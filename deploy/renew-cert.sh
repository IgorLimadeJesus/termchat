#!/bin/sh
set -eu
[ "${RENEWED_LINEAGE:-}" = "/etc/letsencrypt/live/chat.rittech.com.br" ] || exit 0
install -m 600 -o apiuser -g apiuser "$RENEWED_LINEAGE/fullchain.pem" /home/apiuser/.local/share/termchat/fullchain.pem
install -m 600 -o apiuser -g apiuser "$RENEWED_LINEAGE/privkey.pem" /home/apiuser/.local/share/termchat/privkey.pem
systemctl restart termchat.service
