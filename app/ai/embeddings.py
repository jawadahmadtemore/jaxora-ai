"""Embeddings provider abstraction (V2 Stage 2 RAG).

OpenAI embeddings API by default; the client is injectable so tests use a
mock — no network in tests. When no API key (and no injected client) is
available, ``EmbeddingsNotConfigured`` is raised: callers must report the
feature as not configured, never invent vectors.
"""
from __future__ import annotations

import json
import math

from app.core.config import Settings

BATCH_SIZE = 64


class EmbeddingsNotConfigured(RuntimeError):
    pass


class EmbeddingProvider:
    name = "openai"

    def __init__(self, settings: Settings, client=None):
        self.settings = settings
        self._client = client

    @property
    def configured(self) -> bool:
        return bool(self.settings.openai_api_key) or self._client is not None

    @property
    def model(self) -> str:
        return self.settings.embedding_model

    @property
    def client(self):
        if self._client is None:
            from openai import AsyncOpenAI
            self._client = AsyncOpenAI(
                api_key=self.settings.openai_api_key,
                timeout=self.settings.openai_timeout_seconds)
        return self._client

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed texts in batches. Returns one vector per input, in order."""
        if not self.configured:
            raise EmbeddingsNotConfigured(
                "Embeddings are not configured: set OPENAI_API_KEY")
        if not texts:
            return []
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start:start + BATCH_SIZE]
            response = await self.client.embeddings.create(
                model=self.model, input=batch)
            data = sorted(response.data, key=lambda d: getattr(d, "index", 0))
            vectors.extend([list(d.embedding) for d in data])
        if len(vectors) != len(texts):
            raise RuntimeError("embedding provider returned wrong vector count")
        return vectors

    async def embed_one(self, text: str) -> list[float]:
        return (await self.embed([text]))[0]

    def estimate_cost(self, token_estimate: int) -> float:
        return round(token_estimate / 1000 * self.settings.embedding_price_per_1k, 8)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def encode_vector(vector: list[float] | None) -> str | None:
    return json.dumps(vector) if vector else None


def decode_vector(raw: str | None) -> list[float] | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
        return [float(v) for v in value] if isinstance(value, list) else None
    except (ValueError, TypeError):
        return None
