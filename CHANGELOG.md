# Changelog

## 2.0.0a4 — V2 Stage 4 (Phases 9-10): integrations + billing + developer API

- Google OAuth (authorization code, hashed single-use state, Fernet-
  encrypted tokens at rest, auto-refresh): Gmail list/read/send
  (confirm required), Calendar list/create; honest 503/409 when not
  configured/connected. Disconnect deletes stored tokens.
- WhatsApp Business Cloud API: admin-only send (confirm required),
  webhook verification + X-Hub-Signature-256 validation, inbound
  messages stored/deduplicated, optional AI auto-reply (default off).
- Agent tools gmail_search/calendar_list/calendar_create (honest error
  when Google not connected); gmail_send/whatsapp_send are sensitive
  tools behind the human-approval flow.
- Stripe billing via provider abstraction (direct HTTPS, no SDK):
  plans/checkout/customer portal/subscription/invoices, webhook HMAC
  signature verification, idempotent event handling, plan
  upgrade/downgrade, subscription.changed developer webhook. Without
  keys: honest 503, UI shows not-configured, no payment taken.
- Developer webhooks: CRUD, shown-once secret (hash stored), HMAC
  signed deliveries with bounded retries + delivery log, events
  chat.completed/document.uploaded/agent.completed/
  subscription.changed; private-IP URLs rejected.
- API key scopes (chat/documents/agents/read) enforced for X-API-Key
  requests; legacy keys keep full access; JWT unaffected.
- Frontend: /dashboard/integrations, /dashboard/billing,
  /dashboard/developer pages; pricing checkout buttons with honest
  not-configured state; settings API-key scope picker; en/ps/fa
  strings. Frontend build passes (20 routes).
- Alembic 0004; new dep cryptography. Docs:
  docs/INTEGRATIONS_BILLING.md (Google/Meta/Stripe setup), API_V2
  additions, Pashto guide Stage 4, render.yaml new sync:false vars.

## 2.0.0a3 — V2 Stage 3 (Phases 7-8): Next.js frontend + dashboards

- frontend/: Next.js 15 App Router + React 19 + TypeScript + Tailwind 3
  (pinned versions, package-lock included; build + typecheck pass)
- Public pages: landing, features, pricing (backend quotas), docs,
  contact (honest mailto, no fake form), privacy, terms
- Auth UI: login/register/logout, refresh-token rotation in API client
  (401 -> refresh once -> retry), honest 503 when JWT_SECRET unset;
  access token in memory, refresh in localStorage (tradeoff documented)
- User dashboard: streaming chat workspace (SSE, markdown/code copy,
  conversation search, model selection, regenerate/copy/export .md,
  document attach, browser voice input), documents (upload/search/ask
  with citations), agents (run/history/approvals), memory, tasks,
  settings (profile/language/usage vs quota/API keys/export/delete,
  plan display — billing not yet available, labelled honestly)
- Admin UI basics (role-guarded, backend enforces): stats, users
  suspend/activate/role/plan, feature flags, audit logs
- i18n: 8 languages, full en/ps/fa, partial ar/ur/es/fr/de with English
  fallback; RTL for ps/fa/ar/ur; dark/light theme persisted
- render.yaml: second free web service jaxora-frontend (rootDir
  frontend) + CORS_ORIGINS on backend; frontend/Dockerfile for VPS
- Docs: docs/FRONTEND.md, SECURITY_V2 token-storage note, Pashto guide
  Stage 3. Backend/Telegram preserved; no new backend endpoints.

## 2.0.0a2 — V2 Stage 2 (Phases 5-6): RAG + multi-agent

- Phase 5 RAG: document upload (PDF/DOCX/TXT/MD, size/type/quota checks),
  sentence-aware chunking, OpenAI embeddings (EMBEDDING_MODEL), semantic
  search + ask-with-citations (honest not-found), documents/chunks tables
  (Alembic 0003), JSON vectors + Python cosine (SQLite/Postgres; pgvector
  later), 503 without OPENAI_API_KEY — never fake vectors
- Semantic memory: web_memories.embedding, lazy embed on write, hybrid
  GET /memory/search with honest keyword fallback
- Phase 6 multi-agent: 8 specialized agents (en/ps/fa), keyword routing
  (+ optional LLM routing), bounded orchestrator with per-agent tool
  permissions (denied steps recorded), agent_runs/agent_steps history,
  human approval for deletions (approve executes, reject cancels),
  usage/quota integration, Telegram /agents list command
- Docs: docs/RAG_AGENTS.md, API_V2 additions, Pashto guide Stage 2
- New deps: python-docx, python-multipart. Telegram bot preserved.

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
