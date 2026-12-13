#!/usr/bin/env bash
# JAXORA AI restore. Usage:
#   bash scripts/restore.sh backups/jaxora-postgres-YYYYMMDD-HHMMSS.sql.gz
#   bash scripts/restore.sh backups/jaxora-sqlite-YYYYMMDD-HHMMSS.db
# WARNING: this overwrites current data. Stop the app first.
set -euo pipefail
cd "$(dirname "$0")/.."
FILE="${1:-}"
if [ -z "$FILE" ] || [ ! -f "$FILE" ]; then
  echo "Usage: bash scripts/restore.sh <backup-file>" >&2
  exit 1
fi
read -r -p "Restore $FILE and OVERWRITE current data? Type yes: " ANSWER
[ "$ANSWER" = "yes" ] || { echo "Cancelled."; exit 0; }

case "$FILE" in
  *.sql.gz)
    echo "Restoring PostgreSQL from $FILE ..."
    docker compose -f docker-compose.prod.yml up -d postgres
    gunzip -c "$FILE" | docker compose -f docker-compose.prod.yml \
      exec -T postgres psql -U jaxora -d jaxora
    ;;
  *.db)
    echo "Restoring SQLite to ./jaxora.db ..."
    cp "$FILE" ./jaxora.db
    ;;
  *)
    echo "Unknown backup type: $FILE" >&2; exit 1 ;;
esac
echo "Restore done. Start the app and check /health/deep."
