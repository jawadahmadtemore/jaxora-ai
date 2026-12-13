"""Allowlist authorization + in-memory rate limiting."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from app.core.config import Settings


def authorization_state(settings: Settings, telegram_id: int) -> str:
    """Return 'admin' | 'allowed' | 'denied' | 'setup_needed'."""
    if not settings.auth_configured:
        return "setup_needed"
    if settings.is_admin(telegram_id):
        return "admin"
    if settings.is_allowed(telegram_id):
        return "allowed"
    return "denied"


class RateLimiter:
    """Sliding-window limiter per user (single-process; swap for Redis in V2)."""

    def __init__(self, per_minute: int = 20):
        self.per_minute = per_minute
        self._hits: dict[int, deque] = defaultdict(deque)

    def allow(self, user_id: int, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        q = self._hits[user_id]
        while q and q[0] <= now - 60:
            q.popleft()
        if len(q) >= self.per_minute:
            return False
        q.append(now)
        return True
