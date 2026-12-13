import pytest

from app.core.config import Settings, normalize_database_url
from app.core.i18n import STRINGS, t
from app.plugins.registry import plugin_statuses, web_search
from app.security.auth import RateLimiter, authorization_state
from app.tools.builtin import safe_calculate
from app.utils.text import chunk_text, extract_document_text


def test_config_parses_ids():
    s = Settings(admin_ids="111, 222", allowed_user_ids="333")
    assert s.admin_ids == [111, 222] and s.allowed_user_ids == [333]
    assert s.is_admin(111) and s.is_allowed(333) and not s.is_allowed(999)


def test_render_port_env(monkeypatch):
    # Render sets PORT: it wins for the port, host opens to 0.0.0.0.
    monkeypatch.setenv("PORT", "10000")
    monkeypatch.delenv("API_HOST", raising=False)
    monkeypatch.delenv("API_PORT", raising=False)
    s = Settings(_env_file=None)
    assert s.api_port == 10000 and s.api_host == "0.0.0.0"
    # Explicit API_HOST is respected even when PORT is set.
    monkeypatch.setenv("API_HOST", "127.0.0.1")
    s = Settings(_env_file=None)
    assert s.api_port == 10000 and s.api_host == "127.0.0.1"


def test_termux_defaults_without_port(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.delenv("API_HOST", raising=False)
    monkeypatch.delenv("API_PORT", raising=False)
    s = Settings(_env_file=None)
    assert s.api_host == "127.0.0.1" and s.api_port == 8000
    monkeypatch.setenv("API_PORT", "9000")
    assert Settings(_env_file=None).api_port == 9000


def test_database_url_normalization():
    assert normalize_database_url("sqlite+aiosqlite:///./jaxora.db") == \
        "sqlite+aiosqlite:///./jaxora.db"
    assert normalize_database_url("") == "sqlite+aiosqlite:///./jaxora.db"
    assert normalize_database_url("postgres://u:p@host:5432/db") == \
        "postgresql+asyncpg://u:p@host:5432/db"
    assert normalize_database_url("postgresql://u:p@host/db") == \
        "postgresql+asyncpg://u:p@host/db"
    # Neon-style URL: sslmode converted, channel_binding dropped.
    neon = ("postgresql://u:p@ep-example.aws.neon.tech/db"
            "?sslmode=require&channel_binding=require")
    assert normalize_database_url(neon) == \
        "postgresql+asyncpg://u:p@ep-example.aws.neon.tech/db?ssl=require"
    assert normalize_database_url(
        "postgresql+asyncpg://u:p@host/db?sslmode=disable") == \
        "postgresql+asyncpg://u:p@host/db"
    # Settings applies the same normalization.
    s = Settings(_env_file=None, database_url="postgres://u:p@host/db?sslmode=require")
    assert s.database_url == "postgresql+asyncpg://u:p@host/db?ssl=require"


def test_auth_states(settings):
    assert authorization_state(settings, 111) == "admin"
    assert authorization_state(settings, 222) == "allowed"
    assert authorization_state(settings, 999) == "denied"
    assert authorization_state(Settings(), 111) == "setup_needed"


def test_i18n_complete():
    keys = set(STRINGS["en"])
    for lang in ("ps", "fa"):
        assert set(STRINGS[lang]) == keys, lang
        assert all(STRINGS[lang][k].strip() for k in keys)
    assert "123" in t("ps", "not_authorized", id=123)


def test_calculator():
    assert safe_calculate("2 + 3 * 4") == 14
    assert safe_calculate("sqrt(16) + 2**3") == 12
    for bad in ["__import__('os')", "open('x')", "1;2", "x+1", "9**999"]:
        with pytest.raises(Exception):
            safe_calculate(bad)


def test_rate_limiter():
    rl = RateLimiter(per_minute=3)
    assert [rl.allow(1, now=100.0 + i) for i in range(4)] == [True, True, True, False]
    assert rl.allow(2, now=100.0)
    assert rl.allow(1, now=200.0)


def test_plugins_honest_status(settings):
    statuses = {p["name"]: p["status"] for p in plugin_statuses(settings)}
    assert statuses["gmail"] == "not_configured"
    assert statuses["whatsapp"] == "not_configured"
    assert statuses["web_search"] == "not_configured"  # no Tavily key in fixture
    settings.tavily_api_key = "x"
    statuses = {p["name"]: p["status"] for p in plugin_statuses(settings)}
    assert statuses["web_search"] == "ready"


@pytest.mark.asyncio
async def test_web_search_refuses_without_key(settings):
    with pytest.raises(RuntimeError):
        await web_search(settings, "anything")


def test_chunk_and_extract():
    assert all(len(c) <= 100 for c in chunk_text("x\n" * 300, 100))
    assert extract_document_text("a.txt", "سلام".encode()) == "سلام"
    with pytest.raises(ValueError):
        extract_document_text("a.exe", b"x")


def test_empty_and_comma_id_env_values(monkeypatch):
    """Regression: Render empty ALLOWED_USER_IDS crashed pydantic-settings JSON decode."""
    from app.core.config import Settings
    monkeypatch.setenv("ALLOWED_USER_IDS", "")
    monkeypatch.setenv("ADMIN_IDS", "111, 222")
    s = Settings(_env_file=None)
    assert s.allowed_user_ids == []
    assert s.admin_ids == [111, 222]
