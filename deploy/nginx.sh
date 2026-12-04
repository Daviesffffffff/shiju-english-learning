#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mode=${1:-bootstrap}
ip=$(python3 deploy/public_ip.py)
max_mb=$(python3 deploy/public_ip.py --upload-size)
root=/var/www/shiju-acme
name=/etc/nginx/sites-available/shiju
enabled=/etc/nginx/sites-enabled/shiju
install -d -m 755 "$root/.well-known/acme-challenge"
temp=$(mktemp)
trap 'rm -f "$temp"' EXIT
case "$mode" in
bootstrap)
  cat > "$temp" <<EOF
server {
    listen 80;
    server_name $ip;
    server_tokens off;
    location ^~ /.well-known/acme-challenge/ { root $root; try_files \$uri =404; }
    location / { return 404; }
}
EOF
  ;;
https)
  test -r /etc/letsencrypt/live/shiju-ip/fullchain.pem
  test -r /etc/letsencrypt/live/shiju-ip/privkey.pem
  openssl x509 -in /etc/letsencrypt/live/shiju-ip/fullchain.pem -noout -checkip "$ip"
  openssl verify -verify_ip "$ip" -untrusted /etc/letsencrypt/live/shiju-ip/chain.pem /etc/letsencrypt/live/shiju-ip/cert.pem
  cat > "$temp" <<EOF
server {
    listen 80;
    server_name $ip;
    server_tokens off;
    location ^~ /.well-known/acme-challenge/ { root $root; try_files \$uri =404; }
    location / { return 308 https://$ip\$request_uri; }
}
server {
    listen 443 ssl default_server;
    server_name $ip;
    server_tokens off;
    ssl_certificate /etc/letsencrypt/live/shiju-ip/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/shiju-ip/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    client_max_body_size ${max_mb}m;
    location /login/ {
        limit_req zone=shiju_login burst=10 nodelay;
        limit_req_status 429;
        include /etc/nginx/shiju-proxy.conf;
    }
    location / { include /etc/nginx/shiju-proxy.conf; }
}
EOF
  install -m 644 deploy/shiju-proxy.conf /etc/nginx/shiju-proxy.conf
  install -m 644 deploy/shiju-limit.conf /etc/nginx/conf.d/shiju-limit.conf
  ;;
*) echo 'Usage: sudo bash deploy/nginx.sh bootstrap|https' >&2; exit 2 ;;
esac
had_config=0
saved=$(mktemp)
trap 'rm -f "$temp" "$saved"' EXIT
if [[ -f "$name" ]]; then cp "$name" "$saved"; had_config=1; fi
install -m 644 "$temp" "$name"
ln -sfn "$name" "$enabled"
if ! nginx -t; then
  if (( had_config )); then install -m 644 "$saved" "$name"; else rm -f "$enabled" "$name"; fi
  exit 1
fi
systemctl reload nginx
