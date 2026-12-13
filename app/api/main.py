"""FastAPI app: health/status/metrics + V2 REST API (/api/v1).

The Telegram bot shares the same database/services. Stage 5 adds
request IDs, optional Redis rate limiting (in-memory fallback),
structured logging/Sentry hooks, /health/deep and /metrics.
"""
from __future__ import annotations

import hashlib
import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import func, select, text

from app import __version__
from app.api.v1 import build_router
from app.core.config import Settings, get_settings
from app.core.observability import configure_logging, metrics, request_id_var
from app.core.redis_client import RateLimitBackend
from app.database.models import UsageRecord
from app.database.session import make_engine, make_session_factory
from app.plugins.registry import plugin_statuses
from app.tasks.jobs import celery_configured

logger = logging.getLogger("jaxora.api")


def create_app(settings: Settings | None = None, session_factory=None,
               ai_client=None, http_client=None, redis_client=None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)
    app = FastAPI(title="JAXORA AI", version=__version__)
    if session_factory is None:
        session_factory = make_session_factory(make_engine(settings))
    app.state.session_factory = session_factory
    app.state.settings = settings
    limiter = RateLimitBackend(settings, redis_client=redis_client)
    app.state.rate_limiter = limiter

    if settings.cors_origin_list:
        # Explicit origins only, so credentialed (cookie) requests are safe.
        app.add_middleware(
            CORSMiddleware, allow_origins=settings.cors_origin_list,
            allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def observability_and_rate_limit(request: Request, call_next):
        request_id = (request.headers.get("x-request-id") or uuid.uuid4().hex)[:64]
        request_id_var.set(request_id)
        started = time.monotonic()
        if request.url.path.startswith("/api/"):
            key = hashlib.sha256(
                f"{request.client.host if request.client else '?'}:"
                f"{request.headers.get('authorization', '')[:40]}".encode()
            ).hexdigest()
            if not await limiter.allow(key, settings.api_rate_limit_per_minute):
                response = JSONResponse({"detail": "Rate limit exceeded"},
                                        status_code=429)
                response.headers["X-Request-ID"] = request_id
                metrics.observe(429, time.monotonic() - started)
                return response
        try:
            response = await call_next(request)
        except Exception:
            metrics.observe(500, time.monotonic() - started)
            logger.exception("unhandled error %s %s",
                             request.method, request.url.path)
            raise
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if "cache-control" not in response.headers:
            response.headers["Cache-Control"] = "no-store"
        metrics.observe(response.status_code, time.monotonic() - started)
        return response

    @app.get("/health")
    async def health():
        """Liveness: process is up (no dependency checks)."""
        return {"status": "ok", "service": "jaxora-ai", "version": __version__}

    @app.get("/health/deep")
    async def health_deep():
        """Readiness detail, honest per dependency:
        ok | not_configured | unavailable."""
        checks: dict[str, str] = {}
        try:
            async with session_factory() as session:
                await session.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as exc:
            checks["database"] = "unavailable"
            logger.warning("deep health database check failed: %s", exc)
        checks["redis"] = await limiter.ping()
        checks["celery"] = ("configured" if celery_configured(settings)
                            else "not_configured")
        checks["openai"] = "configured" if settings.openai_api_key else "not_configured"
        checks["web_auth"] = "configured" if settings.jwt_secret else "not_configured"
        checks["email"] = "configured" if settings.smtp_configured else "not_configured"
        checks["pgvector"] = ("enabled" if settings.pgvector_enabled
                              else "not_configured")
        degraded = checks["database"] == "unavailable" \
            or checks["redis"] == "unavailable"
        return JSONResponse(
            {"status": "degraded" if degraded else "ok",
             "service": "jaxora-ai", "version": __version__,
             "checks": checks,
             "rate_limit_backend": limiter.backend_name},
            status_code=503 if checks["database"] == "unavailable" else 200)

    @app.get("/metrics")
    async def prometheus_metrics():
        tokens = cost = 0
        try:
            async with session_factory() as session:
                row = (await session.execute(select(
                    func.coalesce(func.sum(UsageRecord.input_tokens), 0)
                    + func.coalesce(func.sum(UsageRecord.output_tokens), 0),
                    func.coalesce(func.sum(UsageRecord.cost_usd), 0.0)))).one()
                tokens, cost = int(row[0]), float(row[1])
        except Exception as exc:
            logger.warning("metrics usage query failed: %s", exc)
        return PlainTextResponse(
            metrics.render(tokens_total=tokens, cost_usd_total=cost,
                           version=__version__),
            media_type="text/plain; version=0.0.4")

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
            "redis": await limiter.ping(),
            "celery_configured": celery_configured(settings),
            "email_configured": settings.smtp_configured,
            "google_login_configured": settings.google_login_configured,
            "plugins": plugin_statuses(settings),
        }

    app.include_router(build_router(settings, session_factory, ai_client=ai_client,
                                    http_client=http_client))
    return app


app = create_app()
