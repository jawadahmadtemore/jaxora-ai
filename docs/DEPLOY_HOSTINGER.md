# JAXORA AI 2.0.0 — Deploy on a Hostinger VPS (production)

Full production stack with Docker: backend (Telegram bot + API),
Celery worker, Next.js frontend, PostgreSQL 16 + pgvector, Redis,
nginx reverse proxy with TLS. This is the always-on home after Render
testing. Everything below runs on the VPS over SSH; from an Android
phone you can use any SSH app, or Hostinger's browser terminal.

You need: a Hostinger VPS (2 GB RAM minimum recommended, Ubuntu 22.04/
24.04), a domain you control, and your keys (Telegram, OpenAI, JWT
secret). Optional: Google/WhatsApp/Stripe/SMTP/Sentry credentials.

## 1. Domain DNS

Create two A records pointing at the VPS IP:
```
app.example.com  ->  YOUR_VPS_IP
api.example.com  ->  YOUR_VPS_IP
```
(Replace example.com with your domain everywhere below.)

## 2. Server basics + firewall

```bash
ssh root@YOUR_VPS_IP
apt update && apt upgrade -y
apt install -y git curl ufw
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw enable
```
Do not open 8000/3000/5432/6379 — nginx is the only public entry.

## 3. Install Docker

```bash
curl -fsSL https://get.docker.com | sh
docker --version
docker compose version
```

## 4. Get the code

```bash
cd /opt
git clone https://github.com/YOUR_GITHUB_USERNAME/jaxora-ai.git
cd jaxora-ai
```
(Private repo: use a GitHub personal access token as the password, or
upload the release ZIP and unzip it here instead.)

## 5. Configure .env (every value separate)

```bash
cp .env.example .env
nano .env
```
Set at least:
```
TELEGRAM_BOT_TOKEN=PASTE_YOUR_BOT_TOKEN_HERE
ADMIN_IDS=PASTE_YOUR_TELEGRAM_ID_HERE
OPENAI_API_KEY=PASTE_YOUR_OPENAI_KEY_HERE
JWT_SECRET=PASTE_GENERATED_SECRET_HERE
ADMIN_EMAILS=PASTE_YOUR_EMAIL_HERE
POSTGRES_PASSWORD=PASTE_STRONG_DATABASE_PASSWORD_HERE
NEXT_PUBLIC_API_URL=https://api.example.com
CORS_ORIGINS=https://app.example.com
FRONTEND_URL=https://app.example.com
COOKIE_SECURE=true
COOKIE_SAMESITE=lax
DEFAULT_LANGUAGE=ps
LOG_FORMAT=json
```
Generate secrets on the server (never paste them in chat):
```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
python3 -c "import secrets; print(secrets.token_urlsafe(32))"   # POSTGRES_PASSWORD
```
Optional features (set only what you use; each stays honestly off
otherwise): `TAVILY_API_KEY`, `INTEGRATION_ENCRYPTION_KEY` (MFA +
Google tokens), `GOOGLE_CLIENT_ID/SECRET`,
`GOOGLE_REDIRECT_URI=https://api.example.com/api/v1/integrations/google/callback`,
`GOOGLE_LOGIN_REDIRECT_URI=https://api.example.com/api/v1/auth/google/callback`,
`WHATSAPP_*`, `STRIPE_*`, `SMTP_*` (+ `REQUIRE_EMAIL_VERIFICATION`),
`SENTRY_DSN`. `DATABASE_URL`, `REDIS_URL` and `CELERY_BROKER_URL` are
set by docker-compose.prod.yml — leave them empty in .env.
For pgvector search set `PGVECTOR_ENABLED=true` **before first start**
(so migration 0005 creates the vector column/index); default off uses
JSON cosine search, which is fine at personal scale.

## 6. nginx domains

Edit `deploy/nginx.prod.conf`: replace `app.example.com` and
`api.example.com` with your domains.

## 7. TLS certificates (Let's Encrypt)

First start without the 443 blocks if certificates do not exist yet:
comment out both `listen 443` server blocks in
`deploy/nginx.prod.conf`, deploy (step 8), then:
```bash
apt install -y certbot
certbot certonly --webroot -w /var/lib/docker/volumes/jaxora-ai_certbot_www/_data \
  -d app.example.com -d api.example.com
mkdir -p deploy/certs
cp /etc/letsencrypt/live/app.example.com/fullchain.pem deploy/certs/
cp /etc/letsencrypt/live/app.example.com/privkey.pem deploy/certs/
```
Then uncomment the 443 blocks and redeploy. Renewal (cron):
```bash
certbot renew --quiet && cp /etc/letsencrypt/live/app.example.com/*.pem deploy/certs/ \
  && docker compose -f docker-compose.prod.yml restart nginx
```
Alternative: put Cloudflare in front and use its TLS; still keep
`COOKIE_SECURE=true`.

## 8. Deploy

```bash
bash scripts/deploy_hostinger.sh
```
This pulls code, backs up the database, builds, runs migrations
(backend start command runs `alembic upgrade head`), starts all
services, and waits for `/health/deep`. Then check:
```bash
curl https://api.example.com/health
curl https://api.example.com/health/deep
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f backend worker
```
Open `https://app.example.com`, register with your `ADMIN_EMAILS`
address (admin), test chat/documents/agents, and message the Telegram
bot `/start`.

## 9. Backups

```bash
bash scripts/backup.sh            # -> backups/jaxora-postgres-*.sql.gz
crontab -e                        # daily 03:00 example:
0 3 * * * cd /opt/jaxora-ai && bash scripts/backup.sh >> backups/backup.log 2>&1
```
Rotation keeps the newest 14 (`BACKUP_KEEP`). Copy backups off the
server regularly. `.env` is not in backups — store it in a password
manager. Restore (overwrites data, asks first):
```bash
bash scripts/restore.sh backups/jaxora-postgres-YYYYMMDD-HHMMSS.sql.gz
```

## 10. Update / rollback

Update: push new code to GitHub, then on the VPS:
```bash
cd /opt/jaxora-ai
bash scripts/deploy_hostinger.sh
```
Rollback code: `git checkout <previous-commit>` then run the deploy
script again. Rollback data: restore the backup taken before the
update. Migrations are additive; downgrading the database schema is
`docker compose -f docker-compose.prod.yml exec backend alembic downgrade -1`
(only if a release note says it is safe).

## Troubleshooting

- `502` from nginx: backend/frontend still building or crashed —
  `docker compose -f docker-compose.prod.yml logs backend frontend`.
- Login works but session drops: check `CORS_ORIGINS` exactly matches
  the frontend origin and `COOKIE_SECURE=true` only behind HTTPS.
- Bot silent: `TELEGRAM_BOT_TOKEN`/`ADMIN_IDS` in .env, backend logs.
- Worker idle is normal; document uploads show `processing` briefly
  while the worker embeds them.
- Disk full: `docker system prune` (never `-a --volumes` — that would
  delete the database volume).
