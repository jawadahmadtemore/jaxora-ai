"""V2 AI Core: provider abstraction + model router.

OpenAI is the only configured provider in Stage 1; the interface keeps
providers replaceable. Bounded retries on transient errors, optional
fallback model, allowlisted model selection, token/cost estimation.
Web tools are scoped to the web user's own memory/tasks.
"""
from __future__ import annotations

import asyncio
import json
import logging

from sqlalchemy import or_, select

from app.ai.client import system_prompt
from app.core.config import Settings
from app.database.models import WebMemory, WebTask, utcnow
from app.tools.builtin import current_datetime, safe_calculate
from app.tools.registry import TOOL_SCHEMAS

logger = logging.getLogger("jaxora.ai.router")
TRANSIENT_STATUS = {408, 409, 429, 500, 502, 503, 504}


class ModelNotAllowed(ValueError):
    pass


class ProviderUnavailable(RuntimeError):
    pass


def is_transient(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    if status in TRANSIENT_STATUS:
        return True
    return type(exc).__name__ in {
        "APITimeoutError", "APIConnectionError", "TimeoutError",
        "ConnectError", "ReadTimeout", "ServiceUnavailableError"}


async def dispatch_web_tool(name, arguments, *, session, web_user_id: int) -> dict:
    try:
        args = json.loads(arguments) if isinstance(arguments, str) else (arguments or {})
        if name == "get_current_datetime":
            return {"datetime": current_datetime()}
        if name == "calculate":
            return {"result": safe_calculate(str(args["expression"]))}
        if name == "save_memory":
            mem = WebMemory(user_id=web_user_id, content=str(args["content"])[:4000])
            session.add(mem); await session.commit(); await session.refresh(mem)
            return {"saved": True, "memory_id": mem.id}
        if name == "search_memory":
            words = [w for w in str(args["query"]).split() if len(w) > 2][:8]
            q = select(WebMemory).where(WebMemory.user_id == web_user_id)
            if words:
                q = q.where(or_(*[WebMemory.content.ilike(f"%{w}%") for w in words]))
            rows = (await session.scalars(q.order_by(WebMemory.id.desc()).limit(20))).all()
            return {"memories": [{"id": m.id, "content": m.content} for m in rows]}
        if name == "create_task":
            task = WebTask(user_id=web_user_id, title=str(args["title"])[:500])
            session.add(task); await session.commit(); await session.refresh(task)
            return {"created": True, "task_id": task.id, "title": task.title}
        if name == "list_tasks":
            rows = (await session.scalars(select(WebTask).where(
                WebTask.user_id == web_user_id).order_by(WebTask.id))).all()
            return {"tasks": [{"id": t.id, "title": t.title, "done": t.is_done} for t in rows]}
        return {"error": f"unknown tool: {name}"}
    except Exception as exc:
        logger.warning("web tool %s failed: %s", name, exc)
        return {"error": f"{name} failed: {exc}"}


class OpenAIProvider:
    name = "openai"

    def __init__(self, settings: Settings, client=None):
        self.settings = settings
        self._client = client

    @property
    def configured(self) -> bool:
        return bool(self.settings.openai_api_key) or self._client is not None

    @property
    def client(self):
        if self._client is None:
            from openai import AsyncOpenAI
            self._client = AsyncOpenAI(api_key=self.settings.openai_api_key,
                                       timeout=self.settings.openai_timeout_seconds)
        return self._client

    async def create(self, **kwargs):
        return await self.client.responses.create(**kwargs)


class ModelRouter:
    def __init__(self, settings: Settings, provider=None, client=None):
        self.settings = settings
        self.provider = provider or OpenAIProvider(settings, client=client)

    def resolve_model(self, requested: str | None) -> str:
        model = (requested or self.settings.openai_model).strip()
        if model not in self.settings.allowed_models:
            raise ModelNotAllowed(
                f"Model '{model}' is not allowed. Allowed: {', '.join(self.settings.allowed_models)}")
        return model

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        return round((input_tokens or 0) / 1000 * self.settings.ai_input_price_per_1k
                     + (output_tokens or 0) / 1000 * self.settings.ai_output_price_per_1k, 8)

    async def _create_with_retry(self, model: str, **kwargs):
        attempts = max(1, self.settings.ai_retry_attempts)
        last = None
        for attempt in range(attempts):
            try:
                return await self.provider.create(model=model, **kwargs)
            except Exception as exc:
                last = exc
                if not is_transient(exc) or attempt == attempts - 1:
                    raise
                await asyncio.sleep(0.2 * (attempt + 1))
        raise last  # pragma: no cover

    async def chat(self, *, session, web_user_id: int, language: str,
                   history: list[dict], user_text: str,
                   model: str | None = None,
                   memories: list[str] | None = None) -> dict:
        if not self.provider.configured:
            raise ProviderUnavailable("OPENAI_API_KEY is not configured")
        chosen = self.resolve_model(model)
        try:
            return await self._chat_model(chosen, session=session,
                                          web_user_id=web_user_id, language=language,
                                          history=history, user_text=user_text,
                                          memories=memories)
        except Exception as exc:
            fallback = self.settings.ai_fallback_model.strip()
            if fallback and fallback != chosen and is_transient(exc):
                logger.warning("model %s failed (%s); trying fallback %s", chosen, exc, fallback)
                result = await self._chat_model(
                    self.resolve_model(fallback), session=session,
                    web_user_id=web_user_id, language=language, history=history,
                    user_text=user_text, memories=memories)
                result["fallback_used"] = True
                return result
            raise

    async def _chat_model(self, model, *, session, web_user_id, language,
                          history, user_text, memories) -> dict:
        input_items = [{"role": m["role"], "content": m["content"]} for m in history]
        input_items.append({"role": "user", "content": user_text})
        tools_used, in_tok, out_tok = [], 0, 0
        for _ in range(max(1, self.settings.ai_max_tool_iterations)):
            response = await self._create_with_retry(
                model, instructions=system_prompt(language, memories),
                input=input_items, tools=TOOL_SCHEMAS,
                max_output_tokens=self.settings.ai_max_output_tokens)
            usage = getattr(response, "usage", None)
            if usage is not None:
                in_tok += getattr(usage, "input_tokens", 0) or 0
                out_tok += getattr(usage, "output_tokens", 0) or 0
            calls = [i for i in (getattr(response, "output", None) or [])
                     if getattr(i, "type", None) == "function_call"]
            if not calls:
                text = (getattr(response, "output_text", "") or "").strip() or "…"
                return {"text": text, "model": model, "provider": self.provider.name,
                        "input_tokens": in_tok, "output_tokens": out_tok,
                        "cost_usd": self.estimate_cost(in_tok, out_tok),
                        "tools_used": tools_used, "fallback_used": False}
            for call in calls:
                tools_used.append(call.name)
                result = await dispatch_web_tool(call.name, call.arguments,
                                                 session=session, web_user_id=web_user_id)
                input_items.append({"type": "function_call", "call_id": call.call_id,
                                    "name": call.name, "arguments": call.arguments})
                input_items.append({"type": "function_call_output", "call_id": call.call_id,
                                    "output": json.dumps(result, ensure_ascii=False)})
        response = await self._create_with_retry(
            model, instructions=system_prompt(language, memories), input=input_items,
            max_output_tokens=self.settings.ai_max_output_tokens)
        text = (getattr(response, "output_text", "") or "").strip() or "…"
        return {"text": text, "model": model, "provider": self.provider.name,
                "input_tokens": in_tok, "output_tokens": out_tok,
                "cost_usd": self.estimate_cost(in_tok, out_tok),
                "tools_used": tools_used, "fallback_used": False}

    async def stream_chat(self, *, session, web_user_id, language, history,
                          user_text, model=None, memories=None):
        """Yield text deltas. Uses provider streaming when available;
        otherwise honest chunked delivery of the completed answer.
        Final yielded dict carries usage. Yields ('delta', str) then
        ('done', result_dict)."""
        chosen = self.resolve_model(model)
        if not self.provider.configured:
            raise ProviderUnavailable("OPENAI_API_KEY is not configured")
        input_items = [{"role": m["role"], "content": m["content"]} for m in history]
        input_items.append({"role": "user", "content": user_text})
        try:
            stream = await self.provider.create(
                model=chosen, instructions=system_prompt(language, memories),
                input=input_items, max_output_tokens=self.settings.ai_max_output_tokens,
                stream=True)
        except TypeError:
            stream = None
        if stream is not None and hasattr(stream, "__aiter__"):
            text_parts, in_tok, out_tok = [], 0, 0
            async for event in stream:
                delta = getattr(event, "delta", None)
                if isinstance(delta, str) and delta:
                    text_parts.append(delta)
                    yield ("delta", delta)
                resp = getattr(event, "response", None)
                usage = getattr(resp, "usage", None) if resp else None
                if usage is not None:
                    in_tok = getattr(usage, "input_tokens", 0) or 0
                    out_tok = getattr(usage, "output_tokens", 0) or 0
            text = "".join(text_parts).strip() or "…"
            if not text_parts:
                yield ("delta", text)
            yield ("done", {"text": text, "model": chosen, "provider": self.provider.name,
                            "input_tokens": in_tok, "output_tokens": out_tok,
                            "cost_usd": self.estimate_cost(in_tok, out_tok),
                            "tools_used": [], "fallback_used": False})
            return
        result = await self.chat(session=session, web_user_id=web_user_id,
                                 language=language, history=history,
                                 user_text=user_text, model=chosen, memories=memories)
        for i in range(0, len(result["text"]), 80):
            yield ("delta", result["text"][i:i + 80])
        yield ("done", result)
