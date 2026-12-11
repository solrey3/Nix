#!/usr/bin/env bash
# Copy only this agent's key from a read-only Secret to a private, memory-backed dir.
set -euo pipefail
umask 077
source=/run/secrets/pi-agent-ssh/id_ed25519
if [[ ! -r "$source" ]]; then
  printf 'Dedicated Tango SSH Secret is required; no fleet-key fallback\n' >&2
  exit 2
fi
mkdir -p /run/pi-agent-ssh/private
chmod 700 /run/pi-agent-ssh/private
key=$(mktemp /run/pi-agent-ssh/private/.key.XXXXXX)
trap 'rm -f "$key"' EXIT
install -m 0600 "$source" "$key"
if ! ssh-keygen -y -P '' -f "$key" >/dev/null 2>&1; then
  printf 'Dedicated Tango SSH key is invalid; details suppressed\n' >&2
  exit 2
fi
mv "$key" /run/pi-agent-ssh/private/id_ed25519
