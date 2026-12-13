"""Optional Redis (Stage 5): API rate limiting + feature-flag cache.

Honest degradation: REDIS_URL unset, redis package missing, or server
unreachable -> in-memory fallback with a log warning. Render free /
Termux (no Redis) keep working exactly as before.
"""
from __future__ import annotations

import logging
import time
from collections import defaultdict, deque

logger = logging.getLogger("jaxora.redis")


class RateLimitBackend:
    """Sliding-window limiter: Redis sorted-set when available, else memory."""

    def __init__(self, settings, redis_client=None):
        self.settings = settings
        self._redis = redis_client  # injected (tests: fakeredis)
        self._redis_checked = redis_client is not None
        self._redis_ok = redis_client is not None
        self._hits: dict[str, deque] = defaultdict(deque)
        self._flag_cache: dict[str, tuple[float, bool]] = {}

    async def _client(self):
        if self._redis_checked:
            return self._redis if self._redis_ok else None
        self._redis_checked = True
        url = (self.settings.redis_url or "").strip()
        if not url:
            return None
        try:
            import redis.asyncio as aioredis
            client = aioredis.from_url(url, socket_connect_timeout=2,
                                       socket_timeout=2)
            await client.ping()
            self._redis, self._redis_ok = client, True
            logger.info("Redis connected for rate limiting/cache")
            return client
        except Exception as exc:
            logger.warning("REDIS_URL set but Redis unavailable (%s); "
                           "falling back to in-memory rate limiting", exc)
            self._redis_ok = False
            return None

    @property
    def backend_name(self) -> str:
        if self._redis_ok:
            return "redis"
        return "redis-unavailable-fallback" if self.settings.redis_url else "memory"

    async def ping(self) -> str:
        """'not_configured' | 'ok' | 'unavailable' (for /health/deep)."""
        if not self.settings.redis_url and self._redis is None:
            return "not_configured"
        client = await self._client()
        if client is None:
            return "unavailable"
        try:
            await client.ping()
            return "ok"
        except Exception:
            return "unavailable"

    async def allow(self, key: str, per_minute: int) -> bool:
        client = await self._client()
        now = time.time()
        if client is not None:
            try:
                zkey = f"jaxora:rl:{key}"
                member = f"{now}:{time.time_ns()}"
                pipe = client.pipeline()
                pipe.zremrangebyscore(zkey, 0, now - 60)
                pipe.zcard(zkey)
                pipe.zadd(zkey, {member: now})
                pipe.expire(zkey, 70)
                results = await pipe.execute()
                if int(results[1]) >= per_minute:
                    await client.zrem(zkey, member)
                    return False
                return True
            except Exception as exc:
                logger.warning("Redis rate limit failed (%s); using memory", exc)
                self._redis_ok = False
        q = self._hits[key]
        mono = time.monotonic()
        while q and q[0] <= mono - 60:
            q.popleft()
        if len(q) >= per_minute:
            return False
        q.append(mono)
        return True

    # Feature-flag cache (30s TTL; Redis when available, else memory).
    async def flag_get(self, key: str) -> bool | None:
        client = await self._client()
        if client is not None:
            try:
                value = await client.get(f"jaxora:flag:{key}")
                if value is not None:
                    if isinstance(value, bytes):
                        value = value.decode()
                    return value == "1"
                return None
            except Exception:
                self._redis_ok = False
        cached = self._flag_cache.get(key)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        return None

    async def flag_set(self, key: str, enabled: bool) -> None:
        self._flag_cache[key] = (time.monotonic() + 30, enabled)
        client = await self._client()
        if client is not None:
            try:
                await client.set(f"jaxora:flag:{key}",
                                 "1" if enabled else "0", ex=30)
            except Exception:
                self._redis_ok = False

    async def flag_invalidate(self, key: str) -> None:
        self._flag_cache.pop(key, None)
        client = await self._client()
        if client is not None:
            try:
                await client.delete(f"jaxora:flag:{key}")
            except Exception:
                self._redis_ok = False
