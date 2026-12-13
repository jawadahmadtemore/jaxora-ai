"""FastAPI app: health + status. V2 admin/user panels will mount here and
share the same services as the Telegram bot."""
from __future__ import annotations

from fastapi import FastAPI

from app import __version__
from app.core.config import Settings, get_settings
from app.plugins.registry import plugin_statuses


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="JAXORA AI", version=__version__)

    @app.get("/health")
    async def health():
        return {"status": "ok", "service": "jaxora-ai", "version": __version__}

    @app.get("/status")
    async def status():
        return {
            "version": __version__,
            "ai_configured": bool(settings.openai_api_key),
            "ai_model": settings.openai_model,
            "auth_configured": settings.auth_configured,
            "database": settings.database_url.split("://")[0],
            "plugins": plugin_statuses(settings),
        }

    return app


app = create_app()
