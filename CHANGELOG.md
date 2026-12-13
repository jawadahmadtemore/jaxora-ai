# Changelog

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
