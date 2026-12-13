# Integrations

Stage 4 (Phase 9) real integrations live here:

- `google.py` — Google OAuth (Gmail + Calendar), encrypted tokens,
  auto-refresh. Needs `GOOGLE_CLIENT_ID/SECRET/REDIRECT_URI` +
  `INTEGRATION_ENCRYPTION_KEY`.
- `whatsapp.py` — WhatsApp Business Cloud API send + webhook receive.
  Needs `WHATSAPP_ACCESS_TOKEN` + `WHATSAPP_PHONE_NUMBER_ID`.
- `billing.py` — Stripe provider (checkout/portal/webhooks).
- `webhooks.py` — developer webhooks (signed, retried, logged).
- `crypto.py` — Fernet token encryption at rest.

Without credentials every provider reports `not_configured` (503) —
never simulated success. Setup guide: `docs/INTEGRATIONS_BILLING.md`.
Web Search (Tavily) lives in `app/plugins/registry.py`; File
Management remains a structured placeholder.
