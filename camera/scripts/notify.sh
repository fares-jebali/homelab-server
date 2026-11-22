#!/bin/sh
# Appelé par motion au début de chaque événement de mouvement (on_event_start).
# Envoie la photo du moment à l'appli (service control), qui envoie la notification
# push chiffrée aux appareils abonnés.
set -u
. /config/camera.env

STATE_FILE=/state/armed                   # écrit par le service control
COOLDOWN=60                                # secondes min. entre deux notifications
STAMP=/tmp/.last_notify

[ "$(cat "$STATE_FILE" 2>/dev/null || echo on)" = "off" ] && exit 0

now=$(date +%s)
last=$(cat "$STAMP" 2>/dev/null || echo 0)
[ $((now - last)) -lt $COOLDOWN ] && exit 0
echo "$now" > "$STAMP"

(
  sleep 1
  img=/tmp/notify.jpg
  # image courante depuis le flux local de motion (non exposé hors du réseau interne)
  curl -fsS -m 5 -o "$img" "http://127.0.0.1:8081/current" || : > "$img"
  curl -fsS -m 20 -o /dev/null -H "X-Hook-Token: ${HOOK_TOKEN:-}" -H "Content-Type: image/jpeg" \
    --data-binary @"$img" "http://control:8766/internal/motion"
  rm -f "$img"
) >/dev/null 2>&1 &
exit 0
