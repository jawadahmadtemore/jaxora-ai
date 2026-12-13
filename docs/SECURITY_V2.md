# JAXORA AI — Security (V2 Stage 1)

- **Passwords:** Argon2id (argon2-cffi defaults), policy ≥10 chars with
  letters+digits. Plaintext never stored or logged.
- **Access tokens:** JWT HS256, short-lived (`JWT_ACCESS_MINUTES`, 30).
  `JWT_SECRET` is required; unset ⇒ auth API 503. Generate:
  `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- **Refresh tokens:** random, stored SHA-256-hashed, rotated on every
  use; reuse of a rotated token revokes the whole family. Logout revokes.
- **API keys:** `jax_...`, shown once, stored hashed, revocable,
  last-used tracked.
- **RBAC:** `user`/`admin`; admin routes 403 for ordinary users;
  suspended users blocked on login and on every request.
- **Isolation:** every web query filters by the authenticated user ID;
  other users' resources return 404 (no existence leak).
- **Headers/CORS:** nosniff, frame-deny, no-referrer, no-store; CORS only
  for `CORS_ORIGINS` allowlist (empty = disabled).
- **Rate limiting:** per-client API limiter (in-memory Stage 1; Redis in
  Phase 11). Telegram limiter unchanged.
- **Audit:** register/login/logout, refresh-reuse, API-key create/revoke,
  admin user/flag changes are audit-logged.
- **AI tools:** allowlist only (datetime, AST calculator, own memory/
  tasks). No shell, no arbitrary code, no host access. Prompt-injection
  guardrails in the system prompt.
- **Quotas:** monthly token/message limits per plan, enforced with 429.
- **Secrets:** env-only; never commit `.env`; rotate any exposed secret.
- **Not yet:** OAuth login, MFA, email verification, password reset —
  later phases; do not expose registration publicly until then without
  understanding the risk (feature flag `registration` can disable it).

## Frontend token storage (Stage 3)

The Next.js frontend keeps the access token in memory only and the
refresh token in `localStorage`. Tradeoff: any XSS bug could read the
refresh token (mitigated by React's escaping, markdown rendering without
raw HTML, and short access-token life + refresh rotation/reuse
detection). The planned hardening is an httpOnly, Secure, SameSite
refresh cookie set by the backend — that needs a backend auth change
and is scheduled with the Phase 11 security pass, not silently assumed.
