# JAXORA AI API v1 (V2 Stage 1)

Base: `/api/v1`. Interactive docs: `/docs` (OpenAPI). All errors are JSON
`{"detail": "..."}`. Auth: `Authorization: Bearer <access_token>` or
`X-API-Key: jax_...` (chat and user endpoints). Without `JWT_SECRET`,
auth endpoints return **503** (never an insecure default).

## Auth flow
1. `POST /auth/register` {email, password, display_name?, language?}
   → 201 {access_token, refresh_token, user}. Language: en ps fa ar es
   fr de ur. Password ≥10 chars with letters+digits (Argon2id stored).
   Emails in `ADMIN_EMAILS` get role `admin`.
2. `POST /auth/login` → tokens. Suspended users: 403.
3. `POST /auth/refresh` {refresh_token} → rotated tokens. Reusing an old
   refresh token revokes the whole session family (401).
4. `POST /auth/logout` {refresh_token} (Bearer) → revokes that token.
5. `GET /auth/me`, `PATCH /auth/me` {display_name, language}.
6. `GET /auth/export` → JSON of own data. `DELETE /auth/me`
   {password} → deletes account and own data.

## API keys
`POST /api-keys` {name} → plaintext shown **once**; `GET /api-keys`
(prefix only); `DELETE /api-keys/{id}` revokes. Keys are stored hashed.

## Chat
- `POST /chat` {message, conversation_id?, model?} → {conversation_id,
  reply, model, provider, input_tokens, output_tokens, cost_usd,
  tools_used, fallback_used}. Model must be in `AI_MODELS` allowlist.
  Monthly plan quota exceeded → 429 with explanation.
- `POST /chat/stream` → Server-Sent Events: `delta` events, final `done`
  event with usage, `error` event on failure.

## User data (isolated per user; others' IDs return 404)
- Conversations: `GET/POST /conversations` (`?q=` searches titles +
  messages), `GET/PATCH/DELETE /conversations/{id}`.
- Memory: `GET/POST /memory` (`?q=` keyword search),
  `PATCH/DELETE /memory/{id}`.
- Tasks: `GET/POST /tasks`, `PATCH/DELETE /tasks/{id}`.
- `GET /usage` → plan, month tokens/messages/cost, quota, models.

## Admin (role=admin only; others 403)
- `GET /admin/users`, `PATCH /admin/users/{id}` {is_active, role, plan}
  (suspend/activate, role, plan free/pro/business/enterprise).
- `GET /admin/stats` → users, conversations, messages, tokens, cost.
- `GET /admin/audit-logs?limit=100`.
- `GET /admin/feature-flags`, `PUT /admin/feature-flags/{key}` {enabled}.
  Flags: `web_chat`, `registration`, `api_keys` (seeded enabled).
