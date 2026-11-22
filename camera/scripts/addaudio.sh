#!/bin/sh
# Ajoute le son du micro à une vidéo terminée.
# Appelé par motion à la fin de chaque vidéo (et de chaque photo, ignorée) avec le chemin %f.
f="$1"
case "$f" in *.mp4) ;; *) exit 0 ;; esac
(
  sleep 8                                   # laisse le dernier segment audio (5 s) se fermer
  [ -f "$f" ] || exit 0
  name=$(basename "$f" .mp4); day=$(basename "$(dirname "$f")")
  start=$(date -d "$day $(echo "$name" | tr - :)" +%s 2>/dev/null) || { echo "nom inattendu: $f"; exit 0; }
  dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$f")
  [ -n "$dur" ] || exit 0
  end=$((start + ${dur%.*} + 2))
  list=""; first=""
  for s in /audio/*.aac; do
    [ -f "$s" ] || continue
    e=$(basename "$s" .aac)
    [ "$e" -ge $((start - 6)) ] && [ "$e" -le "$end" ] || continue
    [ -z "$first" ] && first=$e
    list="${list:+$list|}$s"
  done
  [ -n "$list" ] || { echo "$(date '+%F %T') pas d'audio pour $f"; exit 0; }
  if [ "$first" -le "$start" ]; then ss="-ss $((start - first))"; it=""; else ss=""; it="-itsoffset $((first - start))"; fi
  tmp="$(dirname "$f")/.$name.audio.mp4"
  # shellcheck disable=SC2086
  if ffmpeg -nostdin -loglevel error -y -i "$f" $ss $it -i "concat:$list" -t "$dur" \
       -map 0:v:0 -map 1:a:0 -c:v copy -c:a aac -b:a 48k -movflags +faststart "$tmp"; then
    mv -f "$tmp" "$f" && echo "$(date '+%F %T') son ajouté: $f"
  else
    rm -f "$tmp"; echo "$(date '+%F %T') échec ajout son: $f"
  fi
) >>/tmp/addaudio.log 2>&1 &
exit 0
