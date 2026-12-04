#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
checkout=$(pwd -P)
install -d /etc/letsencrypt/renewal-hooks/deploy
install -m 755 deploy/renew-hook.sh /etc/letsencrypt/renewal-hooks/deploy/shiju-reload
cat >/etc/systemd/system/shiju-certificate.service <<EOF
[Unit]
Description=Check the publicly served Shiju TLS certificate
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
WorkingDirectory="$checkout"
ExecStart=/usr/bin/bash "$checkout/deploy/cert-check.sh"
EOF
cat >/etc/systemd/system/shiju-certificate.timer <<'EOF'
[Unit]
Description=Check Shiju TLS certificate every six hours

[Timer]
OnCalendar=*-*-* 00,06,12,18:15:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now shiju-certificate.timer
