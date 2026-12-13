# JAXORA AI Integrations + Billing + Developer API (V2 Stage 4, 2.0.0a4)

Phases 9-10. Every integration is real code against the real provider
API. Without the owner's credentials it reports `not_configured`
(HTTP 503) — success is never simulated, and no payment is ever taken
without Stripe configured. Tests mock all external HTTP.

## What works with which credentials

| Feature | Needs | Without it |
|---|---|---|
| Google connect (Gmail + Calendar) | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `INTEGRATION_ENCRYPTION_KEY` | 503 not configured |
| Gmail list/read/send, Calendar list/create | above + user connects Google | 409 not connected |
| WhatsApp send + inbox | `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` (admin only) | 503 not configured |
| WhatsApp webhook receive | `WHATSAPP_VERIFY_TOKEN` (+ `WHATSAPP_APP_SECRET` for signature checks) | 503 / unsigned accepted only if no app secret |
| Stripe checkout/portal | `STRIPE_SECRET_KEY`, `STRIPE_PRICE_PRO/BUSINESS/ENTERPRISE`, `FRONTEND_URL` | 503, no payment taken |
| Stripe webhook (plan changes) | `STRIPE_WEBHOOK_SECRET` | 503 |
| Developer webhooks + API key scopes | nothing extra (JWT account) | works |
| Web search | `TAVILY_API_KEY` (Stage 1) | honest error |

## 1. Token encryption key (required for Google)

OAuth tokens are stored Fernet-encrypted at rest; plaintext tokens
never touch the database. Generate a key and put it only in `.env` /
the Render dashboard (never chat, never GitHub):

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

```
INTEGRATION_ENCRYPTION_KEY=PASTE_GENERATED_KEY_HERE
```

If you lose/change this key, stored Google tokens cannot be decrypted;
users must disconnect and reconnect Google.

## 2. Google OAuth (Gmail + Calendar)

1. Google Cloud Console → create/select a project → enable **Gmail API**
   and **Google Calendar API**.
2. OAuth consent screen: External, add your email as a test user while
   the app is in Testing. Scopes used (minimal):
   `openid email profile gmail.readonly gmail.send calendar.events`.
   Note: `gmail.readonly`/`gmail.send` are restricted scopes — Google
   verification is required before public (non-test-user) use.
3. Credentials → OAuth client ID → Web application. Authorized redirect
   URI must be exactly your backend callback:

```
https://YOUR-BACKEND-DOMAIN/api/v1/integrations/google/callback
```

   For Render that is e.g.
   `https://jaxora-ai.onrender.com/api/v1/integrations/google/callback`.
4. Set env vars (each separately, dashboard/.env only):

```
GOOGLE_CLIENT_ID=PASTE_YOUR_CLIENT_ID_HERE
GOOGLE_CLIENT_SECRET=PASTE_YOUR_CLIENT_SECRET_HERE
GOOGLE_REDIRECT_URI=https://YOUR-BACKEND-DOMAIN/api/v1/integrations/google/callback
FRONTEND_URL=https://YOUR-FRONTEND-DOMAIN
```

5. In the dashboard open **Integrations → Connect** (Google). After
   consent you return to `/dashboard/integrations?connected=google`.
   Access tokens refresh automatically; revoking access in Google
   makes calls fail honestly with "reconnect" (401).
6. Sending email always requires `confirm=true` in the API / the
   confirm checkbox in the UI. Agent `gmail_send` goes through the
   human-approval flow.

Endpoints: `GET /integrations`, `GET /integrations/google/connect`,
`GET /integrations/google/callback`, `DELETE /integrations/google`,
`GET /integrations/google/gmail/messages?q=&max_results=`,
`GET /integrations/google/gmail/messages/{id}`,
`POST /integrations/google/gmail/send` {to, subject, body, confirm},
`GET/POST /integrations/google/calendar/events`.

## 3. WhatsApp Business Cloud API

1. Meta for Developers → create an app → add **WhatsApp** product.
2. From WhatsApp → API Setup copy the access token and the
   **Phone number ID**. Use a permanent System User token for
   production (the test token expires in 24h).
3. Webhook: callback URL
   `https://YOUR-BACKEND-DOMAIN/api/v1/integrations/whatsapp/webhook`,
   verify token = your `WHATSAPP_VERIFY_TOKEN` value; subscribe to
   `messages`. Copy the app secret for signature validation.
4. Env vars:

```
WHATSAPP_ACCESS_TOKEN=PASTE_YOUR_TOKEN_HERE
WHATSAPP_PHONE_NUMBER_ID=PASTE_PHONE_NUMBER_ID_HERE
WHATSAPP_VERIFY_TOKEN=CHOOSE_A_RANDOM_VERIFY_TOKEN
WHATSAPP_APP_SECRET=PASTE_APP_SECRET_HERE
WHATSAPP_AUTO_REPLY=false
```

Sending and reading the inbox are **admin-only** (the business number
belongs to the owner). Inbound messages are stored (deduplicated by
message id) and shown in Integrations. AI auto-reply is off unless
`WHATSAPP_AUTO_REPLY=true` (needs `OPENAI_API_KEY` too). Meta's
24-hour customer-service window and template-message rules apply to
real sending; errors from Meta are reported honestly.

## 4. Stripe billing

Architecture: a `PaymentProvider` interface with a Stripe
implementation calling `api.stripe.com` over HTTPS with form-encoded
bodies (no Stripe SDK dependency). Another provider can implement the
same interface later.

1. Stripe Dashboard → Products: create Pro / Business / Enterprise
   recurring prices; copy each **Price ID** (`price_...`).
2. Developers → API keys: copy the secret key (`sk_...`; use test keys
   first). Developers → Webhooks: add endpoint
   `https://YOUR-BACKEND-DOMAIN/api/v1/billing/webhook` with events
   `checkout.session.completed`, `customer.subscription.created`,
   `customer.subscription.updated`, `customer.subscription.deleted`,
   `invoice.paid`, `invoice.payment_failed`; copy the signing secret
   (`whsec_...`).
3. Enable the Customer Portal (Settings → Billing → Customer portal).
4. Env vars:

```
STRIPE_SECRET_KEY=PASTE_YOUR_STRIPE_SECRET_KEY_HERE
STRIPE_WEBHOOK_SECRET=PASTE_YOUR_WEBHOOK_SECRET_HERE
STRIPE_PRICE_PRO=price_PASTE_PRO_PRICE_ID
STRIPE_PRICE_BUSINESS=price_PASTE_BUSINESS_PRICE_ID
STRIPE_PRICE_ENTERPRISE=price_PASTE_ENTERPRISE_PRICE_ID
FRONTEND_URL=https://YOUR-FRONTEND-DOMAIN
```

Flow: Pricing/Billing page → `POST /billing/checkout` → Stripe
Checkout (hosted) → webhook verifies the `Stripe-Signature` HMAC,
deduplicates by event id, updates the user's plan/status, records
invoices, fires the `subscription.changed` developer webhook.
Cancellation downgrades to Free. `POST /billing/portal` opens the
Stripe customer portal. Without keys, checkout is an honest 503 and
the UI shows "billing not configured" — plans can still be assigned
by an admin.

## 5. Developer API: webhooks + API key scopes

API keys (`POST /api-keys`) accept `scopes`: any subset of
`chat`, `documents`, `agents`, `read`. Enforcement for
`X-API-Key` requests: `/chat*` needs `chat`, `/documents*` needs
`documents`, `/agents*` + `/approvals*` need `agents`, other GETs need
`read`, and account-management writes (memory/tasks/keys/integrations/
billing/webhooks) are JWT-only. Keys created before Stage 4 have no
scopes stored and keep full access (compatibility). JWT users are
unaffected.

Webhooks: `POST /webhooks` {url, events} — events:
`chat.completed`, `document.uploaded`, `agent.completed`,
`subscription.changed`. The secret (`whsec_...`) is shown once; only
its SHA-256 hash is stored. Deliveries POST JSON
`{"event": ..., "data": {...}}` with headers `X-Jaxora-Event` and
`X-Jaxora-Signature: sha256=<hex>`, where the HMAC-SHA256 key is the
hex SHA-256 of the secret:

```python
import hashlib, hmac
key = hashlib.sha256(secret.encode()).hexdigest().encode()
expected = hmac.new(key, raw_body, hashlib.sha256).hexdigest()
assert hmac.compare_digest(expected, signature_header.removeprefix("sha256="))
```

Retries are bounded (`WEBHOOK_MAX_ATTEMPTS`, default 3) and every
delivery is logged (`GET /webhooks/{id}/deliveries`,
`POST /webhooks/{id}/test`). URLs pointing at private/internal IPs are
rejected (localhost allowed for development). Interactive OpenAPI docs
are at `/docs` on the backend.

## Agent tools (Stage 4)

`gmail_search`, `calendar_list`, `calendar_create` are in the relevant
agents' allowlists and fail honestly when Google is not
configured/connected. `gmail_send` and `whatsapp_send` are sensitive
tools: they create approval requests and execute only after the user
approves in the dashboard.

## Database

Alembic `0004_v2_stage4`: `integrations`, `oauth_states`,
`whatsapp_messages`, `subscriptions`, `invoices`, `billing_events`,
`user_webhooks`, `webhook_deliveries`, `api_keys.scopes`. Quick-start
mode (`create_all`) also adds the scopes column to existing DBs.
Production: `alembic upgrade head`.
