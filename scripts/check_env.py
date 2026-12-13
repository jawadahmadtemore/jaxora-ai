"""Check configuration without printing secrets: python scripts/check_env.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.core.config import get_settings  # noqa: E402
from app.plugins.registry import plugin_statuses  # noqa: E402

s = get_settings()
print("TELEGRAM_BOT_TOKEN:", "set" if s.telegram_bot_token else "MISSING")
print("ADMIN_IDS:", s.admin_ids or "MISSING (bot will refuse AI until set)")
print("ALLOWED_USER_IDS:", s.allowed_user_ids)
print("OPENAI_API_KEY:", "set" if s.openai_api_key else "MISSING")
print("OPENAI_MODEL:", s.openai_model)
print("DATABASE_URL scheme:", s.database_url.split("://")[0])
print("TAVILY_API_KEY:", "set (web search on)" if s.tavily_api_key else "not set (web search off)")
print("JWT_SECRET:", "set" if s.jwt_secret else "MISSING (web auth off)")
print("REDIS_URL:", "set" if s.redis_url else "empty (in-memory fallback)")
print("CELERY_BROKER_URL:", "set" if s.celery_broker_url else "empty (jobs inline)")
print("SMTP:", "configured" if s.smtp_configured else "not configured (email off)")
print("GOOGLE_LOGIN:", "configured" if s.google_login_configured else "not configured")
print("SENTRY_DSN:", "set" if s.sentry_dsn else "empty (off)")
print("PGVECTOR_ENABLED:", s.pgvector_enabled)
for p in plugin_statuses(s):
    print(f"plugin {p['name']}: {p['status']}")
