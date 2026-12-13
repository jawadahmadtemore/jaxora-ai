"""Environment-based configuration. Secrets come only from the environment / .env."""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _parse_ids(value):
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple)):
        return [int(v) for v in value]
    return [int(p.strip()) for p in str(value).replace(";", ",").split(",") if p.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Telegram
    telegram_bot_token: str = ""
    admin_ids: list[int] = Field(default_factory=list)
    allowed_user_ids: list[int] = Field(default_factory=list)

    # OpenAI
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_transcription_model: str = "gpt-4o-mini-transcribe"
    openai_timeout_seconds: float = 60.0
    ai_max_tool_iterations: int = 5
    ai_max_output_tokens: int = 1500
    ai_history_limit: int = 20

    # Database: SQLite by default; PostgreSQL via
    # postgresql+asyncpg://user:pass@host:5432/dbname (see requirements-prod.txt)
    database_url: str = "sqlite+aiosqlite:///./jaxora.db"

    # API server
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    # Optional web search (real only when a key is configured)
    tavily_api_key: str = ""

    # Limits / retention
    rate_limit_per_minute: int = 20
    max_input_chars: int = 8000
    max_document_bytes: int = 5 * 1024 * 1024
    max_voice_bytes: int = 20 * 1024 * 1024
    memory_retention_days: int = 0  # 0 = keep forever
    default_language: str = "ps"
    log_level: str = "INFO"

    _ids = field_validator("admin_ids", "allowed_user_ids", mode="before")(
        classmethod(lambda cls, v: _parse_ids(v))
    )

    @field_validator("default_language")
    @classmethod
    def _lang(cls, v: str) -> str:
        return v if v in ("ps", "fa", "en") else "ps"

    @property
    def auth_configured(self) -> bool:
        return bool(self.admin_ids or self.allowed_user_ids)

    def is_admin(self, telegram_id: int) -> bool:
        return telegram_id in self.admin_ids

    def is_allowed(self, telegram_id: int) -> bool:
        return self.is_admin(telegram_id) or telegram_id in self.allowed_user_ids


@lru_cache
def get_settings() -> Settings:
    return Settings()
