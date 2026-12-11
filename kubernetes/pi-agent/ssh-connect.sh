#!/usr/bin/env bash
# SSH ProxyCommand. Only Tango and Juliet TCP 22; the tailnet grant is the network boundary.
set -euo pipefail
if [[ $# != 2 || "$2" != 22 ]] || [[ "$1" != 100.116.183.4 && "$1" != 100.104.127.127 ]]; then
  printf 'Only Tango and Juliet TCP 22 are configured for direct SSH\n' >&2
  exit 2
fi
socket=/run/tailscale/socket/tailscaled.sock
status=$(tailscale --socket="$socket" status --json 2>/dev/null) || {
  printf 'Agent Tailscale identity is not ready\n' >&2
  exit 1
}
if ! jq -e '.BackendState == "Running" and ((.Self.Tags // [] | sort) == ["tag:pi-agent"])' \
  <<<"$status" >/dev/null; then
  printf 'Agent requires its dedicated tag:pi-agent identity\n' >&2
  exit 1
fi
exec tailscale --socket="$socket" nc "$1" "$2"
