"""V2 Stage 2 tests: RAG ingestion/search/ask, semantic memory,
multi-agent routing/permissions/approvals, quotas, migration 0003.
Mock embeddings + mock AI — no network."""
import hashlib
import io
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agents.registry import AGENTS, route_by_keywords
from app.ai.embeddings import cosine_similarity
from app.api.main import create_app
from app.core.config import Settings
from app.database.models import Base
from app.rag.service import chunk_document, extract_text, sanitize_filename


def fake_vector(text: str, dim: int = 32) -> list[float]:
    vector = [0.0] * dim
    for word in text.lower().replace(".", " ").replace(",", " ").split():
        idx = int(hashlib.md5(word.encode()).hexdigest(), 16) % dim
        vector[idx] += 1.0
    return vector


class MockEmbeddings:
    async def create(self, model=None, input=None):
        return SimpleNamespace(data=[
            SimpleNamespace(index=i, embedding=fake_vector(t))
            for i, t in enumerate(input)])


class MockResponses:
    def __init__(self):
        self.queue = []

    async def create(self, **kwargs):
        if kwargs.get("stream"):
            raise TypeError("streaming not supported by mock")
        if self.queue:
            return self.queue.pop(0)
        return SimpleNamespace(
            output_text="Answer from mock AI [notes.txt #0]", output=[],
            usage=SimpleNamespace(input_tokens=12, output_tokens=6))


def tool_call(name, arguments):
    return SimpleNamespace(
        output_text="",
        output=[SimpleNamespace(type="function_call", name=name,
                                arguments=json.dumps(arguments),
                                call_id="call-1")],
        usage=SimpleNamespace(input_tokens=10, output_tokens=5))


def text_reply(text):
    return SimpleNamespace(
        output_text=text, output=[],
        usage=SimpleNamespace(input_tokens=10, output_tokens=5))


class MockAI:
    def __init__(self):
        self.responses = MockResponses()
        self.embeddings = MockEmbeddings()


def make_client(ai_client="mock", **overrides):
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
    client = MockAI() if ai_client == "mock" else ai_client
    return TestClient(create_app(settings, session_factory=factory,
                                 ai_client=client)), client


def register(client, email="user@example.com"):
    r = client.post("/api/v1/auth/register",
                    json={"email": email, "password": "password123",
                          "language": "ps"})
    assert r.status_code == 201, r.text
    return r.json()


def auth(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def upload(client, tokens, filename, data, content_type="text/plain"):
    return client.post(
        "/api/v1/documents/upload",
        files={"file": (filename, io.BytesIO(data), content_type)},
        headers=auth(tokens))


def make_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
        + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF").encode()
    return bytes(out)


def make_docx(text: str) -> bytes:
    import docx
    document = docx.Document()
    document.add_paragraph(text)
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def test_chunking_cosine_extraction():
    chunks = chunk_document("One sentence here. " * 40,
                            chunk_size=200, chunk_overlap=40)
    assert len(chunks) > 1
    assert all(0 < len(c) <= 240 for c in chunks)
    assert chunk_document("") == []
    assert cosine_similarity([1, 0], [1, 0]) == 1.0
    assert cosine_similarity([1, 0], [0, 1]) == 0.0
    assert sanitize_filename("../../etc/passwd.txt") == "passwd.txt"
    assert "Kabul" in extract_text("a.txt", b"Kabul city")
    assert "Kabul" in extract_text("a.pdf", make_pdf("Kabul is the capital"))
    assert "Kabul" in extract_text("a.docx", make_docx("Kabul is the capital"))
    try:
        extract_text("a.exe", b"x")
        raise AssertionError("should have raised")
    except ValueError:
        pass


def test_rag_upload_search_ask_isolation_delete_quota():
    c, _ = make_client(quota_free_documents=2)
    one = register(c, "one@example.com")
    two = register(c, "two@example.com")
    # Ask before any document: honest not-found, no citations.
    empty = c.post("/api/v1/documents/ask",
                   json={"question": "What is Kabul?"}, headers=auth(one))
    assert empty.status_code == 200 and empty.json()["found"] is False
    assert empty.json()["citations"] == []
    # Unsupported type rejected.
    assert upload(c, one, "evil.exe", b"x").status_code == 422
    # Upload txt + pdf + docx would exceed quota of 2: txt and pdf OK.
    r1 = upload(c, one, "notes.txt",
                b"Kabul is the capital of Afghanistan. "
                b"Green tea is a popular drink in Kabul.")
    assert r1.status_code == 201, r1.text
    doc_id = r1.json()["id"]
    assert r1.json()["chunk_count"] >= 1
    r2 = upload(c, one, "guide.pdf", make_pdf("School books for students"),
                "application/pdf")
    assert r2.status_code == 201, r2.text
    # Third upload hits the document quota.
    r3 = upload(c, one, "extra.docx", make_docx("More text here"),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert r3.status_code == 429
    # Semantic search finds the Kabul chunk first.
    search = c.post("/api/v1/documents/search",
                    json={"query": "Kabul capital"}, headers=auth(one))
    assert search.status_code == 200
    results = search.json()["results"]
    assert results and results[0]["filename"] == "notes.txt"
    assert results[0]["score"] > 0
    # Ask returns citations.
    ask = c.post("/api/v1/documents/ask",
                 json={"question": "What is the capital Kabul?"},
                 headers=auth(one))
    assert ask.status_code == 200, ask.text
    assert ask.json()["found"] is True
    assert ask.json()["citations"][0]["filename"] == "notes.txt"
    # Isolation: other user sees nothing and cannot read/delete.
    assert c.get("/api/v1/documents", headers=auth(two)).json() == []
    assert c.get(f"/api/v1/documents/{doc_id}",
                 headers=auth(two)).status_code == 404
    assert c.delete(f"/api/v1/documents/{doc_id}",
                    headers=auth(two)).status_code == 404
    other_search = c.post("/api/v1/documents/search",
                          json={"query": "Kabul"}, headers=auth(two)).json()
    assert other_search["results"] == []
    # Delete cascades chunks: search no longer finds it.
    assert c.delete(f"/api/v1/documents/{doc_id}",
                    headers=auth(one)).status_code == 200
    after = c.post("/api/v1/documents/search",
                   json={"query": "Kabul capital"}, headers=auth(one)).json()
    assert all(r["document_id"] != doc_id for r in after["results"])
    # Usage recorded for embeddings + rag ask.
    usage = c.get("/api/v1/usage", headers=auth(one)).json()
    assert usage["month"]["messages"] >= 2


def test_no_openai_key_honest_503():
    c, _ = make_client(ai_client=None, openai_api_key="")
    user = register(c)
    assert upload(c, user, "notes.txt", b"hello world").status_code == 503
    assert c.post("/api/v1/documents/search", json={"query": "hello"},
                  headers=auth(user)).status_code == 503
    assert c.post("/api/v1/agents/run", json={"task": "hello"},
                  headers=auth(user)).status_code == 503
    # Nothing was stored.
    assert c.get("/api/v1/documents", headers=auth(user)).json() == []


def test_semantic_memory_hybrid_and_keyword_fallback():
    c, _ = make_client()
    user = register(c)
    c.post("/api/v1/memory", json={"content": "Likes green tea in Kabul"},
           headers=auth(user))
    c.post("/api/v1/memory", json={"content": "Owns a blue bicycle"},
           headers=auth(user))
    found = c.get("/api/v1/memory/search?q=green tea Kabul",
                  headers=auth(user)).json()
    assert found["mode"] == "hybrid"
    assert found["results"][0]["content"].startswith("Likes green tea")
    # Without embeddings configured: honest keyword mode.
    c2, _ = make_client(ai_client=None, openai_api_key="")
    user2 = register(c2)
    c2.post("/api/v1/memory", json={"content": "Likes green tea"},
            headers=auth(user2))
    found2 = c2.get("/api/v1/memory/search?q=green",
                    headers=auth(user2)).json()
    assert found2["mode"] == "keyword"
    assert found2["results"][0]["content"] == "Likes green tea"


def test_agents_list_routing_run_and_permissions():
    assert len(AGENTS) == 8
    assert route_by_keywords("Please research this topic and find sources") == "research"
    assert route_by_keywords("Write a letter for me") == "writing"
    assert route_by_keywords("hello there") is None
    c, mock = make_client()
    user = register(c)
    agents = c.get("/api/v1/agents", headers=auth(user)).json()
    assert len(agents) == 8
    assert {a["key"] for a in agents} == set(AGENTS)
    assert all(a["name"]["ps"] and a["name"]["fa"] for a in agents)
    # Auto-routed research run with a rag_search tool call.
    mock.responses.queue = [
        tool_call("rag_search", {"query": "Kabul"}),
        text_reply("Research done.")]
    run = c.post("/api/v1/agents/run",
                 json={"task": "Research Kabul and find sources"},
                 headers=auth(user))
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["agent"] == "research" and body["routed_by"] == "rules"
    assert body["status"] == "completed"
    assert body["tools_used"] == ["rag_search"]
    detail = c.get(f"/api/v1/agents/runs/{body['run_id']}",
                   headers=auth(user)).json()
    kinds = [(s["kind"], s["name"], s["status"]) for s in detail["steps"]]
    assert ("route", "research", "ok") in kinds
    assert ("tool", "rag_search", "ok") in kinds
    # Permission denied: coding agent may not delete tasks.
    mock.responses.queue = [
        tool_call("delete_task", {"task_id": 1}),
        text_reply("I cannot delete tasks.")]
    denied = c.post("/api/v1/agents/run",
                    json={"task": "fix my python code", "agent": "coding"},
                    headers=auth(user)).json()
    assert denied["status"] == "completed"
    steps = c.get(f"/api/v1/agents/runs/{denied['run_id']}",
                  headers=auth(user)).json()["steps"]
    assert any(s["name"] == "delete_task" and s["status"] == "denied"
               for s in steps)
    # Unknown agent rejected; runs history + isolation.
    assert c.post("/api/v1/agents/run",
                  json={"task": "x", "agent": "nope"},
                  headers=auth(user)).status_code == 422
    runs = c.get("/api/v1/agents/runs", headers=auth(user)).json()
    assert len(runs) == 2
    other = register(c, "other@example.com")
    assert c.get("/api/v1/agents/runs", headers=auth(other)).json() == []
    assert c.get(f"/api/v1/agents/runs/{body['run_id']}",
                 headers=auth(other)).status_code == 404


def test_approval_flow_approve_and_reject():
    c, mock = make_client()
    user = register(c)
    task = c.post("/api/v1/tasks", json={"title": "Old task"},
                  headers=auth(user)).json()
    mock.responses.queue = [tool_call("delete_task", {"task_id": task["id"]})]
    run = c.post("/api/v1/agents/run",
                 json={"task": "clean my task list", "agent": "automation"},
                 headers=auth(user)).json()
    assert run["status"] == "awaiting_approval"
    approval_id = run["approval_id"]
    # Not executed yet.
    assert c.get("/api/v1/tasks", headers=auth(user)).json()
    pending = c.get("/api/v1/approvals", headers=auth(user)).json()
    assert len(pending) == 1 and pending[0]["action"] == "delete_task"
    approved = c.post(f"/api/v1/approvals/{approval_id}/approve",
                      headers=auth(user))
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "executed"
    assert c.get("/api/v1/tasks", headers=auth(user)).json() == []
    # Double-decide rejected.
    assert c.post(f"/api/v1/approvals/{approval_id}/approve",
                  headers=auth(user)).status_code == 409
    # Reject flow: task survives.
    task2 = c.post("/api/v1/tasks", json={"title": "Keep me"},
                   headers=auth(user)).json()
    mock.responses.queue = [tool_call("delete_task", {"task_id": task2["id"]})]
    run2 = c.post("/api/v1/agents/run",
                  json={"task": "clean tasks", "agent": "automation"},
                  headers=auth(user)).json()
    rejected = c.post(f"/api/v1/approvals/{run2['approval_id']}/reject",
                      headers=auth(user))
    assert rejected.json()["status"] == "rejected"
    assert len(c.get("/api/v1/tasks", headers=auth(user)).json()) == 1


def test_migration_0003_on_temp_sqlite(tmp_path):
    import os
    import sqlite3
    import subprocess
    import sys
    db = tmp_path / "mig3.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{db}"}
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=root, env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    conn = sqlite3.connect(db)
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for expected in ("documents", "document_chunks", "agent_runs",
                     "agent_steps", "approval_requests", "web_users"):
        assert expected in tables
    columns = {r[1] for r in conn.execute("PRAGMA table_info(web_memories)")}
    assert "embedding" in columns
    version = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    assert version[0] >= "0003_v2_stage2"  # head moved on in Stage 4
