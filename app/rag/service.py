"""RAG service: document extraction, chunking, ingestion, semantic search.

Vectors are stored as JSON text and ranked with Python cosine similarity,
so the same code runs on SQLite (Termux / Render free) and PostgreSQL.
This is honest and simple, with a known scale limit: search loads the
user's chunk vectors into memory. pgvector is the future optimization
for large corpora (see docs/RAG_AGENTS.md).
"""
from __future__ import annotations

import io
import logging
import os
import re

from sqlalchemy import delete, func, select, text

from app.ai.embeddings import (EmbeddingProvider, cosine_similarity,
                               decode_vector, encode_vector)
from app.core.config import Settings
from app.database.models import Document, DocumentChunk, UsageRecord

logger = logging.getLogger("jaxora.rag")

ALLOWED_EXTENSIONS = (".pdf", ".docx", ".txt", ".md")


def sanitize_filename(filename: str) -> str:
    name = os.path.basename((filename or "document").replace("\\", "/"))
    name = re.sub(r"[^\w.\- ]+", "_", name, flags=re.UNICODE).strip(" .")
    return (name or "document")[:300]


def extract_text(filename: str, data: bytes) -> str:
    """Extract text from PDF/DOCX/TXT/MD. Raises ValueError otherwise."""
    name = (filename or "").lower()
    if name.endswith((".txt", ".md")):
        return data.decode("utf-8", errors="replace").strip()
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "") for page in reader.pages[:200]]
        return "\n\n".join(pages).strip()
    if name.endswith(".docx"):
        import docx  # python-docx
        document = docx.Document(io.BytesIO(data))
        parts = [p.text for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n".join(parts).strip()
    raise ValueError("unsupported document type; allowed: pdf, docx, txt, md")


_SENTENCE_RE = re.compile(r"(?<=[.!?؟۔])\s+|\n{2,}")


def chunk_document(text: str, chunk_size: int = 1200,
                   chunk_overlap: int = 200) -> list[str]:
    """Sentence-aware chunking with overlap. Never returns empty chunks."""
    text = (text or "").strip()
    if not text:
        return []
    chunk_size = max(100, chunk_size)
    chunk_overlap = max(0, min(chunk_overlap, chunk_size // 2))
    units: list[str] = []
    for part in _SENTENCE_RE.split(text):
        part = part.strip()
        if not part:
            continue
        while len(part) > chunk_size:  # very long sentence: hard-split
            units.append(part[:chunk_size])
            part = part[chunk_size:]
        if part:
            units.append(part)
    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current} {unit}".strip() if current else unit
        if len(candidate) <= chunk_size:
            current = candidate
            continue
        if current:
            chunks.append(current)
        tail = current[-chunk_overlap:] if chunk_overlap and current else ""
        current = f"{tail} {unit}".strip() if tail else unit
        while len(current) > chunk_size:
            chunks.append(current[:chunk_size])
            current = current[chunk_size - chunk_overlap:] if chunk_overlap else current[chunk_size:]
    if current.strip():
        chunks.append(current.strip())
    return [c for c in chunks if c.strip()]


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


async def document_count(session, user_id: int) -> int:
    return await session.scalar(select(func.count(Document.id)).where(
        Document.user_id == user_id)) or 0


async def create_document_chunks(session, settings: Settings, *, user_id: int,
                                 filename: str, content_type: str | None,
                                 data: bytes) -> Document:
    """Extract + chunk + store (status=processing, embeddings pending).
    Stage 5: embedding can then run inline or in a Celery worker."""
    safe_name = sanitize_filename(filename)
    text = extract_text(safe_name, data)
    if not text:
        raise ValueError("no readable text found in the document")
    chunks = chunk_document(text, settings.chunk_size, settings.chunk_overlap)
    if not chunks:
        raise ValueError("no readable text found in the document")
    doc = Document(user_id=user_id, filename=safe_name,
                   content_type=(content_type or "")[:128] or None,
                   size_bytes=len(data), status="processing",
                   chunk_count=len(chunks))
    session.add(doc)
    await session.commit()
    await session.refresh(doc)
    for index, chunk in enumerate(chunks):
        session.add(DocumentChunk(
            document_id=doc.id, user_id=user_id, chunk_index=index,
            text=chunk, embedding=None,
            token_estimate=estimate_tokens(chunk)))
    await session.commit()
    await session.refresh(doc)
    return doc


async def embed_document_chunks(session, settings: Settings,
                                embeddings: EmbeddingProvider,
                                document_id: int) -> Document | None:
    """Embed all pending chunks of a document; mark ready/failed."""
    doc = await session.get(Document, document_id)
    if doc is None:
        return None
    rows = (await session.scalars(select(DocumentChunk).where(
        DocumentChunk.document_id == doc.id,
        DocumentChunk.embedding.is_(None))
        .order_by(DocumentChunk.chunk_index))).all()
    if rows:
        try:
            vectors = await embeddings.embed([r.text for r in rows])
        except Exception:
            doc.status = "failed"
            await session.commit()
            raise
        total_tokens = 0
        for row, vector in zip(rows, vectors):
            row.embedding = encode_vector(vector)
            total_tokens += row.token_estimate
        session.add(UsageRecord(
            user_id=doc.user_id, provider=embeddings.name,
            model=embeddings.model, kind="embedding",
            input_tokens=total_tokens, output_tokens=0,
            cost_usd=embeddings.estimate_cost(total_tokens)))
    if settings.pgvector_enabled and rows:
        await _sync_pgvector(session, rows)
    doc.status = "ready"
    await session.commit()
    await session.refresh(doc)
    return doc


async def _sync_pgvector(session, rows) -> None:
    """Best-effort copy JSON vectors into the pgvector column.

    Only on PostgreSQL with the Stage 5 migration applied
    (PGVECTOR_ENABLED=true at migration time). Failures are logged and
    JSON cosine search remains available — never silently claimed.
    """
    try:
        if session.bind is None or session.bind.dialect.name != "postgresql":
            return
        for row in rows:
            await session.execute(
                text("UPDATE document_chunks SET embedding_vec = "
                     "CAST(:vec AS vector) WHERE id = :id"),
                {"vec": row.embedding, "id": row.id})
    except Exception as exc:
        logger.warning("pgvector sync skipped: %s", exc)


async def ingest_document(session, settings: Settings,
                          embeddings: EmbeddingProvider, *, user_id: int,
                          filename: str, content_type: str | None,
                          data: bytes) -> Document:
    """Extract, chunk, embed and store one document (synchronous path)."""
    doc = await create_document_chunks(
        session, settings, user_id=user_id, filename=filename,
        content_type=content_type, data=data)
    return await embed_document_chunks(session, settings, embeddings, doc.id)


async def semantic_search(session, embeddings: EmbeddingProvider, *,
                          user_id: int, query: str,
                          top_k: int = 5) -> list[dict]:
    """Rank the user's chunks by cosine similarity to the query."""
    query_vector = await embeddings.embed_one(query)
    settings = embeddings.settings
    if settings.pgvector_enabled:
        try:
            if session.bind is not None \
                    and session.bind.dialect.name == "postgresql":
                result = await session.execute(text(
                    "SELECT c.document_id, d.filename, c.chunk_index, "
                    "c.text, 1 - (c.embedding_vec <=> CAST(:vec AS vector)) "
                    "AS score FROM document_chunks c "
                    "JOIN documents d ON d.id = c.document_id "
                    "WHERE c.user_id = :uid AND c.embedding_vec IS NOT NULL "
                    "ORDER BY c.embedding_vec <=> CAST(:vec AS vector) "
                    "LIMIT :k"),
                    {"vec": encode_vector(query_vector), "uid": user_id,
                     "k": max(1, top_k)})
                return [{"document_id": r[0], "filename": r[1],
                         "chunk_index": r[2], "text": r[3],
                         "score": round(float(r[4]), 6)}
                        for r in result.all()]
        except Exception as exc:
            logger.warning("pgvector search failed (%s); JSON cosine "
                           "fallback", exc)
            await session.rollback()
    rows = (await session.execute(
        select(DocumentChunk, Document.filename)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(DocumentChunk.user_id == user_id))).all()
    scored = []
    for chunk, filename in rows:
        vector = decode_vector(chunk.embedding)
        if vector is None:
            continue
        scored.append({
            "document_id": chunk.document_id, "filename": filename,
            "chunk_index": chunk.chunk_index, "text": chunk.text,
            "score": round(cosine_similarity(query_vector, vector), 6)})
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored[:max(1, top_k)]


async def delete_document(session, *, user_id: int, document_id: int) -> bool:
    doc = await session.scalar(select(Document).where(
        Document.id == document_id, Document.user_id == user_id))
    if doc is None:
        return False
    await session.execute(delete(DocumentChunk).where(
        DocumentChunk.document_id == doc.id))
    await session.delete(doc)
    await session.commit()
    return True


def document_out(doc: Document) -> dict:
    return {"id": doc.id, "filename": doc.filename,
            "content_type": doc.content_type, "size_bytes": doc.size_bytes,
            "status": doc.status, "chunk_count": doc.chunk_count,
            "created_at": doc.created_at.isoformat() if doc.created_at else None}
