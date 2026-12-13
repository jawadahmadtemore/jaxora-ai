# JAXORA AI

Advanced modular autonomous AI agent — **V2.0.3**.

A personal AI assistant controlled through Telegram (Pashto / Dari / English),
V2 Stage 1 added the web platform backend (auth, AI core, chat API);
Stage 2 added RAG document knowledge + semantic memory and a multi-agent
system; Stage 3 added the Next.js web frontend in `frontend/`; Stage 4
adds real integrations (Google OAuth Gmail/Calendar, WhatsApp Business),
Stripe billing, developer webhooks and API key scopes — each reporting
`not_configured` honestly until the owner's credentials are set. Stage 5
(2.0.0) adds httpOnly-cookie auth, email verification/password reset,
Google login, TOTP MFA, optional Redis/Celery/pgvector/Sentry,
observability (/health/deep, /metrics, JSON logs) and the production
Docker stack. See [docs/RELEASE_2.0.0.md](docs/RELEASE_2.0.0.md).

## Features (Telegram, V1 — preserved)

- Telegram bot (aiogram 3, async): `/start /menu /help /status /settings /ask
  /search /memory /tasks /reset /admin`, natural chat, inline main menu
  and an admin-only Telegram panel (statistics, users, plugins, system)
- OpenAI Responses API with a bounded function-calling loop and safe tools
  only: current datetime, safe calculator (AST, no eval), save/search memory,
  create/list tasks. No shell access, ever.
- Voice messages (OpenAI transcription), documents (.txt/.md/.pdf text
  extraction), image understanding via the Responses API
- Long-term memory (CRUD + keyword search), per-user conversation history,
  tasks, preferences — all user-isolated
- Allowlist authorization (`ADMIN_IDS` / `ALLOWED_USER_IDS`), rate limiting,
  audit log, usage log, prompt-injection guardrails
- Optional real web search via Tavily (`TAVILY_API_KEY`); without a key the
  bot honestly says search is not configured — it never fakes results
- Plugin architecture with honest status reporting (Stage 4: Gmail,
  Google Calendar and WhatsApp are real when configured; File
  Management remains a structured placeholder)
- FastAPI health/status API running alongside the bot
- SQLite locally (Termux-friendly), PostgreSQL-ready for production
  (`requirements-prod.txt`), Alembic migrations, Docker-compatible

## Quick start (Android Termux)

See **[docs/PASHTO_GUIDE.md](docs/PASHTO_GUIDE.md)** for simple Pashto
step-by-step instructions. In short:

```bash
cd ~
unzip JAXORA-AI-v1.0.1.zip
cd JAXORA-AI
pip install -r requirements.txt
cp .env.example .env   # then edit .env with your own values
python scripts/check_env.py
python main.py
```

## Configuration

All secrets come from `.env` (see `.env.example`, every value listed
separately). Never commit `.env`. Required: `TELEGRAM_BOT_TOKEN`,
`ADMIN_IDS`, `OPENAI_API_KEY`.

## Run modes

```bash
python main.py             # bot + FastAPI together
python main.py --bot-only  # Telegram bot only
python main.py --api-only  # FastAPI only (GET /health, /status)
```

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
cd frontend && npm ci && npm test && npm run build
```

## GitHub

Keep the repository **private** during development:

```bash
git clone https://github.com/YOUR_GITHUB_USERNAME/jaxora-ai.git
```

See `docs/PASHTO_GUIDE.md` for creating the private repository and pushing
from Termux, plus update and rollback instructions.

## Deploy on Render (test) / VPS (later)

`render.yaml` is a ready Blueprint: free Python web service,
`pip install -r requirements-prod.txt`, `python main.py`, health check
`/health`. Secrets are entered in the Render dashboard only. The app
binds `0.0.0.0:$PORT` automatically; plain `postgresql://` URLs from
Neon/Render Postgres work as `DATABASE_URL` unchanged. Note: free
services sleep after ~15 idle minutes, and SQLite data on Render is
ephemeral — use Neon PostgreSQL for permanent memory/tasks. For a VPS
(e.g. Hostinger) the included `Dockerfile` runs the same code.

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — architecture, database
  schema, modules, security plan, roadmap V1.0 → V2.1
- [docs/PASHTO_GUIDE.md](docs/PASHTO_GUIDE.md) — Pashto Termux guide
- [docs/RAG_AGENTS.md](docs/RAG_AGENTS.md) — RAG + multi-agent (Stage 2)
- [docs/FRONTEND.md](docs/FRONTEND.md) — Next.js frontend (Stage 3)
- [docs/INTEGRATIONS_BILLING.md](docs/INTEGRATIONS_BILLING.md) — Google/WhatsApp/Stripe/webhooks setup (Stage 4)
- [docs/RELEASE_2.0.0.md](docs/RELEASE_2.0.0.md) — 2.0.0 inventory, credential gates, limitations
- [docs/FREE_KEYS.md](docs/FREE_KEYS.md) — test free first: Gemini/Groq/OpenRouter keys (2.0.2)
- [docs/DEPLOY_RENDER.md](docs/DEPLOY_RENDER.md) / [docs/DEPLOY_HOSTINGER.md](docs/DEPLOY_HOSTINGER.md) — deployment checklists
- [CHANGELOG.md](CHANGELOG.md)


## V2 status (2.0.0)

| Area | Status |
|---|---|
| Phase 1 audit (`docs/AUDIT_V2.md`) | ✅ done |
| Phase 2 DB upgrade + docker-compose | ✅ done |
| Phase 3 web auth/RBAC/API keys/admin API | ✅ done |
| Phase 4 AI core/router, chat API + SSE, quotas/usage | ✅ done |
| Phase 5 RAG / semantic memory | ✅ done (Stage 2) |
| Phase 6 multi-agent system | ✅ done (Stage 2) |
| Phase 7 Next.js frontend + user dashboard | ✅ done (Stage 3) |
| Phase 8 Admin dashboard UI | ✅ basics (Stage 3) |
| Phase 9 integrations (Gmail/Calendar/WhatsApp) | ✅ done (Stage 4, credential-gated) |
| Phase 10 billing / developer ecosystem | ✅ done (Stage 4, Stripe credential-gated) |
| Phase 11 testing/optimization (Redis/Celery/monitoring/pgvector/E2E) | ✅ done (Stage 5, optional infra) |
| Phase 12 production deployment (Hostinger stack, TLS, backups, CI) | ✅ done (Stage 5) |
| Auth hardening (cookie refresh, email verify/reset, Google login, MFA) | ✅ done (Stage 5, credential-gated) |

Web API: `/api/v1` (see `docs/API_V2.md`, `docs/RAG_AGENTS.md`,
`docs/SECURITY_V2.md`,
`docs/MIGRATION_V2.md`). Set `JWT_SECRET` to enable web auth.
