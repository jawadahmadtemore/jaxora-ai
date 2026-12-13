"""Background job bodies + dispatch (Celery when configured, else inline).

Job bodies are plain async functions shared by both paths, so behavior
is identical with or without a worker; only *where* they run differs.
"""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from app.database.models import UserWebhook, WebhookDelivery

logger = logging.getLogger("jaxora.tasks")


def celery_configured(settings) -> bool:
    return bool((settings.celery_broker_url or "").strip())


def _send_task(settings, name: str, args: list) -> bool:
    """Queue a task; False when Celery/broker unavailable (caller inlines)."""
    if not celery_configured(settings):
        return False
    try:
        from app.tasks.celery_app import get_celery_app
        app = get_celery_app(settings)
        if app is None:
            return False
        app.send_task(name, args=args)
        return True
    except Exception as exc:
        logger.warning("Celery dispatch failed (%s); running inline", exc)
        return False


async def dispatch_document_embedding(session, settings, embeddings,
                                      document_id: int) -> str:
    """Return 'queued' or 'inline' after embedding (inline) / queueing."""
    if _send_task(settings, "jaxora.embed_document", [document_id]):
        return "queued"
    from app.rag import service as rag
    await rag.embed_document_chunks(session, settings, embeddings, document_id)
    return "inline"


async def dispatch_webhook_delivery(session, settings, webhook, event,
                                    payload) -> str:
    """Create the delivery row, then queue or deliver inline."""
    delivery = WebhookDelivery(webhook_id=webhook.id, user_id=webhook.user_id,
                               event=event, status="pending")
    session.add(delivery)
    await session.commit()
    await session.refresh(delivery)
    if _send_task(settings, "jaxora.deliver_webhook",
                  [delivery.id, event, payload]):
        return "queued"
    from app.integrations.webhooks import deliver
    await deliver(session, settings, webhook, event, payload,
                  delivery=delivery)
    return "inline"


# --- worker-side bodies (own engine/session from env settings) ---
async def _embed_document(document_id: int) -> str:
    from app.ai.embeddings import EmbeddingProvider
    from app.core.config import get_settings
    from app.database.session import make_engine, make_session_factory
    from app.rag import service as rag
    settings = get_settings()
    factory = make_session_factory(make_engine(settings))
    async with factory() as session:
        doc = await rag.embed_document_chunks(
            session, settings, EmbeddingProvider(settings), document_id)
        return doc.status if doc else "missing"


async def _deliver_webhook(delivery_id: int, event: str, payload: dict) -> str:
    from app.core.config import get_settings
    from app.database.session import make_engine, make_session_factory
    from app.integrations.webhooks import deliver
    settings = get_settings()
    factory = make_session_factory(make_engine(settings))
    async with factory() as session:
        delivery = await session.get(WebhookDelivery, delivery_id)
        if delivery is None:
            return "missing"
        webhook = await session.get(UserWebhook, delivery.webhook_id)
        if webhook is None:
            delivery.status = "failed"
            delivery.error = "webhook deleted before delivery"
            await session.commit()
            return "failed"
        result = await deliver(session, settings, webhook, event, payload,
                               delivery=delivery)
        return result.status


def run_embed_document(document_id: int) -> str:
    return asyncio.run(_embed_document(document_id))


def run_deliver_webhook(delivery_id: int, event: str, payload: dict) -> str:
    return asyncio.run(_deliver_webhook(delivery_id, event, payload))
