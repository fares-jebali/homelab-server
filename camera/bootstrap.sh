#!/bin/bash
# Installation (sans root) : génère les secrets, construit et démarre la pile,
# puis configure la caméra. Relançable sans risque.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p motioneye/etc media state

if [ ! -f .env ]; then
  umask 077
  gen() { tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"; }
  # nom MagicDNS de la machine sur le tailnet (ex. machine.tailXXXX.ts.net)
  host=$(tailscale status --json 2>/dev/null | grep -m1 '"DNSName"' | sed 's/.*"DNSName": *"\([^"]*\)\.".*/\1/')
  [ -n "$host" ] || { echo "Tailscale introuvable : impossible de déterminer le nom de la machine"; exit 1; }
  cat > .env <<EOF
# Secrets du projet camera — NE PAS COMMITER
CAM_USER=${USER:-admin}
CAM_PASS=$(gen 20)
CAM_VIEWER_PASS=$(gen 20)
CAMERA_URL=https://$host:8443/
SWITCH_URL=https://$host:8445/
HOOK_TOKEN=$(gen 40)
TZ=${TZ:-Etc/UTC}
EOF
  chmod 600 .env
fi
grep -q '^HOOK_TOKEN=' .env || echo "HOOK_TOKEN=$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 40)" >> .env

docker compose up -d --build

# --- motionEye (API motion joignable par control sur le réseau interne)
nt() { docker compose exec -T "$@"; }
for i in $(seq 1 30); do nt motioneye test -f /etc/motioneye/motioneye.conf 2>/dev/null && break; sleep 1; done
nt motioneye sed -i 's/^motion_control_localhost true/motion_control_localhost false/' /etc/motioneye/motioneye.conf
nt motioneye python3 /setup/configure_camera.py
docker compose restart motioneye control

# --- watchdog de motion : crontab de l'utilisateur, toutes les 5 min (remplace l'ancienne ligne)
line="*/5 * * * * /bin/sh $PWD/scripts/watchdog.sh >/dev/null 2>&1"
{ crontab -l 2>/dev/null | grep -v 'scripts/watchdog.sh'; echo "$line"; } | crontab -
echo "Installation terminée. Partie root : sudo bash root-setup.sh"
