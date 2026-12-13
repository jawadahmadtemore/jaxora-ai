from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.ai.client import AIClient, system_prompt
from app.api.main import create_app
from app.tools.registry import dispatch_tool


async def test_tool_dispatch(session, user):
    assert "datetime" in await dispatch_tool("get_current_datetime", "{}", session=session, user_id=user.id)
    assert (await dispatch_tool("calculate", {"expression": "6*7"}, session=session, user_id=user.id))["result"] == 42
    saved = await dispatch_tool("save_memory", {"content": "likes tea"}, session=session, user_id=user.id)
    assert saved["saved"] is True
    found = await dispatch_tool("search_memory", {"query": "tea"}, session=session, user_id=user.id)
    assert found["memories"][0]["content"] == "likes tea"
    created = await dispatch_tool("create_task", {"title": "Study"}, session=session, user_id=user.id)
    assert created["created"] is True
    listed = await dispatch_tool("list_tasks", {}, session=session, user_id=user.id)
    assert listed["tasks"][0]["title"] == "Study"


async def test_tool_failures_are_honest(session, user):
    assert "error" in await dispatch_tool("run_shell", {"cmd": "ls"}, session=session, user_id=user.id)
    assert "error" in await dispatch_tool("calculate", {"expression": "__import__('os')"},
                                          session=session, user_id=user.id)


class FakeResponses:
    """Mock OpenAI Responses API: first a function call, then a final answer."""

    def __init__(self):
        self.calls = 0

    async def create(self, **kwargs):
        self.calls += 1
        if self.calls == 1:
            call = SimpleNamespace(type="function_call", name="calculate",
                                   arguments='{"expression": "2+2"}', call_id="c1")
            return SimpleNamespace(output=[call], output_text="",
                                   usage=SimpleNamespace(input_tokens=10, output_tokens=5))
        return SimpleNamespace(output=[], output_text="2+2 = 4",
                               usage=SimpleNamespace(input_tokens=12, output_tokens=6))


async def test_ai_tool_loop_with_mock(settings, session, user):
    fake = SimpleNamespace(responses=FakeResponses())
    ai = AIClient(settings, client=fake)
    result = await ai.chat(session=session, user_id=user.id, language="en",
                           history=[], user_text="What is 2+2?")
    assert result["text"] == "2+2 = 4"
    assert result["tools_used"] == ["calculate"]
    assert fake.responses.calls == 2


async def test_ai_not_configured():
    from app.core.config import Settings
    ai = AIClient(Settings(openai_api_key=""))
    assert ai.configured is False
    with pytest.raises(RuntimeError):
        await ai.chat(session=None, user_id=1, language="en", history=[], user_text="hi")


def test_system_prompt_guardrails():
    prompt = system_prompt("ps", ["likes tea"])
    assert "Pashto" in prompt and "likes tea" in prompt
    assert "never pretend" in prompt


def test_health_and_status(settings):
    client = TestClient(create_app(settings))
    health = client.get("/health")
    assert health.status_code == 200 and health.json()["status"] == "ok"
    status = client.get("/status").json()
    assert status["version"] == "2.0.0a4"
    assert {p["name"] for p in status["plugins"]} >= {"gmail", "web_search"}


def test_bot_router_builds():
    from app.bot.handlers import build_router, confirm_keyboard, language_keyboard
    assert build_router() is not None
    assert language_keyboard().inline_keyboard[0][0].callback_data == "lang:ps"
    assert confirm_keyboard("en", "reset").inline_keyboard[0][0].callback_data == "confirm:reset"
