#!/bin/sh
# Surveillance de motion, lancée toutes les 5 min par la crontab de l'utilisateur (sans root).
# Installée par bootstrap.sh. Redémarre le conteneur motioneye si :
#   - l'API de motion ne répond pas deux fois de suite (panne franche) ;
#   - le compteur de processus du conteneur dépasse 75 % de pids_limit : le noyau garde
#     comptés des processus déjà terminés, et à 100 % plus rien ne peut démarrer
#     (« caméra injoignable ») ;
#   - la mémoire de motion (hors cache disque) dépasse 85 % de mem_limit (fuite mémoire).
# Les deux derniers cas sont préventifs : on attend qu'aucune vidéo ne soit en cours d'écriture.
# Un conteneur arrêté volontairement (docker compose stop) n'est jamais relancé.
set -u
cd "$(dirname "$0")/.." || exit 1
NAME=camera-motioneye-1
FAILS=.watchdog-fails
LOG=watchdog.log
PIDS_PCT=75
MEM_PCT=85

exec 9>.watchdog.lock
flock -n 9 || exit 0

log() {
  echo "$(date '+%F %T') $*" >> "$LOG"
  tail -n 500 "$LOG" > "$LOG.tmp" && mv -f "$LOG.tmp" "$LOG"
}

restart() {
  log "redémarrage de motioneye : $1"
  timeout 120 docker compose restart motioneye >> "$LOG" 2>&1 || log "échec du redémarrage"
  rm -f "$FAILS"
}

[ "$(timeout 20 docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null)" = "true" ] || exit 0

# 1. l'API de motion répond-elle ? (depuis l'hôte : rien à lancer dans le conteneur)
ip=$(timeout 20 docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$NAME" | cut -d' ' -f1)
if [ -n "$ip" ] && curl -fsS -m 10 -o /dev/null "http://$ip:7999/1/detection/status" 2>/dev/null; then
  rm -f "$FAILS"
else
  n=$(( $(cat "$FAILS" 2>/dev/null || echo 0) + 1 ))
  echo "$n" > "$FAILS"
  log "motion ne répond pas ($n/2)"
  [ "$n" -ge 2 ] && { restart "API motion injoignable"; exit 0; }
fi

# 2. et 3. compteurs du cgroup du conteneur
cg=/sys/fs/cgroup/system.slice/docker-$(timeout 20 docker inspect -f '{{.Id}}' "$NAME").scope
[ -d "$cg" ] || exit 0
reason=""
pids=$(cat "$cg/pids.current"); pmax=$(cat "$cg/pids.max")
if [ "$pmax" != "max" ] && [ $((pids * 100)) -ge $((pmax * PIDS_PCT)) ]; then
  reason="processus $pids/$pmax"
fi
mmax=$(cat "$cg/memory.max")
if [ "$mmax" != "max" ]; then
  anon=$(awk '$1 == "anon" {print $2}' "$cg/memory.stat")
  swap=$(cat "$cg/memory.swap.current" 2>/dev/null || echo 0)
  used=$((anon + swap))
  [ $((used / 1048576 * 100)) -ge $((mmax / 1048576 * MEM_PCT)) ] && reason="${reason:+$reason, }mémoire $((used >> 20))/$((mmax >> 20)) Mo"
fi
[ -n "$reason" ] || exit 0

if [ -n "$(find media -name '*.mp4' -mmin -1 2>/dev/null | head -1)" ]; then
  log "redémarrage préventif reporté (vidéo en cours) : $reason"
  exit 0
fi
restart "$reason"
