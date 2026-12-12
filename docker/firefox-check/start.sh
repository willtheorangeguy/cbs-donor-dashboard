#!/bin/sh
set -eu
umask 077
password=$(openssl rand -hex 4)
authfile=$(mktemp)
x11vnc -storepasswd "$password" "$authfile" >/dev/null 2>&1
if [ "${DONOR_CAPTURE:-}" = 1 ]; then
    printf '%s\n' "$password" > /tmp/viewer-password
else
    printf 'Temporary viewer password: %s\n' "$password"
fi
unset password
x11vnc -localhost -rfbport 5900 -rfbauth "$authfile" -forever -display "$DISPLAY" >/dev/null 2>&1 &
websockify --web=/usr/share/novnc 6080 127.0.0.1:5900 &
if [ "${DONOR_CAPTURE:-}" = 1 ]; then
    python3 -u /opt/capture/capture.py &
    exec firefox-esr --no-remote --profile /home/donor/profile http://127.0.0.1:8090/ https://myaccount.blood.ca/en/dashboard
fi
if [ "${DONOR_PERSISTENT_PROFILE:-}" = 1 ]; then
    socat TCP4-LISTEN:8080,bind=127.0.0.1,reuseaddr,fork TCP:web:8000 &
    exec firefox-esr --no-remote --profile /home/donor/profile https://myaccount.blood.ca/en/dashboard
fi
exec firefox-esr --no-remote --private-window https://myaccount.blood.ca/en/dashboard
