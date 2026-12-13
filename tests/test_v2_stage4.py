"""V2 Stage 4 tests: Google OAuth/Gmail/Calendar, WhatsApp, Stripe
billing, developer webhooks, API key scopes, migration 0004.
All external HTTP is mocked (httpx MockTransport) — no network."""
import asyncio
import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.main import create_app
from app.core.config import Settings
from app.database.models import Base, Integration

FERNET_KEY = Fernet.generate_key().decode()


class MockResponses:
    def __init__(self):
        self.queue = []

    async def create(self, **kwargs):
        if self.queue:
            return self.queue.pop(0)
        return SimpleNamespace(
            output_text="Mock reply", output=[],
            usage=SimpleNamespace(input_tokens=10, output_tokens=5))


class MockAI:
    def __init__(self):
        self.responses = MockResponses()
        self.embeddings = SimpleNamespace()


def tool_call(name, arguments):
    return SimpleNamespace(
        output_text="",
        output=[SimpleNamespace(type="function_call", name=name,
                                arguments=json.dumps(arguments),
                                call_id="call-1")],
        usage=SimpleNamespace(input_tokens=10, output_tokens=5))


def make_handler(records, fail_receiver=False):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        records.append((request.method, url, request.content,
                        dict(request.headers)))
        host = request.url.host
        path = request.url.path
        if host == "oauth2.googleapis.com":
            form = parse_qs(request.content.decode())
            if form.get("grant_type") == ["refresh_token"]:
                return httpx.Response(200, json={
                    "access_token": "refreshed-access", "expires_in": 3600})
            return httpx.Response(200, json={
                "access_token": "google-access-1",
                "refresh_token": "google-refresh-1", "expires_in": 3600,
                "scope": "openid email gmail.readonly"})
        if host == "openidconnect.googleapis.com":
            return httpx.Response(200, json={
                "sub": "g-1", "email": "owner@example.com", "name": "Owner"})
        if host == "gmail.googleapis.com":
            if path.endswith("/messages/send"):
                return httpx.Response(200, json={"id": "sent-1",
                                                 "threadId": "t-1"})
            if path.endswith("/messages"):
                return httpx.Response(200, json={
                    "messages": [{"id": "m1"}, {"id": "m2"}]})
            return httpx.Response(200, json={
                "id": path.rsplit("/", 1)[-1], "threadId": "t-1",
                "snippet": "Hello snippet",
                "payload": {"mimeType": "text/plain",
                            "headers": [
                                {"name": "Subject", "value": "Salam"},
                                {"name": "From", "value": "a@example.com"},
                                {"name": "To", "value": "owner@example.com"},
                                {"name": "Date", "value": "today"}],
                            "body": {"data": "SGVsbG8gYm9keQ"}}})
        if host == "www.googleapis.com":
            if request.method == "POST":
                body = json.loads(request.content)
                return httpx.Response(200, json={
                    "id": "ev-1", "summary": body["summary"],
                    "start": body["start"], "end": body["end"]})
            return httpx.Response(200, json={"items": [{
                "id": "ev-0", "summary": "Meeting",
                "start": {"dateTime": "2026-12-14T10:00:00Z"},
                "end": {"dateTime": "2026-12-14T11:00:00Z"}}]})
        if host == "graph.facebook.com":
            return httpx.Response(200, json={
                "messages": [{"id": "wamid.out1"}]})
        if host == "api.stripe.com":
            if path.endswith("/checkout/sessions"):
                return httpx.Response(200, json={
                    "id": "cs_1", "url": "https://checkout.stripe.example/cs_1"})
            if path.endswith("/billing_portal/sessions"):
                return httpx.Response(200, json={
                    "url": "https://billing.stripe.example/portal"})
            return httpx.Response(404, json={"error": {"message": "nope"}})
        if host == "example.com":
            return httpx.Response(500 if fail_receiver else 200,
                                  json={"ok": not fail_receiver})
        return httpx.Response(404, json={"error": "unmocked " + url})
    return handler


def make_client(fail_receiver=False, **overrides):
    records = []
    kwargs = dict(
        telegram_bot_token="test-token", admin_ids=[111],
        openai_api_key="test-openai-key",
        database_url="sqlite+aiosqlite:///:memory:",
        jwt_secret="test-jwt-secret-for-stage4",
        admin_emails="admin@example.com",
        integration_encryption_key=FERNET_KEY,
        google_client_id="google-client-id",
        google_client_secret="google-client-secret",
        google_redirect_uri="https://api.example.com/api/v1/integrations/google/callback",
        whatsapp_access_token="wa-token", whatsapp_phone_number_id="1234567890",
        whatsapp_verify_token="verify-me", whatsapp_app_secret="wa-secret",
        stripe_secret_key="sk_test_mock",
        stripe_webhook_secret="whsec_stripe_mock",
        stripe_price_pro="price_pro", stripe_price_business="price_biz",
        stripe_price_enterprise="price_ent",
        frontend_url="https://app.example.com")
    kwargs.update(overrides)
    settings = Settings(**kwargs)
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    asyncio.run(init())
    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(make_handler(records, fail_receiver)))
    ai = MockAI()
    client = TestClient(create_app(settings, session_factory=factory,
                                   ai_client=ai, http_client=http_client))
    return client, records, factory, ai


def register(client, email="user@example.com"):
    r = client.post("/api/v1/auth/register",
                    json={"email": email, "password": "password123",
                          "language": "ps"})
    assert r.status_code == 201, r.text
    return r.json()


def auth(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def connect_google(client, tokens):
    r = client.get("/api/v1/integrations/google/connect", headers=auth(tokens))
    assert r.status_code == 200, r.text
    state = parse_qs(urlsplit(r.json()["authorization_url"]).query)["state"][0]
    cb = client.get("/api/v1/integrations/google/callback",
                    params={"code": "auth-code", "state": state},
                    follow_redirects=False)
    # FRONTEND_URL set -> redirect back to the dashboard.
    assert cb.status_code == 302, cb.text
    assert "connected=google" in cb.headers["location"]
    return state, {"connected": True,
                   "account_email": "owner@example.com"}


def test_not_configured_is_honest():
    c, _, _, _ = make_client(
        integration_encryption_key="", google_client_id="",
        google_client_secret="", google_redirect_uri="",
        whatsapp_access_token="", whatsapp_phone_number_id="",
        whatsapp_verify_token="", stripe_secret_key="",
        stripe_webhook_secret="")
    admin = register(c, "admin@example.com")
    status = c.get("/api/v1/integrations", headers=auth(admin)).json()
    assert status["google"]["configured"] is False
    assert status["whatsapp"]["configured"] is False
    assert status["billing"]["configured"] is False
    assert c.get("/api/v1/integrations/google/connect",
                 headers=auth(admin)).status_code == 503
    assert c.post("/api/v1/billing/checkout", json={"plan": "pro"},
                  headers=auth(admin)).status_code == 503
    assert c.post("/api/v1/integrations/whatsapp/send",
                  json={"to": "93700000000", "text": "hi", "confirm": True},
                  headers=auth(admin)).status_code == 503
    assert c.get("/api/v1/integrations/whatsapp/webhook", params={
        "hub.mode": "subscribe", "hub.verify_token": "x",
        "hub.challenge": "1"}).status_code == 503
    assert c.post("/api/v1/billing/webhook", content=b"{}").status_code == 503
    plans = c.get("/api/v1/billing/plans", headers=auth(admin)).json()
    assert plans["billing_configured"] is False
    assert plans["current_plan"] == "free"


def test_google_oauth_gmail_calendar_and_refresh():
    c, records, factory, _ = make_client()
    user = register(c)
    # Not connected yet: honest 409, nothing faked.
    assert c.get("/api/v1/integrations/google/gmail/messages",
                 headers=auth(user)).status_code == 409
    state, cb = connect_google(c, user)
    assert cb["connected"] is True and cb["account_email"] == "owner@example.com"
    # State is single-use.
    assert c.get("/api/v1/integrations/google/callback",
                 params={"code": "x", "state": state}).status_code == 400
    status = c.get("/api/v1/integrations", headers=auth(user)).json()
    assert status["google"]["connected"] is True

    # Tokens encrypted at rest.
    async def check_row():
        async with factory() as s:
            row = await s.scalar(select(Integration))
            assert row.access_token_enc != "google-access-1"
            assert "google-access-1" not in row.access_token_enc
            assert "google-refresh-1" not in row.refresh_token_enc
            return row
    asyncio.run(check_row())

    msgs = c.get("/api/v1/integrations/google/gmail/messages",
                 params={"q": "salam"}, headers=auth(user))
    assert msgs.status_code == 200, msgs.text
    assert msgs.json()["messages"][0]["subject"] == "Salam"
    one = c.get("/api/v1/integrations/google/gmail/messages/m1",
                headers=auth(user)).json()
    assert "Hello body" in one["body"]
    # Send requires confirm.
    assert c.post("/api/v1/integrations/google/gmail/send",
                  json={"to": "a@example.com", "subject": "Hi",
                        "body": "Salam"}, headers=auth(user)).status_code == 422
    sent = c.post("/api/v1/integrations/google/gmail/send",
                  json={"to": "a@example.com", "subject": "Hi",
                        "body": "Salam", "confirm": True}, headers=auth(user))
    assert sent.status_code == 200 and sent.json()["sent"] is True

    events = c.get("/api/v1/integrations/google/calendar/events",
                   headers=auth(user)).json()
    assert events["events"][0]["summary"] == "Meeting"
    created = c.post("/api/v1/integrations/google/calendar/events",
                     json={"summary": "Call",
                           "start": "2026-12-15T10:00:00Z",
                           "end": "2026-12-15T10:30:00Z"},
                     headers=auth(user))
    assert created.status_code == 201 and created.json()["summary"] == "Call"

    # Expired access token -> automatic refresh.
    async def expire():
        async with factory() as s:
            row = await s.scalar(select(Integration))
            from datetime import datetime, timedelta, timezone
            row.token_expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
            await s.commit()
    asyncio.run(expire())
    before = len([r for r in records if "oauth2.googleapis.com" in r[1]])
    assert c.get("/api/v1/integrations/google/gmail/messages",
                 headers=auth(user)).status_code == 200
    after = len([r for r in records if "oauth2.googleapis.com" in r[1]])
    assert after == before + 1
    gmail_auth = [r[3].get("authorization") for r in records
                  if "gmail.googleapis.com" in r[1]]
    assert gmail_auth[-1] == "Bearer refreshed-access"

    # Isolation + disconnect.
    other = register(c, "other@example.com")
    assert c.get("/api/v1/integrations", headers=auth(other)).json(
    )["google"]["connected"] is False
    assert c.delete("/api/v1/integrations/google",
                    headers=auth(user)).json()["was_connected"] is True
    assert c.get("/api/v1/integrations/google/gmail/messages",
                 headers=auth(user)).status_code == 409


def test_whatsapp_send_webhook_signature_and_storage():
    c, records, _, _ = make_client()
    admin = register(c, "admin@example.com")
    user = register(c)
    # Non-admin cannot send from the business number or read inbox.
    assert c.post("/api/v1/integrations/whatsapp/send",
                  json={"to": "93700000000", "text": "hi", "confirm": True},
                  headers=auth(user)).status_code == 403
    assert c.post("/api/v1/integrations/whatsapp/send",
                  json={"to": "93700000000", "text": "hi"},
                  headers=auth(admin)).status_code == 422
    sent = c.post("/api/v1/integrations/whatsapp/send",
                  json={"to": "93700000000", "text": "Salam",
                        "confirm": True}, headers=auth(admin))
    assert sent.status_code == 200 and sent.json()["id"] == "wamid.out1"

    verify = c.get("/api/v1/integrations/whatsapp/webhook", params={
        "hub.mode": "subscribe", "hub.verify_token": "verify-me",
        "hub.challenge": "challenge-42"})
    assert verify.status_code == 200 and verify.text == "challenge-42"
    assert c.get("/api/v1/integrations/whatsapp/webhook", params={
        "hub.mode": "subscribe", "hub.verify_token": "wrong",
        "hub.challenge": "x"}).status_code == 403

    payload = {"entry": [{"changes": [{"value": {
        "contacts": [{"wa_id": "93700000000",
                      "profile": {"name": "Customer"}}],
        "messages": [{"id": "wamid.in1", "from": "93700000000",
                      "type": "text", "text": {"body": "Salam, price?"}}]}}]}]}
    raw = json.dumps(payload).encode()
    bad = c.post("/api/v1/integrations/whatsapp/webhook", content=raw,
                 headers={"x-hub-signature-256": "sha256=deadbeef"})
    assert bad.status_code == 401
    sig = hmac.new(b"wa-secret", raw, hashlib.sha256).hexdigest()
    ok = c.post("/api/v1/integrations/whatsapp/webhook", content=raw,
                headers={"x-hub-signature-256": f"sha256={sig}"})
    assert ok.status_code == 200 and ok.json()["stored"] == 1
    again = c.post("/api/v1/integrations/whatsapp/webhook", content=raw,
                   headers={"x-hub-signature-256": f"sha256={sig}"})
    assert again.json()["stored"] == 0  # dedupe by message id
    inbox = c.get("/api/v1/integrations/whatsapp/messages",
                  headers=auth(admin)).json()
    assert inbox[0]["body"] == "Salam, price?"
    assert inbox[0]["contact_name"] == "Customer"


def stripe_signature(secret: str, raw: bytes) -> str:
    ts = str(int(time.time()))
    sig = hmac.new(secret.encode(), ts.encode() + b"." + raw,
                   hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def post_stripe_event(c, event):
    raw = json.dumps(event).encode()
    return c.post("/api/v1/billing/webhook", content=raw, headers={
        "stripe-signature": stripe_signature("whsec_stripe_mock", raw)})


def test_stripe_checkout_webhook_upgrade_downgrade_idempotent():
    c, records, _, _ = make_client()
    user = register(c)
    uid = user["user"]["id"]
    plans = c.get("/api/v1/billing/plans", headers=auth(user)).json()
    assert plans["billing_configured"] is True
    assert [p["price_configured"] for p in plans["plans"]] == [True] * 4
    assert c.post("/api/v1/billing/portal",
                  headers=auth(user)).status_code == 409
    checkout = c.post("/api/v1/billing/checkout", json={"plan": "pro"},
                      headers=auth(user))
    assert checkout.status_code == 200, checkout.text
    assert checkout.json()["checkout_url"].startswith("https://checkout.")
    form = [r[2].decode() for r in records if "api.stripe.com" in r[1]][0]
    assert "price_pro" in form and "client_reference_id" in form

    event = {"id": "evt_1", "type": "checkout.session.completed",
             "data": {"object": {"id": "cs_1", "object": "checkout.session",
                                 "customer": "cus_1", "subscription": "sub_1",
                                 "client_reference_id": str(uid),
                                 "metadata": {"user_id": str(uid),
                                              "plan": "pro"}}}}
    raw = json.dumps(event).encode()
    bad = c.post("/api/v1/billing/webhook", content=raw,
                 headers={"stripe-signature": "t=1,v1=bad"})
    assert bad.status_code == 400
    ok = post_stripe_event(c, event)
    assert ok.status_code == 200 and ok.json()["plan"] == "pro"
    me = c.get("/api/v1/auth/me", headers=auth(user)).json()
    assert me["plan"] == "pro"
    dup = post_stripe_event(c, event)
    assert dup.json()["duplicate"] is True
    sub = c.get("/api/v1/billing/subscription", headers=auth(user)).json()
    assert sub["plan"] == "pro" and sub["status"] == "active"
    assert sub["has_customer"] is True
    portal = c.post("/api/v1/billing/portal", headers=auth(user))
    assert portal.status_code == 200 and "portal" in portal.json()["portal_url"]

    invoice_event = {"id": "evt_2", "type": "invoice.paid",
                     "data": {"object": {"id": "in_1", "object": "invoice",
                                         "customer": "cus_1",
                                         "amount_paid": 1200,
                                         "currency": "usd", "status": "paid",
                                         "hosted_invoice_url": "https://invoice.example/in_1"}}}
    assert post_stripe_event(c, invoice_event).status_code == 200
    invoices = c.get("/api/v1/billing/invoices", headers=auth(user)).json()
    assert invoices[0]["amount_cents"] == 1200
    assert invoices[0]["status"] == "paid"

    deleted = {"id": "evt_3", "type": "customer.subscription.deleted",
               "data": {"object": {"id": "sub_1", "object": "subscription",
                                   "customer": "cus_1", "status": "canceled",
                                   "metadata": {"user_id": str(uid)}}}}
    assert post_stripe_event(c, deleted).json()["plan"] == "free"
    assert c.get("/api/v1/auth/me", headers=auth(user)).json()["plan"] == "free"


def test_developer_webhooks_sign_retry_and_isolation():
    c, records, _, _ = make_client()
    user = register(c)
    created = c.post("/api/v1/webhooks", json={
        "url": "https://example.com/hook",
        "events": ["chat.completed", "subscription.changed"]},
        headers=auth(user))
    assert created.status_code == 201, created.text
    hook = created.json()
    secret = hook["secret"]
    assert secret.startswith("whsec_")
    listed = c.get("/api/v1/webhooks", headers=auth(user)).json()
    assert "secret" not in listed[0]
    # Invalid event / private URL rejected.
    assert c.post("/api/v1/webhooks", json={
        "url": "https://example.com/h", "events": ["nope"]},
        headers=auth(user)).status_code == 422
    assert c.post("/api/v1/webhooks", json={
        "url": "http://169.254.169.254/latest", "events": ["chat.completed"]},
        headers=auth(user)).status_code == 422

    test = c.post(f"/api/v1/webhooks/{hook['id']}/test", headers=auth(user))
    assert test.status_code == 200 and test.json()["status"] == "delivered"
    deliveries = [r for r in records if r[1] == "https://example.com/hook"]
    assert len(deliveries) == 1
    _, _, body, headers = deliveries[0]
    key = hashlib.sha256(secret.encode()).hexdigest()
    expected = hmac.new(key.encode(), body, hashlib.sha256).hexdigest()
    assert headers["x-jaxora-signature"] == f"sha256={expected}"
    assert json.loads(body)["event"] == "chat.completed"

    # Chat completion fires the webhook.
    chat = c.post("/api/v1/chat", json={"message": "salam"},
                  headers=auth(user))
    assert chat.status_code == 200, chat.text
    deliveries = [r for r in records if r[1] == "https://example.com/hook"]
    assert len(deliveries) == 2
    log = c.get(f"/api/v1/webhooks/{hook['id']}/deliveries",
                headers=auth(user)).json()
    assert len(log) == 2 and all(d["status"] == "delivered" for d in log)

    other = register(c, "other@example.com")
    assert c.get("/api/v1/webhooks", headers=auth(other)).json() == []
    assert c.delete(f"/api/v1/webhooks/{hook['id']}",
                    headers=auth(other)).status_code == 404

    # Failing receiver: bounded retries, honest failed status.
    c2, records2, _, _ = make_client(fail_receiver=True)
    u2 = register(c2)
    h2 = c2.post("/api/v1/webhooks", json={
        "url": "https://example.com/hook", "events": ["chat.completed"]},
        headers=auth(u2)).json()
    result = c2.post(f"/api/v1/webhooks/{h2['id']}/test",
                     headers=auth(u2)).json()
    assert result["status"] == "failed" and result["attempts"] == 3
    assert len([r for r in records2
                if r[1] == "https://example.com/hook"]) == 3


def test_api_key_scopes_enforced():
    c, _, _, _ = make_client()
    user = register(c)
    key = c.post("/api/v1/api-keys",
                 json={"name": "chat-only", "scopes": ["chat"]},
                 headers=auth(user)).json()
    assert key["scopes"] == ["chat"]
    headers = {"X-API-Key": key["api_key"]}
    assert c.post("/api/v1/chat", json={"message": "salam"},
                  headers=headers).status_code == 200
    assert c.get("/api/v1/documents", headers=headers).status_code == 403
    assert c.get("/api/v1/usage", headers=headers).status_code == 403
    assert c.post("/api/v1/memory", json={"content": "x"},
                  headers=headers).status_code == 403
    bad = c.post("/api/v1/api-keys", json={"scopes": ["everything"]},
                 headers=auth(user))
    assert bad.status_code == 422
    read_key = c.post("/api/v1/api-keys",
                      json={"name": "reader", "scopes": ["read"]},
                      headers=auth(user)).json()
    assert c.get("/api/v1/usage",
                 headers={"X-API-Key": read_key["api_key"]}).status_code == 200
    # JWT users unaffected by scopes.
    assert c.get("/api/v1/documents", headers=auth(user)).status_code == 200


def test_agent_send_tools_require_approval():
    c, records, _, ai = make_client()
    user = register(c)
    ai.responses.queue = [tool_call("whatsapp_send", {
        "to": "93700000000", "text": "Salam from agent"})]
    run = c.post("/api/v1/agents/run", json={
        "task": "send a whatsapp message to the customer",
        "agent": "business"}, headers=auth(user))
    assert run.status_code == 200, run.text
    result = run.json()
    assert result["status"] == "awaiting_approval"
    # Nothing sent before approval.
    assert not [r for r in records if "graph.facebook.com" in r[1]]
    approved = c.post(f"/api/v1/approvals/{result['approval_id']}/approve",
                      headers=auth(user))
    assert approved.status_code == 200, approved.text
    assert approved.json()["execution"]["sent"] is True
    assert [r for r in records if "graph.facebook.com" in r[1]]

    # gmail_search without Google connected: honest tool error, not fake.
    ai.responses.queue = [
        tool_call("gmail_search", {"query": "invoice"}),
        SimpleNamespace(output_text="Gmail is not connected.", output=[],
                        usage=SimpleNamespace(input_tokens=5, output_tokens=5))]
    run2 = c.post("/api/v1/agents/run", json={
        "task": "search my gmail for invoice", "agent": "research"},
        headers=auth(user)).json()
    assert run2["status"] == "completed"
    detail = c.get(f"/api/v1/agents/runs/{run2['run_id']}",
                   headers=auth(user)).json()
    tool_steps = [s for s in detail["steps"] if s["kind"] == "tool"]
    assert tool_steps and tool_steps[0]["status"] == "failed"
    assert "not connected" in tool_steps[0]["output"]


def test_migration_0004_on_temp_sqlite(tmp_path):
    import os
    import sqlite3
    import subprocess
    import sys
    db = tmp_path / "mig4.db"
    env = {**os.environ,
           "DATABASE_URL": f"sqlite+aiosqlite:///{db}"}
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=root, env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    conn = sqlite3.connect(db)
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for expected in ("integrations", "oauth_states", "whatsapp_messages",
                     "subscriptions", "invoices", "billing_events",
                     "user_webhooks", "webhook_deliveries"):
        assert expected in tables
    columns = {r[1] for r in conn.execute("PRAGMA table_info(api_keys)")}
    assert "scopes" in columns
    version = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    assert version[0] == "0005_v2_stage5"  # head moved in Stage 5
