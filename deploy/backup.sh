#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
target=${1:-backups/$(date -u +%Y%m%dT%H%M%SZ)}
if [[ -e "$target" ]]; then echo "Backup path already exists" >&2; exit 1; fi
mkdir -p "$target"
chmod 700 "$target"
docker compose stop web worker scheduler
trap 'docker compose start worker scheduler web' EXIT
docker compose exec -T db sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$target/database.dump"
docker compose run -T --rm --no-deps web tar -C /data/private -czf - . > "$target/private.tar.gz"
if [[ -f .env ]]; then install -m 600 .env "$target/settings.env"; fi
(cd "$target" && sha256sum database.dump private.tar.gz > SHA256SUMS)
echo "Saved $target"
