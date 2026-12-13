"""WhatsApp Business Cloud API (Stage 4, Phase 9).

Real calls to Meta's Graph API. Without WHATSAPP_ACCESS_TOKEN /
WHATSAPP_PHONE_NUMBER_ID, sending reports not_configured (503).
Inbound messages arrive on the webhook and are stored; AI auto-reply
is OFF unless WHATSAPP_AUTO_REPLY=true.
"""
from __future__ import annotations

import hashlib
import hmac

import httpx

from app.integrations.google import IntegrationError, _client

GRAPH_BASE = "https://graph.facebook.com/v21.0"


async def send_text(settings, to: str, body: str, client=None) -> dict:
    if not settings.whatsapp_configured:
        raise IntegrationError(
            503, "WhatsApp is not configured: set WHATSAPP_ACCESS_TOKEN "
                 "and WHATSAPP_PHONE_NUMBER_ID.")
    http, owned = _client(client)
    try:
        resp = await http.post(
            f"{GRAPH_BASE}/{settings.whatsapp_phone_number_id}/messages",
            headers={"Authorization": f"Bearer {settings.whatsapp_access_token}"},
            json={"messaging_product": "whatsapp", "to": to,
                  "type": "text", "text": {"body": body}})
    except httpx.HTTPError as exc:
        raise IntegrationError(502, f"WhatsApp API unreachable: {exc}")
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
            502, f"WhatsApp API error ({resp.status_code}): {detail}")
    data = resp.json() if resp.content else {}
    messages = data.get("messages") or [{}]
    return {"sent": True, "id": messages[0].get("id"), "to": to}


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    """Validate Meta's X-Hub-Signature-256 header."""
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[len("sha256="):])


def parse_webhook(payload: dict) -> list[dict]:
    """Extract inbound messages from a Meta webhook payload."""
    out = []
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            contacts = {c.get("wa_id"): (c.get("profile") or {}).get("name")
                        for c in value.get("contacts", []) or []}
            for msg in value.get("messages", []) or []:
                body = None
                if msg.get("type") == "text":
                    body = (msg.get("text") or {}).get("body")
                out.append({
                    "wa_message_id": msg.get("id", ""),
                    "from_number": msg.get("from", ""),
                    "contact_name": contacts.get(msg.get("from")),
                    "message_type": msg.get("type", "text"),
                    "body": body,
                })
    return [m for m in out if m["wa_message_id"]]
