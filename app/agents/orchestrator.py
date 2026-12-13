"""Agent orchestrator (V2 Stage 2, Phase 6).

Routes a task to a specialized agent, runs a bounded tool-calling loop
with per-agent tool permissions, records every step, and turns sensitive
actions (deletions) into human approval requests instead of executing
them. No shell, no code execution, ever.
"""
from __future__ import annotations

import json
import logging

from sqlalchemy import delete, select

from app.agents.registry import AGENTS, SENSITIVE_TOOLS, Agent, agent_tool_schemas, route_by_keywords
from app.ai.embeddings import EmbeddingProvider, EmbeddingsNotConfigured
from app.ai.router import ModelRouter, ProviderUnavailable
from app.core.config import Settings
from app.database.models import (AgentRun, AgentStep, ApprovalRequest,
                                 UsageRecord, WebMemory, WebTask, utcnow)
from app.integrations import google as google_svc
from app.integrations import whatsapp as whatsapp_svc
from app.integrations.google import IntegrationError
from app.plugins.registry import web_search as tavily_search
from app.rag import service as rag
from app.tools.builtin import current_datetime, safe_calculate

logger = logging.getLogger("jaxora.agents")


async def _record_step(session, run, index, kind, name, status="ok",
                       step_input=None, step_output=None):
    session.add(AgentStep(
        run_id=run.id, user_id=run.user_id, step_index=index, kind=kind,
        name=name, status=status,
        input=(json.dumps(step_input, ensure_ascii=False)[:4000]
               if step_input is not None else None),
        output=(json.dumps(step_output, ensure_ascii=False)[:8000]
                if step_output is not None else None)))
    await session.commit()


async def dispatch_agent_tool(name, arguments, *, session, settings: Settings,
                              embeddings: EmbeddingProvider,
                              web_user_id: int, http_client=None) -> dict:
    """Execute one non-sensitive agent tool, scoped to the web user.
    Failures return {"error": ...} honestly."""
    try:
        args = json.loads(arguments) if isinstance(arguments, str) else (arguments or {})
        if name == "get_current_datetime":
            return {"datetime": current_datetime()}
        if name == "calculate":
            return {"result": safe_calculate(str(args["expression"]))}
        if name == "save_memory":
            mem = WebMemory(user_id=web_user_id, content=str(args["content"])[:4000])
            if embeddings.configured:
                try:
                    from app.ai.embeddings import encode_vector
                    mem.embedding = encode_vector(
                        await embeddings.embed_one(mem.content))
                except Exception as exc:  # lazy embed is best-effort
                    logger.warning("memory embed failed: %s", exc)
            session.add(mem); await session.commit(); await session.refresh(mem)
            return {"saved": True, "memory_id": mem.id}
        if name == "search_memory":
            rows = (await session.scalars(select(WebMemory).where(
                WebMemory.user_id == web_user_id)
                .order_by(WebMemory.id.desc()).limit(50))).all()
            query = str(args["query"]).lower()
            words = [w for w in query.split() if len(w) > 2]
            matched = [m for m in rows
                       if not words or any(w in m.content.lower() for w in words)]
            return {"memories": [{"id": m.id, "content": m.content}
                                 for m in matched[:20]]}
        if name == "create_task":
            task = WebTask(user_id=web_user_id, title=str(args["title"])[:500])
            session.add(task); await session.commit(); await session.refresh(task)
            return {"created": True, "task_id": task.id, "title": task.title}
        if name == "list_tasks":
            rows = (await session.scalars(select(WebTask).where(
                WebTask.user_id == web_user_id).order_by(WebTask.id))).all()
            return {"tasks": [{"id": t.id, "title": t.title, "done": t.is_done}
                              for t in rows]}
        if name == "rag_search":
            if not embeddings.configured:
                return {"error": "document search is not configured: "
                                 "set OPENAI_API_KEY for embeddings"}
            results = await rag.semantic_search(
                session, embeddings, user_id=web_user_id,
                query=str(args["query"]),
                top_k=int(args.get("top_k") or settings.rag_top_k))
            return {"results": results}
        if name == "web_search":
            if not settings.tavily_api_key:
                return {"error": "web search is not configured: "
                                 "set TAVILY_API_KEY"}
            return {"results": await tavily_search(settings, str(args["query"]))}
        if name in ("gmail_search", "calendar_list", "calendar_create"):
            if not settings.google_configured:
                return {"error": "Google integration is not configured: set "
                                 "GOOGLE_CLIENT_ID/SECRET/REDIRECT_URI"}
            try:
                _, token = await google_svc.ensure_google_token(
                    session, settings, web_user_id, client=http_client)
                if name == "gmail_search":
                    return {"messages": await google_svc.gmail_list(
                        token, query=str(args.get("query", "")),
                        max_results=int(args.get("max_results") or 10),
                        client=http_client)}
                if name == "calendar_list":
                    return {"events": await google_svc.calendar_list(
                        token, max_results=int(args.get("max_results") or 10),
                        client=http_client)}
                return {"event": await google_svc.calendar_create(
                    token, str(args["summary"]), str(args["start"]),
                    str(args["end"]),
                    description=str(args.get("description", "")),
                    client=http_client)}
            except IntegrationError as exc:
                return {"error": exc.message}
        return {"error": f"unknown tool: {name}"}
    except EmbeddingsNotConfigured as exc:
        return {"error": str(exc)}
    except Exception as exc:
        logger.warning("agent tool %s failed: %s", name, exc)
        return {"error": f"{name} failed: {exc}"}


async def classify_with_model(router: ModelRouter, model: str, task: str) -> str | None:
    """Optional LLM routing. Returns an agent key or None on any problem."""
    keys = ", ".join(AGENTS)
    try:
        response = await router.provider.create(
            model=model,
            instructions=("Classify the task into exactly one agent key from: "
                          f"{keys}. Reply with the key only."),
            input=[{"role": "user", "content": task[:2000]}],
            max_output_tokens=20)
        answer = (getattr(response, "output_text", "") or "").strip().lower()
        return answer if answer in AGENTS else None
    except Exception as exc:
        logger.warning("model routing failed, falling back to rules: %s", exc)
        return None


async def run_agent(session, settings: Settings, router: ModelRouter,
                    embeddings: EmbeddingProvider, *, web_user_id: int,
                    language: str, task: str, agent_key: str | None = None,
                    model: str | None = None, http_client=None) -> dict:
    if not router.provider.configured:
        raise ProviderUnavailable("OPENAI_API_KEY is not configured")
    chosen_model = router.resolve_model(model)
    routed_by = "requested" if agent_key else "rules"
    if agent_key is None:
        agent_key = route_by_keywords(task)
        if agent_key is None and settings.agent_model_routing:
            agent_key = await classify_with_model(router, chosen_model, task)
            routed_by = "model" if agent_key else "rules"
        agent_key = agent_key or "general"
    if agent_key not in AGENTS:
        raise ValueError(f"Unknown agent '{agent_key}'. "
                         f"Available: {', '.join(AGENTS)}")
    agent: Agent = AGENTS[agent_key]
    run = AgentRun(user_id=web_user_id, agent=agent_key, task=task[:8000],
                   status="running", model=chosen_model)
    session.add(run)
    await session.commit()
    await session.refresh(run)
    step_index = 0
    await _record_step(session, run, step_index, "route", agent_key,
                       step_output={"routed_by": routed_by})
    step_index += 1
    input_items = [{"role": "user", "content": task}]
    in_tok = out_tok = 0
    tools_used: list[str] = []
    final_text = ""
    try:
        for _ in range(max(1, settings.max_agent_steps)):
            response = await router._create_with_retry(
                chosen_model, instructions=agent.system_prompt,
                input=input_items, tools=agent_tool_schemas(agent),
                max_output_tokens=settings.ai_max_output_tokens)
            usage = getattr(response, "usage", None)
            if usage is not None:
                in_tok += getattr(usage, "input_tokens", 0) or 0
                out_tok += getattr(usage, "output_tokens", 0) or 0
            calls = [i for i in (getattr(response, "output", None) or [])
                     if getattr(i, "type", None) == "function_call"]
            await _record_step(session, run, step_index, "model", chosen_model,
                               step_output={"tool_calls": [c.name for c in calls]})
            step_index += 1
            if not calls:
                final_text = (getattr(response, "output_text", "") or "").strip() or "…"
                break
            approval_pending = None
            for call in calls:
                tools_used.append(call.name)
                if call.name not in agent.tools:
                    result = {"error": f"tool '{call.name}' is not allowed "
                                       f"for agent '{agent_key}'"}
                    await _record_step(session, run, step_index, "tool",
                                       call.name, status="denied",
                                       step_input=call.arguments,
                                       step_output=result)
                    step_index += 1
                elif call.name in SENSITIVE_TOOLS:
                    args = (json.loads(call.arguments)
                            if isinstance(call.arguments, str)
                            else (call.arguments or {}))
                    approval = ApprovalRequest(
                        user_id=web_user_id, run_id=run.id, action=call.name,
                        arguments=json.dumps(args, ensure_ascii=False),
                        status="pending")
                    session.add(approval)
                    await session.commit()
                    await session.refresh(approval)
                    approval_pending = approval
                    result = {"approval_required": True,
                              "approval_id": approval.id,
                              "action": call.name, "arguments": args,
                              "note": "Waiting for the user's approval; "
                                      "the action has NOT been executed."}
                    await _record_step(session, run, step_index, "approval",
                                       call.name, status="awaiting_approval",
                                       step_input=args, step_output=result)
                    step_index += 1
                else:
                    result = await dispatch_agent_tool(
                        call.name, call.arguments, session=session,
                        settings=settings, embeddings=embeddings,
                        web_user_id=web_user_id, http_client=http_client)
                    await _record_step(
                        session, run, step_index, "tool", call.name,
                        status="failed" if "error" in result else "ok",
                        step_input=call.arguments, step_output=result)
                    step_index += 1
                input_items.append({"type": "function_call",
                                    "call_id": call.call_id, "name": call.name,
                                    "arguments": call.arguments})
                input_items.append({"type": "function_call_output",
                                    "call_id": call.call_id,
                                    "output": json.dumps(result, ensure_ascii=False)})
            if approval_pending is not None:
                run.status = "awaiting_approval"
                run.output = (f"Approval required before '{approval_pending.action}' "
                              f"(approval_id={approval_pending.id}). "
                              "The action has not been executed yet.")
                run.input_tokens, run.output_tokens = in_tok, out_tok
                run.finished_at = utcnow()
                session.add(UsageRecord(
                    user_id=web_user_id, provider=router.provider.name,
                    model=chosen_model, kind="agent", input_tokens=in_tok,
                    output_tokens=out_tok,
                    cost_usd=router.estimate_cost(in_tok, out_tok)))
                await session.commit()
                return {"run_id": run.id, "agent": agent_key,
                        "routed_by": routed_by, "status": run.status,
                        "output": run.output, "model": chosen_model,
                        "tools_used": tools_used,
                        "approval_id": approval_pending.id,
                        "input_tokens": in_tok, "output_tokens": out_tok}
        else:
            final_text = final_text or (
                "The agent reached the maximum number of steps "
                f"({settings.max_agent_steps}) without a final answer.")
        run.status = "completed"
        run.output = final_text
    except Exception as exc:
        run.status = "failed"
        run.output = f"Agent run failed: {exc}"
        logger.exception("agent run %s failed", run.id)
    run.input_tokens, run.output_tokens = in_tok, out_tok
    run.finished_at = utcnow()
    session.add(UsageRecord(
        user_id=web_user_id, provider=router.provider.name, model=chosen_model,
        kind="agent", input_tokens=in_tok, output_tokens=out_tok,
        cost_usd=router.estimate_cost(in_tok, out_tok)))
    await session.commit()
    return {"run_id": run.id, "agent": agent_key, "routed_by": routed_by,
            "status": run.status, "output": run.output, "model": chosen_model,
            "tools_used": tools_used, "approval_id": None,
            "input_tokens": in_tok, "output_tokens": out_tok}


async def execute_approved_action(session, approval: ApprovalRequest,
                                  settings: Settings | None = None,
                                  http_client=None) -> dict:
    """Execute a sensitive action after human approval. User-scoped."""
    args = json.loads(approval.arguments or "{}")
    user_id = approval.user_id
    if approval.action == "delete_memory":
        result = await session.execute(delete(WebMemory).where(
            WebMemory.id == int(args["memory_id"]),
            WebMemory.user_id == user_id))
        await session.commit()
        if not result.rowcount:
            return {"error": "memory not found"}
        return {"deleted": True, "memory_id": int(args["memory_id"])}
    if approval.action == "delete_task":
        result = await session.execute(delete(WebTask).where(
            WebTask.id == int(args["task_id"]), WebTask.user_id == user_id))
        await session.commit()
        if not result.rowcount:
            return {"error": "task not found"}
        return {"deleted": True, "task_id": int(args["task_id"])}
    if approval.action == "delete_document":
        ok = await rag.delete_document(
            session, user_id=user_id, document_id=int(args["document_id"]))
        if not ok:
            return {"error": "document not found"}
        return {"deleted": True, "document_id": int(args["document_id"])}
    if approval.action == "gmail_send":
        if settings is None or not settings.google_configured:
            return {"error": "Google integration is not configured"}
        try:
            _, token = await google_svc.ensure_google_token(
                session, settings, user_id, client=http_client)
            return await google_svc.gmail_send(
                token, str(args["to"]), str(args.get("subject", "")),
                str(args["body"]), client=http_client)
        except IntegrationError as exc:
            return {"error": exc.message}
    if approval.action == "whatsapp_send":
        if settings is None:
            return {"error": "WhatsApp is not configured"}
        try:
            return await whatsapp_svc.send_text(
                settings, str(args["to"]), str(args["text"]),
                client=http_client)
        except IntegrationError as exc:
            return {"error": exc.message}
    return {"error": f"unknown action: {approval.action}"}
