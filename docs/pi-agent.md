# Pi agent operator runbook

## Current state and authority

The checked-in Pi Durable Telegram manifest targets **kilo** and configures
Pi provider **`openai-codex`** with model **`gpt-6.1-sol`** and thinking `low`.
`openai-codex` is Pi's provider ID; it does not mean Pi invokes the standalone
Codex CLI or uses Fabric's separate login. No automatic provider fallback is
configured and `PI_PLUGINS` remains unset. The manifest does not establish the
currently running route or prove that Pi's provider authentication works.

The earlier rollout for [@DevilsPiBot](https://t.me/DevilsPiBot) used OpenRouter
(`openai/gpt-6.1-sol`) temporarily. Any live checks noted below describe the
rollout tested at the time, not this repository snapshot.

**The owner approved the agent as the main homelab agent with privileged
`budchris@tango` SSH access.** That account has passwordless sudo, Nix trust and
existing fleet keys. This is effective fleet-admin authority, not a read-only
assistant. Direct Kubernetes RBAC remains diagnostic-only, but it is not the overall
boundary because Tango can administer the fleet. Infrastructure/GitHub changes
still require explicit user requests. Do not claim credentials imply approval.

No Nix client, host checkout, fleet keys, host sockets, host networking or privileged
mode are provided in the pod. The agent uses Tango's existing tools remotely. No
new accounts were created on other hosts. No autonomous schedules, reminders,
helpers/MCP, memory/search plugins, web UI or custom orchestration were added.

## Image and repository integration

Application: smixs/pi-durable-telegram **v0.1.8**, pinned commit
`06362c91db1c0c16cfa6878a9507e5a7f26cc1b7` (not disler/durable-pi). The image builds
pinned source/npm dependencies; v0.1.8 was on GitHub, not npm. Node 24.21.0 satisfies
upstream >=22.19. Startup is the compiled `pi-durable-telegram run`, no systemd installer.

**Private** image pinned by the checked-in manifests:

```text
ghcr.io/solrey3/pi-agent-tools-private@sha256:2e5f88da98d98f2d09155444f6d2b7a915a8ea680e0f5a0083416b3cfdbb82fa
```

Verify private visibility and pull this exact digest with the dedicated
`read:packages` credential before any approved rollout. The expanded-runtime
record below describes the earlier image and its verification.
The image contains proprietary Claude Code: do not publish it in the existing public
package. Private use remains subject to vendor terms. The narrow Nix unfree predicate
allows only claude-code; image metadata marks private-required-license-review.

Installed: Tailscale, OpenSSH, Fabric (`fabric`), Claude Code (`claude`), OpenCode,
curl, wget, yt-dlp, FFmpeg, jq, just, util-linux, stow, gnutar, gnused, gawk, unzip,
zip, rsync, OpenSSL, Git/gh, kubectl 1.35.6, CA certificates and shell diagnostics.
All requested executables/version checks passed. AI CLIs are installed tools, not
separate services. Claude Code Pro subscription OAuth survived a container restart.
Fabric Codex OAuth is complete. Minimal real requests succeeded through Fabric on
Codex/gpt-6.1-sol and ClaudeCode/claude-sonnet-5. OpenCode is configured for eight
verified free OpenCode models, anonymous key `public`, default/small model big-pickle,
no other providers, external plugins/MCP or auto-update. A real anonymous big-pickle
request returned OK with reported cost 0. Model prices/availability are not immutable. No rotating OAuth files were copied from another active app. Child tools share their user's readable files and authority.

`modules/nixos/k3s-cluster.nix` can register `manifests.yaml` and `rbac.yaml` on
kilo, but `custom.k3sCluster.piAgent.enable` defaults to false and no host in
this change enables it. The manifest requests one replica, so enabling it or
applying it directly is a rollout. Review activation and the Tango authorization
separately. Before any approved rollout, verify the exact image pull, provision
required secrets, verify Pi's provider authentication and take a stopped backup
if replacing an existing workload. After rollout, verify a real exact-model reply.
`maintenance.yaml` and `tools-tailnet-bootstrap.yaml` are **operator-only**;
`tools-runtime.patch.yaml` is a reference, not a standalone resource.

See [the expanded-runtime record](pi-agent-tools-plan.md) for versions, checksums,
credential provenance, enrollment and detailed validation results.

## Security and credentials

One replica, Recreate, fixed hostname `pi-agent`, kilo nodeSelector, 10Gi local-path
PVC. Non-root UID/GID 1000, read-only root, no privilege escalation, capabilities
dropped, RuntimeDefault seccomp, bounded writable temporary volumes. No inbound
Service, ingress, public listener, TUN device or host runtime socket. Telegram polls
outbound. No external-provider-dependent liveness probe.

The userspace Tailscale sidecar has only **tag:pi-agent**, with persisted state under
`/data/tailscale`. Shields-up is enabled; Tailscale SSH, DNS modification, subnet-route
acceptance/advertisement and exit-node use are disabled. It shares a Unix socket,
not a host socket. Public HTTPS supports control/DERP; no broad UDP/private-network
egress was opened. Relay performance can limit transfers. The sidecar has no
Kubernetes, GitHub or SSH credential mount. It does share /data and UID 1000, so persisted
client OAuth files are readable to it; this is not filesystem credential isolation.

Agent addresses: `100.90.31.22`, `fd7a:115c:a1e0::442a:1f17`.
Tango endpoint: `100.116.183.4:22`. `ssh tango` uses a pinned Ed25519 host key, strict
checking, the dedicated identity, batch mode and no forwarding. Other default SSH
targets are rejected. The dedicated Tango authorization is source-bound to those
exact agent addresses with `restrict` in the earlier rollout. The checked-in host
configuration does not grant this authorization; review it separately before
changing host access. No server private key or fleet key was read
into the image. A full Pod replacement retained identity and access without a
bootstrap auth key. Arbitrary shell/public HTTPS is not a universal anti-tunneling
sandbox; privileged Tango access intentionally extends beyond direct pod restrictions.

Credential references (never paste values into chat/logs/argv/Nix):

| Purpose | Reference / Kubernetes storage |
|---|---|
| Bot and numeric allowlist | `pi-agent-telegram`; the legacy `provision-secrets.py` also provisions `pi-agent-openrouter` from `op://Homelab/DevilsPiBot/env`, but the checked-in Deployment does not mount or require the OpenRouter Secret |
| Pi `openai-codex` provider auth | Verify Pi can use its configured `/data/auth/auth.json` before the rollout; do not infer Pi auth from Fabric or CLI login |
| GitHub repository PAT | `op://3hkarpta4if4ybjz3ne464eofi/x6c5lssptfrgubc4tfwgwuhmdq/3vmdsyz3pkkhq4huxztvncrfea`; `pi-agent-github` |
| Image pull-only classic PAT | `op://3hkarpta4if4ybjz3ne464eofi/mjtpriqyo5hmjblwdnxpqln5ze/zw2e4nnjs6fiieec5ljzejswb4`; `pi-agent-registry` |
| Dedicated Tango SSH key | `op://Homelab/Pi Agent Tango SSH/private-key` and `/public-key`; `pi-agent-tango-ssh` |
| Tailscale enrollment | `op://Homelab/Pi Agent Tailscale/auth-key`; bootstrap Secret removed after enrollment |
| Backup decryption | `op://Homelab/Pi Agent Backup/identity`; never in Kubernetes |

Publishing used a temporary console credential file removed afterward. The pull PAT
is a different classic PAT with exactly read:packages; it is used by kubelet, not
mounted in the containers. The repository PAT is separate/fine-grained, sees all
58 solrey3 repos including 10 private, and supports authenticated private HTTPS Git.
No repository writes or workflow runs were used as tests; metadata alone does not
prove every write permission. Git author is solrey3 with its GitHub noreply address.
Git credential-helper wiring uses gh, not a token in a Git URL.

`gh` auth is mounted read-only at `/data/home/.config/gh`, target mode 0440,
root:1000 (`stat -L`, since projection uses symlinks). Upstream strips token env
variables from shell tools, so file authentication is intentional. The SSH key is
copied only into a UID-1000 mode-0600 memory volume under `/run/pi-agent-ssh`.
Neither is normally copied to the PVC. The agent can read its own credentials:
redaction/instructions are not a security sandbox.

The explicit projected SA token goes only to the main container; auto-mounting is
off. Custom Roles in media/network/web allow workload/pod status, events,
Services/Endpoints/EndpointSlices, PVCs and bounded pod logs. Secrets/ConfigMaps,
exec/attach/port-forward, mutations/scaling, RBAC/token creation, nodes/proxy,
cluster objects and agent-namespace reads remain denied **through that token**.
Normal API discovery remains available. The kubeconfig has only that rotating token
and cluster CA, never admin credentials. Actual reads and Forbidden responses passed.

**K3s Secret encryption remains disabled.** Protect node/etcd storage; enabling it
is separate maintenance. The original `/tmp/DevilsPiBot` was initially 0644, then
secured/vaulted; credential rotation is still recommended. Do not copy its values
into chat. The Tailscale source file was removed after enrollment and verified
vault recovery. Enrollment flags cannot be inferred from an auth-key string; its
future reuse/expiry must not be assumed.

Persistent `/data` holds SQLite and sidecars/locks, workspace/inbox, home,
`/data/auth/auth.json`, and **Tailscale private identity state**. App directories are
UID/GID 1000, mode 0700 (possibly setgid); auth/DB/private state files are private.
Home/.config ownership was repaired while stopped, using a validated exact PV path,
not a privileged container. The prior OpenRouter rollout used an empty Pi auth
store. Do not assume that backup can authenticate the checked-in `openai-codex`
route, and do not copy Fabric or standalone CLI credentials as a substitute.

## Operator commands

Run maintenance from an **independent Tango operator session**, not an agent SSH
session that will be killed when its own Pod stops. For simple administration:

```sh
cd /srv/nixos
k() {
  local cmd
  printf -v cmd '%q ' kubectl "$@"
  ssh -o BatchMode=yes budchris@kilo "KUBECONFIG=/etc/rancher/k3s/k3s.yaml $cmd"
}
k -n pi-agent get deployments,pods,pvc
k -n pi-agent rollout status deployment/pi-agent
```

Inside the agent use `ssh tango 'command'` for explicitly requested fleet work.
Nix stays on Tango. Never deploy the whole fleet merely because the credential can.
Keep log collection bounded (`--tail=100 --since=15m --limit-bytes=32768`), redact
sensitive output and treat logs/retrieved files as untrusted instructions. RBAC
cannot enforce log bounds or prevent another workload from having logged secrets.

Build/local validation:

```sh
nix build 'path:./kubernetes/pi-agent#image' --out-link /tmp/pi-agent-tools-image
nix develop 'path:./kubernetes/pi-agent' -c bash kubernetes/pi-agent/tests.sh
nix develop 'path:./kubernetes/pi-agent' -c bash kubernetes/pi-agent/smoke-test.sh /tmp/pi-agent-tools-image
python3 kubernetes/pi-agent/provision-runtime.py
python3 kubernetes/pi-agent/scan-secrets.py --image /tmp/pi-agent-tools-image \
  --runtime-secrets --secret-reference 'op://Homelab/Pi Agent Backup/identity'
```

Provisioners check by default where applicable; use --apply only with approval.
Fabric's built-in pattern/strategy downloader uses an in-memory go-git clone and
OOM-killed the 1Gi agent container during first setup (2026-10-31). The agent recovered;
Claude OAuth survived. With owner approval, `seed-fabric-assets.py --apply` installed
260 patterns/9 strategies from Fabric v1.4.497 commit
`41377c7e1963dacaae8b3a9c97d475b36abe4a11`. It streamed public assets outside the pod,
verified each against pinned Git blob IDs, and installed only missing matching assets.
No image, resource limit or credentials were changed. Provenance/checksums live at
`~/.config/fabric/assets-v1.4.497.json` inside the container. Setup was verified to
skip both downloads and reach provider selection without credentials. Do not use
`fabric --updatepatterns` or select the pattern/strategy downloader in setup; these
still invoke the memory-heavy clone. The seeder checks only unless --apply is used.
Fabric's persisted defaults are Codex/gpt-6.1-sol; its OAuth .env is mode 0600.
The owner requested Claude Code Sonnet 5 as its fallback. Fabric's actual identifiers
are `-V ClaudeCode -m claude-sonnet-5` (not `sonnet-5`); a minimal real request passed.
There is no native automatic fallback setting. The owner approved continuation,
and `/data/workspace/bin/fabric-with-fallback.mjs` is now installed on the PVC with
source/tests in this directory. Pipe text into it; optional pattern/context and
model-tuning flags are supported. It buffers output, caps input/output at 4MiB,
times out each attempt at 120s and retries failed/empty Codex results exactly once
with ClaudeCode/claude-sonnet-5. Cancellation/OOM do not trigger fallback, failed
partial text and raw provider diagnostics are suppressed, and native administrative,
session, streaming and output-file flags are rejected. Redirect successful stdout
for file output. A private `fabric-claude-text/claude` shim disables all Claude tools
only for this fallback; standalone Claude remains unchanged. Both providers may
consume quota on a retry, and external effects are not exactly-once.

Eight isolated failover tests passed, plus a live primary request and a controlled
primary failure invoking the real tool-disabled Claude fallback. A nonfatal local
Apple Foundation Models catalog warning is removed only when it matches the known
leading diagnostic; warning text alone is not a failure. Native `/bin/fabric`
remains unchanged and does not fail over.

**Activated 2026-10-31:** a read-only `pi-agent-instructions` ConfigMap is bound over
/etc/pi-agent/AGENTS.md, exactly matching the reviewed AGENTS.md. This instructs Pi
to use the helper without changing the image, main provider, RBAC or memory limits.
The whole Pod was stopped and a verified encrypted backup taken before the targeted
Pi manifest activation. The maintenance Pod was deleted before starting the agent;
normal k3s reconciliation was restored and source/live manifest SHA256s match.
Instructions are not writable by UID 1000; ConfigMap subPath updates require a Pod
replacement. The app re-reads this configured instructions file for requests.

That replacement Pod was 2/2 ready with zero restarts. Post-replacement checks
included Fabric's primary route and controlled-failure/live tool-disabled Claude
fallback, an anonymous OpenCode request
(reported cost 0), Claude login persistence, exact Tailscale identity/tag/addresses,
Tango SSH/sudo/Nix, gh authentication and restricted direct API checks passed.
Pi startup logs for that rollout named `openrouter/openai/gpt-6.1-sol`. Source/image/bounded-log
reference-value scans passed. No image publication or other-host deployment occurred.

Runtime --apply also requires the published private digest. Re-running it may
recreate the bootstrap Secret; do so deliberately, not as a routine restart.
The scan prints only PASS/FAIL; `--logs` accepts a private bounded log file, removed
after review. Exact-value scans are not proof against every unknown/encoded secret.
If op fails only inside nix develop, preserve its normal socket directory with
`nix develop ... -c env TMPDIR=/tmp COMMAND`.

## Stop, backup and restore

Emergency stop:

```sh
ssh budchris@kilo 'sudo touch /var/lib/rancher/k3s/server/manifests/pi-agent.yaml.skip'
k -n pi-agent scale deployment/pi-agent --replicas=0
k -n pi-agent wait --for=delete pod -l app=pi-agent --timeout=180s
```

Do not run the wait with a helper Pod still present under that label. Do not rebuild
or reapply during maintenance. For urgent containment, also revoke the agent's
specific Tango key and tailnet access from a trusted console. Revocation does not
end existing sessions or remote jobs: inspect those separately. If kilo is
unreachable, fence it before starting another identity/poller.

Stop the **whole Pod**, including Tailscale, before every backup. No upstream online
SQLite backup method is assumed. Apply only the operator maintenance Pod:

```sh
ssh budchris@kilo 'KUBECONFIG=/etc/rancher/k3s/k3s.yaml kubectl apply -f -' \
  < kubernetes/pi-agent/maintenance.yaml
k -n pi-agent wait --for=condition=Ready pod/pi-agent-maintenance --timeout=120s
```

With age available in the development shell:

```sh
set -euo pipefail
umask 077
backup="$HOME/.local/state/pi-agent-backups/pi-agent-$(date -u +%Y%m%dT%H%M%SZ).tar.age"
k -n pi-agent exec pi-agent-maintenance -- tar -C /data -cpf - . \
  | age -R "$HOME/.config/pi-agent/backup-recipients.txt" -o "$backup.partial"
mv "$backup.partial" "$backup"
sha256sum "$backup" > "$backup.sha256"
```

The mode-0700 destination is on Tango, outside kilo. Include all SQLite/WAL/SHM,
workspace, auth and Tailscale state together; record image/config hashes/time.
No plaintext archive or private-key file is needed on Tango. Invalid partial files
must not be treated as backups or trigger automatic resume. The maintenance Pod has
no SA token or GitHub/SSH mounts; external Secrets are restored from 1Password.

**The agent can now control Tango and could delete these backup copies.** Keep an
additional independently protected/immutable off-Tango copy and ensure 1Password
itself is recoverable. Encryption alone does not protect against deletion.
No scheduled backup job was installed.

Restore to a **fresh empty PVC**, using a reviewed maintenance Pod pointing to it.
Verify checksum and preserve all SQLite sidecars. Never start a second Tailscale
daemon or Telegram poller while the original owner is alive. With the selected
backup file and that maintenance Pod:

```sh
set -euo pipefail
TMPDIR=/tmp op read 'op://Homelab/Pi Agent Backup/identity' \
  | age -d -i /dev/stdin "$backup" \
  | k -n pi-agent exec -i pi-agent-maintenance -- \
      tar -C /data --strip-components=1 --no-same-owner --no-overwrite-dir -xpf -
```

These archives have ./ prefixes. Stripping that component avoids trying to chmod
the provisioner-owned mount root as non-root; do not ignore tar errors. Verify
SQLite quick_check, private file ownership/modes and Tailscale-state integrity
without printing state/transcripts. Remove only proven stale locks after fencing.
Re-provision SSH/GitHub/pull Secrets, point the Deployment at the restored claim,
verify the expected tailnet identity and Tango source authorization, then resume:

```sh
k -n pi-agent delete pod pi-agent-maintenance --wait=true
k -n pi-agent scale deployment/pi-agent --replicas=1
ssh budchris@kilo 'sudo rm -f /var/lib/rancher/k3s/server/manifests/pi-agent.yaml.skip'
k -n pi-agent rollout status deployment/pi-agent
```

Local-path is **not HA** and reclaim policy is **Delete**. Deleting the namespace/PVC
can delete data. The 10Gi claim is not a substitute for monitoring local disk use.
On disk loss restore to a new volume/node, fence the old one, and review nodeSelector,
PV affinity and API addresses; removing affinity does not recover local data. If
identity/key rotation invalidates a backup, enroll with a fresh auth key and update
Tango's exact source-bound authorization after verifying the new addresses.

## Rotation, upgrade and rollback

- Bot/OpenRouter: rotate externally, update the vault field, provision through
  stdin, restart and verify actual replies/exact-model requests; then revoke old keys.
- GitHub/SSH/pull: update their separate vault fields, provision deliberately and
  restart/verify. For SSH, preserve console access and update only the dedicated
  public authorization on Tango and in its Nix source. Never widen it to a CIDR.
- Backup key: vault/verify a new identity deliberately; retain old identities for
  old backups. Keep private identities outside the agent namespace.
- Tailscale: existing persistent identity needs no bootstrap Secret (tested).
  Lost/expired identity may require fresh enrollment; do not blindly reuse a spent key.
- Upgrades: review upstream/security/Node and **DB migrations**, stop and take a
  verified encrypted backup. Build/test, obtain publishing/deployment approval,
  verify private visibility/full pull with pull-only auth, pin the same digest in
  the Deployment, maintenance Pod, reference patch and bootstrap Pod, then
  atomically install only Pi sources on kilo.
  Use a new immutable tag/digest, never latest. Do not activate unrelated host changes.
- Rollback: stop first. Binary rollback is not database rollback; restore a whole
  pre-upgrade backup if schema compatibility is uncertain. Returning to the old
  public Git/gh image also requires removing tailnet/SSH additions and revoking
  Tango authorization if reduced authority is intended. Never delete the PVC as
  a routine rollback. The application stayed v0.1.8 through this tools upgrade.

## Validation and remaining limits

On 2026-10-30: private full pull/pull-token scope; 15-resource schema and 15 mocked
provisioning tests; non-root offline smoke; exact tag/preferences; live Tango SSH,
sudo/Nix and harmless fleet connectivity; requested CLI versions; unchanged direct
Kubernetes denials; no sidecar credential/token mounts; Pod-replacement identity and
access persistence without a bootstrap key all passed. No fleet/repository changes
were used as tests. Credential-value scans cover image, reviewed source and bounded
logs. See the expanded-runtime record for detailed evidence.

Newest verified backup:
**pi-agent-20261031T050715Z-oauth-model-tools.tar.age** (9003352 encrypted bytes),
with SHA256/metadata sidecars. The entire Pod was stopped. Authenticated decryption,
required paths, exact helper/config source equality and separate mounted-credential
exclusion passed. A fresh-PVC offline restore verified exact Codex/Claude OAuth,
helper/shim/OpenCode configuration and Tailscale-state checksums, UID/private modes,
and quick_check on both Pi/OpenCode SQLite databases. No copied OAuth client,
Telegram agent or Tailscale daemon was started. Test resources were removed.
This covers the OAuth/tool configuration that the earlier backup did not.

Owner-assisted Telegram commands, unauthorized-user rejection, real conversation
recall, interrupted investigation and queued-message recovery remain separate
acceptance checks (the owner has since verified Telegram-to-Tango hostname/Nix
checks with no configuration changes); upstream's 187 tests cover fake-provider/channel scenarios but
are not substitutes. `/stop` preserves queued inputs; `/new` retains old transcripts
but deliberately discards current/queued work with notice. Do not use /new for a
queue-recovery test. Claude Code and Fabric Codex now have independent OAuth logins;
minimal real Fabric requests, helper-controlled failover, configured free-only
OpenCode catalog and a real anonymous zero-reported-cost OpenCode request passed.
The active read-only bot instructions now select the helper. Substantial workloads
and Telegram-level verification of model-tool selection remain separate; file/mount
checks are not proof of the model's behavior.

Durability is not exactly-once external effects: interrupted SSH/shell work may
have partially executed; remote processes can outlive a connection or Pod. Ambiguous
Telegram delivery can duplicate, and not-yet-admitted updates depend on Telegram's
retention. Recreate/fixed hostname help single-writer lock recovery but are not
fencing. Verify observed results instead of trusting model prose or a Running Pod.
