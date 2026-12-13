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

## Documents / RAG (Stage 2; needs OPENAI_API_KEY for embeddings, else 503)
- `POST /documents/upload` (multipart file: pdf/docx/txt/md,
  `MAX_UPLOAD_MB` limit, per-plan document quota) → 201 document.
- `GET /documents`, `GET /documents/{id}` (with chunks),
  `DELETE /documents/{id}` (chunks cascade). User-isolated (404 others).
- `POST /documents/search` {query, top_k?} → semantic results with
  filename, chunk_index, text, cosine score.
- `POST /documents/ask` {question, top_k?, model?} → answer only from
  the user's documents + citations; `found: false` when nothing matches.
- `GET /memory/search?q=` → hybrid semantic+keyword memory search
  (`mode: hybrid|keyword` reported honestly).

## Multi-agent (Stage 2)
- `GET /agents` → 8 agents (en/ps/fa names, descriptions, tool lists).
- `POST /agents/run` {task, agent?, model?} → {run_id, agent, routed_by,
  status, output, tools_used, approval_id, tokens}. Auto-routing by
  keyword rules (optional LLM routing via `AGENT_MODEL_ROUTING`).
  Sensitive actions (deletions) stop the run as `awaiting_approval`.
- `GET /agents/runs`, `GET /agents/runs/{id}` (steps included).
- `GET /approvals?status=pending`, `POST /approvals/{id}/approve`
  (executes + records), `POST /approvals/{id}/reject`.
  See `docs/RAG_AGENTS.md`.


## Integrations (Stage 4; see docs/INTEGRATIONS_BILLING.md)
- `GET /integrations` → per-provider configured/connected status
  (google, whatsapp, web_search, billing).
- Google: `GET /integrations/google/connect` → {authorization_url};
  `GET /integrations/google/callback?code&state` (OAuth redirect);
  `DELETE /integrations/google`.
- Gmail: `GET /integrations/google/gmail/messages?q=&max_results=`,
  `GET .../messages/{id}`, `POST .../gmail/send`
  {to, subject, body, confirm:true}.
- Calendar: `GET/POST /integrations/google/calendar/events`.
- WhatsApp (admin): `POST /integrations/whatsapp/send`
  {to, text, confirm:true}, `GET /integrations/whatsapp/messages`;
  Meta webhook `GET/POST /integrations/whatsapp/webhook`.
- Unconfigured providers → 503 with the exact env vars to set;
  Google not connected → 409. Nothing is simulated.

## Billing (Stage 4, Stripe)
- `GET /billing/plans`, `POST /billing/checkout` {plan} →
  {checkout_url}, `POST /billing/portal` → {portal_url},
  `GET /billing/subscription`, `GET /billing/invoices`,
  `POST /billing/webhook` (Stripe signature verified, idempotent).

## Developer webhooks + API key scopes (Stage 4)
- `POST /webhooks` {url, events} → secret shown once;
  `GET/PATCH/DELETE /webhooks/{id}`;
  `GET /webhooks/{id}/deliveries`; `POST /webhooks/{id}/test`.
  Events: chat.completed, document.uploaded, agent.completed,
  subscription.changed. Signature: `X-Jaxora-Signature: sha256=<hex>`
  HMAC keyed by hex sha256(secret).
- `POST /api-keys` accepts `scopes` (chat/documents/agents/read),
  enforced on X-API-Key requests; empty/legacy keys = all scopes.


## Stage 5 (2.0.0) additions

- `GET /auth/providers` — which login methods are configured.
- `POST /auth/verify-email` `{token}`, `POST /auth/resend-verification`
  `{email}`, `POST /auth/forgot-password` `{email}`,
  `POST /auth/reset-password` `{token, new_password}` — SMTP-gated
  (503 when `SMTP_HOST/SMTP_FROM` unset).
- `GET /auth/google/start` → `{authorization_url}`;
  `GET /auth/google/callback` sets the refresh cookie and redirects to
  `FRONTEND_URL/dashboard` (or returns tokens JSON without FRONTEND_URL).
- MFA: `GET /auth/mfa/status`, `POST /auth/mfa/setup`,
  `POST /auth/mfa/enable` `{code}`, `POST /auth/mfa/disable`
  `{password, code}`. Login accepts `totp_code`; when MFA is enabled
  and the code is missing/invalid the 401 detail is
  `{"message": ..., "mfa_required": true}`.
- Login/register/refresh set the `jaxora_refresh` httpOnly cookie;
  `POST /auth/refresh` and `/auth/logout` accept an empty body and use
  the cookie (body token still accepted for API clients).
- Ops (outside /api/v1): `GET /health`, `GET /health/deep`,
  `GET /metrics` (Prometheus text). Every response carries
  `X-Request-ID`.
