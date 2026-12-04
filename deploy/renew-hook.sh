#!/bin/sh
set -eu
case "$RENEWED_LINEAGE" in
  /etc/letsencrypt/live/shiju-ip)
    nginx -t
    systemctl reload nginx
    ;;
esac
