#!/bin/bash
# Partie qui exige root. À lancer UNE fois :  sudo bash ~/camera/root-setup.sh
# Ne touche ni aux autres services de la machine, ni à leurs ports tailscale serve.
set -euo pipefail

echo "== 1. Rétroéclairage éteint en permanence (service camera-backlight-off)"
cat > /etc/systemd/system/camera-backlight-off.service <<'EOF'
[Unit]
Description=Eteint le retroeclairage de l'ecran (portable serveur camera)
After=multi-user.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'for b in /sys/class/backlight/*; do echo 0 > $b/brightness; [ -e $b/bl_power ] && echo 4 > $b/bl_power; done; setterm --blank force --term linux </dev/tty1 >/dev/tty1 2>/dev/null || true'
ExecStop=/bin/sh -c 'for b in /sys/class/backlight/*; do [ -e $b/bl_power ] && echo 0 > $b/bl_power; cat $b/max_brightness > $b/brightness; done'

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now camera-backlight-off.service
for b in /sys/class/backlight/*; do echo "$b: brightness=$(cat $b/brightness) bl_power=$(cat $b/bl_power 2>/dev/null)"; done

echo "== 2. Veille : vérification (déjà bloquée, rien à changer)"
systemctl is-enabled sleep.target suspend.target hibernate.target hybrid-sleep.target 2>&1 | paste -sd' ' || true   # « masked » = code retour non nul
grep -h HandleLidSwitch /etc/systemd/logind.conf.d/*.conf 2>/dev/null || true

echo "== 3. tailscale serve (nouveaux ports uniquement, HTTPS, tailnet seulement)"
tailscale serve --bg --https=8443 http://127.0.0.1:8765   # motionEye (réglages avancés)
tailscale serve --bg --https=8445 http://127.0.0.1:8766   # appli PWA « Caméra »
# ancien port ntfy (retiré du projet) : fermé s'il existe encore
if tailscale serve status 2>/dev/null | grep -q ':8444'; then tailscale serve --https=8444 off; fi
tailscale serve status

echo "== 4. Anti-blocage : watchdog matériel + redémarrage auto sur plantage noyau"
# Ubuntu met tous les pilotes watchdog en liste noire ; un chargement explicite reste possible.
WDT=""
if modprobe iTCO_wdt 2>/dev/null && sleep 2 && [ -e /dev/watchdog0 ]; then
  WDT=iTCO_wdt
elif modprobe softdog 2>/dev/null && sleep 2 && [ -e /dev/watchdog0 ]; then
  WDT=softdog
fi
if [ -n "$WDT" ]; then
  echo "$WDT" > /etc/modules-load.d/camera-watchdog.conf
  echo "pilote watchdog : $WDT ($(cat /sys/class/watchdog/watchdog0/identity 2>/dev/null))"
  mkdir -p /etc/systemd/system.conf.d
  cat > /etc/systemd/system.conf.d/camera-watchdog.conf <<'EOF'
# systemd « nourrit » le watchdog ; si le système se fige 30 s, le matériel redémarre la machine.
[Manager]
RuntimeWatchdogSec=30s
RebootWatchdogSec=2min
EOF
  systemctl daemon-reexec
else
  echo "ATTENTION : aucun watchdog disponible, seule la partie noyau est appliquée"
fi
cat > /etc/sysctl.d/90-camera-anti-blocage.conf <<'EOF'
# Redémarrage automatique 10 s après un plantage ou un blocage du noyau
kernel.panic = 10
kernel.panic_on_oops = 1
kernel.softlockup_panic = 1
kernel.hardlockup_panic = 1
EOF
sysctl -q -p /etc/sysctl.d/90-camera-anti-blocage.conf
systemctl show -p RuntimeWatchdogUSec -p RebootWatchdogUSec | paste -sd' '
sysctl kernel.panic kernel.panic_on_oops kernel.softlockup_panic kernel.hardlockup_panic | paste -sd' '
echo "Terminé."
