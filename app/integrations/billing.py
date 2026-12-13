"""Billing (Stage 4, Phase 10): payment-provider abstraction + Stripe.

Stripe is called directly over HTTPS with form-encoded bodies (no SDK
dependency — smaller Termux/Render installs). Without
STRIPE_SECRET_KEY + price IDs, checkout returns an honest 503; no
payment is ever simulated. Webhook signatures are verified manually
(HMAC-SHA256 over "<timestamp>.<raw body>", Stripe's scheme) and
events are deduplicated by event id.
"""
from __future__ import annotations

import hashlib
import hmac
import time
from datetime import datetime, timezone

import httpx
from sqlalchemy import select

from app.database.models import (BillingEvent, Invoice, Subscription,
                                 WebUser, utcnow)
from app.integrations.google import IntegrationError, _client
from app.integrations.webhooks import fire_event

STRIPE_BASE = "https://api.stripe.com/v1"


class PaymentProvider:
    """Interface other providers (e.g. a local gateway) can implement."""
    name = "base"

    async def create_checkout(self, user, plan: str) -> dict:
        raise NotImplementedError

    async def create_portal(self, customer_id: str) -> dict:
        raise NotImplementedError


def _flatten(data: dict, prefix: str = "") -> dict:
    """Flatten nested dicts/lists into Stripe form keys a[b][0][c]."""
    out = {}
    for key, value in data.items():
        full = f"{prefix}[{key}]" if prefix else str(key)
        if isinstance(value, dict):
            out.update(_flatten(value, full))
        elif isinstance(value, (list, tuple)):
            for i, item in enumerate(value):
                if isinstance(item, dict):
                    out.update(_flatten(item, f"{full}[{i}]"))
                else:
                    out[f"{full}[{i}]"] = item
        elif value is not None:
            out[full] = value
    return out


class StripeProvider(PaymentProvider):
    name = "stripe"

    def __init__(self, settings, client=None):
        self.settings = settings
        self.client = client

    @property
    def configured(self) -> bool:
        return self.settings.stripe_configured

    def _require(self):
        if not self.configured:
            raise IntegrationError(
                503, "Billing is not configured: set STRIPE_SECRET_KEY "
                     "and STRIPE_PRICE_PRO/BUSINESS/ENTERPRISE. "
                     "No payment was taken.")

    async def _post(self, path: str, data: dict) -> dict:
        self._require()
        http, owned = _client(self.client)
        try:
            resp = await http.post(
                f"{STRIPE_BASE}{path}",
                headers={"Authorization": f"Bearer {self.settings.stripe_secret_key}"},
                data=_flatten(data))
        except httpx.HTTPError as exc:
            raise IntegrationError(502, f"Stripe API unreachable: {exc}")
        finally:
            if owned:
                await http.aclose()
        if resp.status_code >= 400:
            detail = ""
            try:
                detail = str(resp.json().get("error", {}).get("message", ""))[:300]
            except Exception:
                detail = resp.text[:300]
            raise IntegrationError(
                502, f"Stripe API error ({resp.status_code}): {detail}")
        return resp.json()

    def _return_base(self) -> str:
        base = (self.settings.frontend_url or "").rstrip("/")
        if not base and self.settings.cors_origin_list:
            base = self.settings.cors_origin_list[0].rstrip("/")
        return base or "http://127.0.0.1:3000"

    async def create_checkout(self, user, plan: str,
                              customer_id: str | None = None) -> dict:
        self._require()
        price = self.settings.stripe_price_for(plan)
        if not price:
            raise IntegrationError(
                503, f"No Stripe price configured for plan '{plan}': set "
                     f"STRIPE_PRICE_{plan.upper()}. No payment was taken.")
        base = self._return_base()
        data = {
            "mode": "subscription",
            "line_items": [{"price": price, "quantity": 1}],
            "success_url": f"{base}/dashboard/billing?checkout=success",
            "cancel_url": f"{base}/dashboard/billing?checkout=canceled",
            "client_reference_id": str(user.id),
            "metadata": {"user_id": str(user.id), "plan": plan},
            "subscription_data": {"metadata": {"user_id": str(user.id),
                                               "plan": plan}},
        }
        if customer_id:
            data["customer"] = customer_id
        else:
            data["customer_email"] = user.email
        session = await self._post("/checkout/sessions", data)
        return {"checkout_url": session.get("url"),
                "session_id": session.get("id"), "plan": plan}

    async def create_portal(self, customer_id: str) -> dict:
        self._require()
        if not customer_id:
            raise IntegrationError(
                409, "No billing customer yet. Subscribe to a plan first.")
        data = await self._post("/billing_portal/sessions", {
            "customer": customer_id,
            "return_url": f"{self._return_base()}/dashboard/billing"})
        return {"portal_url": data.get("url")}


def verify_stripe_signature(secret: str, payload: bytes, header: str | None,
                            tolerance_seconds: int = 300) -> bool:
    """Verify Stripe-Signature: t=<ts>,v1=<hmac> over '<ts>.<payload>'."""
    if not secret or not header:
        return False
    parts = {}
    for piece in header.split(","):
        if "=" in piece:
            k, v = piece.strip().split("=", 1)
            parts.setdefault(k, []).append(v)
    timestamp = (parts.get("t") or [None])[0]
    signatures = parts.get("v1") or []
    if not timestamp or not signatures:
        return False
    try:
        if abs(time.time() - int(timestamp)) > tolerance_seconds:
            return False
    except ValueError:
        return False
    signed = timestamp.encode() + b"." + payload
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, sig) for sig in signatures)


def plan_from_price(settings, price_id: str | None) -> str | None:
    for plan in ("pro", "business", "enterprise"):
        if price_id and settings.stripe_price_for(plan) == price_id:
            return plan
    return None


def _subscription_plan(settings, obj: dict) -> str | None:
    meta_plan = (obj.get("metadata") or {}).get("plan")
    if meta_plan in ("pro", "business", "enterprise"):
        return meta_plan
    items = ((obj.get("items") or {}).get("data") or [])
    for item in items:
        plan = plan_from_price(settings, (item.get("price") or {}).get("id"))
        if plan:
            return plan
    return None


async def _find_user(session, obj: dict):
    meta = obj.get("metadata") or {}
    user_id = meta.get("user_id") or obj.get("client_reference_id")
    if user_id:
        try:
            user = await session.get(WebUser, int(user_id))
            if user is not None:
                return user
        except (TypeError, ValueError):
            pass
    customer = obj.get("customer")
    if customer:
        sub = await session.scalar(select(Subscription).where(
            Subscription.customer_id == customer))
        if sub is not None:
            return await session.get(WebUser, sub.user_id)
    return None


async def _upsert_subscription(session, user, obj: dict, plan: str | None,
                               status: str):
    sub = await session.scalar(select(Subscription).where(
        Subscription.user_id == user.id, Subscription.provider == "stripe"))
    if sub is None:
        sub = Subscription(user_id=user.id, provider="stripe")
        session.add(sub)
    if obj.get("customer"):
        sub.customer_id = obj["customer"]
    sub_id = obj.get("subscription") or (
        obj.get("id") if obj.get("object") == "subscription" else None)
    if sub_id:
        sub.subscription_id = sub_id
    if plan:
        sub.plan = plan
    sub.status = status
    period_end = obj.get("current_period_end")
    if period_end:
        sub.current_period_end = datetime.fromtimestamp(
            int(period_end), tz=timezone.utc)
    sub.updated_at = utcnow()
    return sub


async def process_stripe_event(session, settings, event: dict,
                               client=None) -> dict:
    """Apply one verified Stripe webhook event. Idempotent by event id."""
    event_id = event.get("id", "")
    event_type = event.get("type", "")
    if event_id:
        seen = await session.scalar(select(BillingEvent).where(
            BillingEvent.event_id == event_id))
        if seen is not None:
            return {"received": True, "duplicate": True, "type": event_type}
        session.add(BillingEvent(provider="stripe", event_id=event_id,
                                 event_type=event_type))
        await session.commit()
    obj = ((event.get("data") or {}).get("object") or {})
    user = await _find_user(session, obj)
    if user is None:
        return {"received": True, "duplicate": False, "type": event_type,
                "ignored": "no matching user"}

    old_plan = user.plan
    if event_type == "checkout.session.completed":
        plan = (obj.get("metadata") or {}).get("plan") or _subscription_plan(settings, obj)
        if plan in ("pro", "business", "enterprise"):
            user.plan = plan
        await _upsert_subscription(session, user, obj, plan, "active")
    elif event_type in ("customer.subscription.updated",
                        "customer.subscription.created"):
        status = obj.get("status", "active")
        plan = _subscription_plan(settings, obj)
        if status in ("active", "trialing") and plan:
            user.plan = plan
        elif status in ("canceled", "unpaid", "incomplete_expired"):
            user.plan = "free"
        await _upsert_subscription(session, user, obj, plan, status)
    elif event_type == "customer.subscription.deleted":
        user.plan = "free"
        await _upsert_subscription(session, user, obj, "free", "canceled")
    elif event_type in ("invoice.paid", "invoice.payment_failed",
                        "invoice.finalized"):
        invoice_id = obj.get("id")
        if invoice_id:
            inv = await session.scalar(select(Invoice).where(
                Invoice.provider_invoice_id == invoice_id))
            if inv is None:
                inv = Invoice(user_id=user.id, provider="stripe",
                              provider_invoice_id=invoice_id)
                session.add(inv)
            inv.amount_cents = int(obj.get("amount_paid")
                                   or obj.get("amount_due") or 0)
            inv.currency = (obj.get("currency") or "usd").lower()
            inv.status = obj.get("status") or (
                "paid" if event_type == "invoice.paid" else "open")
            inv.hosted_url = obj.get("hosted_invoice_url")
        if event_type == "invoice.payment_failed":
            sub = await session.scalar(select(Subscription).where(
                Subscription.user_id == user.id,
                Subscription.provider == "stripe"))
            if sub is not None:
                sub.status = "past_due"
                sub.updated_at = utcnow()
    else:
        return {"received": True, "duplicate": False, "type": event_type,
                "ignored": "unhandled event type"}
    await session.commit()
    if user.plan != old_plan:
        await fire_event(session, settings, user.id, "subscription.changed",
                         {"plan": user.plan, "previous_plan": old_plan,
                          "event": event_type}, client=client)
    return {"received": True, "duplicate": False, "type": event_type,
            "user_id": user.id, "plan": user.plan}
