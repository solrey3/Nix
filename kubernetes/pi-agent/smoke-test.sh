#!/usr/bin/env bash
# Offline, rootless image checks. No real tokens, network, or cluster access.
set -euo pipefail
image_archive="${1:-/tmp/pi-agent-image}"
tmp=$(mktemp -d)
image=$(python3 - "$image_archive" <<'PY'
import json,sys,tarfile
with tarfile.open(sys.argv[1]) as t:
    manifest=json.load(t.extractfile('manifest.json'))[0]
    config=json.load(t.extractfile(manifest['Config']))['config']
    assert config['Labels']['io.homelab.publication']=='private-required-license-review'
    assert manifest['RepoTags'][0].startswith('pi-agent-tools-private:')
    print(manifest['RepoTags'][0])
PY
)
image="localhost/${image#localhost/}"
trap 'rm -rf "$tmp"' EXIT
# Accept only the locally built archive, without altering host trust policy.
printf '{"default":[{"type":"reject"}],"transports":{"docker-archive":{"": [{"type":"insecureAcceptAnything"}]}}}\n' > "$tmp/policy.json"
podman unshare skopeo --policy "$tmp/policy.json" copy \
  "docker-archive:$image_archive" "containers-storage:$image" >/dev/null
mkdir -p "$tmp/data/home/.config/gh" "$tmp/github-config"
# Nonsecret fake token: prove file-based authentication without network or env tokens.
printf 'github.com:\n    user: solrey3\n    git_protocol: https\n    oauth_token: github_pat_%040d\n' 0 > "$tmp/github-config/hosts.yml"
printf 'git_protocol: https\nprompt: disabled\nversion: 1\n' > "$tmp/github-config/config.yml"
chmod 0440 "$tmp/github-config/"*
run() {
  local entrypoint="$1"
  shift
  local extra=()
  if [[ "$entrypoint" != default ]]; then extra=(--entrypoint="$entrypoint"); fi
  podman --cgroup-manager=cgroupfs run -i --rm --pull=never \
    --userns=keep-id:uid=1000,gid=1000 --hostname=pi-agent --network=none \
    --read-only --cap-drop=ALL --security-opt=no-new-privileges \
    --tmpfs /tmp:rw,nosuid,nodev,size=64m \
    --tmpfs /run/pi-agent-ssh:rw,nosuid,nodev,mode=1777,size=1m \
    --tmpfs /run/secrets/pi-agent-ssh:rw,nosuid,nodev,mode=1777,size=1m \
    --tmpfs /run/tailscale:rw,nosuid,nodev,mode=1777,size=16m \
    -v "$tmp/data:/data:rw" \
    -v "$tmp/github-config:/data/home/.config/gh:ro" "${extra[@]}" "$image" "$@"
}
run /bin/bash -c 'test "$(id -u)" = 1000; test -r /etc/pi-agent/AGENTS.md; test ! -w /etc/pi-agent/AGENTS.md; test -z "${PI_PLUGINS+x}"; node --version; kubectl version --client -o json | jq -e '\''.clientVersion.gitVersion == "v1.35.6"'\''; touch /tmp/writable; ! touch /etc/not-writable 2>/dev/null'
run /bin/env -i HOME=/data/home PATH=/bin /bin/bash -s <<'SH'
set -euo pipefail
# Match the application tool's sanitized environment: GH_TOKEN is NOT required.
git --version
gh --version | head -1
test "$(git config --get user.name)" = solrey3
test "$(git config --get user.email)" = 1338405+solrey3@users.noreply.github.com
test "$(git config --get credential.https://github.com.helper)" = '!/bin/gh auth git-credential'
test -r "$(git config --get http.sslCAInfo)"
test "$(git config --get protocol.ssh.allow)" = never
for tool in tailscale tailscaled ssh fabric claude opencode curl wget yt-dlp ffmpeg jq just \
  uuidgen stow tar sed awk unzip zip rsync openssl; do command -v "$tool" >/dev/null; done
! command -v nix >/dev/null 2>&1
ssh -V
ssh -G tango > /tmp/tango-config
ssh -G not-a-tailnet-target.example > /tmp/other-config
rg -q '^hostname 100\.116\.183\.4$' /tmp/tango-config
rg -q '^user budchris$' /tmp/tango-config
rg -q '^stricthostkeychecking true$' /tmp/tango-config
rg -q '^proxycommand /bin/false$' /tmp/other-config
if pi-agent-ssh-connect 192.168.1.1 22 >/tmp/rejected-target 2>&1; then exit 1; fi
ssh-keygen -q -t ed25519 -N '' -f /run/secrets/pi-agent-ssh/id_ed25519 </dev/null
pi-agent-prepare-ssh
test "$(stat -c %a /run/pi-agent-ssh/private/id_ed25519)" = 600
test "$(stat -c %u /run/pi-agent-ssh/private/id_ed25519)" = 1000
test "$(ssh-keygen -y -P '' -f /run/secrets/pi-agent-ssh/id_ed25519)" = \
  "$(ssh-keygen -y -P '' -f /run/pi-agent-ssh/private/id_ed25519)"
printf 'PASS: pinned Tango SSH configuration, other-target denial, memory-only private-key preparation\n'
tailscale version </dev/null
fabric --version </dev/null
claude --version </dev/null
OPENCODE_DISABLE_MODELS_FETCH=1 opencode --version </dev/null
wget --version </dev/null > /tmp/wget-version
ffmpeg -version </dev/null > /tmp/ffmpeg-version
head -1 /tmp/wget-version /tmp/ffmpeg-version
yt-dlp --version
just --version
uuidgen --version
stow --version > /tmp/stow-version
rsync --version > /tmp/rsync-version
openssl version
printf 'PASS: expanded CLI versions, no Nix client, no enrollment or provider login attempted\n'
test ! -w "$HOME/.config/gh/hosts.yml"
! touch "$HOME/.config/gh/cannot-write" 2>/dev/null
test -z "${GH_TOKEN+x}${GITHUB_TOKEN+x}"
printf 'protocol=https\nhost=github.com\npath=solrey3/Nix.git\n\n' | git credential fill | node -e '
const s=require("fs").readFileSync(0,"utf8");
const m=Object.fromEntries(s.trim().split("\n").map(x=>{const i=x.indexOf("=");return [x.slice(0,i),x.slice(i+1)]}));
if(m.username!=="solrey3" || m.password!=="github_pat_"+"0".repeat(40))process.exit(1);
console.log("PASS: Git authenticates through gh using the read-only config, without env tokens");'
git init -q /data/workspace/git-smoke
git -C /data/workspace/git-smoke commit -q --allow-empty -m 'Offline identity check'
test "$(git -C /data/workspace/git-smoke log -1 --format=%an)" = solrey3
SH
# Default entrypoint must fail closed before attempting network without auth.
set +e
run default > "$tmp/start.log" 2>&1
status=$?
set -e
[[ "$status" == 4 ]]
grep -q 'Dedicated provider login required' "$tmp/start.log"
# Non-root userspace tailscaled must start offline without enrollment material.
run /bin/bash -s <<'SH'
set -euo pipefail
pi-agent-tailnet-start >/tmp/tailnet-test.log 2>&1 &
pid=$!
trap 'kill -TERM "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true' EXIT
for _ in $(seq 1 30); do
  if [[ -S /run/tailscale/socket/tailscaled.sock ]]; then break; fi
  kill -0 "$pid"
  sleep 1
done
test -S /run/tailscale/socket/tailscaled.sock
if pi-agent-tailnet-ready; then echo 'FAIL: unenrolled identity marked ready'; exit 1; fi
kill -TERM "$pid"
wait "$pid"
trap - EXIT
printf 'PASS: non-root userspace sidecar starts/stops offline, with no enrollment or readiness claim\n'
SH
# Authentication config is a separate read-only mount, never copied into the PVC.
test ! -e "$tmp/data/home/.config/gh/hosts.yml"
# Exercise SQLite and upstream lock takeover across actual isolated processes.
run /bin/node --input-type=module -e '
import {DatabaseSync} from "node:sqlite";
import {globSync,writeFileSync} from "node:fs";
const [modulePath]=globSync("/nix/store/*-pi-durable-telegram-0.1.8/lib/node_modules/pi-durable-telegram/dist/runtime/lock.js");
if (!modulePath) throw new Error("lock module not found");
const {acquireDataDirLock}=await import(modulePath);
acquireDataDirLock("/data/state"); // Intentionally leave the crash lock behind.
const db=new DatabaseSync("/data/state/smoke.sqlite");
db.exec("CREATE TABLE marker (value TEXT); INSERT INTO marker VALUES ('\''persisted'\'')");db.close();
writeFileSync("/data/workspace/smoke-marker","persisted",{mode:0o600});'
run /bin/node --input-type=module -e '
import {DatabaseSync} from "node:sqlite";
import {globSync,readFileSync} from "node:fs";
const [modulePath]=globSync("/nix/store/*-pi-durable-telegram-0.1.8/lib/node_modules/pi-durable-telegram/dist/runtime/lock.js");
const {acquireDataDirLock}=await import(modulePath);
const lock=acquireDataDirLock("/data/state");
const db=new DatabaseSync("/data/state/smoke.sqlite",{readOnly:true});
if(db.prepare("SELECT value FROM marker").get().value!=="persisted")throw new Error("SQLite marker missing");
if(readFileSync("/data/workspace/smoke-marker","utf8")!=="persisted")throw new Error("workspace marker missing");
db.close();lock.release();console.log("PASS: SQLite, workspace, and crash-lock takeover after container replacement");'
run /bin/bash -c 'test "$(git -C /data/workspace/git-smoke log -1 --format=%ae)" = 1338405+solrey3@users.noreply.github.com'
printf 'PASS: offline Git/gh auth, identity, non-root, immutable-root, CLI, missing-auth guard, and storage smoke tests\n'
