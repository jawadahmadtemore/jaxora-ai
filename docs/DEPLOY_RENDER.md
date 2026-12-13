# JAXORA AI 2.0.0 — Deploy on Render (final checklist)

Two free web services from `render.yaml` (Blueprint) or created manually:
backend `jaxora-ai` (Python) + frontend `jaxora-frontend` (Node).
Free tier reality: services sleep after ~15 idle minutes (first request
wakes them, ~30-60s), SQLite data is ephemeral (lost on restart/deploy)
— use Neon PostgreSQL `DATABASE_URL` for permanent data. Celery worker
is a paid Render service; on free tier leave `CELERY_BROKER_URL` empty
and jobs run inline.

## Order (important)

1. Push the code to your **private** GitHub repository.
2. Render → New → Blueprint → select the repo (`render.yaml`), or create
   the two web services manually with the build/start commands below.
3. Fill backend env vars (below), deploy backend, open
   `https://jaxora-ai.onrender.com/health` → `{"status":"ok",...}` and
   `/health/deep` to see honest per-dependency status.
4. Fill frontend env var, deploy frontend.
5. Set backend `CORS_ORIGINS` + `FRONTEND_URL` to the frontend URL and
   **Manual Deploy → Deploy latest commit** on the backend (CORS/cookie
   login will not work from the browser until this is done).
6. Register on the website with an `ADMIN_EMAILS` address to become
   admin. Test Telegram `/start`, web login, chat.

Manual service settings (if not using the Blueprint):
- Backend: Runtime Python 3, Build `pip install -r requirements-prod.txt`,
  Start `python main.py`, Health check path `/health`.
- Frontend: Runtime Node, Root directory `frontend`,
  Build `npm install && npm run build`, Start `npm start`.

## Backend environment variables (each separate)

Required:
```
TELEGRAM_BOT_TOKEN=PASTE_YOUR_BOT_TOKEN_HERE
ADMIN_IDS=PASTE_YOUR_TELEGRAM_ID_HERE
ALLOWED_USER_IDS=
OPENAI_API_KEY=PASTE_YOUR_OPENAI_KEY_HERE
OPENAI_MODEL=gpt-4o-mini
OPENAI_TRANSCRIPTION_MODEL=gpt-4o-mini-transcribe
DATABASE_URL=sqlite+aiosqlite:///./jaxora.db
JWT_SECRET=PASTE_GENERATED_SECRET_HERE
ADMIN_EMAILS=PASTE_YOUR_EMAIL_HERE
CORS_ORIGINS=https://jaxora-frontend.onrender.com
FRONTEND_URL=https://jaxora-frontend.onrender.com
DEFAULT_LANGUAGE=ps
COOKIE_SECURE=true
COOKIE_SAMESITE=lax
LOG_FORMAT=json
```
For permanent data replace `DATABASE_URL` with your Neon PostgreSQL URL
pasted exactly as given (`postgresql://...` is converted automatically).
Generate `JWT_SECRET` in Termux:
`python -c "import secrets; print(secrets.token_urlsafe(48))"` —
paste only into Render, never chat/GitHub. Do NOT set `PORT`,
`API_HOST`, or `API_PORT` (Render sets `PORT`; the app binds 0.0.0.0).

Optional (each feature stays honestly off until set):
```
TAVILY_API_KEY=
INTEGRATION_ENCRYPTION_KEY=PASTE_GENERATED_FERNET_KEY_HERE
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_REDIRECT_URI=https://jaxora-ai.onrender.com/api/v1/integrations/google/callback
GOOGLE_LOGIN_REDIRECT_URI=https://jaxora-ai.onrender.com/api/v1/auth/google/callback
WHATSAPP_ACCESS_TOKEN=
WHATSAPP_PHONE_NUMBER_ID=
WHATSAPP_VERIFY_TOKEN=
WHATSAPP_APP_SECRET=
WHATSAPP_AUTO_REPLY=false
STRIPE_SECRET_KEY=
STRIPE_WEBHOOK_SECRET=
STRIPE_PRICE_PRO=
STRIPE_PRICE_BUSINESS=
STRIPE_PRICE_ENTERPRISE=
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=
REQUIRE_EMAIL_VERIFICATION=false
REDIS_URL=
CELERY_BROKER_URL=
SENTRY_DSN=
PGVECTOR_ENABLED=false
```
Notes: `REDIS_URL` can point at Upstash/Render Redis for shared rate
limiting. `PGVECTOR_ENABLED=true` only with PostgreSQL+pgvector and
after running the migration with it set — leave `false` on Neon free
unless you enabled the extension there. MFA needs
`INTEGRATION_ENCRYPTION_KEY` (generate:
`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`).

## Frontend environment variable

```
NEXT_PUBLIC_API_URL=https://jaxora-ai.onrender.com
```
No trailing slash. It is baked in at build time — changing it needs a
frontend redeploy.

## After deploy checks

- `https://jaxora-ai.onrender.com/health` → version `2.0.0`
- `https://jaxora-ai.onrender.com/health/deep` → database ok; optional
  services show configured/not_configured honestly
- Frontend loads, register/login works (cookie session), chat streams
- Telegram bot answers `/start`
- Logs: Render dashboard → service → Logs (JSON lines with request IDs)

## Update / rollback

Push to GitHub, then Manual Deploy on both services (or enable
auto-deploy). Rollback: Render → service → Deploys → roll back to the
previous deploy, or push the previous commit. Database: Neon keeps its
own backups on paid plans; export regularly from the dashboard
(Settings → Export my data) on free setups.
