#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$HOME/projects"
(
  while sleep 1h; do
    /opt/workspace/cli.sh update || :
  done
) &
# --lan accepts the private proxy IP. An explicit --host disables that check.
# The foreground server prints a pairing URL. Never send it to Kubernetes logs.
exec t3 serve --lan --port 3773 --base-dir "$HOME/.t3" >/dev/null 2>&1
