#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
ip=$(python3 deploy/public_ip.py)
cert=$(mktemp)
trap 'rm -f "$cert"' EXIT
if timeout 15 openssl s_client -connect "$ip:443" -verify_return_error -verify_ip "$ip" -showcerts </dev/null >"$cert" &&
    openssl x509 -in "$cert" -noout -dates -checkend 172800; then
  exit 0
fi
echo '拾句 HTTPS 证书不可用或将在 48 小时内到期。请检查 certbot 续期日志。' >&2
docker compose run --rm --no-deps web python manage.py ops_alert certificate || true
exit 1
