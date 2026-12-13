"""Environment-based configuration. Secrets come only from the environment / .env."""
from __future__ import annotations

from functools import lru_cache
from typing import Annotated
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEFAULT_DATABASE_URL = "sqlite+aiosqlite:///./jaxora.db"


def normalize_database_url(value: str) -> str:
    """Accept plain PostgreSQL URLs (Neon/Render) and make them async-ready.

    - ``postgres://`` / ``postgresql://`` -> ``postgresql+asyncpg://``
    - ``sslmode`` (libpq) is converted to asyncpg's ``ssl`` parameter;
      ``channel_binding`` (unsupported by asyncpg) is dropped.
    - SQLite and already-async URLs are returned unchanged.
    - Empty value falls back to the local SQLite default.
    """
    url = (value or "").strip()
    if not url:
        return DEFAULT_DATABASE_URL
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+asyncpg://" + url[len(prefix):]
            break
    if not url.startswith("postgresql+asyncpg://"):
        return url
    parts = urlsplit(url)
    params = dict(parse_qsl(parts.query, keep_blank_values=True))
    sslmode = params.pop("sslmode", None)
    params.pop("channel_binding", None)
    if sslmode and "ssl" not in params:
        mode = sslmode.strip().lower()
        if mode in ("require", "verify-ca", "verify-full"):
            params["ssl"] = "require"
        elif mode in ("prefer", "allow"):
            params["ssl"] = "prefer"
        # "disable" -> no ssl parameter (plain connection)
    return urlunsplit(parts._replace(query=urlencode(params)))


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
    admin_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)
    allowed_user_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)

    # OpenAI
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_transcription_model: str = "gpt-4o-mini-transcribe"
    openai_timeout_seconds: float = 60.0
    ai_max_tool_iterations: int = 5
    ai_max_output_tokens: int = 1500
    ai_history_limit: int = 20

    # Database: SQLite by default; PostgreSQL via DATABASE_URL.
    # Plain postgresql:// / postgres:// URLs (Neon, Render) are normalized
    # to postgresql+asyncpg:// automatically (see normalize_database_url).
    database_url: str = DEFAULT_DATABASE_URL

    # API server. Local/Termux default: 127.0.0.1:8000.
    # On Render (and similar hosts) the platform sets PORT; when PORT is
    # present it wins for the port and the host defaults to 0.0.0.0
    # unless API_HOST was explicitly set.
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    port: int | None = Field(default=None, gt=0, lt=65536)  # env: PORT

    # Optional web search (real only when a key is configured)
    tavily_api_key: str = ""

    # --- V2 web platform (Stage 1) ---
    jwt_secret: str = ""  # env JWT_SECRET; empty = web auth returns 503
    jwt_access_minutes: int = 30
    refresh_token_days: int = 30
    cors_origins: str = ""
    admin_emails: str = ""  # comma-separated; these emails get admin role
    api_rate_limit_per_minute: int = 120  # comma-separated allowlist, empty = no CORS
    ai_models: str = ""  # comma-separated allowlist; empty = [OPENAI_MODEL]
    ai_fallback_model: str = ""
    ai_retry_attempts: int = 2
    ai_input_price_per_1k: float = 0.00015  # estimate only, USD
    ai_output_price_per_1k: float = 0.0006  # estimate only, USD
    quota_free_tokens: int = 100000
    quota_free_messages: int = 200
    quota_pro_tokens: int = 1000000
    quota_pro_messages: int = 2000
    quota_business_tokens: int = 5000000
    quota_business_messages: int = 10000
    quota_enterprise_tokens: int = 0  # 0 = unlimited
    quota_enterprise_messages: int = 0

    # --- V2 Stage 2: RAG + multi-agent ---
    embedding_model: str = "text-embedding-3-small"
    embedding_price_per_1k: float = 0.00002  # estimate only, USD
    max_upload_mb: int = 10
    chunk_size: int = 1200  # characters per document chunk
    chunk_overlap: int = 200
    rag_top_k: int = 5
    rag_min_score: float = 0.0  # cosine floor for RAG answers
    max_agent_steps: int = 6
    agent_model_routing: bool = False  # optional LLM classification fallback
    quota_free_documents: int = 20
    quota_pro_documents: int = 200
    quota_business_documents: int = 1000
    quota_enterprise_documents: int = 0  # 0 = unlimited

    # --- V2 Stage 4: integrations + billing + developer API ---
    # Fernet key encrypting stored integration tokens at rest. Without it
    # connecting an integration returns an honest 503. Generate:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    integration_encryption_key: str = ""
    # Google OAuth (Gmail + Calendar), one OAuth client for both.
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = ""  # e.g. https://YOUR-API/api/v1/integrations/google/callback
    # WhatsApp Business Cloud API (Meta app).
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_auto_reply: bool = False
    # Stripe billing (prices are Stripe Price IDs, price_...).
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_price_pro: str = ""
    stripe_price_business: str = ""
    stripe_price_enterprise: str = ""
    # Public frontend URL for Stripe checkout/portal return links.
    frontend_url: str = ""
    # Outbound user-webhook delivery attempts (bounded retry).
    webhook_max_attempts: int = 3

    # --- V2 Stage 5 (2.0.0): optional infra + auth hardening ---
    # Redis: rate limiting + feature-flag cache. Empty/unreachable =
    # in-memory fallback (Render free / Termux keep working).
    redis_url: str = ""
    # Celery broker (e.g. redis://redis:6379/1). Empty = background jobs
    # (document embedding, webhook delivery) run synchronously inline.
    celery_broker_url: str = ""
    celery_result_backend: str = ""
    # Observability
    log_format: str = "text"  # text | json
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.0
    # pgvector (PostgreSQL + extension only; JSON cosine stays default)
    pgvector_enabled: bool = False
    embedding_dimensions: int = 1536
    # Refresh-token cookie (httpOnly). COOKIE_SECURE=true behind HTTPS;
    # set false only for plain-http local development.
    cookie_secure: bool = True
    cookie_domain: str = ""
    cookie_samesite: str = "lax"  # lax | strict | none (none needs Secure)
    # Email (verification + password reset) via SMTP. Unset = endpoints
    # return an honest 503; tokens are never logged unless debug is on.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_tls: bool = True
    email_debug_log: bool = False
    require_email_verification: bool = False
    email_token_hours: int = 24
    # Google OAuth *login* (separate redirect from the Gmail/Calendar
    # integration callback; same Google Cloud OAuth client can be reused
    # if both redirect URIs are registered there).
    google_login_redirect_uri: str = ""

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

    @field_validator("database_url", mode="before")
    @classmethod
    def _database_url(cls, v) -> str:
        return normalize_database_url("" if v is None else str(v))

    @model_validator(mode="after")
    def _apply_platform_port(self) -> "Settings":
        if self.port is not None:
            self.api_port = self.port
            if "api_host" not in self.model_fields_set:
                self.api_host = "0.0.0.0"
        return self

    @property
    def allowed_models(self) -> list[str]:
        models=[m.strip() for m in self.ai_models.split(",") if m.strip()]
        if self.openai_model not in models:
            models.insert(0, self.openai_model)
        return models

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def plan_quota(self, plan: str) -> tuple[int,int]:
        plan=(plan or "free").lower()
        return (getattr(self, f"quota_{plan}_tokens", self.quota_free_tokens),
                getattr(self, f"quota_{plan}_messages", self.quota_free_messages))

    def plan_document_quota(self, plan: str) -> int:
        plan = (plan or "free").lower()
        return getattr(self, f"quota_{plan}_documents", self.quota_free_documents)

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)

    @property
    def google_login_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret
                    and self.google_login_redirect_uri)

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret
                    and self.google_redirect_uri)

    @property
    def whatsapp_configured(self) -> bool:
        return bool(self.whatsapp_access_token and self.whatsapp_phone_number_id)

    @property
    def stripe_configured(self) -> bool:
        return bool(self.stripe_secret_key)

    def stripe_price_for(self, plan: str) -> str:
        return {"pro": self.stripe_price_pro,
                "business": self.stripe_price_business,
                "enterprise": self.stripe_price_enterprise}.get(
                    (plan or "").lower(), "")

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
