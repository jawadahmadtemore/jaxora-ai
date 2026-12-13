"""Tool registry + dispatch for OpenAI function calling.

Only allowlisted tools exist. No shell, no arbitrary code. Every dispatch
returns a JSON-serialisable dict; failures return {"error": ...} honestly so
the model can tell the user the truth instead of pretending success.
"""
from __future__ import annotations

import json
import logging

from app.memory import service as memory_service
from app.services import core as svc
from app.tools.builtin import current_datetime, safe_calculate

logger = logging.getLogger("jaxora.tools")

TOOL_SCHEMAS = [
    {"type": "function", "name": "get_current_datetime",
     "description": "Get the current date and time in UTC.",
     "parameters": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"type": "function", "name": "calculate",
     "description": "Safely calculate a math expression, e.g. '12 * (3 + 4)'.",
     "parameters": {"type": "object",
                    "properties": {"expression": {"type": "string"}},
                    "required": ["expression"], "additionalProperties": False}},
    {"type": "function", "name": "save_memory",
     "description": "Save an important fact about the user to long-term memory.",
     "parameters": {"type": "object",
                    "properties": {"content": {"type": "string"}},
                    "required": ["content"], "additionalProperties": False}},
    {"type": "function", "name": "search_memory",
     "description": "Search the user's long-term memory by keywords.",
     "parameters": {"type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"], "additionalProperties": False}},
    {"type": "function", "name": "create_task",
     "description": "Create a task / to-do item for the user.",
     "parameters": {"type": "object",
                    "properties": {"title": {"type": "string"}},
                    "required": ["title"], "additionalProperties": False}},
    {"type": "function", "name": "list_tasks",
     "description": "List the user's tasks.",
     "parameters": {"type": "object", "properties": {}, "additionalProperties": False}},
]

TOOL_NAMES = {t["name"] for t in TOOL_SCHEMAS}


async def dispatch_tool(name: str, arguments: str | dict, *, session, user_id: int) -> dict:
    """Execute one allowlisted tool. Unknown/failed tools return an error dict."""
    if name not in TOOL_NAMES:
        return {"error": f"unknown tool: {name}"}
    try:
        args = json.loads(arguments) if isinstance(arguments, str) else (arguments or {})
        if name == "get_current_datetime":
            return {"datetime": current_datetime()}
        if name == "calculate":
            return {"result": safe_calculate(str(args["expression"]))}
        if name == "save_memory":
            mem = await memory_service.save_memory(session, user_id, str(args["content"]))
            return {"saved": True, "memory_id": mem.id}
        if name == "search_memory":
            mems = await memory_service.search_memories(session, user_id, str(args["query"]))
            return {"memories": [{"id": m.id, "content": m.content} for m in mems]}
        if name == "create_task":
            task = await svc.create_task(session, user_id, str(args["title"]))
            return {"created": True, "task_id": task.id, "title": task.title}
        if name == "list_tasks":
            tasks = await svc.list_tasks(session, user_id)
            return {"tasks": [{"id": t.id, "title": t.title, "done": t.is_done} for t in tasks]}
    except Exception as exc:  # honest failure, never fake success
        logger.warning("tool %s failed: %s", name, exc)
        return {"error": f"{name} failed: {exc}"}
    return {"error": f"unhandled tool: {name}"}
