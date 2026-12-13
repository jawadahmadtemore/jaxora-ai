# Changelog

## 2.0.0a1 — V2 Stage 1 (Phases 1-4): web backend foundation

- Phase 1 audit: docs/AUDIT_V2.md; migration plan: docs/MIGRATION_V2.md
- Phase 2 DB: web_users, refresh_tokens, api_keys, web_conversations,
  web_messages, web_memories, web_tasks, usage_records, feature_flags
  (Alembic 0002, SQLite + PostgreSQL), docker-compose (app+Postgres+Redis),
  deploy/nginx.example.conf
- Phase 3 auth/security: Argon2id, JWT access + rotating refresh tokens
  with reuse rejection, RBAC, API keys (hashed, shown once), security
  headers, CORS allowlist, API rate limiting, audit logging, data
  export/delete, admin API (users/stats/audit/feature flags)
- Phase 4 AI core: provider abstraction + model router (AI_MODELS
  allowlist, retries, AI_FALLBACK_MODEL), token/cost usage records,
  plan quotas, POST /api/v1/chat + SSE /api/v1/chat/stream, conversations/
  memory/tasks CRUD, 8 profile languages (en ps fa ar es fr de ur)
- Telegram bot unchanged. No frontend/RAG/multi-agent/billing yet
  (later V2 stages). New deps: PyJWT, argon2-cffi.

## 1.0.1 — Render-ready

- Respect platform `PORT` env var (Render): binds `0.0.0.0:$PORT`;
  Termux defaults stay `127.0.0.1:8000`
- `DATABASE_URL` normalization: plain `postgresql://` / `postgres://`
  URLs (Neon, Render Postgres) auto-convert to `postgresql+asyncpg://`,
  including `sslmode` handling
- Added `render.yaml` Blueprint (free web service, `/health` check,
  secrets entered in Render dashboard only)
- Pashto guide: Render deployment + Hostinger VPS note
- No feature changes; V1.0.0 behavior preserved

## 1.0.0 — Initial release

- Telegram AI agent (aiogram 3): commands, natural chat, inline keyboards,
  Pashto/Dari/English UI
- OpenAI Responses API + bounded function-calling loop with safe tools
  (datetime, AST calculator, memory, tasks)
- Voice transcription, document text extraction (txt/md/pdf), image input
- Long-term memory CRUD + search, conversation history, tasks, preferences
- Allowlist authorization, admin commands, rate limiting, audit/usage logs
- Optional Tavily web search (real only with a key; honest otherwise)
- Plugin registry with honest `not_configured` placeholders
- FastAPI `/health` + `/status`, SQLite default, PostgreSQL-ready, Alembic
  initial migration, Docker, GitHub Actions CI, pytest suite (mocked OpenAI)
