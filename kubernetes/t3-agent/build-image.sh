#!/usr/bin/env bash
# Run on kilo as the normal login user. Never give the build a host or cluster socket.
set -euo pipefail
cd "$(dirname "$0")"
if [[ $# -gt 1 || ( $# == 1 && $1 != --import ) ]]; then
  echo "Usage: $0 [--import]" >&2
  exit 2
fi
[[ $(hostname -s) == kilo && $EUID != 0 && $(uname -m) == x86_64 ]]
if [[ ! -f /etc/containers/policy.json && -f $HOME/.local/state/t3-agent/containers/policy.json ]]; then
  export XDG_CONFIG_HOME="$HOME/.local/state/t3-agent"
fi
[[ $(podman info --format '{{.Host.Security.Rootless}}') == true ]]
profile=$(sudo -n readlink -e /var/lib/kubelet/seccomp/t3-agent.json)
[[ $profile == /nix/store/*-t3-agent-seccomp.json && -r $profile ]]

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/context"
cp Containerfile package.json package-lock.json "$work/context/"
podman build --pull=missing --layers --iidfile "$work/id" "$work/context"
id=$(<"$work/id")
id=${id#sha256:}
[[ $id =~ ^[a-f0-9]{64}$ ]]
image="localhost/t3-agent:$id"

# The real home will be a PVC. Nothing essential may depend on files baked into it.
podman run --rm -i --pull=never --network=none --shm-size=1g \
  --tmpfs /home/agent:rw,mode=1777 --tmpfs /tmp:rw,mode=1777 \
  --security-opt "seccomp=$profile" "$id" /bin/bash -se < smoke-image.sh
podman tag "$id" "$image"

if [[ ${1:-} == --import ]]; then
  podman save --format oci-archive -o "$work/image.tar" "$image"
  sudo -n k3s ctr images import "$work/image.tar"
  sudo -n k3s crictl inspecti "$image" | jq -e --arg id "sha256:$id" --arg tag "$image" \
    '.status.id == $id and (.status.repoTags | index($tag) != null)' >/dev/null
fi
printf '%s\n' "$image"
