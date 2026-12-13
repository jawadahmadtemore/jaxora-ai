"""V2 Stage 4 REST API: integrations (Google OAuth/Gmail/Calendar,
WhatsApp), Stripe billing, developer webhooks. Mounted under /api/v1.

Honest rule: without the owner's credentials every provider reports
not_configured (503) — success is never simulated.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.database.models import (PLANS, WEBHOOK_EVENTS, Integration, Invoice,
                                 OAuthState, Subscription, UserWebhook,
                                 WebUser, WhatsAppMessage, WebhookDelivery,
                                 utcnow)
from app.integrations import billing as billing_svc
from app.integrations import google as google_svc
from app.integrations import whatsapp as whatsapp_svc
from app.integrations.crypto import (EncryptionNotConfigured,
                                     encrypt_token, encryption_configured)
from app.integrations.google import IntegrationError
from app.integrations.webhooks import deliver as deliver_webhook
from app.security.web import sha256_hex

logger = logging.getLogger("jaxora.stage4")


class GmailSendIn(BaseModel):
    to: str = Field(min_length=3)
    subject: str = ""
    body: str = Field(min_length=1)
    confirm: bool = False


class CalendarEventIn(BaseModel):
    summary: str = Field(min_length=1)
    start: str = Field(min_length=1)  # ISO 8601 dateTime
    end: str = Field(min_length=1)
    description: str = ""
    timezone: str = "UTC"


class WhatsAppSendIn(BaseModel):
    to: str = Field(min_length=5)
    text: str = Field(min_length=1)
    confirm: bool = False


class CheckoutIn(BaseModel):
    plan: str


class WebhookIn(BaseModel):
    url: str = Field(min_length=8)
    events: list[str] = Field(min_length=1)


class WebhookPatch(BaseModel):
    url: str | None = None
    events: list[str] | None = None
    is_active: bool | None = None


def _raise(exc: IntegrationError):
    raise HTTPException(exc.status, exc.message)


def build_stage4_router(settings, ai, current_user, admin_user, audit,
                        get_session, http_client=None) -> APIRouter:
    router = APIRouter()
    stripe = billing_svc.StripeProvider(settings, client=http_client)

    def require_google_configured():
        if not settings.google_configured:
            raise HTTPException(
                503, "Google integration is not configured: set "
                     "GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and "
                     "GOOGLE_REDIRECT_URI. Nothing was connected.")
        if not encryption_configured(settings):
            raise HTTPException(
                503, "Integration token encryption is not configured: set "
                     "INTEGRATION_ENCRYPTION_KEY. Nothing was connected.")

    # ---------- integrations status / disconnect ----------
    @router.get("/integrations")
    async def integrations_status(session=Depends(get_session),
                                  user: WebUser = Depends(current_user)):
        google_row = await google_svc.get_integration(session, user.id, "google")
        phone = settings.whatsapp_phone_number_id or ""
        return {
            "google": {
                "configured": settings.google_configured
                              and encryption_configured(settings),
                "connected": bool(google_row and google_row.status == "connected"),
                "account_email": google_row.account_email if google_row else None,
                "scopes": (google_row.scopes.split() if google_row else []),
                "services": ["gmail", "calendar"],
            },
            "whatsapp": {
                "configured": settings.whatsapp_configured,
                "connected": settings.whatsapp_configured,
                "phone_number_id_hint": ("…" + phone[-4:]) if phone else None,
                "auto_reply": settings.whatsapp_auto_reply,
                "webhook_configured": bool(settings.whatsapp_verify_token),
            },
            "web_search": {
                "configured": bool(settings.tavily_api_key),
                "connected": bool(settings.tavily_api_key),
                "provider": "tavily",
            },
            "billing": {
                "configured": settings.stripe_configured,
                "provider": "stripe",
                "plans_configured": [p for p in ("pro", "business", "enterprise")
                                     if settings.stripe_price_for(p)],
            },
        }

    @router.delete("/integrations/{provider}")
    async def disconnect(provider: str, session=Depends(get_session),
                         user: WebUser = Depends(current_user)):
        if provider == "whatsapp":
            raise HTTPException(
                400, "WhatsApp is configured server-wide via environment "
                     "variables; remove WHATSAPP_ACCESS_TOKEN / "
                     "WHATSAPP_PHONE_NUMBER_ID on the server to disable it.")
        if provider != "google":
            raise HTTPException(404, f"Unknown integration provider '{provider}'")
        result = await session.execute(delete(Integration).where(
            Integration.user_id == user.id, Integration.provider == "google"))
        await session.commit()
        await audit(session, user.id, "integration_disconnected", "google")
        return {"ok": True, "provider": "google",
                "was_connected": bool(result.rowcount)}

    # ---------- Google OAuth ----------
    @router.get("/integrations/google/connect")
    async def google_connect(session=Depends(get_session),
                             user: WebUser = Depends(current_user)):
        require_google_configured()
        state = secrets.token_urlsafe(32)
        session.add(OAuthState(
            user_id=user.id, provider="google",
            state_hash=sha256_hex(state),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10)))
        await session.commit()
        return {"authorization_url": google_svc.build_auth_url(settings, state)}

    @router.get("/integrations/google/callback")
    async def google_callback(code: str | None = None,
                              state: str | None = None,
                              error: str | None = None,
                              session=Depends(get_session)):
        if error:
            raise HTTPException(400, f"Google authorization failed: {error}")
        if not code or not state:
            raise HTTPException(400, "Missing code or state")
        require_google_configured()
        row = await session.scalar(select(OAuthState).where(
            OAuthState.state_hash == sha256_hex(state),
            OAuthState.provider == "google"))
        if row is None:
            raise HTTPException(400, "Invalid or already used OAuth state")
        expires = row.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        user_id = row.user_id
        await session.delete(row)  # single use, even on failure below
        await session.commit()
        if expires < datetime.now(timezone.utc):
            raise HTTPException(400, "OAuth state expired; start the "
                                     "connection again")
        try:
            tokens = await google_svc.exchange_code(
                settings, code, client=http_client)
            access = tokens.get("access_token")
            if not access:
                raise IntegrationError(502, "Google returned no access token")
            info = await google_svc.get_userinfo(access, client=http_client)
        except IntegrationError as exc:
            _raise(exc)
        existing = await google_svc.get_integration(session, user_id, "google")
        if existing is None:
            existing = Integration(user_id=user_id, provider="google")
            session.add(existing)
        existing.status = "connected"
        existing.account_email = info.get("email")
        existing.scopes = tokens.get("scope") or " ".join(google_svc.GOOGLE_SCOPES)
        existing.access_token_enc = encrypt_token(settings, access)
        if tokens.get("refresh_token"):
            existing.refresh_token_enc = encrypt_token(
                settings, tokens["refresh_token"])
        existing.token_expires_at = datetime.now(timezone.utc) + timedelta(
            seconds=int(tokens.get("expires_in", 3600)))
        existing.metadata_json = json.dumps(
            {"sub": info.get("sub"), "name": info.get("name")})
        existing.updated_at = utcnow()
        await session.commit()
        await audit(session, user_id, "integration_connected",
                    f"google {info.get('email', '')}")
        if settings.frontend_url:
            return RedirectResponse(
                settings.frontend_url.rstrip("/")
                + "/dashboard/integrations?connected=google", status_code=302)
        return {"connected": True, "provider": "google",
                "account_email": info.get("email")}

    async def google_token(session, user):
        require_google_configured()
        try:
            return await google_svc.ensure_google_token(
                session, settings, user.id, client=http_client)
        except EncryptionNotConfigured as exc:
            raise HTTPException(503, str(exc))
        except IntegrationError as exc:
            _raise(exc)

    # ---------- Gmail ----------
    @router.get("/integrations/google/gmail/messages")
    async def gmail_messages(q: str = "", max_results: int = 10,
                             session=Depends(get_session),
                             user: WebUser = Depends(current_user)):
        _, token = await google_token(session, user)
        try:
            return {"messages": await google_svc.gmail_list(
                token, query=q, max_results=max_results, client=http_client)}
        except IntegrationError as exc:
            _raise(exc)

    @router.get("/integrations/google/gmail/messages/{message_id}")
    async def gmail_message(message_id: str, session=Depends(get_session),
                            user: WebUser = Depends(current_user)):
        _, token = await google_token(session, user)
        try:
            return await google_svc.gmail_get(token, message_id,
                                              client=http_client)
        except IntegrationError as exc:
            _raise(exc)

    @router.post("/integrations/google/gmail/send")
    async def gmail_send(body: GmailSendIn, session=Depends(get_session),
                         user: WebUser = Depends(current_user)):
        if not body.confirm:
            raise HTTPException(
                422, "Sending email requires confirm=true. Nothing was sent.")
        _, token = await google_token(session, user)
        try:
            result = await google_svc.gmail_send(
                token, body.to, body.subject, body.body, client=http_client)
        except IntegrationError as exc:
            _raise(exc)
        await audit(session, user.id, "gmail_sent", body.to)
        return result

    # ---------- Calendar ----------
    @router.get("/integrations/google/calendar/events")
    async def calendar_events(max_results: int = 10,
                              session=Depends(get_session),
                              user: WebUser = Depends(current_user)):
        _, token = await google_token(session, user)
        try:
            return {"events": await google_svc.calendar_list(
                token, max_results=max_results, client=http_client)}
        except IntegrationError as exc:
            _raise(exc)

    @router.post("/integrations/google/calendar/events", status_code=201)
    async def calendar_create(body: CalendarEventIn,
                              session=Depends(get_session),
                              user: WebUser = Depends(current_user)):
        _, token = await google_token(session, user)
        try:
            event = await google_svc.calendar_create(
                token, body.summary, body.start, body.end,
                description=body.description, timezone_name=body.timezone,
                client=http_client)
        except IntegrationError as exc:
            _raise(exc)
        await audit(session, user.id, "calendar_event_created", body.summary)
        return event

    # ---------- WhatsApp ----------
    @router.post("/integrations/whatsapp/send")
    async def whatsapp_send(body: WhatsAppSendIn, session=Depends(get_session),
                            admin: WebUser = Depends(admin_user)):
        if not body.confirm:
            raise HTTPException(
                422, "Sending a WhatsApp message requires confirm=true. "
                     "Nothing was sent.")
        try:
            result = await whatsapp_svc.send_text(
                settings, body.to, body.text, client=http_client)
        except IntegrationError as exc:
            _raise(exc)
        await audit(session, admin.id, "whatsapp_sent", body.to)
        return result

    @router.get("/integrations/whatsapp/messages")
    async def whatsapp_messages(limit: int = 50, session=Depends(get_session),
                                admin: WebUser = Depends(admin_user)):
        rows = (await session.scalars(select(WhatsAppMessage).order_by(
            WhatsAppMessage.id.desc()).limit(min(limit, 200)))).all()
        return [{"id": m.id, "from_number": m.from_number,
                 "contact_name": m.contact_name, "type": m.message_type,
                 "body": m.body, "replied": m.replied,
                 "created_at": m.created_at.isoformat() if m.created_at else None}
                for m in rows]

    @router.get("/integrations/whatsapp/webhook")
    async def whatsapp_webhook_verify(
            hub_mode: str | None = Query(default=None, alias="hub.mode"),
            hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
            hub_challenge: str | None = Query(default=None, alias="hub.challenge")):
        if not settings.whatsapp_verify_token:
            raise HTTPException(
                503, "WhatsApp webhook is not configured: set "
                     "WHATSAPP_VERIFY_TOKEN.")
        if hub_mode == "subscribe" and hub_verify_token == settings.whatsapp_verify_token:
            return PlainTextResponse(hub_challenge or "")
        raise HTTPException(403, "Webhook verification failed")

    @router.post("/integrations/whatsapp/webhook")
    async def whatsapp_webhook(request: Request, session=Depends(get_session)):
        raw = await request.body()
        if settings.whatsapp_app_secret:
            signature = request.headers.get("x-hub-signature-256")
            if not whatsapp_svc.verify_signature(
                    settings.whatsapp_app_secret, raw, signature):
                raise HTTPException(401, "Invalid WhatsApp webhook signature")
        try:
            payload = json.loads(raw or b"{}")
        except ValueError:
            raise HTTPException(400, "Invalid JSON payload")
        stored = []
        for item in whatsapp_svc.parse_webhook(payload):
            exists = await session.scalar(select(WhatsAppMessage).where(
                WhatsAppMessage.wa_message_id == item["wa_message_id"]))
            if exists is not None:
                continue
            msg = WhatsAppMessage(**item)
            session.add(msg)
            await session.commit()
            await session.refresh(msg)
            stored.append(msg)
            if (settings.whatsapp_auto_reply and msg.body
                    and settings.whatsapp_configured
                    and ai is not None and ai.provider.configured):
                try:
                    response = await ai.provider.create(
                        model=settings.openai_model,
                        instructions=("You are JAXORA AI replying on "
                                      "WhatsApp. Be brief, helpful and "
                                      "reply in the sender's language."),
                        input=[{"role": "user", "content": msg.body[:4000]}],
                        max_output_tokens=500)
                    reply = (getattr(response, "output_text", "") or "").strip()
                    if reply:
                        await whatsapp_svc.send_text(
                            settings, msg.from_number, reply,
                            client=http_client)
                        msg.replied = True
                        await session.commit()
                except Exception as exc:  # auto-reply is best-effort
                    logger.warning("whatsapp auto-reply failed: %s", exc)
        return {"received": True, "stored": len(stored)}

    # ---------- billing ----------
    @router.get("/billing/plans")
    async def billing_plans(user: WebUser = Depends(current_user)):
        plans = []
        for plan in PLANS:
            tokens, messages = settings.plan_quota(plan)
            plans.append({
                "plan": plan,
                "quota": {"tokens": tokens or None,
                          "messages": messages or None,
                          "documents": settings.plan_document_quota(plan) or None},
                "price_configured": bool(settings.stripe_price_for(plan))
                                    if plan != "free" else True,
                "current": user.plan == plan,
            })
        return {"billing_configured": settings.stripe_configured,
                "provider": "stripe", "current_plan": user.plan,
                "plans": plans}

    @router.post("/billing/checkout")
    async def billing_checkout(body: CheckoutIn, session=Depends(get_session),
                               user: WebUser = Depends(current_user)):
        plan = (body.plan or "").lower()
        if plan not in ("pro", "business", "enterprise"):
            raise HTTPException(
                422, "Plan must be one of pro, business, enterprise")
        sub = await session.scalar(select(Subscription).where(
            Subscription.user_id == user.id, Subscription.provider == "stripe"))
        try:
            result = await stripe.create_checkout(
                user, plan, customer_id=sub.customer_id if sub else None)
        except IntegrationError as exc:
            _raise(exc)
        await audit(session, user.id, "billing_checkout_started", plan)
        return result

    @router.post("/billing/portal")
    async def billing_portal(session=Depends(get_session),
                             user: WebUser = Depends(current_user)):
        sub = await session.scalar(select(Subscription).where(
            Subscription.user_id == user.id, Subscription.provider == "stripe"))
        try:
            return await stripe.create_portal(sub.customer_id if sub else None)
        except IntegrationError as exc:
            _raise(exc)

    @router.get("/billing/subscription")
    async def billing_subscription(session=Depends(get_session),
                                   user: WebUser = Depends(current_user)):
        sub = await session.scalar(select(Subscription).where(
            Subscription.user_id == user.id, Subscription.provider == "stripe"))
        return {"plan": user.plan,
                "billing_configured": settings.stripe_configured,
                "status": sub.status if sub else "inactive",
                "current_period_end": (sub.current_period_end.isoformat()
                                       if sub and sub.current_period_end else None),
                "has_customer": bool(sub and sub.customer_id)}

    @router.get("/billing/invoices")
    async def billing_invoices(session=Depends(get_session),
                               user: WebUser = Depends(current_user)):
        rows = (await session.scalars(select(Invoice).where(
            Invoice.user_id == user.id).order_by(Invoice.id.desc()))).all()
        return [{"id": i.id, "provider_invoice_id": i.provider_invoice_id,
                 "amount_cents": i.amount_cents, "currency": i.currency,
                 "status": i.status, "hosted_url": i.hosted_url,
                 "created_at": i.created_at.isoformat() if i.created_at else None}
                for i in rows]

    @router.post("/billing/webhook")
    async def billing_webhook(request: Request, session=Depends(get_session)):
        if not settings.stripe_webhook_secret:
            raise HTTPException(
                503, "Stripe webhook is not configured: set "
                     "STRIPE_WEBHOOK_SECRET.")
        raw = await request.body()
        signature = request.headers.get("stripe-signature")
        if not billing_svc.verify_stripe_signature(
                settings.stripe_webhook_secret, raw, signature):
            raise HTTPException(400, "Invalid Stripe webhook signature")
        try:
            event = json.loads(raw or b"{}")
        except ValueError:
            raise HTTPException(400, "Invalid JSON payload")
        return await billing_svc.process_stripe_event(
            session, settings, event, client=http_client)

    # ---------- developer webhooks ----------
    def validate_webhook_url(url: str) -> str:
        url = (url or "").strip()
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname:
            raise HTTPException(422, "Webhook URL must be an http(s) URL")
        host = parts.hostname.lower()
        if host not in ("localhost",):
            try:
                ip = ipaddress.ip_address(host)
                if ip.is_private or ip.is_loopback or ip.is_link_local \
                        or ip.is_reserved or ip.is_multicast:
                    raise HTTPException(
                        422, "Webhook URL must not point to a private/"
                             "internal address")
            except ValueError:
                pass  # a DNS name, not an IP literal
        return url

    def validate_events(events) -> list[str]:
        cleaned = []
        for event in events or []:
            if event not in WEBHOOK_EVENTS:
                raise HTTPException(
                    422, f"Unknown event '{event}'. Allowed: "
                         f"{', '.join(WEBHOOK_EVENTS)}")
            if event not in cleaned:
                cleaned.append(event)
        if not cleaned:
            raise HTTPException(422, "At least one event is required")
        return cleaned

    def webhook_out(hook: UserWebhook) -> dict:
        return {"id": hook.id, "url": hook.url,
                "events": [e for e in (hook.events or "").split(",") if e],
                "is_active": hook.is_active,
                "created_at": hook.created_at.isoformat() if hook.created_at else None}

    async def own_webhook(session, user, webhook_id) -> UserWebhook:
        hook = await session.scalar(select(UserWebhook).where(
            UserWebhook.id == webhook_id, UserWebhook.user_id == user.id))
        if hook is None:
            raise HTTPException(404, "Webhook not found")
        return hook

    @router.post("/webhooks", status_code=201)
    async def create_webhook(body: WebhookIn, session=Depends(get_session),
                             user: WebUser = Depends(current_user)):
        url = validate_webhook_url(body.url)
        events = validate_events(body.events)
        secret = "whsec_" + secrets.token_urlsafe(32)
        hook = UserWebhook(user_id=user.id, url=url,
                           events=",".join(events),
                           secret_hash=sha256_hex(secret))
        session.add(hook)
        await session.commit()
        await session.refresh(hook)
        await audit(session, user.id, "webhook_created", url)
        return {**webhook_out(hook), "secret": secret,
                "note": "Shown once. Verify deliveries with "
                        "HMAC-SHA256 keyed by sha256(secret) hex — see "
                        "docs/INTEGRATIONS_BILLING.md."}

    @router.get("/webhooks")
    async def list_webhooks(session=Depends(get_session),
                            user: WebUser = Depends(current_user)):
        rows = (await session.scalars(select(UserWebhook).where(
            UserWebhook.user_id == user.id).order_by(UserWebhook.id))).all()
        return [webhook_out(h) for h in rows]

    @router.patch("/webhooks/{webhook_id}")
    async def patch_webhook(webhook_id: int, body: WebhookPatch,
                            session=Depends(get_session),
                            user: WebUser = Depends(current_user)):
        hook = await own_webhook(session, user, webhook_id)
        if body.url is not None:
            hook.url = validate_webhook_url(body.url)
        if body.events is not None:
            hook.events = ",".join(validate_events(body.events))
        if body.is_active is not None:
            hook.is_active = body.is_active
        await session.commit()
        return webhook_out(hook)

    @router.delete("/webhooks/{webhook_id}")
    async def delete_webhook(webhook_id: int, session=Depends(get_session),
                             user: WebUser = Depends(current_user)):
        hook = await own_webhook(session, user, webhook_id)
        await session.execute(delete(WebhookDelivery).where(
            WebhookDelivery.webhook_id == hook.id))
        await session.delete(hook)
        await session.commit()
        await audit(session, user.id, "webhook_deleted", str(webhook_id))
        return {"ok": True}

    @router.get("/webhooks/{webhook_id}/deliveries")
    async def webhook_deliveries(webhook_id: int, session=Depends(get_session),
                                 user: WebUser = Depends(current_user)):
        hook = await own_webhook(session, user, webhook_id)
        rows = (await session.scalars(select(WebhookDelivery).where(
            WebhookDelivery.webhook_id == hook.id)
            .order_by(WebhookDelivery.id.desc()).limit(100))).all()
        return [{"id": d.id, "event": d.event, "status": d.status,
                 "attempts": d.attempts, "response_code": d.response_code,
                 "error": d.error,
                 "created_at": d.created_at.isoformat() if d.created_at else None}
                for d in rows]

    @router.post("/webhooks/{webhook_id}/test")
    async def test_webhook(webhook_id: int, session=Depends(get_session),
                           user: WebUser = Depends(current_user)):
        hook = await own_webhook(session, user, webhook_id)
        events = [e for e in (hook.events or "").split(",") if e]
        event = events[0] if events else "chat.completed"
        delivery = await deliver_webhook(
            session, settings, hook, event,
            {"test": True, "message": "JAXORA webhook test delivery"},
            client=http_client)
        return {"delivery_id": delivery.id, "event": event,
                "status": delivery.status, "attempts": delivery.attempts,
                "response_code": delivery.response_code,
                "error": delivery.error}

    return router
