#!/bin/sh
# Nettoyage des enregistrements : âge max RETENTION_DAYS, taille max MAX_GB.
set -u
DIR=/media
RETENTION_DAYS=${RETENTION_DAYS:-7}
MAX_GB=${MAX_GB:-10}
INTERVAL_SECONDS=${INTERVAL_SECONDS:-3600}

clean() {
  # 1) âge : -mmin plutôt que -mtime pour une limite exacte
  find "$DIR" -mindepth 2 -type f \( -name '*.jpg' -o -name '*.mp4' -o -name '*.mkv' -o -name '*.avi' -o -name '*.thumb' \) \
       -mmin +$((RETENTION_DAYS * 1440)) -print -delete | sed 's/^/[janitor] age: supprime /'
  # 2) plafond : supprime les plus anciens tant que la taille dépasse MAX_GB
  max_kb=$((${MAX_MB:-$((MAX_GB * 1024))} * 1024))   # MAX_MB prioritaire (tests)
  while :; do
    used_kb=$(du -sk "$DIR" | cut -f1)
    [ "$used_kb" -le "$max_kb" ] && break
    oldest=$(find "$DIR" -mindepth 2 -type f ! -name '.*' -exec stat -c '%Y %n' {} + | sort -n | head -1 | cut -d' ' -f2-)
    [ -z "$oldest" ] && break
    echo "[janitor] plafond ${MAX_GB}G: supprime $oldest"
    rm -f "$oldest" "$oldest.thumb"
  done
  find "$DIR" -mindepth 2 -type d -empty -delete
}

trap 'exit 0' TERM INT   # PID 1 : sans trap, SIGTERM serait ignoré
echo "[janitor] démarré : rétention ${RETENTION_DAYS} j, plafond ${MAX_GB} Go, toutes les ${INTERVAL_SECONDS} s"
while :; do
  clean
  [ "${RUN_ONCE:-0}" = 1 ] && exit 0
  sleep "$INTERVAL_SECONDS" & wait $!
done
