# JAXORA AI — RAG + Multi-Agent (V2 Stage 2, Phases 5-6)

Version 2.0.0a2. Telegram bot and Stage 1 APIs are preserved.

## Phase 5 — RAG knowledge system

- **Upload** `POST /api/v1/documents/upload` (multipart): PDF, DOCX, TXT,
  MD. Size limit `MAX_UPLOAD_MB` (default 10), filename sanitized, type
  allowlist, per-plan document quota (`QUOTA_<PLAN>_DOCUMENTS`).
- **Pipeline**: text extraction (pypdf / python-docx) → sentence-aware
  chunking (`CHUNK_SIZE`, `CHUNK_OVERLAP`) → embeddings
  (`EMBEDDING_MODEL`, default `text-embedding-3-small`) → stored in
  `documents` + `document_chunks` (Alembic `0003_v2_stage2`).
- **Search** `POST /api/v1/documents/search` {query, top_k?}: semantic
  ranking with cosine scores, always scoped to the requesting user.
- **Ask** `POST /api/v1/documents/ask` {question, top_k?, model?}:
  retrieves chunks and answers **only** from them, with citations
  `[{document_id, filename, chunk_index, score}]`. If nothing relevant
  is found it honestly returns `found: false` — it never invents an
  answer from outside the documents.
- **Manage**: `GET /documents`, `GET /documents/{id}` (with chunks),
  `DELETE /documents/{id}` (chunks cascade).
- **No key, no fake**: without `OPENAI_API_KEY` the document endpoints
  return **503 not configured** and store nothing.
- **Usage**: embedding tokens (estimated) and RAG-ask tokens are recorded
  in `usage_records`; plan quotas apply to asks.

### Vector storage — honest limits

Embeddings are stored as JSON text and ranked with Python cosine
similarity. This runs identically on SQLite (Termux, Render free) and
PostgreSQL, with no extra infrastructure. The trade-off: search loads
the user's chunk vectors into memory, so it suits personal/small-team
corpora (thousands of chunks), not millions. **pgvector** on PostgreSQL
is the planned optimization for the production/VPS stage; the schema
keeps vectors in one column so migration is straightforward.

### Semantic memory

`web_memories.embedding` (nullable). Memories created/updated through
the API (or by agents) are embedded lazily when embeddings are
configured. `GET /api/v1/memory/search?q=` ranks hybrid
(vector + keyword bonus) and reports `"mode": "hybrid"`, or falls back
to keyword ranking with `"mode": "keyword"` when embeddings are
unavailable. Existing memories without embeddings still match by
keyword; they gain vectors when edited.

## Phase 6 — Multi-agent system

Eight specialized agents (`app/agents/registry.py`), each with English /
Pashto / Dari names and descriptions, its own system prompt, and a
strict tool allowlist:

| Agent | Tools |
|---|---|
| research | rag_search, web_search*, search_memory, datetime |
| coding | calculate, rag_search, search_memory |
| writing | search_memory, save_memory, rag_search |
| data_analysis | calculate, rag_search, datetime |
| document | rag_search, delete_document† |
| business | calculate, web_search*, search_memory, tasks |
| automation | tasks, memory, delete_task†, delete_memory†, datetime |
| general | datetime, calculate, memory, tasks, rag_search |

\* `web_search` is real only with `TAVILY_API_KEY`; otherwise the tool
returns an honest "not configured" error to the agent.
† Sensitive: never executed directly (see approvals).

- **Run** `POST /api/v1/agents/run` {task, agent?, model?}. Without
  `agent`, routing is keyword-rule based (English/Pashto/Dari keywords);
  optional LLM classification can be enabled with
  `AGENT_MODEL_ROUTING=true` (falls back to rules/general on failure).
- **Orchestrator** (`app/agents/orchestrator.py`): bounded loop
  (`MAX_AGENT_STEPS`, default 6), per-agent permission enforcement —
  a disallowed tool call is recorded as a **denied** step and reported
  to the model, never executed. Every route/model/tool/approval step is
  stored in `agent_steps`; runs in `agent_runs` with token usage.
  Plan quotas apply before a run starts.
- **History**: `GET /agents`, `GET /agents/runs`,
  `GET /agents/runs/{id}` (with steps). User-isolated.
- **Human approval**: when an agent requests `delete_memory`,
  `delete_task` or `delete_document`, the run stops with
  `status: "awaiting_approval"` and creates an `approval_requests` row.
  Nothing is deleted yet. `GET /approvals` lists pending requests;
  `POST /approvals/{id}/approve` executes (user-scoped) and records the
  result; `POST /approvals/{id}/reject` cancels. Double-decisions
  return 409.
- **Safety**: no shell, no code execution, no arbitrary file access.
  The coding agent writes and explains code only.

Telegram: `/agents` lists the agents in the user's language. Running
agents from Telegram is a later stage; the web API is the interface now.

## Configuration (new in Stage 2)

See `.env.example` — each value separate: `EMBEDDING_MODEL`,
`EMBEDDING_PRICE_PER_1K`, `MAX_UPLOAD_MB`, `CHUNK_SIZE`,
`CHUNK_OVERLAP`, `RAG_TOP_K`, `RAG_MIN_SCORE`, `MAX_AGENT_STEPS`,
`AGENT_MODEL_ROUTING`, `QUOTA_FREE_DOCUMENTS`, `QUOTA_PRO_DOCUMENTS`,
`QUOTA_BUSINESS_DOCUMENTS`, `QUOTA_ENTERPRISE_DOCUMENTS`.
Only `OPENAI_API_KEY` (already required for chat) enables embeddings;
everything else has safe defaults.

## Remaining V2 phases

Frontend/user dashboard (Next.js), admin UI, real integrations
(Gmail/Calendar/WhatsApp OAuth), billing/payments, Redis/Celery +
monitoring, pgvector, production VPS deployment. See
`docs/MIGRATION_V2.md`.


## Stage 5: background embedding + optional pgvector

- With `CELERY_BROKER_URL` set (and a worker running), document upload
  returns `status: "processing"` and embedding finishes in the worker;
  without it, embedding runs inline and upload returns `ready`. Same
  code path (`app/rag/service.py` create chunks → embed chunks).
- pgvector: on PostgreSQL with the extension available, run migrations
  with `PGVECTOR_ENABLED=true` to add `document_chunks.embedding_vec`
  + ivfflat index; semantic search then uses pgvector cosine distance,
  with automatic JSON-cosine fallback on any error. Default off.
  The production compose stack uses the `pgvector/pgvector:pg16` image.
  Live pgvector behavior is untested without a real server.
