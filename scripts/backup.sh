#!/usr/bin/env bash
# JAXORA AI backup: PostgreSQL (docker compose prod) or SQLite file,
# plus .env copy reminder. Usage: bash scripts/backup.sh [backup-dir]
set -euo pipefail
cd "$(dirname "$0")/.."
BACKUP_DIR="${1:-./backups}"
KEEP="${BACKUP_KEEP:-14}"
mkdir -p "$BACKUP_DIR"
STAMP="$(date +%Y%m%d-%H%M%S)"

if docker compose -f docker-compose.prod.yml ps postgres 2>/dev/null | grep -q "Up\|running"; then
  OUT="$BACKUP_DIR/jaxora-postgres-$STAMP.sql.gz"
  echo "Backing up PostgreSQL -> $OUT"
  docker compose -f docker-compose.prod.yml exec -T postgres \
    pg_dump -U jaxora -d jaxora | gzip > "$OUT"
elif [ -f ./jaxora.db ]; then
  OUT="$BACKUP_DIR/jaxora-sqlite-$STAMP.db"
  echo "Backing up SQLite -> $OUT"
  cp ./jaxora.db "$OUT"
else
  echo "ERROR: no running postgres container and no ./jaxora.db found." >&2
  exit 1
fi

# Rotation: keep newest $KEEP backups of each kind.
for pattern in "jaxora-postgres-*.sql.gz" "jaxora-sqlite-*.db"; do
  # shellcheck disable=SC2012
  ls -1t "$BACKUP_DIR"/$pattern 2>/dev/null | tail -n +$((KEEP + 1)) | \
    while read -r old; do rm -f "$old"; echo "rotated out: $old"; done
done
echo "Done. NOTE: .env is NOT backed up here (it holds secrets)."
echo "Store a copy of .env in your password manager / safe place."
ls -lh "$BACKUP_DIR" | tail -5
