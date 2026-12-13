"""Google OAuth + Gmail + Calendar (Stage 4, Phase 9).

Real calls to Google APIs via httpx. Without GOOGLE_CLIENT_ID /
GOOGLE_CLIENT_SECRET / GOOGLE_REDIRECT_URI the endpoints report
not_configured (503) — nothing is simulated. OAuth tokens are stored
Fernet-encrypted and refreshed automatically when expired.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import urlencode

import httpx
from sqlalchemy import select

from app.database.models import Integration, utcnow
from app.integrations.crypto import decrypt_token, encrypt_token

GOOGLE_SCOPES = [
    "openid", "email", "profile",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar.events",
]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GMAIL_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDAR_BASE = "https://www.googleapis.com/calendar/v3/calendars/primary"


class IntegrationError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class NotConnected(IntegrationError):
    def __init__(self, provider: str = "google"):
        super().__init__(409, f"{provider} is not connected for this account. "
                              "Connect it first from Integrations.")


def _client(client):
    """Return (client, owned). Tests inject an httpx client with a
    MockTransport; production creates a real one per call."""
    if client is not None:
        return client, False
    return httpx.AsyncClient(timeout=30), True


async def _request(client, method, url, **kwargs):
    http, owned = _client(client)
    try:
        resp = await http.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise IntegrationError(502, f"Google API unreachable: {exc}")
    finally:
        if owned:
            await http.aclose()
    if resp.status_code == 401:
        raise IntegrationError(
            401, "Google authorization expired or was revoked. "
                 "Reconnect Google from Integrations.")
    if resp.status_code == 429:
        raise IntegrationError(429, "Google API quota/rate limit reached. "
                                    "Try again later.")
    if resp.status_code >= 400:
        detail = ""
        try:
            detail = str(resp.json().get("error", {}).get("message", ""))[:300]
        except Exception:
            detail = resp.text[:300]
        raise IntegrationError(502, f"Google API error ({resp.status_code}): {detail}")
    return resp.json() if resp.content else {}


LOGIN_SCOPES = ["openid", "email", "profile"]


def build_auth_url(settings, state: str, *, redirect_uri: str | None = None,
                   scopes: list[str] | None = None) -> str:
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": redirect_uri or settings.google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes or GOOGLE_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(params)}"


async def exchange_code(settings, code: str, client=None,
                        redirect_uri: str | None = None) -> dict:
    return await _request(client, "POST", TOKEN_URL, data={
        "code": code,
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret,
        "redirect_uri": redirect_uri or settings.google_redirect_uri,
        "grant_type": "authorization_code",
    })


async def refresh_access_token(settings, refresh_token: str, client=None) -> dict:
    return await _request(client, "POST", TOKEN_URL, data={
        "refresh_token": refresh_token,
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret,
        "grant_type": "refresh_token",
    })


async def get_userinfo(access_token: str, client=None) -> dict:
    return await _request(client, "GET", USERINFO_URL,
                          headers={"Authorization": f"Bearer {access_token}"})


async def get_integration(session, user_id: int, provider: str = "google"):
    return await session.scalar(select(Integration).where(
        Integration.user_id == user_id, Integration.provider == provider))


async def ensure_google_token(session, settings, user_id: int, client=None):
    """Return (integration, plaintext access token), refreshing if needed."""
    row = await get_integration(session, user_id, "google")
    if row is None or row.status != "connected" or not row.access_token_enc:
        raise NotConnected("google")
    expires = row.token_expires_at
    if expires is not None and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires is not None and expires > datetime.now(timezone.utc) + timedelta(seconds=60):
        return row, decrypt_token(settings, row.access_token_enc)
    if not row.refresh_token_enc:
        raise IntegrationError(
            401, "Google access token expired and no refresh token is "
                 "stored. Reconnect Google from Integrations.")
    data = await refresh_access_token(
        settings, decrypt_token(settings, row.refresh_token_enc), client=client)
    access = data.get("access_token")
    if not access:
        raise IntegrationError(502, "Google token refresh returned no access token.")
    row.access_token_enc = encrypt_token(settings, access)
    row.token_expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=int(data.get("expires_in", 3600)))
    if data.get("refresh_token"):
        row.refresh_token_enc = encrypt_token(settings, data["refresh_token"])
    row.updated_at = utcnow()
    await session.commit()
    return row, access


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _message_out(data: dict) -> dict:
    headers = {}
    for h in (data.get("payload", {}) or {}).get("headers", []) or []:
        headers[h.get("name", "").lower()] = h.get("value", "")
    return {"id": data.get("id"), "thread_id": data.get("threadId"),
            "from": headers.get("from", ""), "to": headers.get("to", ""),
            "subject": headers.get("subject", ""), "date": headers.get("date", ""),
            "snippet": data.get("snippet", "")}


async def gmail_list(token: str, query: str = "", max_results: int = 10,
                     client=None) -> list[dict]:
    max_results = max(1, min(int(max_results or 10), 20))
    params = {"maxResults": max_results}
    if query:
        params["q"] = query
    data = await _request(client, "GET", f"{GMAIL_BASE}/messages",
                          headers=_headers(token), params=params)
    out = []
    for item in data.get("messages", []) or []:
        detail = await _request(
            client, "GET", f"{GMAIL_BASE}/messages/{item['id']}",
            headers=_headers(token),
            params={"format": "metadata",
                    "metadataHeaders": ["Subject", "From", "To", "Date"]})
        out.append(_message_out(detail))
    return out


async def gmail_get(token: str, message_id: str, client=None) -> dict:
    data = await _request(client, "GET", f"{GMAIL_BASE}/messages/{message_id}",
                          headers=_headers(token), params={"format": "full"})
    out = _message_out(data)

    def extract(part) -> str:
        if not isinstance(part, dict):
            return ""
        body = part.get("body", {}) or {}
        if part.get("mimeType") == "text/plain" and body.get("data"):
            raw = body["data"].replace("-", "+").replace("_", "/")
            raw += "=" * (-len(raw) % 4)
            try:
                return base64.b64decode(raw).decode("utf-8", "replace")
            except Exception:
                return ""
        for sub in part.get("parts", []) or []:
            text = extract(sub)
            if text:
                return text
        return ""

    out["body"] = extract(data.get("payload", {}))[:20000]
    return out


async def gmail_send(token: str, to: str, subject: str, body: str,
                     client=None) -> dict:
    msg = EmailMessage()
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    data = await _request(client, "POST", f"{GMAIL_BASE}/messages/send",
                          headers=_headers(token), json={"raw": raw})
    return {"sent": True, "id": data.get("id"), "thread_id": data.get("threadId")}


def _event_out(item: dict) -> dict:
    return {"id": item.get("id"), "summary": item.get("summary", ""),
            "description": item.get("description", ""),
            "location": item.get("location", ""),
            "start": (item.get("start") or {}).get("dateTime")
                     or (item.get("start") or {}).get("date"),
            "end": (item.get("end") or {}).get("dateTime")
                   or (item.get("end") or {}).get("date"),
            "html_link": item.get("htmlLink")}


async def calendar_list(token: str, max_results: int = 10, client=None) -> list[dict]:
    data = await _request(client, "GET", f"{CALENDAR_BASE}/events",
                          headers=_headers(token), params={
                              "maxResults": max(1, min(int(max_results or 10), 50)),
                              "singleEvents": "true",
                              "orderBy": "startTime",
                              "timeMin": datetime.now(timezone.utc).isoformat()})
    return [_event_out(i) for i in data.get("items", []) or []]


async def calendar_create(token: str, summary: str, start: str, end: str,
                          description: str = "", timezone_name: str = "UTC",
                          client=None) -> dict:
    data = await _request(client, "POST", f"{CALENDAR_BASE}/events",
                          headers=_headers(token), json={
                              "summary": summary, "description": description,
                              "start": {"dateTime": start, "timeZone": timezone_name},
                              "end": {"dateTime": end, "timeZone": timezone_name}})
    return _event_out(data)
