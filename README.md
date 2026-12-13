# JAXORA AI

Advanced modular autonomous Telegram AI agent — V1.0.1.

A personal AI assistant controlled through Telegram (Pashto / Dari / English),
built on a foundation designed to grow into a full AI platform with web admin
and user panels in V2.0.0 — without rewriting the backend.

## Features (V1.0.1)

- Telegram bot (aiogram 3, async): `/start /help /status /settings /ask
  /search /memory /tasks /reset /admin`, natural chat, inline keyboards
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
- Plugin architecture with honest status reporting (Gmail, WhatsApp,
  Google Calendar, File Management are structured placeholders in V1)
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
- [CHANGELOG.md](CHANGELOG.md)
