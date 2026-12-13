"""V2 Stage 2 REST API: RAG documents + semantic memory search +
multi-agent runs/approvals. Mounted under /api/v1 by app.api.v1,
reusing Stage 1 auth/quota helpers."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.agents import orchestrator
from app.agents.registry import AGENTS
from app.ai.embeddings import (EmbeddingProvider, EmbeddingsNotConfigured,
                               cosine_similarity, decode_vector, encode_vector)
from app.ai.router import ModelNotAllowed, ProviderUnavailable
from app.database.models import (AgentRun, AgentStep, ApprovalRequest,
                                 Document, DocumentChunk, UsageRecord,
                                 WebMemory, WebUser, utcnow)
from app.integrations.webhooks import fire_event
from app.rag import service as rag


class SearchIn(BaseModel):
    query: str = Field(min_length=1)
    top_k: int | None = None


class AskIn(BaseModel):
    question: str = Field(min_length=1)
    top_k: int | None = None
    model: str | None = None


class AgentRunIn(BaseModel):
    task: str = Field(min_length=1)
    agent: str | None = None
    model: str | None = None


def build_stage2_router(settings, ai, current_user, enforce_quota, audit,
                        get_session, embedding_client=None,
                        http_client=None) -> APIRouter:
    router = APIRouter()
    embeddings = EmbeddingProvider(settings, client=embedding_client)
    router.state_embeddings = embeddings  # exposed for memory endpoints

    def require_embeddings():
        if not embeddings.configured:
            raise HTTPException(
                503, "Document search is not configured: set OPENAI_API_KEY "
                     "(embeddings). Nothing was stored or faked.")

    # ---------- documents / RAG ----------
    @router.post("/documents/upload", status_code=201)
    async def upload_document(file: UploadFile = File(...),
                              session=Depends(get_session),
                              user: WebUser = Depends(current_user)):
        require_embeddings()
        filename = rag.sanitize_filename(file.filename or "document")
        if not filename.lower().endswith(rag.ALLOWED_EXTENSIONS):
            raise HTTPException(
                422, "Unsupported file type. Allowed: pdf, docx, txt, md")
        limit = settings.max_upload_mb * 1024 * 1024
        data = await file.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(
                413, f"File too large. Maximum is {settings.max_upload_mb} MB")
        if not data:
            raise HTTPException(422, "Empty file")
        doc_quota = settings.plan_document_quota(user.plan)
        if doc_quota and await rag.document_count(session, user.id) >= doc_quota:
            raise HTTPException(
                429, f"Document quota reached for plan '{user.plan}' "
                     f"({doc_quota} documents). Delete a document or upgrade.")
        try:
            # Stage 5: chunk now; embed inline, or in the Celery worker
            # when CELERY_BROKER_URL is configured (status=processing
            # until the worker finishes). Same code path either way.
            from app.tasks.jobs import dispatch_document_embedding
            doc = await rag.create_document_chunks(
                session, settings, user_id=user.id,
                filename=filename, content_type=file.content_type, data=data)
            await dispatch_document_embedding(session, settings, embeddings,
                                              doc.id)
            await session.refresh(doc)
        except EmbeddingsNotConfigured as exc:
            raise HTTPException(503, str(exc))
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        await audit(session, user.id, "document_uploaded",
                    f"{doc.filename} chunks={doc.chunk_count}")
        await fire_event(session, settings, user.id, "document.uploaded",
                         {"document_id": doc.id, "filename": doc.filename,
                          "chunk_count": doc.chunk_count}, client=http_client)
        return rag.document_out(doc)

    @router.get("/documents")
    async def list_documents(session=Depends(get_session),
                             user: WebUser = Depends(current_user)):
        rows = (await session.scalars(select(Document).where(
            Document.user_id == user.id).order_by(Document.id.desc()))).all()
        return [rag.document_out(d) for d in rows]

    @router.get("/documents/{document_id}")
    async def get_document(document_id: int, session=Depends(get_session),
                           user: WebUser = Depends(current_user)):
        doc = await session.scalar(select(Document).where(
            Document.id == document_id, Document.user_id == user.id))
        if doc is None:
            raise HTTPException(404, "Document not found")
        chunks = (await session.scalars(select(DocumentChunk).where(
            DocumentChunk.document_id == doc.id)
            .order_by(DocumentChunk.chunk_index))).all()
        return {**rag.document_out(doc), "chunks": [
            {"chunk_index": c.chunk_index, "text": c.text,
             "token_estimate": c.token_estimate} for c in chunks]}

    @router.delete("/documents/{document_id}")
    async def delete_document(document_id: int, session=Depends(get_session),
                              user: WebUser = Depends(current_user)):
        if not await rag.delete_document(session, user_id=user.id,
                                         document_id=document_id):
            raise HTTPException(404, "Document not found")
        await audit(session, user.id, "document_deleted", str(document_id))
        return {"ok": True}

    @router.post("/documents/search")
    async def search_documents(body: SearchIn, session=Depends(get_session),
                               user: WebUser = Depends(current_user)):
        require_embeddings()
        try:
            results = await rag.semantic_search(
                session, embeddings, user_id=user.id, query=body.query,
                top_k=body.top_k or settings.rag_top_k)
        except EmbeddingsNotConfigured as exc:
            raise HTTPException(503, str(exc))
        return {"query": body.query, "results": results}

    @router.post("/documents/ask")
    async def ask_documents(body: AskIn, session=Depends(get_session),
                            user: WebUser = Depends(current_user)):
        require_embeddings()
        await enforce_quota(session, user)
        try:
            model = ai.resolve_model(body.model)
        except ModelNotAllowed as exc:
            raise HTTPException(422, str(exc))
        results = await rag.semantic_search(
            session, embeddings, user_id=user.id, query=body.question,
            top_k=body.top_k or settings.rag_top_k)
        useful = [r for r in results if r["score"] >= settings.rag_min_score]
        if not useful:
            return {"answer": "I could not find the answer in your uploaded "
                              "documents.", "citations": [], "model": model,
                    "found": False}
        context = "\n\n".join(
            f"[{r['filename']} #{r['chunk_index']}]\n{r['text']}" for r in useful)
        if not ai.provider.configured:
            raise HTTPException(503, "OPENAI_API_KEY is not configured")
        try:
            response = await ai._create_with_retry(
                model,
                instructions=(
                    "You are JAXORA AI answering ONLY from the document "
                    "context provided. Cite sources as [filename #chunk] "
                    "after each claim. If the context does not contain the "
                    "answer, say so honestly. Reply in the user's language."),
                input=[{"role": "user",
                        "content": f"Context:\n{context}\n\nQuestion: {body.question}"}],
                max_output_tokens=settings.ai_max_output_tokens)
        except Exception as exc:
            raise HTTPException(502, f"AI provider error: {exc}")
        usage = getattr(response, "usage", None)
        in_tok = getattr(usage, "input_tokens", 0) or 0 if usage else 0
        out_tok = getattr(usage, "output_tokens", 0) or 0 if usage else 0
        session.add(UsageRecord(
            user_id=user.id, provider=ai.provider.name, model=model,
            kind="rag_ask", input_tokens=in_tok, output_tokens=out_tok,
            cost_usd=ai.estimate_cost(in_tok, out_tok)))
        await session.commit()
        citations = [{"document_id": r["document_id"], "filename": r["filename"],
                      "chunk_index": r["chunk_index"], "score": r["score"]}
                     for r in useful]
        return {"answer": (getattr(response, "output_text", "") or "").strip(),
                "citations": citations, "model": model, "found": True,
                "input_tokens": in_tok, "output_tokens": out_tok}

    # ---------- semantic memory search ----------
    @router.get("/memory/search")
    async def search_memory_semantic(q: str, session=Depends(get_session),
                                     user: WebUser = Depends(current_user)):
        rows = (await session.scalars(select(WebMemory).where(
            WebMemory.user_id == user.id).order_by(WebMemory.id.desc()))).all()
        words = [w.lower() for w in q.split() if len(w) > 2]
        keyword_score = {
            m.id: (sum(1 for w in words if w in m.content.lower())
                   / max(1, len(words))) for m in rows}
        mode = "keyword"
        vector_score: dict[int, float] = {}
        embedded = [m for m in rows if decode_vector(m.embedding)]
        if embeddings.configured and embedded:
            try:
                query_vector = await embeddings.embed_one(q)
                vector_score = {
                    m.id: cosine_similarity(query_vector,
                                            decode_vector(m.embedding))
                    for m in embedded}
                mode = "hybrid"
            except Exception:
                mode = "keyword"  # honest fallback, reported in response
        ranked = sorted(
            rows,
            key=lambda m: vector_score.get(m.id, 0.0) + 0.25 * keyword_score[m.id],
            reverse=True)
        return {"query": q, "mode": mode, "results": [
            {"id": m.id, "content": m.content,
             "score": round(vector_score.get(m.id, 0.0)
                            + 0.25 * keyword_score[m.id], 6)}
            for m in ranked[:20]
            if vector_score.get(m.id, 0.0) > 0 or keyword_score[m.id] > 0]}

    # ---------- multi-agent ----------
    @router.get("/agents")
    async def list_agents(user: WebUser = Depends(current_user)):
        return [agent.out() for agent in AGENTS.values()]

    @router.post("/agents/run")
    async def run_agent(body: AgentRunIn, session=Depends(get_session),
                        user: WebUser = Depends(current_user)):
        if len(body.task) > settings.max_input_chars:
            raise HTTPException(422, "Task too long")
        if body.agent is not None and body.agent not in AGENTS:
            raise HTTPException(
                422, f"Unknown agent '{body.agent}'. Available: {', '.join(AGENTS)}")
        await enforce_quota(session, user)
        try:
            result = await orchestrator.run_agent(
                session, settings, ai, embeddings, web_user_id=user.id,
                language=user.language, task=body.task,
                agent_key=body.agent, model=body.model,
                http_client=http_client)
        except ProviderUnavailable as exc:
            raise HTTPException(503, str(exc))
        except ModelNotAllowed as exc:
            raise HTTPException(422, str(exc))
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        await audit(session, user.id, "agent_run",
                    f"agent={result['agent']} status={result['status']}")
        if result["status"] == "completed":
            await fire_event(session, settings, user.id, "agent.completed",
                             {"run_id": result["run_id"],
                              "agent": result["agent"]}, client=http_client)
        return result

    def run_out(run: AgentRun) -> dict:
        return {"id": run.id, "agent": run.agent, "task": run.task,
                "status": run.status, "model": run.model,
                "output": run.output, "input_tokens": run.input_tokens,
                "output_tokens": run.output_tokens,
                "created_at": run.created_at.isoformat() if run.created_at else None,
                "finished_at": run.finished_at.isoformat() if run.finished_at else None}

    @router.get("/agents/runs")
    async def list_runs(session=Depends(get_session),
                        user: WebUser = Depends(current_user)):
        rows = (await session.scalars(select(AgentRun).where(
            AgentRun.user_id == user.id).order_by(AgentRun.id.desc())
            .limit(100))).all()
        return [run_out(r) for r in rows]

    @router.get("/agents/runs/{run_id}")
    async def get_run(run_id: int, session=Depends(get_session),
                      user: WebUser = Depends(current_user)):
        run = await session.scalar(select(AgentRun).where(
            AgentRun.id == run_id, AgentRun.user_id == user.id))
        if run is None:
            raise HTTPException(404, "Agent run not found")
        steps = (await session.scalars(select(AgentStep).where(
            AgentStep.run_id == run.id).order_by(AgentStep.step_index))).all()
        return {**run_out(run), "steps": [
            {"step_index": s.step_index, "kind": s.kind, "name": s.name,
             "status": s.status, "input": s.input, "output": s.output}
            for s in steps]}

    # ---------- approvals ----------
    def approval_out(a: ApprovalRequest) -> dict:
        return {"id": a.id, "run_id": a.run_id, "action": a.action,
                "arguments": json.loads(a.arguments or "{}"),
                "status": a.status, "result": a.result,
                "created_at": a.created_at.isoformat() if a.created_at else None,
                "decided_at": a.decided_at.isoformat() if a.decided_at else None}

    @router.get("/approvals")
    async def list_approvals(status: str | None = "pending",
                             session=Depends(get_session),
                             user: WebUser = Depends(current_user)):
        query = select(ApprovalRequest).where(
            ApprovalRequest.user_id == user.id)
        if status:
            query = query.where(ApprovalRequest.status == status)
        rows = (await session.scalars(query.order_by(
            ApprovalRequest.id.desc()).limit(100))).all()
        return [approval_out(a) for a in rows]

    async def own_approval(session, user, approval_id) -> ApprovalRequest:
        approval = await session.scalar(select(ApprovalRequest).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.user_id == user.id))
        if approval is None:
            raise HTTPException(404, "Approval request not found")
        if approval.status != "pending":
            raise HTTPException(409, f"Approval already {approval.status}")
        return approval

    @router.post("/approvals/{approval_id}/approve")
    async def approve(approval_id: int, session=Depends(get_session),
                      user: WebUser = Depends(current_user)):
        approval = await own_approval(session, user, approval_id)
        approval.status = "approved"
        approval.decided_at = utcnow()
        await session.commit()
        result = await orchestrator.execute_approved_action(
            session, approval, settings=settings, http_client=http_client)
        approval.status = "failed" if "error" in result else "executed"
        approval.result = json.dumps(result, ensure_ascii=False)
        await session.commit()
        if approval.run_id:
            run = await session.get(AgentRun, approval.run_id)
            if run is not None and run.status == "awaiting_approval":
                run.status = "completed" if "error" not in result else "failed"
                run.output = (f"Approved action '{approval.action}' executed: "
                              f"{approval.result}" if "error" not in result
                              else f"Approved action failed: {approval.result}")
                await session.commit()
        await audit(session, user.id, "approval_approved",
                    f"{approval.action} id={approval.id}")
        return {**approval_out(approval), "execution": result}

    @router.post("/approvals/{approval_id}/reject")
    async def reject(approval_id: int, session=Depends(get_session),
                     user: WebUser = Depends(current_user)):
        approval = await own_approval(session, user, approval_id)
        approval.status = "rejected"
        approval.decided_at = utcnow()
        approval.result = json.dumps({"executed": False})
        await session.commit()
        if approval.run_id:
            run = await session.get(AgentRun, approval.run_id)
            if run is not None and run.status == "awaiting_approval":
                run.status = "completed"
                run.output = (f"Action '{approval.action}' was rejected by "
                              "the user and was not executed.")
                await session.commit()
        await audit(session, user.id, "approval_rejected",
                    f"{approval.action} id={approval.id}")
        return approval_out(approval)

    return router
