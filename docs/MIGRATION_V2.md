# JAXORA AI V2 — Migration Plan & Phase Status

Version scheme: Stage 1 shipped as **2.0.0a1**, Stage 2 (Phases 5-6) as **2.0.0a2**, Stage 3 (Phases 7-8, Next.js
frontend + dashboards) as **2.0.0a3**, Stage 4 (Phases 9-10,
integrations + billing/developer API) as **2.0.0a4**, Stage 5 (Phases
11-12 + auth hardening) as **2.0.0**. Telegram bot behavior is
preserved at every stage; existing `.env` values keep working, new values
are additive.

| Phase | Scope | Status |
|---|---|---|
| 1 | Full repository audit (`docs/AUDIT_V2.md`) | ✅ Stage 1 |
| 2 | Architecture + DB upgrade (web tables, migration 0002, docker-compose, nginx example) | ✅ Stage 1 |
| 3 | Authentication & security (Argon2id, JWT + refresh rotation, RBAC, API keys, headers, CORS, rate limit, audit) | ✅ Stage 1 |
| 4 | AI core & model router (provider abstraction, retries, fallback, cost/usage, chat API + SSE, quotas) | ✅ Stage 1 |
| 5 | Memory & RAG (embeddings, PDF/DOCX/TXT ingestion, chunking, citations, semantic memory; JSON vectors now, pgvector later) | ✅ Stage 2 |
| 6 | Multi-agent system (8 specialist agents, orchestration, approvals, execution tracking) | ✅ Stage 2 |
| 7 | Frontend & user dashboard (Next.js/React/TS/Tailwind, 8 languages RTL/LTR, chat workspace, streaming UI) | ✅ Stage 3 |
| 8 | Admin dashboard UI (on Stage 1 admin API) | ✅ Stage 3 (basics) |
| 9 | Integrations (Gmail/Calendar OAuth, WhatsApp, web search; cloud storage later) | ✅ Stage 4 |
| 10 | Billing & developer API (Stripe provider, subscriptions, invoices, webhooks, API key scopes; SDK later) | ✅ Stage 4 |
| 11 | Testing & optimization (E2E, structured logging, monitoring, Redis/Celery, pgvector) | ✅ Stage 5 (optional infra, honest fallback) |
| 12 | Production deployment (Hostinger VPS stack, TLS, backups, CI) | ✅ Stage 5 |

## Database migration plan
- `0001_initial` (V1 Telegram tables) is untouched.
- `0002_v2_stage1` adds: `web_users`, `refresh_tokens`, `api_keys`,
  `web_conversations`, `web_messages`, `web_memories`, `web_tasks`,
  `usage_records`, `feature_flags`, plus `audit_logs.web_user_id`.
  Runs on SQLite and PostgreSQL. Downgrade drops only the new tables.
- Quick-start `create_all` also creates new tables on fresh installs;
  existing databases should run `alembic upgrade head` (create_all does
  not add the new audit column to an existing table).
- `0003_v2_stage2` documents/chunks/agent runs/approvals;
  `0004_v2_stage4` integrations/billing/webhooks + API key scopes;
  `0005_v2_stage5` email tokens, web_users auth-hardening columns,
  nullable oauth_states.user_id, optional pgvector column/index
  (PostgreSQL + PGVECTOR_ENABLED only). All additive; Telegram and web
  users remain separate (no account linking yet).

## What each phase added (honest scope)
- **RAG (5):** document upload/ingestion, embeddings provider, pgvector
  (PostgreSQL) with SQLite fallback note, source citations in answers.
- **Multi-agent (6):** specialist agent definitions on the Phase 4 router,
  delegation + tool permissions + human approval for sensitive actions.
- **Frontend (7-8):** Next.js app consuming `/api/v1` (auth, chat SSE,
  memory, tasks, usage, admin). 8 languages with RTL for ps/fa/ar/ur.
- **Integrations (9):** real OAuth flows; nothing simulated.
- **Billing (10):** payment-provider abstraction; plans/quotas already
  enforced from Stage 1, payments only when a provider is configured.
- **Deployment (12):** docker-compose + nginx + TLS on VPS; Render remains
  the test environment (free tier sleeps; SQLite there is ephemeral —
  use Neon/PostgreSQL + JWT_SECRET for real web data).
