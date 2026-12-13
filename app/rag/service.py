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

from sqlalchemy import delete, func, select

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


async def ingest_document(session, settings: Settings,
                          embeddings: EmbeddingProvider, *, user_id: int,
                          filename: str, content_type: str | None,
                          data: bytes) -> Document:
    """Extract, chunk, embed and store one document. Caller checks quotas
    and that embeddings are configured (honest 503 otherwise)."""
    safe_name = sanitize_filename(filename)
    text = extract_text(safe_name, data)
    if not text:
        raise ValueError("no readable text found in the document")
    chunks = chunk_document(text, settings.chunk_size, settings.chunk_overlap)
    if not chunks:
        raise ValueError("no readable text found in the document")
    vectors = await embeddings.embed(chunks)
    doc = Document(user_id=user_id, filename=safe_name,
                   content_type=(content_type or "")[:128] or None,
                   size_bytes=len(data), status="ready",
                   chunk_count=len(chunks))
    session.add(doc)
    await session.commit()
    await session.refresh(doc)
    total_tokens = 0
    for index, (chunk, vector) in enumerate(zip(chunks, vectors)):
        tokens = estimate_tokens(chunk)
        total_tokens += tokens
        session.add(DocumentChunk(
            document_id=doc.id, user_id=user_id, chunk_index=index,
            text=chunk, embedding=encode_vector(vector),
            token_estimate=tokens))
    session.add(UsageRecord(
        user_id=user_id, provider=embeddings.name, model=embeddings.model,
        kind="embedding", input_tokens=total_tokens, output_tokens=0,
        cost_usd=embeddings.estimate_cost(total_tokens)))
    await session.commit()
    await session.refresh(doc)
    return doc


async def semantic_search(session, embeddings: EmbeddingProvider, *,
                          user_id: int, query: str,
                          top_k: int = 5) -> list[dict]:
    """Rank the user's chunks by cosine similarity to the query."""
    query_vector = await embeddings.embed_one(query)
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
