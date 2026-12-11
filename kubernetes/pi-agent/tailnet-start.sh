#!/usr/bin/env bash
# Non-root sidecar lifecycle. No host sockets/TUN, no Kubernetes API, no key in argv.
set -euo pipefail
umask 077
socket=/run/tailscale/socket/tailscaled.sock
mkdir -p /data/tailscale /run/tailscale/socket
chmod 700 /data/tailscale /run/tailscale/socket
log=$(mktemp /tmp/pi-agent-tailnet.XXXXXX)
daemon=""
# Invoked indirectly by the EXIT trap below.
# shellcheck disable=SC2329
cleanup() {
  if [[ -n "$daemon" ]]; then kill -TERM "$daemon" 2>/dev/null || true; wait "$daemon" 2>/dev/null || true; fi
  rm -f "$log"
}
trap cleanup EXIT
trap 'exit 0' TERM INT
tailscaled --tun=userspace-networking --state=/data/tailscale/tailscaled.state \
  --socket="$socket" --port=0 >/dev/null 2>&1 &
daemon=$!
last_state=""
hardened=false
while kill -0 "$daemon" 2>/dev/null; do
  status=$(tailscale --socket="$socket" status --json 2>/dev/null || true)
  state=$(jq -r '.BackendState // "Starting"' <<<"$status" 2>/dev/null || printf Starting)
  if [[ "$state" != "$last_state" ]]; then
    # Do not print arbitrary backend text, URLs, tags, or credential-bearing errors.
    case "$state" in
      Running|NeedsLogin|NeedsMachineAuth|Starting|Stopped|NoState)
        printf 'tailnet state=%s\n' "$state" ;;
      *) printf 'tailnet state=pending\n' ;;
    esac
    last_state="$state"
  fi
  case "$state" in
    Running)
      if [[ "$hardened" == false ]]; then
        if ! timeout 20 tailscale --socket="$socket" set --accept-dns=false \
          --accept-routes=false --shields-up=true --ssh=false >"$log" 2>&1; then
          printf 'tailnet preference hardening failed; details suppressed\n' >&2
          exit 2
        fi
        hardened=true
      fi
      if ! jq -e '(.Self.Tags // [] | sort) == ["tag:pi-agent"]' <<<"$status" >/dev/null; then
        printf 'tailnet configuration rejected: expected only tag:pi-agent\n' >&2
        exit 2
      fi
      ;;
    NeedsLogin|Stopped)
      options=(--hostname=pi-agent --advertise-tags=tag:pi-agent --accept-dns=false
        --accept-routes=false --shields-up=true --ssh=false --timeout=20s)
      if [[ "$state" == NeedsLogin ]] || ! jq -e '(.TailscaleIPs // [] | length) > 0' \
        <<<"$status" >/dev/null; then
        if [[ ! -r /run/secrets/pi-agent-tailnet/auth-key ]]; then
          sleep 10
          continue
        fi
        options+=(--auth-key=file:/run/secrets/pi-agent-tailnet/auth-key)
      fi
      # Output is private/ephemeral and is never emitted into container logs.
      if ! timeout 30 tailscale --socket="$socket" up "${options[@]}" >"$log" 2>&1; then
        printf 'tailnet initialization pending; credential/control-plane details suppressed\n' >&2
        sleep 10
      fi
      ;;
  esac
  sleep 5
done
printf 'tailnet daemon exited; private diagnostic output suppressed\n' >&2
exit 1
