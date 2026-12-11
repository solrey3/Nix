#!/usr/bin/env bash
# Local state only; no external probe and never a liveness-triggered agent restart.
set -euo pipefail
tailscale --socket=/run/tailscale/socket/tailscaled.sock status --json 2>/dev/null \
  | jq -e '.BackendState == "Running" and ((.Self.Tags // [] | sort) == ["tag:pi-agent"])' >/dev/null
