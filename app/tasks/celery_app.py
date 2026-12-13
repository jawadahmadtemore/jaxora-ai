"""Celery application (optional, Stage 5).

Worker:  celery -A app.tasks.celery_app:celery_app worker --loglevel=info
Needs CELERY_BROKER_URL (e.g. redis://redis:6379/1) and requirements-prod.
Without a broker the API never imports this for execution — jobs inline.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("jaxora.celery")
_apps: dict[str, object] = {}


def get_celery_app(settings):
    broker = (settings.celery_broker_url or "").strip()
    if not broker:
        return None
    if broker in _apps:
        return _apps[broker]
    try:
        from celery import Celery
    except ImportError:
        logger.warning("CELERY_BROKER_URL set but celery is not installed "
                       "(pip install -r requirements-prod.txt); inline mode")
        return None
    app = Celery("jaxora", broker=broker,
                 backend=settings.celery_result_backend or None)
    app.conf.update(task_serializer="json", accept_content=["json"],
                    result_serializer="json", timezone="UTC",
                    task_acks_late=True, worker_prefetch_multiplier=1)

    @app.task(name="jaxora.embed_document")
    def embed_document(document_id: int):
        from app.tasks.jobs import run_embed_document
        return run_embed_document(document_id)

    @app.task(name="jaxora.deliver_webhook")
    def deliver_webhook(delivery_id: int, event: str, payload: dict):
        from app.tasks.jobs import run_deliver_webhook
        return run_deliver_webhook(delivery_id, event, payload)

    _apps[broker] = app
    return app


def _module_app():
    from app.core.config import get_settings
    settings = get_settings()
    app = get_celery_app(settings)
    if app is None:
        # Placeholder so `celery -A ... worker` fails with a clear broker
        # error instead of an import error; API code never uses this.
        try:
            from celery import Celery
            return Celery("jaxora")
        except ImportError:
            return None
    return app


celery_app = _module_app()
