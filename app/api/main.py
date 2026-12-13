"""FastAPI app: health/status + V2 Stage 1 REST API (/api/v1).

The Telegram bot shares the same database/services. Web frontend
(Next.js) is a later V2 stage; this API is its backend.
"""
from __future__ import annotations

import hashlib
import time
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api.v1 import build_router
from app.core.config import Settings, get_settings
from app.database.session import make_engine, make_session_factory
from app.plugins.registry import plugin_statuses


def create_app(settings: Settings | None = None, session_factory=None,
               ai_client=None, http_client=None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="JAXORA AI", version=__version__)
    if session_factory is None:
        session_factory = make_session_factory(make_engine(settings))
    app.state.session_factory = session_factory
    app.state.settings = settings

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware, allow_origins=settings.cors_origin_list,
            allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

    hits: dict[str, deque] = defaultdict(deque)

    @app.middleware("http")
    async def security_and_rate_limit(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            key = hashlib.sha256(
                f"{request.client.host if request.client else '?'}:"
                f"{request.headers.get('authorization', '')[:40]}".encode()
            ).hexdigest()
            now = time.monotonic()
            q = hits[key]
            while q and q[0] <= now - 60:
                q.popleft()
            if len(q) >= settings.api_rate_limit_per_minute:
                return JSONResponse({"detail": "Rate limit exceeded"},
                                    status_code=429)
            q.append(now)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/health")
    async def health():
        return {"status": "ok", "service": "jaxora-ai", "version": __version__}

    @app.get("/status")
    async def status():
        return {
            "version": __version__,
            "ai_configured": bool(settings.openai_api_key),
            "ai_model": settings.openai_model,
            "ai_models": settings.allowed_models,
            "web_auth_configured": bool(settings.jwt_secret),
            "auth_configured": settings.auth_configured,
            "database": settings.database_url.split("://")[0],
            "plugins": plugin_statuses(settings),
        }

    app.include_router(build_router(settings, session_factory, ai_client=ai_client,
                                    http_client=http_client))
    return app


app = create_app()
