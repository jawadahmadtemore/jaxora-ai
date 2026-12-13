"""V2 Stage 1 tests: web auth, RBAC, API keys, chat/SSE, quotas, admin,
isolation, export/delete, migration. Mock AI — no network."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ai.router import ModelNotAllowed, ModelRouter
from app.api.main import create_app
from app.core.config import Settings
from app.database.models import Base


class MockResponses:
    async def create(self, **kwargs):
        if kwargs.get("stream"):
            raise TypeError("streaming not supported by mock")
        return SimpleNamespace(
            output_text="Hello from mock AI", output=[],
            usage=SimpleNamespace(input_tokens=10, output_tokens=5))


class MockAI:
    responses = MockResponses()


def make_client(**overrides):
    kwargs = dict(
        telegram_bot_token="x", admin_ids=[111], openai_api_key="test",
        database_url="sqlite+aiosqlite:///:memory:",
        jwt_secret="test-secret-at-least-32-chars-long!!",
        admin_emails="admin@example.com")
    kwargs.update(overrides)
    settings = Settings(**kwargs)
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    import asyncio
    asyncio.run(init())
    return TestClient(create_app(settings, session_factory=factory,
                                 ai_client=MockAI()))


def register(client, email="user@example.com", password="password123"):
    r = client.post("/api/v1/auth/register",
                    json={"email": email, "password": password, "language": "ps"})
    assert r.status_code == 201, r.text
    return r.json()


def auth(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def test_register_login_refresh_rotation_reuse_logout():
    c = make_client()
    tokens = register(c)
    assert tokens["user"]["role"] == "user"
    bad = c.post("/api/v1/auth/login",
                 json={"email": "user@example.com", "password": "wrongpass123"})
    assert bad.status_code == 401
    login = c.post("/api/v1/auth/login",
                   json={"email": "user@example.com", "password": "password123"})
    assert login.status_code == 200
    old_refresh = login.json()["refresh_token"]
    refreshed = c.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert refreshed.status_code == 200
    # Reuse of rotated token is rejected and revokes the family.
    reuse = c.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert reuse.status_code == 401
    family_dead = c.post("/api/v1/auth/refresh",
                         json={"refresh_token": refreshed.json()["refresh_token"]})
    assert family_dead.status_code == 401
    # Fresh login + logout revokes refresh token.
    again = c.post("/api/v1/auth/login",
                   json={"email": "user@example.com", "password": "password123"}).json()
    out = c.post("/api/v1/auth/logout",
                 json={"refresh_token": again["refresh_token"]}, headers=auth(again))
    assert out.status_code == 200
    assert c.post("/api/v1/auth/refresh",
                  json={"refresh_token": again["refresh_token"]}).status_code == 401
    # Weak password + bad language rejected.
    assert c.post("/api/v1/auth/register", json={
        "email": "a@b.com", "password": "short"}).status_code == 422
    assert c.post("/api/v1/auth/register", json={
        "email": "a@b.com", "password": "password123",
        "language": "xx"}).status_code == 422


def test_no_jwt_secret_returns_503():
    c = make_client(jwt_secret="")
    r = c.post("/api/v1/auth/register",
               json={"email": "u@example.com", "password": "password123"})
    assert r.status_code == 503


def test_rbac_suspended_and_admin():
    c = make_client()
    user = register(c)
    admin = register(c, "admin@example.com")
    assert admin["user"]["role"] == "admin"
    assert c.get("/api/v1/admin/users", headers=auth(user)).status_code == 403
    assert c.get("/api/v1/admin/stats", headers=auth(admin)).status_code == 200
    uid = user["user"]["id"]
    patched = c.patch(f"/api/v1/admin/users/{uid}",
                      json={"is_active": False, "plan": "pro"}, headers=auth(admin))
    assert patched.status_code == 200 and patched.json()["plan"] == "pro"
    # Suspended: existing token blocked + login blocked.
    assert c.get("/api/v1/auth/me", headers=auth(user)).status_code == 403
    assert c.post("/api/v1/auth/login", json={
        "email": "user@example.com", "password": "password123"}).status_code == 403
    c.patch(f"/api/v1/admin/users/{uid}", json={"is_active": True},
            headers=auth(admin))
    assert c.get("/api/v1/auth/me", headers=auth(user)).status_code == 200
    flags = c.get("/api/v1/admin/feature-flags", headers=auth(admin)).json()
    assert any(f["key"] == "web_chat" and f["enabled"] for f in flags)
    toggled = c.put("/api/v1/admin/feature-flags/web_chat",
                    json={"enabled": False}, headers=auth(admin))
    assert toggled.json()["enabled"] is False
    logs = c.get("/api/v1/admin/audit-logs", headers=auth(admin)).json()
    assert any(entry["action"] == "feature_flag_update" for entry in logs)


def test_chat_usage_isolation_memory_tasks_apikey_stream():
    c = make_client()
    one = register(c, "one@example.com")
    two = register(c, "two@example.com")
    chat = c.post("/api/v1/chat", json={"message": "Salam"},
                  headers=auth(one))
    assert chat.status_code == 200, chat.text
    body = chat.json()
    assert body["reply"] == "Hello from mock AI"
    assert body["input_tokens"] == 10 and body["cost_usd"] > 0
    conv_id = body["conversation_id"]
    # Isolation: other user cannot read the conversation.
    assert c.get(f"/api/v1/conversations/{conv_id}",
                 headers=auth(two)).status_code == 404
    assert c.get("/api/v1/conversations", headers=auth(two)).json() == []
    usage = c.get("/api/v1/usage", headers=auth(one)).json()
    assert usage["month"]["total_tokens"] == 15
    assert usage["month"]["messages"] == 1
    # Memory + tasks CRUD + isolation.
    mem = c.post("/api/v1/memory", json={"content": "Likes green tea"},
                 headers=auth(one)).json()
    assert c.get("/api/v1/memory?q=green", headers=auth(one)).json()
    assert c.get("/api/v1/memory", headers=auth(two)).json() == []
    assert c.delete(f"/api/v1/memory/{mem['id']}",
                    headers=auth(two)).status_code == 404
    task = c.post("/api/v1/tasks", json={"title": "Read book"},
                  headers=auth(one)).json()
    done = c.patch(f"/api/v1/tasks/{task['id']}", json={"is_done": True},
                   headers=auth(one)).json()
    assert done["is_done"] is True
    # API key auth + revoke.
    key = c.post("/api/v1/api-keys", json={"name": "dev"},
                 headers=auth(one)).json()
    assert key["api_key"].startswith("jax_")
    via_key = c.post("/api/v1/chat", json={"message": "Hi"},
                     headers={"X-API-Key": key["api_key"]})
    assert via_key.status_code == 200
    listed = c.get("/api/v1/api-keys", headers=auth(one)).json()
    assert "api_key" not in listed[0]
    c.delete(f"/api/v1/api-keys/{key['id']}", headers=auth(one))
    assert c.post("/api/v1/chat", json={"message": "Hi"},
                  headers={"X-API-Key": key["api_key"]}).status_code == 401
    # SSE stream (chunked fallback with mock).
    with c.stream("POST", "/api/v1/chat/stream", json={"message": "Stream"},
                  headers=auth(one)) as resp:
        text = "".join(resp.iter_text())
    assert "event: delta" in text and "event: done" in text
    # Bad model rejected.
    assert c.post("/api/v1/chat", json={"message": "x", "model": "nope"},
                  headers=auth(one)).status_code == 422


def test_quota_enforcement():
    c = make_client(quota_free_messages=1, quota_free_tokens=100000)
    user = register(c)
    assert c.post("/api/v1/chat", json={"message": "one"},
                  headers=auth(user)).status_code == 200
    blocked = c.post("/api/v1/chat", json={"message": "two"}, headers=auth(user))
    assert blocked.status_code == 429
    assert "quota" in blocked.json()["detail"].lower()


def test_export_and_delete_account():
    c = make_client()
    user = register(c)
    c.post("/api/v1/memory", json={"content": "fact"}, headers=auth(user))
    exported = c.get("/api/v1/auth/export", headers=auth(user)).json()
    assert exported["user"]["email"] == "user@example.com"
    assert exported["memories"][0]["content"] == "fact"
    assert c.request("DELETE", "/api/v1/auth/me",
                     json={"password": "wrongpass123"},
                     headers=auth(user)).status_code == 401
    assert c.request("DELETE", "/api/v1/auth/me",
                     json={"password": "password123"},
                     headers=auth(user)).status_code == 200
    assert c.post("/api/v1/auth/login", json={
        "email": "user@example.com", "password": "password123"}).status_code == 401


def test_model_router_validation():
    settings = Settings(openai_api_key="x", openai_model="gpt-4o-mini",
                        ai_models="gpt-4o-mini,gpt-4o")
    router = ModelRouter(settings, client=MockAI())
    assert router.resolve_model(None) == "gpt-4o-mini"
    assert router.resolve_model("gpt-4o") == "gpt-4o"
    with pytest.raises(ModelNotAllowed):
        router.resolve_model("unknown-model")
    assert router.estimate_cost(1000, 1000) > 0


def test_migration_0002_on_temp_sqlite(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys
    db = tmp_path / "mig.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{db}"}
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=root, env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    import sqlite3
    tables = {r[0] for r in sqlite3.connect(db).execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for expected in ("web_users", "refresh_tokens", "api_keys",
                     "web_conversations", "web_messages", "web_memories",
                     "web_tasks", "usage_records", "feature_flags", "users"):
        assert expected in tables
