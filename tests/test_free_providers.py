"""2.0.3 free-provider tests: Gemini/Groq/OpenRouter Chat Completions.

All provider HTTP is mocked — no network. Covers provider config
defaults + key precedence, chat + tool loop, streaming, usage,
embeddings honesty, and the health provider field.
"""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.ai.client import AIClient
from app.ai.embeddings import EmbeddingProvider, EmbeddingsNotConfigured
from app.ai.provider import convert_input_items, convert_tools
from app.ai.router import ModelRouter
from app.api.main import create_app
from app.core.config import Settings
from app.tools.registry import TOOL_SCHEMAS


def make_settings(**kw):
    base = {"telegram_bot_token": "t", "admin_ids": [111],
            "database_url": "sqlite+aiosqlite:///:memory:"}
    base.update(kw)
    return Settings(_env_file=None, **base)


class FakeChatCompletions:
    """Queue of chat-completion responses; records kwargs."""

    def __init__(self, queue):
        self.queue = list(queue)
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs.get("stream"):
            chunks = self.queue.pop(0)
            async def gen():
                for chunk in chunks:
                    yield chunk
            return gen()
        return self.queue.pop(0)


def chat_response(text="", tool_calls=None, prompt=11, completion=7):
    message = SimpleNamespace(content=text, tool_calls=tool_calls)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message)],
        usage=SimpleNamespace(prompt_tokens=prompt,
                              completion_tokens=completion))


def chat_tool_call(name, arguments, call_id="call_1"):
    return SimpleNamespace(
        id=call_id, type="function",
        function=SimpleNamespace(name=name, arguments=arguments))


def fake_client(queue):
    completions = FakeChatCompletions(queue)
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=completions))
    return client, completions


def test_provider_defaults_and_key_precedence():
    s = make_settings(ai_provider="gemini")
    assert s.effective_model == "gemini-2.5-flash"
    assert s.effective_base_url.endswith("/v1beta/openai/")
    assert s.allowed_models == ["gemini-2.5-flash"]
    assert not s.ai_configured
    # OPENAI_API_KEY slot works for the selected provider...
    s = make_settings(ai_provider="groq", openai_api_key="slot-key")
    assert s.effective_api_key == "slot-key"
    assert s.effective_model == "llama-3.3-70b-versatile"
    # ...but the provider-specific key wins.
    s = make_settings(ai_provider="groq", openai_api_key="slot-key",
                      groq_api_key="groq-key")
    assert s.effective_api_key == "groq-key"
    s = make_settings(ai_provider="openrouter", openai_api_key="slot-key")
    assert s.effective_model.endswith(":free")
    # AI_MODEL overrides; OPENAI_MODEL only applies to openai provider.
    s = make_settings(ai_provider="gemini", ai_model="gemini-2.5-pro",
                      openai_model="gpt-4o")
    assert s.effective_model == "gemini-2.5-pro"
    s = make_settings(openai_model="gpt-4o")
    assert s.effective_model == "gpt-4o"
    # Unknown provider falls back to openai instead of crashing.
    assert make_settings(ai_provider="bogus").ai_provider == "openai"


def test_tool_and_message_conversion():
    tools = convert_tools(TOOL_SCHEMAS)
    assert tools[0]["type"] == "function"
    assert tools[0]["function"]["name"] == "get_current_datetime"
    assert "parameters" in tools[0]["function"]
    messages = convert_input_items(
        [{"role": "user", "content": "hi"},
         {"type": "function_call", "call_id": "c1", "name": "calculate",
          "arguments": '{"expression": "2+2"}'},
         {"type": "function_call_output", "call_id": "c1",
          "output": '{"result": 4}'}],
        "be nice", "gemini")
    assert messages[0] == {"role": "system", "content": "be nice"}
    assert messages[2]["tool_calls"][0]["function"]["name"] == "calculate"
    assert messages[3] == {"role": "tool", "tool_call_id": "c1",
                           "content": '{"result": 4}'}
    # Image input: gemini accepts, groq refuses honestly.
    img = [{"role": "user", "content": [
        {"type": "input_text", "text": "what is this?"},
        {"type": "input_image", "image_url": "data:image/png;base64,AA=="}]}]
    converted = convert_input_items(img, None, "gemini")
    assert converted[0]["content"][1]["type"] == "image_url"
    with pytest.raises(RuntimeError, match="not supported"):
        convert_input_items(img, None, "groq")


@pytest.mark.asyncio
async def test_telegram_chat_tool_loop_gemini(session, user):
    client, completions = fake_client([
        chat_response(tool_calls=[chat_tool_call(
            "calculate", '{"expression": "12 * (3 + 4)"}')]),
        chat_response(text="ځواب ۸۴ دی", prompt=20, completion=5),
    ])
    settings = make_settings(ai_provider="gemini", gemini_api_key="g-key")
    ai = AIClient(settings, client=client)
    result = await ai.chat(session=session, user_id=user.id, language="ps",
                           history=[], user_text="12 * (3 + 4) څو کېږي؟")
    assert result["text"] == "ځواب ۸۴ دی"
    assert result["tools_used"] == ["calculate"]
    assert result["input_tokens"] == 20
    assert result["output_tokens"] == 5
    first = completions.calls[0]
    assert first["model"] == "gemini-2.5-flash"
    assert first["messages"][0]["role"] == "system"
    assert first["tools"][0]["function"]["name"] == "get_current_datetime"
    second_messages = completions.calls[1]["messages"]
    assert any(m.get("role") == "tool" and "84" in m["content"]
               for m in second_messages)


@pytest.mark.asyncio
async def test_web_router_chat_and_stream_groq(session):
    from app.database.models import WebUser
    web = WebUser(email="a@example.com", password_hash="x")
    session.add(web)
    await session.commit()
    await session.refresh(web)
    client, completions = fake_client([
        chat_response(text="hello from groq", prompt=9, completion=4)])
    settings = make_settings(ai_provider="groq", groq_api_key="gq-key")
    router = ModelRouter(settings, client=client)
    result = await router.chat(session=session, web_user_id=web.id,
                               language="en", history=[], user_text="hi")
    assert result["text"] == "hello from groq"
    assert result["provider"] == "groq"
    assert result["model"] == "llama-3.3-70b-versatile"
    assert result["input_tokens"] == 9 and result["output_tokens"] == 4
    assert result["cost_usd"] >= 0

    def chunk(text, usage=None):
        return SimpleNamespace(
            choices=[SimpleNamespace(
                delta=SimpleNamespace(content=text))],
            usage=usage)
    client2, _ = fake_client([[
        chunk("Hel"), chunk("lo"),
        chunk("", usage=SimpleNamespace(prompt_tokens=3,
                                        completion_tokens=2))]])
    router2 = ModelRouter(settings, client=client2)
    events = [e async for e in router2.stream_chat(
        session=session, web_user_id=web.id, language="en",
        history=[], user_text="hi")]
    deltas = [p for kind, p in events if kind == "delta"]
    done = [p for kind, p in events if kind == "done"][0]
    assert "".join(deltas) == "Hello"
    assert done["input_tokens"] == 3 and done["output_tokens"] == 2
    assert done["provider"] == "groq"


@pytest.mark.asyncio
async def test_embeddings_gemini_and_honest_refusal():
    class FakeEmbeddings:
        def __init__(self):
            self.calls = []

        async def create(self, **kwargs):
            self.calls.append(kwargs)
            return SimpleNamespace(data=[
                SimpleNamespace(index=i, embedding=[0.1, 0.2])
                for i, _ in enumerate(kwargs["input"])])

    fake = FakeEmbeddings()
    client = SimpleNamespace(embeddings=fake)
    settings = make_settings(ai_provider="gemini", gemini_api_key="g-key")
    provider = EmbeddingProvider(settings, client=client)
    assert provider.configured
    assert provider.model == "text-embedding-004"
    vectors = await provider.embed(["hello"])
    assert vectors == [[0.1, 0.2]]
    assert fake.calls[0]["model"] == "text-embedding-004"

    groq = EmbeddingProvider(
        make_settings(ai_provider="groq", groq_api_key="gq-key"))
    assert not groq.configured
    with pytest.raises(EmbeddingsNotConfigured):
        await groq.embed(["hello"])


def test_health_deep_reports_provider():
    settings = make_settings(ai_provider="gemini", gemini_api_key="g-key",
                            jwt_secret="test-secret")
    app = create_app(settings)
    with TestClient(app) as client:
        deep = client.get("/health/deep").json()
        assert deep["version"] == "2.0.3"
        assert deep["checks"]["ai_provider"] == "gemini:configured"
        status = client.get("/status").json()
        assert status["ai_provider"] == "gemini"
        assert status["ai_model"] == "gemini-2.5-flash"
        assert status["ai_configured"] is True


def test_transcription_openai_only():
    gemini = AIClient(make_settings(ai_provider="gemini",
                                    gemini_api_key="g-key"))
    assert gemini.configured
    assert not gemini.transcription_configured
    openai = AIClient(make_settings(openai_api_key="sk-test"))
    assert openai.transcription_configured
