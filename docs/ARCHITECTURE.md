# JAXORA AI — Architecture (V1.0.0)

## 1. Architecture plan

```
Telegram ──► aiogram 3 handlers (app/bot) ──► services (app/services, app/memory)
                                                  │            │
FastAPI (app/api) ── /health /status ─────────────┘            ▼
                                          AI engine (app/ai) ──► OpenAI Responses API
                                                  │  function calling (bounded loop)
                                                  ▼
                                          Tool registry (app/tools) — allowlist only
Database: SQLAlchemy 2 async ── SQLite (local/Termux) | PostgreSQL (production)
Plugins: app/plugins registry — honest status, real web search with Tavily key
```

`main.py` runs bot polling + FastAPI together (`asyncio.gather`), or either
alone with `--bot-only` / `--api-only`. The V2 admin/user panels will mount on
the same FastAPI app and call the same service layer as Telegram — no rewrite.

## 2. Database schema

| Table | Purpose |
|---|---|
| `users` | telegram_id (unique), username, language, role (user/admin), is_active |
| `messages` | short-term conversation history per user |
| `memories` | long-term memory per user (CRUD + keyword search) |
| `tasks` | to-do items per user (title, is_done, timestamps) |
| `usage_logs` | AI/search usage events + token counts |
| `audit_logs` | security/admin actions (telegram id, action, detail) |
| `preferences` | per-user key/value settings (unique user+key) |
| `plugin_status` | plugin name/status for V2 panel display |

Quick start creates tables automatically (SQLite). Production: run
`alembic upgrade head` (initial migration `0001_initial` matches the models).
PostgreSQL: set `DATABASE_URL=postgresql+asyncpg://...` and install
`requirements-prod.txt` (asyncpg is kept out of the base requirements because
it can need compilation on Android/Termux; local V1 uses SQLite).

## 3. Modules

- `app/core` — settings (pydantic-settings, env-only secrets), i18n (ps/fa/en)
- `app/ai` — OpenAI Responses client, system prompt + guardrails, tool loop,
  transcription; client is injectable for tests
- `app/bot` — aiogram router, keyboards, authorization gate, media handlers
- `app/api` — FastAPI health/status (V2 panels mount here)
- `app/database` — models + async engine/session factory
- `app/memory` — long-term memory service (user-isolated)
- `app/tools` — tool schemas, allowlist dispatch, safe calculator/datetime
- `app/plugins` — plugin base + registry; Gmail/WhatsApp/Calendar/File are
  structured placeholders reporting `not_configured`; Web Search is real
  with `TAVILY_API_KEY`
- `app/integrations` — integration notes; real adapters land behind plugins
- `app/security` — allowlist authorization states, sliding-window rate limiter
- `app/services` — users, history, tasks, usage, audit, admin stats, pruning
- `app/utils` — message chunking, document text extraction (txt/md/pdf)

## 4. Security plan

- Secrets only from environment/`.env`; `.env.example` has placeholders only;
  `.env`, databases and caches are git-ignored and excluded from ZIPs
- Allowlist auth: if neither `ADMIN_IDS` nor `ALLOWED_USER_IDS` is set, the
  bot refuses AI and replies with the sender's Telegram ID + setup steps
- Admin-only `/admin` (stats, user list, suspend/activate, plugin status)
- Rate limiting per user, input/document/voice size limits, user isolation
  on every query (memory/tasks/history filtered by owner)
- Tool allowlist: no shell, no eval (AST calculator), bounded tool loop;
  tool failures return errors the model must report honestly
- Prompt-injection guardrails in the system prompt; destructive actions
  (reset, memory delete) require inline-keyboard confirmation
- Audit log for admin/security actions; usage log for cost tracking
- Backup/recovery: copy the SQLite file (or `pg_dump`); retention pruning via
  `MEMORY_RETENTION_DAYS` + `prune_old_data()`

## 5. Roadmap

- **V1.0.0** — Telegram AI agent (this release)
- **V1.1.0** — advanced memory + voice improvements
- **V1.2.0** — web search expansion + Gmail (real OAuth integration)
- **V1.3.0** — WhatsApp Business + more integrations
- **V1.4.0** — advanced task automation
- **V2.0.0** — professional Admin Panel + User Panel (RBAC, same services)
- **V2.1.0** — subscriptions / commercial features

Every update: preserve `.env` and user data, ship Alembic migrations, a
complete ZIP, tests, changelog and rollback instructions.
