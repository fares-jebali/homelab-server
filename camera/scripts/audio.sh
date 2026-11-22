#!/bin/sh
# Capture du micro dans un tampon en RAM (volume tmpfs /audio) : segments AAC de 5 s
# nommés par leur heure de début (epoch). On garde 15 min, jamais écrit sur disque.
# Micro COUPÉ quand la caméra est désarmée.
set -u
DEV=${MIC_DEVICE:-plughw:0,0}
PID=""

stop() { [ -n "$PID" ] && kill "$PID" 2>/dev/null; wait "$PID" 2>/dev/null; PID=""; }
trap 'stop; exit 0' TERM INT

amixer -c0 -q sset Capture "${MIC_CAPTURE:-75%}" cap || echo "[audio] réglage Capture impossible"
amixer -c0 -q sset 'Internal Mic Boost' "${MIC_BOOST:-1}" 2>/dev/null || true
mkdir -p /audio
echo "[audio] démarré (périphérique $DEV)"

while :; do
  state=$(cat /state/armed 2>/dev/null || echo on)
  running=0; [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null && running=1
  if [ "$state" = "on" ] && [ $running = 0 ]; then
    ffmpeg -nostdin -loglevel error -f alsa -channels 1 -sample_rate 16000 -i "$DEV" \
      -c:a aac -b:a 32k -f segment -segment_time 5 -segment_format adts -strftime 1 "/audio/%s.aac" &
    PID=$!
    echo "[audio] micro actif (armé)"
  elif [ "$state" = "off" ] && [ $running = 1 ]; then
    stop; rm -f /audio/*.aac
    echo "[audio] micro coupé (désarmé), tampon vidé"
  fi
  find /audio -name '*.aac' -mmin +15 -delete 2>/dev/null
  sleep 3 & wait $!
done
