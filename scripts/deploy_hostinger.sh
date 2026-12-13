#!/usr/bin/env bash
# JAXORA AI — deploy/update on a Hostinger VPS (or any Docker host).
# Run from the project folder on the VPS:  bash scripts/deploy_hostinger.sh
# First-time setup (Docker, domain, certificates): docs/DEPLOY_HOSTINGER.md
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  echo "ERROR: .env not found. Copy .env.example to .env and fill it first" >&2
  echo "(see docs/DEPLOY_HOSTINGER.md for every value)." >&2
  exit 1
fi
command -v docker >/dev/null || { echo "ERROR: docker not installed" >&2; exit 1; }

echo "== Pulling latest code (if this is a git checkout) =="
if [ -d .git ]; then git pull --ff-only || echo "git pull skipped/failed; continuing with local files"; fi

echo "== Backing up current database (best effort) =="
bash scripts/backup.sh ./backups || echo "backup skipped (first deploy?)"

echo "== Building and starting production stack =="
docker compose -f docker-compose.prod.yml up -d --build

echo "== Waiting for backend health =="
for i in $(seq 1 30); do
  if docker compose -f docker-compose.prod.yml exec -T backend \
      python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health/deep', timeout=5).read().decode())" 2>/dev/null; then
    echo "Backend is up."
    break
  fi
  sleep 5
  if [ "$i" = "30" ]; then
    echo "Backend did not become healthy. Logs:" >&2
    docker compose -f docker-compose.prod.yml logs --tail=50 backend >&2
    exit 1
  fi
done

docker compose -f docker-compose.prod.yml ps
echo "Deploy done. Check https://YOUR-APP-DOMAIN and /health/deep on the API domain."
echo "Rollback: git checkout <previous-commit> && bash scripts/deploy_hostinger.sh"
echo "Data rollback: bash scripts/restore.sh backups/<file>"
