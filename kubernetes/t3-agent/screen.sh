#!/usr/bin/env bash
# No PVC in this container. Only the X socket and its cookie are shared.
set -euo pipefail
umask 077
mkdir -p "$HOME"
# A container restart (as opposed to a pod replacement) keeps emptyDirs.
rm -f /tmp/.X99-lock /tmp/.X11-unix/X99 "$XAUTHORITY"
: > "$XAUTHORITY"
xauth -f "$XAUTHORITY" add "$DISPLAY" . "$(mcookie)"
Xvfb "$DISPLAY" -screen 0 1440x900x24 -nolisten tcp -noreset -auth "$XAUTHORITY" &
for _ in {1..100}; do
  if xdpyinfo >/dev/null 2>&1; then break; fi
  sleep 0.1
done
xdpyinfo >/dev/null
openbox --sm-disable &
# LibVNCServer can otherwise open a second socket on [::1]:5900.
x11vnc -display "$DISPLAY" -auth "$XAUTHORITY" -rfbport 5999 -listen "${POD_IP:?}" -no6 -noipv6 -rfbportv6 0 \
  -passwdfile /run/vnc/password -forever -noremote -nolookup -quiet &
# Restart the sidecar if any of the three required processes stops.
wait -n
exit 1
