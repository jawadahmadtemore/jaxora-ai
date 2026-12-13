# JAXORA AI — V2 Phase 1 Repository Audit

Audited version: V1.0.1 (commit `200bc4e`, 21 tests). Method: read every
source file (bot handlers, AI client, services, memory, tools, plugins,
security, config, models, migrations, API, tests, Dockerfile, render.yaml).

## Current architecture (V1.0.1)

- `main.py` runs aiogram 3 Telegram polling + FastAPI (`/health`, `/status`)
  in one process (`--bot-only` / `--api-only` options).
- `app/ai/client.py`: OpenAI Responses API, bounded function-calling loop,
  injectable client (mocked in tests), voice transcription.
- Safe tools only (datetime, AST calculator, memory, tasks); no shell.
- SQLAlchemy 2 async; SQLite default, PostgreSQL via `DATABASE_URL`
  normalization (Neon/Render URLs, sslmode conversion); Alembic `0001`.
- Allowlist Telegram auth (`ADMIN_IDS`/`ALLOWED_USER_IDS`), in-memory rate
  limiter, audit/usage logs, ps/fa/en i18n, honest plugin placeholders.
- Render-ready (`PORT`/`0.0.0.0`, `render.yaml`), Dockerfile, CI.

## Findings

### Security gaps (addressed in Stage 1 where noted)
1. No web authentication at all — no users/passwords/JWT/RBAC for a web
   platform. → Stage 1 Phase 3.
2. No security headers / CORS policy on FastAPI. → Stage 1 middleware.
3. Rate limiter is in-memory, single-process, Telegram-only; API had none.
   → Stage 1 API limiter (still in-memory; Redis later).
4. `/status` exposes model name + plugin states unauthenticated (low risk,
   kept; no secrets). Consider restricting in production.
5. Usage log records tokens but no cost, no quotas — cost abuse possible
   if allowlist grows. → Stage 1 usage_records + quotas (web).
6. Prompt-injection guardrails exist in system prompt; tool allowlist is
   enforced. Good. No output filtering beyond that.
7. Secrets handling is correct: env-only, `.env.example`, `.gitignore`
   covers `.env`/DB; verified no secrets in repo history of V1 commits.

### Bugs / robustness
8. `init_db` uses `create_all` (quick-start) — new columns on existing
   tables are NOT added by `create_all`; production must run Alembic.
   Documented; migration `0002` provided.
9. SQLite foreign keys are not enforced by default (no PRAGMA), so
   `ondelete=CASCADE` may not fire locally. Stage 1 delete-account removes
   rows explicitly. TODO: enable FK pragma for SQLite connections.
10. Telegram message content truncated at 20,000 chars silently.
11. AI token counts only from the last tool-loop response (undercounts
    multi-tool turns). Web router sums across iterations; Telegram client
    should be aligned in a later stage.
12. No retry/fallback on transient OpenAI errors in Telegram path.
    Web router has both; align later.

### Missing features vs V2 vision
13. No web frontend, RAG/embeddings, multi-agent, billing, OAuth/MFA/
    email verification, Gmail/Calendar/WhatsApp real integrations,
    Redis/Celery, vector search, TTS, video. All later phases (see
    MIGRATION_V2.md) — none are faked in Stage 1.
14. Memory search is keyword `ILIKE`, not semantic.
15. Only 3 UI languages (ps/fa/en); web profile now validates 8.

### Tech debt
16. `app/bot/handlers.py` is the largest file (~400 lines) — acceptable,
    split when commands grow.
17. No structured JSON logging / metrics / tracing yet (Phase 11).
18. `requirements.txt` ranges are wide; pin tighter before public release.
19. Tests mock OpenAI well but have no live integration tests (by design;
    need real keys).

## Verdict
Solid, honest V1 foundation. Stage 1 builds the web backend on top without
touching Telegram behavior: DB upgrade, auth/RBAC/API keys, AI core/router,
chat API + SSE, quotas/usage, admin API, docker-compose.
