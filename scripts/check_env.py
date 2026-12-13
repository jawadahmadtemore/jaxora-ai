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
for p in plugin_statuses(s):
    print(f"plugin {p['name']}: {p['status']}")
