#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
target=$(realpath "$1")
project=${2:?Supply a new isolated Docker Compose project name}
if [[ "$project" == shiju || ! "$project" =~ ^shiju-restore-[a-z0-9-]+$ ]]; then
  echo 'Use an empty Compose project named shiju-restore-*' >&2; exit 2
fi
(cd "$target" && sha256sum -c SHA256SUMS)
compose=(docker compose -p "$project")
if [[ -f "$target/settings.env" ]]; then compose+=(--env-file "$target/settings.env"); fi
if [[ -n $("${compose[@]}" ps -aq) || -n $(docker volume ls -q --filter "label=com.docker.compose.project=$project") ]]; then
  echo 'The restore project already exists. Choose a new project name.' >&2; exit 2
fi
"${compose[@]}" up -d --wait db redis
"${compose[@]}" exec -T db sh -c 'pg_restore -e --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$target/database.dump"
"${compose[@]}" run -T --rm --no-deps web tar -C /data/private -xzf - < "$target/private.tar.gz"
"${compose[@]}" run -T --rm --no-deps web python manage.py verify_restore
