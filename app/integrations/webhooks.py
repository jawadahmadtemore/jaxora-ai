"""Developer webhooks (Stage 4, Phase 10).

Users register HTTPS endpoints for events (chat.completed,
document.uploaded, agent.completed, subscription.changed). Deliveries
are POSTed as JSON with header:

    X-Jaxora-Signature: sha256=<hex HMAC-SHA256 of the raw body>

The HMAC key is the hex SHA-256 of the webhook secret (only that hash
is stored server-side). Receivers verify with:
    key = hashlib.sha256(secret.encode()).hexdigest().encode()
    expected = hmac.new(key, raw_body, hashlib.sha256).hexdigest()

Delivery retries are bounded (WEBHOOK_MAX_ATTEMPTS) and every delivery
is logged. Failures never break the originating request.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging

import httpx
from sqlalchemy import select

from app.database.models import UserWebhook, WebhookDelivery
from app.integrations.google import _client

logger = logging.getLogger("jaxora.webhooks")


def sign_payload(secret_hash: str, body: bytes) -> str:
    return hmac.new(secret_hash.encode(), body, hashlib.sha256).hexdigest()


async def deliver(session, settings, webhook: UserWebhook, event: str,
                  payload: dict, client=None,
                  delivery: WebhookDelivery | None = None) -> WebhookDelivery:
    body = json.dumps({"event": event, "data": payload},
                      ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json",
               "X-Jaxora-Event": event,
               "X-Jaxora-Signature": f"sha256={sign_payload(webhook.secret_hash, body)}"}
    attempts_allowed = max(1, min(int(settings.webhook_max_attempts or 3), 5))
    if delivery is None:
        delivery = WebhookDelivery(webhook_id=webhook.id,
                                   user_id=webhook.user_id,
                                   event=event, status="failed")
        session.add(delivery)
        await session.commit()
    last_error = None
    for attempt in range(1, attempts_allowed + 1):
        delivery.attempts = attempt
        http, owned = _client(client)
        try:
            resp = await http.post(webhook.url, content=body, headers=headers,
                                   timeout=10)
            delivery.response_code = resp.status_code
            if 200 <= resp.status_code < 300:
                delivery.status = "delivered"
                delivery.error = None
                await session.commit()
                return delivery
            last_error = f"HTTP {resp.status_code}"
        except Exception as exc:  # network errors retry, then log honestly
            last_error = str(exc)[:300]
        finally:
            if owned:
                await http.aclose()
        if attempt < attempts_allowed:
            await asyncio.sleep(0.1 * attempt)
    delivery.error = last_error
    await session.commit()
    logger.warning("webhook %s delivery failed: %s", webhook.id, last_error)
    return delivery


async def fire_event(session, settings, user_id: int, event: str,
                     payload: dict, client=None) -> int:
    """Deliver an event to all of the user's active matching webhooks.
    Returns the number of deliveries attempted. Never raises."""
    try:
        rows = (await session.scalars(select(UserWebhook).where(
            UserWebhook.user_id == user_id,
            UserWebhook.is_active.is_(True)))).all()
        count = 0
        for hook in rows:
            events = [e.strip() for e in (hook.events or "").split(",") if e.strip()]
            if event not in events:
                continue
            if settings.celery_broker_url and client is None:
                # Stage 5: queue for the Celery worker; inline fallback
                # inside dispatch if the broker is unreachable.
                from app.tasks.jobs import dispatch_webhook_delivery
                await dispatch_webhook_delivery(
                    session, settings, hook, event, payload)
            else:
                await deliver(session, settings, hook, event, payload,
                              client=client)
            count += 1
        return count
    except Exception as exc:
        logger.warning("fire_event %s failed: %s", event, exc)
        return 0
