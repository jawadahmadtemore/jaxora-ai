# JAXORA AI Frontend (V2 Stage 3, 2.0.0a3)

Next.js 15 (App Router) + React 19 + TypeScript + Tailwind CSS 3, in
`frontend/`. It talks to the existing backend `/api/v1` — no backend
changes were needed (CORS was already env-based). Telegram bot untouched.

## Pages

Public: `/` landing, `/features`, `/pricing` (quotas mirror backend
`QUOTA_*` defaults), `/docs` (usage + API overview), `/contact`
(mailto form — there is no contact backend yet, and the page says so),
`/privacy`, `/terms`, `/login`, `/register`.

Dashboard (login required): `/dashboard` streaming chat workspace
(SSE, markdown + code copy, conversation search/new/delete, model
selection from `/usage`, regenerate, export `.md`, document attach,
browser voice input where supported), `/dashboard/documents`
(upload/search/ask with citations), `/dashboard/agents` (8 agents,
run, history with steps, approvals), `/dashboard/memory`,
`/dashboard/tasks`, `/dashboard/settings` (profile, language, usage
vs quota, API keys shown once, data export, account deletion, plan
display — billing is not available yet and is labelled as such),
`/dashboard/admin` (role `admin` only; hidden from navigation and
route-guarded, backend also enforces 403: stats, users
suspend/activate/role/plan, feature flags, audit logs).

## Auth handling

Access token is kept in memory only. The refresh token is stored in
`localStorage`; on a 401 the client refreshes once (rotation) and
retries, and a failed refresh returns to login. See
`docs/SECURITY_V2.md` for the XSS tradeoff and the planned httpOnly
cookie hardening.

## Languages and theme

8 languages: en, ps, fa, ar, ur, es, fr, de. Full UI strings for
English, Pashto and Dari; Arabic, Urdu, Spanish, French and German are
partial (navigation/core actions) and fall back to English — completing
them is future work. RTL layout switches automatically for ps/fa/ar/ur.
Language is persisted locally and synced to the backend profile.
Dark/light theme toggle is persisted.

## Run locally

```bash
# backend (repo root)
python main.py --api-only            # http://127.0.0.1:8000
# frontend
cd frontend
cp .env.example .env.local           # NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
npm install
npm run dev                          # http://127.0.0.1:3000
```

Backend env for local web use: `JWT_SECRET` (required, else login
returns an honest 503), `ADMIN_EMAILS` (your email = admin role),
`CORS_ORIGINS=http://127.0.0.1:3000`.

## Deploy on Render (two free web services)

`render.yaml` now defines both services:

1. `jaxora-ai` — Python backend + Telegram bot (existing).
2. `jaxora-frontend` — Node, `rootDir: frontend`,
   build `npm install && npm run build`, start `npm start`.

Order matters because each needs the other's URL:

1. Deploy the backend; note its URL, e.g. `https://jaxora-ai.onrender.com`.
2. Create the frontend service with
   `NEXT_PUBLIC_API_URL=https://jaxora-ai.onrender.com` (no trailing slash).
   Note: `NEXT_PUBLIC_*` is baked in at build time — changing it needs a
   redeploy.
3. On the backend set `CORS_ORIGINS=https://jaxora-frontend.onrender.com`
   and Manual Deploy. Without this the browser blocks API calls.
4. Register on the frontend with the email in `ADMIN_EMAILS` to get the
   admin dashboard.

Free-tier reality: both services sleep after ~15 idle minutes; the
first page/API call can take a while to wake. SQLite on Render is
temporary — use Neon PostgreSQL `DATABASE_URL` for permanent data.

## Docker (Hostinger later)

`frontend/Dockerfile` builds the frontend; pass the public backend URL
at build time: `docker build --build-arg NEXT_PUBLIC_API_URL=https://api.example.com frontend/`.

## Tests

Gate for this stage: `npm run build` (includes TypeScript typecheck)
plus backend `pytest`. No frontend unit-test suite yet — adding one
(Vitest/Playwright) is Phase 11 work. Live Render deploy is untested.


## Stage 5 (2.0.0)

- Session: access token in memory only; refresh via httpOnly cookie
  (`credentials: "include"` on every API call). No refresh token in
  localStorage anymore.
- New pages: `/verify-email`, `/forgot-password`, `/reset-password`;
  Google login button on `/login` (shown only when the backend reports
  it configured via `/auth/providers`); MFA code field appears when the
  API signals `mfa_required`; Settings gains email-verification status
  + resend and the MFA setup/enable/disable section with recovery codes.
- Unit tests: `npm test` (Vitest) covers i18n fallback and the API
  client's refresh-cookie retry logic. CI also runs `npm run build`.
