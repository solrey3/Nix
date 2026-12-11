# Pi agent tools and privileged Tango SSH

**Historical record of the 2026-10-30 rollout.** The image, SSH authorization
and live checks below describe that rollout. See the [operator runbook](pi-agent.md)
for the checked-in image and rollout prerequisites.

## Authority and topology

Pi is the main homelab agent. Its only configured direct SSH destination is
**`budchris@tango` over Tailscale**. Tango supplies its existing fleet access and
Nix/deploy tooling. The user explicitly approved this change from a diagnostic
assistant to a deployment-capable agent.

A budchris shell on Tango has passwordless sudo, Nix trusted-user status, existing
SSH keys and access to credentials/files readable by that account. Therefore this
is **effective fleet-administrator authority**. The pod's direct Kubernetes token
still has diagnostic-only RBAC, but that is **not the overall security boundary**
now that privileged Tango access exists. Make infrastructure/GitHub changes only
on explicit user requests; never infer approval from credentials.

No host infrastructure checkout or fleet private key was mounted/copied into the
pod. No Nix client, host Nix store or daemon socket is provided. No new user account
was created on Tango or other hosts. The abandoned fleet-wide non-sudo-account
module was removed before deployment; the shared NixOS module was restored.

## Private image and tools

```text
ghcr.io/solrey3/pi-agent-tools-private@sha256:f0b7d1d3243f8e40067cecf12f2771711f5b9f3eb4893d063fb3cae866319ed6
```

Tag: `0.1.8-06362c91db1c-24a5051159ea`. Package owner is solrey3; visibility was
verified **private**. A complete download with the dedicated read:packages PAT
preserved the digest. Anonymous access was denied. The existing public image package
was not changed to private or used to distribute the proprietary tools.

The same pinned application/nixpkgs revisions now supply:

| Tools | Version |
|---|---|
| Tailscale | 1.104.1 |
| OpenSSH | 10.5p1 |
| Fabric (`fabric-ai`, executable `fabric`) | 1.4.497 |
| Claude Code (`claude`) | 2.1.296 |
| OpenCode | 1.19.0 |
| curl / wget | 8.22.0 / 1.25.0 |
| yt-dlp / FFmpeg | 2026.08.19 / 9.0.1 |
| jq / just / util-linux | 1.8.2 / 1.58.0 / 2.42.3 |
| stow / gnutar / gnused / gawk | 2.4.1 / 1.35 / 4.10 / 5.4.1 |
| unzip / zip / rsync / OpenSSL | 6.0 / 3.0 / 3.5.0 / 3.5.8 |

Git, gh, Node, CA certificates, kubectl and existing diagnostics remain installed.
All requested executable/version checks passed offline under non-root/read-only
root conditions; Fabric/Claude/OpenCode versions also ran inside the live pod.
These AI tools are **CLIs**, not separately running services. As of 2026-10-31,
Claude Code Pro OAuth is authenticated and survives a container restart. Fabric
Codex OAuth is complete with defaults Codex/gpt-6.1-sol (.env mode 0600). Minimal
real Fabric requests returned OK on both Codex/gpt-6.1-sol and
ClaudeCode/claude-sonnet-5. OpenCode now enables only eight verified zero-cost models
from the anonymous OpenCode provider; default/small model is big-pickle, API key is
the nonsecret literal public, plugins/MCP are empty, auto-update disabled, permissions
ask. A real big-pickle request returned OK with reported cost zero. No paid provider
or fallback was configured; metadata/pricing and project overrides still need care.
Sandbox behavior and substantial workloads are not claimed tested. No active OAuth files were copied from another application.
`PI_PLUGINS` stays unset; no automatic helpers, MCP, reminders or schedules.
Child tools have their user's file access; they are not isolated security domains.

Claude Code is proprietary: nixpkgs marks its license unfree/non-redistributable,
and upstream points to Anthropic's Commercial Terms. This image is private for the
owner's licensed use, not for public redistribution; private visibility is not a
license grant. The flake's unfree predicate allows only claude-code. The image
label remains `io.homelab.publication=private-required-license-review`; future
publishing must preserve private visibility and applicable license restrictions.

Local archive `/tmp/pi-agent-tools-image`: approximately 863MiB compressed,
SHA256 `24a5051159ea6407cc678ed0b394b9efeb8f0cf2ad68575344b8414b93b3b7f2`.
This archive checksum is **not** the registry digest.

## Credentials and ownership

References only—never print their values:

- Pull PAT: `op://3hkarpta4if4ybjz3ne464eofi/mjtpriqyo5hmjblwdnxpqln5ze/zw2e4nnjs6fiieec5ljzejswb4`.
  Verified classic PAT for solrey3, distinct from console and exactly read:packages.
  Stored as `pi-agent-registry`, used by kubelet, not mounted in containers.
- Enrollment key: `op://Homelab/Pi Agent Tailscale/auth-key`. Imported from the
  owner-supplied mode-0600 file and exact vault readback verified. The source
  `/tmp/tailscale_auth` was removed only after successful enrollment, backup and
  another vault comparison. The Kubernetes bootstrap Secret was removed after
  enrollment; the optional mount permits persisted identity reuse without it.
  Never assume a consumed/expired key can enroll a replacement identity.
- Dedicated SSH key: `op://Homelab/Pi Agent Tango SSH/private-key` and `/public-key`.
  Ed25519 keypair and vault readback verified. Private material existed only in
  tmpfs during generation/validation. The Secret `pi-agent-tango-ssh` is read-only;
  `prepare-ssh.sh` copies it to a UID-1000 mode-0600 memory-backed runtime file,
  **not** the PVC or a derivation. No fleet-key fallback.
- Backup identity: `op://Homelab/Pi Agent Backup/identity`, unchanged.

`provision-runtime.py` checks only by default. It verifies pull identity/scopes,
separation from console, key format and SSH keypair. `--apply --image <private-digest>`
also verifies private package metadata and streams separate Secrets through SSH/
stdin using server-side apply, with no secret-bearing last-applied annotation.
It does not itself call tailscale up or authorize Tango. Enrollment may react to
an explicitly provisioned bootstrap Secret when that runtime is active.

The existing PVC home/.config was root-owned and unwritable to the new CLIs. With
the application stopped and backed up, the operator verified the exact local PV
path and repaired only that directory's owner to 1000:1000. Its mode is 2700 (0700
plus fsGroup setgid). No privileged container or capability was added.

K3s Secret encryption remains disabled. Protect node/etcd storage separately;
cluster-wide encryption maintenance was not silently performed. These credentials
now lead to privileged fleet access and must be treated accordingly.

## Tailscale and SSH configuration

- Node: `pi-agent.tail32b131.ts.net`, only **tag:pi-agent**.
- Agent addresses: `100.90.31.22`, `fd7a:115c:a1e0::442a:1f17`.
- Destination: Tango `100.116.183.4:22` (DNS `tango.tail32b131.ts.net`).
- Backend state Running and exact tag were verified. Preferences verified:
  shields-up true; Tailscale SSH, DNS changes and route acceptance false;
  no advertised subnet routes or exit node.
- Key-generation settings such as enrollment-key reuse/expiry cannot be inferred
  from the key string. No tailnet administrative API credential was used.

A non-root userspace `tailscaled` sidecar uses `/data/tailscale/tailscaled.state`
and a private Unix socket. There is no TUN device, NET_ADMIN, host networking,
host socket, SOCKS listener, exit node, subnet advertisement or inbound Service.
Raw daemon output is discarded; lifecycle logs whitelist states and suppress
credential-bearing diagnostics. Readiness checks local state only; no liveness
probe restarts the main agent for external-control/provider outages.

The existing public-HTTPS egress permits control/DERP connectivity. Direct UDP is
not broadly opened, so relay performance may limit large transfers. Existing DNS
and Kubernetes API allowances remain unchanged.

`ssh_config`, `ssh_known_hosts` and `ssh-connect.sh` pin Tango's Ed25519 public host
key, enforce strict checking and default other destinations to failure. The proxy
checks the dedicated tag and only dials Tango TCP 22. GitHub Git remains HTTPS via
gh. Tango's dedicated authorized key has `restrict` (no forwarding/PTY/user rc) and
`from="100.90.31.22,fd7a:115c:a1e0::442a:1f17"`. It was appended to budchris's home
authorized_keys without replacing existing keys; the same public authorization is
recorded in `hosts/tango/default.nix` for future reviewed Nix activations. No broad
Tango host rebuild was performed.

The owner saved a policy replacing the wildcard source grant with explicit member/
k8s grants plus agent-to-Tango TCP 22. The agent carries no k8s tags. A bounded raw
Tailscale TCP attempt from the pod to known-reachable kilo SSH did not connect;
SSH through Tango to kilo succeeded. This is a bounded connectivity check, not a
proof against every possible tunnel. Arbitrary shell plus public HTTPS is not a
universal SSH-over-any-port sandbox, and privileged Tango intentionally reaches
beyond the pod's direct network/RBAC restrictions.

## Deployment and validation record

Only the private registry package, three initial runtime Secrets, Pi deployment
source on kilo, its PVC ownership and dedicated Tango authorization changed.
Direct Roles/RoleBindings were not broadened. The bootstrap Secret was then removed.
No other host was deployed or given a new account/key.

The first-enrollment Pod (`tools-tailnet-bootstrap.yaml`) had no Telegram/provider,
GitHub/SSH credentials or Kubernetes token. The application was stopped; the Pod
enrolled exactly one identity. After verifying its tag/addresses and authorizing
Tango, the bootstrap Pod was deleted before starting the combined Deployment.
`tools-runtime.patch.yaml` is now a reference for the merged main manifest, not a
standalone auto-applied resource. Both containers and maintenance pin the private
digest. Only the two main Pi manifest sources belong in kilo's auto-deploy directory.

Automatic SA mounting is disabled. A bound, rotating diagnostic token is explicitly
projected only into the main container; the sidecar has neither that token nor the
GitHub/SSH credential mounts. Actual direct Secret reads still return Forbidden.

Verified on 2026-10-30:
- 15 resources passed schema validation; 15 mocked provisioning tests passed.
- Full private-image pull with pull-only PAT; anonymous access denied.
- Offline versions, private-key preparation, pinned configuration, other-target
  rejection, userspace daemon lifecycle, SQLite/workspace/crash-lock smoke tests.
- Live exact tag/preferences; main/sidecar non-root and no extra capabilities.
- Live SSH identity budchris@tango, `sudo -n true`, Tango's `nix --version`, no
  forwarded agent socket, and harmless fleet SSH from Tango to kilo.
- Live requested executables, AI CLI versions, gh identity and direct diagnostic API.
- Unchanged impersonated Kubernetes denials; no token/SSH credential mount in sidecar.
- Full Pod replacement retained the same addresses and privileged Tango SSH
  **without any bootstrap Secret**. No Nix client appeared in the container.

No deployment, repository mutation or workflow run on another host was used as a
test. AI CLI inference/authentication and owner-assisted Telegram/queue/interrupted
investigation acceptance remain separate from these technical checks.

## Fabric setup OOM workaround (2026-10-31)

Fabric's go-git downloader clones the repository into memory even at depth 1. First
setup was OOMKilled under the shared 1Gi agent-container limit. The main container
restarted twice; both containers recovered and Claude's independent OAuth persisted.
With explicit owner approval, `seed-fabric-assets.py --apply` streamed a pinned
v1.4.497 snapshot on Tango and selected only official patterns/strategies. Every
selected file was checked against the immutable commit's Git blob SHA1 plus a
SHA256 manifest. Only 347 files (1,430,057 bytes) were transferred into private staging
on the PVC: 260 pattern directories, associated documentation, and 9 JSON strategies.
No existing differing file is overwritten, and no .env values or credentials are
read or backed up. The Fabric directory is now 0700, its .env 0600.

`fabric --listpatterns` and `--liststrategies` passed. A bounded, credential-free
setup probe confirmed both downloads are skipped and AI-provider selection is
reached. No additional OOM/restart, image rollout, resource change or OAuth login was
performed by the seeder. Leftover public staging files were removed. Do not invoke
native `--updatepatterns`/pattern-or-strategy setup downloads until the in-memory
clone is addressed; the pinned seeder is an operator-only alternative, not a
background updater. It does not install Pi skills/plugins. The owner's loopback
SSH/Kubernetes callback tunnel was needed only through the now-completed Fabric
OAuth and can be closed. The owner requested Claude Code Sonnet 5 if Codex fails;
its Fabric model identifier is `claude-sonnet-5`, not the rejected `sonnet-5` alias.
This Fabric release has no native automatic failover setting. On the owner's
continue request, a bounded text helper was installed at
`/data/workspace/bin/fabric-with-fallback.mjs`: Codex/gpt-6.1-sol first, then one
ClaudeCode/claude-sonnet-5 retry on nonzero/empty output. It buffers/discards partial
failed output, caps input/output at 4MiB and attempts at 120s, and does not retry on
cancellation/OOM. It rejects administrative/session/output/streaming flags. The
fallback-only private PATH shim `fabric-claude-text/claude` forces `--tools ""`;
standalone Claude remains unchanged. Neither raw provider errors nor input are logged.
A nonfatal leading local Apple catalog warning is stripped narrowly, not treated
as Codex failure. Eight isolated tests plus real primary and controlled-failure/live
fallback tests passed. The native Fabric binary is unchanged.

The read-only instructions ConfigMap bind is **active as of 2026-10-31** after the
owner restored op access and a complete stopped-Pod backup was verified. The
16-resource schema/server dry-run and 23 isolated tests passed before activation.
The live instruction hash matches reviewed AGENTS.md and the file is not writable
by UID 1000. The replacement Pod is 2/2 ready with zero restarts; normal k3s
reconciliation is restored and live/source manifest hashes match. Post-replacement
real primary, controlled-failure/live tool-disabled fallback, anonymous OpenCode
inference (reported cost zero), OAuth persistence, exact tailnet identity, Tango
SSH/sudo/Nix, gh and diagnostic API/Secret-denial checks passed. Reference-value
source/image/bounded-log scans passed. The native Fabric command remains unchanged;
Pi is instructed to select the helper, which is not proof of every future model's
tool selection. No image, memory limit, direct API RBAC or other-host deployment
changed. The OAuth callback tunnel is closed.

## Backup and recovery evidence

Tango destination: `~/.local/state/pi-agent-backups/`, mode 0700.
- `pi-agent-20261030T222141Z-pre-tailnet.tar.age`, 399656 encrypted bytes: old-image
  stopped state, complete authenticated decryption/archive validation.
- `pi-agent-20261030T223235Z-tools-tailnet.tar.age`, 440616 encrypted bytes: entire
  Pod stopped, including Tailscale; complete authenticated decryption, SQLite/auth/
  Tailscale identity paths checked. Mounted GitHub config, SSH key and pull PAT were
  absent from the backup. Metadata/SHA256 sidecars were written.

- `pi-agent-20261031T050715Z-oauth-model-tools.tar.age`, 9003352 encrypted bytes:
  complete stopped-Pod model/OAuth state before instruction activation. Recipient
  matched the vault; full authenticated decryption and required archive paths passed,
  installed helper/shim/config matched reviewed source, both Pi/OpenCode SQLite
  quick_check results were ok. Mounted GitHub/pull/SSH credentials were excluded.
  A separate fresh-volume offline restore verified exact Codex/Claude OAuth,
  helper/shim/OpenCode settings and Tailscale-state integrity plus UID/private modes
  and both SQLite databases. No restored clients, poller or daemon were started;
  test Pod/PVC were deleted. Metadata and SHA256 sidecars are alongside the backup.

The earlier tools/Tailscale backup was restored into a fresh temporary PVC using a sleeping, non-root
maintenance Pod with **no Tailscale daemon**. SQLite quick_check, the exact restored
Tailscale-state checksum, owner/private mode, and absence of mounted credential
files passed. No duplicate tailnet identity or Telegram poller was started. The
test Pod/PVC were removed.

The Tailscale private identity is intentionally backed up, encrypted. SSH/pull/GitHub
Secrets are restored separately from 1Password. Stop the **whole Pod** for backups,
fence old owners before restoring identity, and never assume a stale key/session
backup will remain valid after rotation. If identity must be recreated, verify new
addresses and update Tango's exact source-bound authorization before granting access.
A restore with a second running daemon can duplicate/compromise the identity.

For emergency shutdown, stop the Pod and revoke its tailnet access/dedicated Tango
key from a trusted console. Revocation does not terminate already-established SSH
sessions or remote jobs; inspect those separately. For a rollback to the former
public Git/gh image, remove the sidecar and SSH/token-projection additions, restore
the matching old template, and revoke the dedicated Tango authorization if the
expanded authority is no longer intended. Do not delete production PVCs as rollback.
