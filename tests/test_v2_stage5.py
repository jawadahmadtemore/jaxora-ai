"""V2 Stage 5 (2.0.0) tests: Redis fallback, Celery sync fallback,
observability, cookie auth, email verify/reset, Google login, MFA,
migration 0005, full-flow E2E. All external services mocked."""
import asyncio
import hashlib
import re
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.main import create_app
from app.core.config import Settings
from app.database.models import Base

FERNET_KEY = Fernet.generate_key().decode()
JWT = "test-jwt-secret-for-stage5-tests-0123456789"


def fake_vector(text, dim=32):
    vector = [0.0] * dim
    for word in text.lower().replace(".", " ").split():
        vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % dim] += 1.0
    return vector


class MockAI:
    def __init__(self):
        outer = self

        class Responses:
            async def create(self, **kwargs):
                if kwargs.get("stream"):
                    raise TypeError("no streaming in mock")
                return SimpleNamespace(
                    output_text="Mock AI reply", output=[],
                    usage=SimpleNamespace(input_tokens=10, output_tokens=5))

        class Embeddings:
            async def create(self, model=None, input=None):
                return SimpleNamespace(data=[
                    SimpleNamespace(index=i, embedding=fake_vector(t))
                    for i, t in enumerate(input)])

        self.responses = Responses()
        self.embeddings = Embeddings()


def make_client(http_client=None, redis_client=None, **overrides):
    kwargs = dict(telegram_bot_token="123456:test",
                  database_url="sqlite+aiosqlite:///:memory:",
                  jwt_secret=JWT, admin_emails="admin@example.com",
                  cookie_secure=False)
    kwargs.update(overrides)
    settings = Settings(**kwargs)
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    app = create_app(settings, session_factory=factory, ai_client=MockAI(),
                     http_client=http_client, redis_client=redis_client)
    return TestClient(app), settings, factory


def register(c, email="user@example.com", password="password123"):
    r = c.post("/api/v1/auth/register",
               json={"email": email, "password": password, "language": "en"})
    assert r.status_code == 201, r.text
    return r


def auth(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


# ---------- observability ----------
def test_health_deep_metrics_request_id():
    c, _, _ = make_client()
    r = c.get("/health")
    assert r.json()["version"] == "2.0.1"
    assert r.headers.get("x-request-id")
    r2 = c.get("/health", headers={"X-Request-ID": "my-id-123"})
    assert r2.headers["x-request-id"] == "my-id-123"
    deep = c.get("/health/deep")
    assert deep.status_code == 200
    checks = deep.json()["checks"]
    assert checks["database"] == "ok"
    assert checks["redis"] == "not_configured"
    assert checks["celery"] == "not_configured"
    assert checks["email"] == "not_configured"
    assert deep.json()["rate_limit_backend"] == "memory"
    m = c.get("/metrics")
    assert m.status_code == 200
    assert "jaxora_http_requests_total" in m.text
    assert 'jaxora_build_info{version="2.0.1"} 1' in m.text


def test_json_logging_and_sentry_guards():
    from app.core.observability import JsonLogFormatter, init_sentry
    import logging
    record = logging.LogRecord("jaxora", logging.INFO, __file__, 1,
                               "hello %s", ("world",), None)
    out = JsonLogFormatter().format(record)
    assert '"message": "hello world"' in out
    c, settings, _ = make_client(sentry_dsn="")
    assert init_sentry(settings) is False  # no DSN: honest no-op


# ---------- Redis ----------
@pytest.mark.asyncio
async def test_redis_rate_limit_and_flag_cache_with_fakeredis():
    import fakeredis.aioredis
    from app.core.redis_client import RateLimitBackend
    settings = Settings(redis_url="redis://localhost:6379/0")
    backend = RateLimitBackend(
        settings, redis_client=fakeredis.aioredis.FakeRedis())
    assert backend.backend_name == "redis"
    assert await backend.ping() == "ok"
    assert await backend.allow("k", 2) is True
    assert await backend.allow("k", 2) is True
    assert await backend.allow("k", 2) is False
    await backend.flag_set("web_chat", False)
    assert await backend.flag_get("web_chat") is False
    await backend.flag_invalidate("web_chat")
    assert await backend.flag_get("web_chat") is None


@pytest.mark.asyncio
async def test_redis_unreachable_falls_back_to_memory():
    from app.core.redis_client import RateLimitBackend
    settings = Settings(redis_url="redis://127.0.0.1:63999/0")
    backend = RateLimitBackend(settings)
    assert await backend.ping() == "unavailable"
    assert await backend.allow("k", 1) is True
    assert await backend.allow("k", 1) is False  # memory limiter works
    assert "fallback" in backend.backend_name


# ---------- Celery sync fallback ----------
@pytest.mark.asyncio
async def test_celery_sync_fallback_dispatch():
    from app.tasks.jobs import (_send_task, celery_configured,
                                dispatch_webhook_delivery)
    settings = Settings()
    assert celery_configured(settings) is False
    assert _send_task(settings, "jaxora.embed_document", [1]) is False
    # Broker configured but unreachable: dispatch falls back, never raises
    # (send_task may queue into the void without connecting for redis
    # transport, so only assert the app/tasks exist here).
    from app.tasks.celery_app import get_celery_app
    app = get_celery_app(Settings(celery_broker_url="redis://localhost:6379/1"))
    assert "jaxora.embed_document" in app.tasks
    assert "jaxora.deliver_webhook" in app.tasks


# ---------- cookie auth ----------
def test_cookie_refresh_flow_and_logout_clears():
    c, _, _ = make_client()
    r = register(c)
    cookie = r.headers.get("set-cookie", "")
    assert "jaxora_refresh=" in cookie and "HttpOnly" in cookie
    # Refresh with empty body: cookie carries the token, rotation happens.
    refreshed = c.post("/api/v1/auth/refresh", json={})
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["access_token"]
    # Logout via cookie revokes; further refresh fails.
    assert c.post("/api/v1/auth/logout", json={}).status_code == 200
    c.cookies.clear()
    assert c.post("/api/v1/auth/refresh", json={}).status_code == 401


def test_cookie_secure_flag_by_default():
    c, _, _ = make_client(cookie_secure=True)
    r = register(c, "secure@example.com")
    assert "Secure" in r.headers.get("set-cookie", "")


# ---------- email verification + reset ----------
def test_email_verify_and_reset_flow(monkeypatch):
    sent = []

    async def fake_send(settings, to, subject, body):
        sent.append((to, subject, body))

    monkeypatch.setattr("app.api.v1.send_email", fake_send)
    c, _, _ = make_client(smtp_host="smtp.example.com",
                          smtp_from="noreply@example.com",
                          frontend_url="https://app.example.com")
    r = register(c)
    assert r.json()["email_verification_sent"] is True
    assert r.json()["user"]["email_verified"] is False
    token = re.search(r"token=([\w\-]+)", sent[-1][2]).group(1)
    ok = c.post("/api/v1/auth/verify-email", json={"token": token})
    assert ok.status_code == 200 and ok.json()["email_verified"] is True
    # Token is single-use.
    assert c.post("/api/v1/auth/verify-email",
                  json={"token": token}).status_code == 400
    # Forgot + reset; old sessions revoked.
    assert c.post("/api/v1/auth/forgot-password",
                  json={"email": "user@example.com"}).status_code == 200
    reset_token = re.search(r"token=([\w\-]+)", sent[-1][2]).group(1)
    assert c.post("/api/v1/auth/reset-password", json={
        "token": reset_token, "new_password": "newpassword456"}
    ).status_code == 200
    assert c.post("/api/v1/auth/login", json={
        "email": "user@example.com", "password": "password123"}
    ).status_code == 401
    assert c.post("/api/v1/auth/login", json={
        "email": "user@example.com", "password": "newpassword456"}
    ).status_code == 200
    # Unknown email: same response (no enumeration).
    assert c.post("/api/v1/auth/forgot-password",
                  json={"email": "ghost@example.com"}).status_code == 200


def test_email_endpoints_503_without_smtp():
    c, _, _ = make_client()
    assert c.post("/api/v1/auth/forgot-password",
                  json={"email": "user@example.com"}).status_code == 503
    assert c.post("/api/v1/auth/resend-verification",
                  json={"email": "user@example.com"}).status_code == 503
    providers = c.get("/api/v1/auth/providers").json()
    assert providers["password"] is True
    assert providers["google"] is False
    assert providers["password_reset"] is False


def test_require_email_verification_blocks_login(monkeypatch):
    sent = []

    async def fake_send(settings, to, subject, body):
        sent.append(body)

    monkeypatch.setattr("app.api.v1.send_email", fake_send)
    c, _, _ = make_client(smtp_host="smtp.example.com",
                          smtp_from="noreply@example.com",
                          require_email_verification=True)
    r = c.post("/api/v1/auth/register", json={
        "email": "v@example.com", "password": "password123"})
    assert r.status_code == 201
    assert r.json()["email_verification_required"] is True
    assert "access_token" not in r.json()
    blocked = c.post("/api/v1/auth/login", json={
        "email": "v@example.com", "password": "password123"})
    assert blocked.status_code == 403
    token = re.search(r"token: ([\w\-]+)", sent[-1]).group(1)
    assert c.post("/api/v1/auth/verify-email",
                  json={"token": token}).status_code == 200
    assert c.post("/api/v1/auth/login", json={
        "email": "v@example.com", "password": "password123"}
    ).status_code == 200


# ---------- Google login ----------
def google_mock():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "oauth2.googleapis.com/token" in url:
            form = parse_qs(request.content.decode())
            assert form["redirect_uri"] == [
                "https://api.example.com/api/v1/auth/google/callback"]
            return httpx.Response(200, json={
                "access_token": "g-access", "expires_in": 3600})
        if "userinfo" in url:
            return httpx.Response(200, json={
                "sub": "google-sub-1", "email": "person@example.com",
                "email_verified": True, "name": "Person"})
        return httpx.Response(404, json={})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_google_login_creates_and_links_user():
    c, _, _ = make_client(
        http_client=google_mock(),
        google_client_id="cid", google_client_secret="secret",
        google_login_redirect_uri=
        "https://api.example.com/api/v1/auth/google/callback")
    assert c.get("/api/v1/auth/providers").json()["google"] is True
    start = c.get("/api/v1/auth/google/start").json()
    state = parse_qs(urlsplit(start["authorization_url"]).query)["state"][0]
    assert "gmail" not in start["authorization_url"]  # login scopes only
    cb = c.get("/api/v1/auth/google/callback",
               params={"code": "code-1", "state": state})
    assert cb.status_code == 200, cb.text
    assert cb.json()["user"]["email"] == "person@example.com"
    assert cb.json()["user"]["email_verified"] is True
    assert "jaxora_refresh=" in cb.headers.get("set-cookie", "")
    # State is single-use.
    assert c.get("/api/v1/auth/google/callback",
                 params={"code": "code-1", "state": state}).status_code == 400


def test_google_login_not_configured_503():
    c, _, _ = make_client()
    assert c.get("/api/v1/auth/google/start").status_code == 503


# ---------- MFA ----------
def test_mfa_setup_enable_login_recovery_disable():
    c, _, _ = make_client(integration_encryption_key=FERNET_KEY)
    tokens = register(c).json()
    h = auth(tokens)
    assert c.get("/api/v1/auth/mfa/status", headers=h).json()["enabled"] is False
    setup = c.post("/api/v1/auth/mfa/setup", json={}, headers=h)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/")
    bad = c.post("/api/v1/auth/mfa/enable", json={"code": "000000"}, headers=h)
    assert bad.status_code == 401
    code = pyotp.TOTP(secret).now()
    enabled = c.post("/api/v1/auth/mfa/enable", json={"code": code}, headers=h)
    assert enabled.status_code == 200
    recovery = enabled.json()["recovery_codes"]
    assert len(recovery) == 8
    # Login without code -> mfa_required signal.
    no_code = c.post("/api/v1/auth/login", json={
        "email": "user@example.com", "password": "password123"})
    assert no_code.status_code == 401
    assert no_code.json()["detail"]["mfa_required"] is True
    # Login with TOTP works; recovery code works once.
    assert c.post("/api/v1/auth/login", json={
        "email": "user@example.com", "password": "password123",
        "totp_code": pyotp.TOTP(secret).now()}).status_code == 200
    assert c.post("/api/v1/auth/login", json={
        "email": "user@example.com", "password": "password123",
        "totp_code": recovery[0]}).status_code == 200
    assert c.post("/api/v1/auth/login", json={
        "email": "user@example.com", "password": "password123",
        "totp_code": recovery[0]}).status_code == 401
    # Disable needs password + code.
    assert c.post("/api/v1/auth/mfa/disable", json={
        "password": "password123", "code": pyotp.TOTP(secret).now()},
        headers=h).status_code == 200
    assert c.post("/api/v1/auth/login", json={
        "email": "user@example.com", "password": "password123"}
    ).status_code == 200


def test_mfa_setup_503_without_encryption_key():
    c, _, _ = make_client()
    tokens = register(c).json()
    assert c.post("/api/v1/auth/mfa/setup", json={},
                  headers=auth(tokens)).status_code == 503


# ---------- migration + E2E ----------
def test_migration_0005_on_temp_sqlite(tmp_path):
    import os
    import sqlite3
    import subprocess
    import sys
    db = tmp_path / "mig5.db"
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
    assert "email_tokens" in tables
    cols = {r[1] for r in conn.execute("PRAGMA table_info(web_users)")}
    assert {"email_verified", "google_sub", "mfa_enabled",
            "mfa_secret_enc", "mfa_recovery_hashes"} <= cols
    version = conn.execute(
        "SELECT version_num FROM alembic_version").fetchone()[0]
    assert version == "0005_v2_stage5"


def test_full_flow_e2e():
    """Register -> login -> chat -> document -> agent -> billing honesty."""
    c, _, _ = make_client()
    tokens = register(c).json()
    h = auth(tokens)
    chat = c.post("/api/v1/chat", json={"message": "Hello JAXORA"}, headers=h)
    assert chat.status_code == 200 and chat.json()["reply"]
    upload = c.post(
        "/api/v1/documents/upload", headers=h,
        files={"file": ("notes.txt",
                        b"JAXORA is a modular AI agent platform. " * 5,
                        "text/plain")})
    assert upload.status_code == 201, upload.text
    assert upload.json()["status"] == "ready"  # inline embedding path
    search = c.post("/api/v1/documents/search",
                    json={"query": "modular AI agent"}, headers=h)
    assert search.status_code == 200 and search.json()["results"]
    agents = c.get("/api/v1/agents", headers=h)
    assert agents.status_code == 200 and len(agents.json()) == 8
    run = c.post("/api/v1/agents/run",
                 json={"task": "Write a short poem about spring"}, headers=h)
    assert run.status_code == 200, run.text
    # Billing without Stripe keys: honest not-configured, no fake checkout.
    plans = c.get("/api/v1/billing/plans", headers=h)
    assert plans.status_code == 200
    assert plans.json()["billing_configured"] is False
    assert c.post("/api/v1/billing/checkout", json={"plan": "pro"},
                  headers=h).status_code == 503
    usage = c.get("/api/v1/usage", headers=h).json()
    assert usage["month"]["total_tokens"] > 0
