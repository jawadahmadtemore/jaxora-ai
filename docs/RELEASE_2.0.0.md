# JAXORA AI 2.0.0 — Release Notes

Final V2 release (Stage 5: Phase 11 quality/optimization + Phase 12
production deployment + auth hardening). All Telegram V1 behavior and
Stages 1-4 APIs are preserved; every new infrastructure piece is
optional and degrades honestly (SQLite + in-memory defaults still work
on Android Termux and Render free).

## What is included (done and tested)

### Telegram agent (V1, preserved)
- aiogram 3 bot: /start /help /status /settings /ask /search /memory
  /tasks /reset /admin /agents; Pashto/Dari/English; natural chat
- OpenAI Responses API, bounded function calling, safe tools only
  (datetime, AST calculator, memory, tasks, RAG search, Gmail/Calendar
  read tools when connected; sends behind human approval). No shell.
- Voice transcription, document text extraction, image understanding
- Allowlist auth, rate limiting (Redis-shared when REDIS_URL set),
  audit/usage logs, prompt-injection guardrails

### Web platform (Stages 1-4)
- Auth: Argon2id passwords, JWT access tokens, refresh rotation with
  reuse detection, RBAC, API keys with scopes, admin API + UI
- AI core: model router/allowlist, retries, fallback model, token/cost
  tracking, plan quotas, chat API + SSE streaming
- RAG: PDF/DOCX/TXT/MD ingestion, chunking, embeddings, semantic search,
  cited answers, semantic memory (JSON vectors + Python cosine default;
  optional pgvector on PostgreSQL, see below)
- Multi-agent: 8 specialist agents, routing, per-agent tool allowlists,
  execution tracking, human approval for sensitive actions
- Frontend: Next.js 15 + React 19 + TypeScript + Tailwind; public pages,
  auth, streaming chat workspace, documents, agents, memory, tasks,
  settings, integrations, billing, developer, admin; 8 languages
  (en/ps/fa full, ar/ur/es/fr/de partial with English fallback), RTL,
  dark/light, responsive
- Integrations (real code, credential-gated): Google OAuth Gmail +
  Calendar (Fernet-encrypted tokens), WhatsApp Business send/webhook,
  Tavily web search
- Billing/developer: Stripe checkout/portal/webhooks with signature
  verification and idempotency, plan sync, invoices; developer
  webhooks (HMAC-signed, retries, delivery log)

### Stage 5 / 2.0.0 additions
- **httpOnly cookie refresh auth**: refresh token in an httpOnly,
  Secure, SameSite cookie (`COOKIE_SECURE/DOMAIN/SAMESITE`); access
  token memory-only in the frontend; body-token refresh still accepted
  for API clients. CORS stays explicit-origin allowlist.
- **Email verification + password reset**: hashed single-use tokens,
  SMTP via stdlib (`SMTP_*`); honest 503 when SMTP is unset;
  `REQUIRE_EMAIL_VERIFICATION` gate (default off); reset revokes all
  refresh sessions. Frontend: /verify-email, /forgot-password,
  /reset-password.
- **Google OAuth login**: `/auth/google/start|callback`,
  `/auth/providers`; creates/links verified-email users; MFA accounts
  are not bypassed. Needs `GOOGLE_LOGIN_REDIRECT_URI` registered.
- **MFA (TOTP)**: setup/enable/disable, encrypted secret
  (`INTEGRATION_ENCRYPTION_KEY` required, honest 503 otherwise),
  recovery codes shown once (hashes stored), login `mfa_required`
  signal + code field in UI, settings MFA section.
- **Redis optional**: API rate limiting + feature-flag cache
  (`REDIS_URL`); unreachable/unset = in-memory fallback with warning.
- **Celery optional**: document embedding + webhook delivery queued
  when `CELERY_BROKER_URL` is set (worker in docker-compose profile /
  prod stack); synchronous inline fallback otherwise, same code path.
- **Observability**: `LOG_FORMAT=json` structured logs with request
  IDs (`X-Request-ID` in/out), `/health` liveness, `/health/deep`
  per-dependency status, `/metrics` Prometheus text (in-process HTTP
  counters + database token/cost totals), optional Sentry
  (`SENTRY_DSN`, requirements-prod).
- **pgvector optional**: migration 0005 adds `embedding_vec` + ivfflat
  index only on PostgreSQL with `PGVECTOR_ENABLED=true`; search uses
  pgvector then, JSON cosine otherwise. Untested live without a
  PostgreSQL+pgvector server (prod compose uses pgvector/pgvector:pg16).
- **Deployment**: `docker-compose.prod.yml` (backend, worker, frontend,
  PostgreSQL+pgvector, Redis, nginx; healthchecks, restart policies,
  volumes), `deploy/nginx.prod.conf` (TLS placeholders, SSE, upload
  size), `scripts/backup.sh` / `restore.sh` / `deploy_hostinger.sh`,
  `docs/DEPLOY_HOSTINGER.md`, `docs/DEPLOY_RENDER.md`, CI runs backend
  pytest + frontend Vitest + Next build.
- **Tests**: backend pytest suite (mocked OpenAI/Google/Stripe/SMTP/
  Redis) incl. full-flow E2E; frontend Vitest unit tests (i18n
  fallback, API refresh-cookie logic). Exact counts in the delivery
  report / CI.

## Credential-gated (works only with the owner's accounts/keys)

| Feature | Needs |
|---|---|
| Telegram bot | BotFather token + owner Telegram ID |
| AI chat/voice/image/embeddings | OpenAI API key |
| Web search | Tavily API key |
| Gmail/Calendar + Google login | Google Cloud OAuth client (+ encryption key; Gmail restricted scopes need Google verification for public users) |
| WhatsApp | Meta WhatsApp Business app/token/phone-number-id (24h window/template rules apply) |
| Stripe billing | Stripe account, products/prices, webhook secret |
| Email verify/reset | SMTP provider account |
| MFA | INTEGRATION_ENCRYPTION_KEY only |
| Redis/Celery/Sentry/pgvector | Servers/DSN as documented; all optional |

Without each credential the feature reports not-configured honestly;
nothing is simulated and no payment/email/message is faked.

## Known limitations / future work (honest)

- **Never live-tested yet** at release time: real Telegram, OpenAI,
  Google, Meta, Stripe, SMTP, Render deploy, Hostinger VPS, and the
  owner's Android/Termux phone still need a real test pass.
- Render free services sleep after ~15 idle minutes; SQLite there is
  ephemeral — use Neon/PostgreSQL for permanent data. Celery worker on
  Render is a paid service; free tier runs jobs inline.
- JSON-vector RAG loads the user's chunk vectors into memory — fine at
  personal scale; pgvector path exists for larger corpora (untested live).
- ar/ur/es/fr/de UI translations are partial (English fallback).
- No cloud-storage integration, no SDK packages, no organization/team
  accounts, no video analysis; account linking between Telegram and web
  users is not implemented.
- `/metrics` counters are per-process and reset on restart.
- Cost figures are configurable estimates, not provider invoices.
