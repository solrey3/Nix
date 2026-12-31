# T3 Agent on kilo

This is a **single-owner** K3s adaptation of [t3os](https://github.com/pingdotgg/t3os/tree/d40d76f0d684dceb67251a382da00bfffab57d78).
`custom.k3sCluster.t3Agent.enable` deploys one [workspace](../kubernetes/t3-agent/manifests.yaml.in)
with a `Recreate` strategy on `kilo`. Every agent and full-access client shares
the same files, provider logins, desktop and **passwordless sudo inside the
agent container**. This is not a multi-user sandbox or an Agent0 integration.

## Connect

Use a device on the tailnet:

- **T3 Code:** <https://t3-agent.tail32b131.ts.net/>. The Tailscale Ingress
  terminates HTTPS and proxies HTTP and WebSockets to TCP 3773. Sign in with
  a one-time pairing link, not the pod address printed by a bare `t3 pair`.
- **Desktop:** `t3-agent-vnc.tail32b131.ts.net`, TCP **5999** (TigerVNC:
  `t3-agent-vnc.tail32b131.ts.net::5999`). This is a separate Tailscale
  LoadBalancer with no NodePort. Use the password from `t3-agent-vnc`.

Tailnet grants to the operator's `tag:k8s` devices still apply. Neither endpoint
uses Funnel. The workspace has no Tailscale identity, host port, public load
balancer or Kubernetes API token. Don't run `t3 pair --tailscale` in the pod.

### Pair privately

In a **private, unrecorded terminal on tango**, run:

```sh
/srv/nixos/scripts/t3-agent-pair
```

Open the printed HTTPS link **once within five minutes**. Bookmark only the
server root. The [helper](../scripts/t3-agent-pair) uses non-interactive SSH
to `kilo`, waits for the deployment, checks the Ingress against kilo's
MagicDNS suffix and calls `t3 auth pairing create` in the pod. It refuses
redirected output. Never paste a link, token or password into chat, a command
line, logs or Git.

- Default: **full workspace access**, including the terminal and sudo.
- Add `--token` for a client that asks separately for the server URL and token.
- Add `--read-only` to grant only `orchestration:read` for inspection. This can
  still expose sensitive conversations. Some UI features need more scopes.

Expiry limits **redemption**, not the resulting session. Revoke lost clients
in **Sharing & access**. If locked out, run `t3 auth pairing list` and
`t3 auth pairing revoke ID` for unused links, or `t3 auth session list` and
`t3 auth session revoke SESSION_ID` for signed-in clients, in the workspace
shell below. Identify the specific entry first; issuing a new link does not
revoke existing sessions.

### Desktop and workspace shell

For VNC, read the separate password only in a private terminal on `kilo`:

```sh
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
kubectl -n t3-agent get secret t3-agent-vnc -o jsonpath='{.data.password}' | base64 --decode
```

Classic VNC uses only eight characters. Keep the Tailscale restriction even
with a password. Only `screen` mounts the Secret, but every agent can observe
and control the display. Don't use the shared desktop for sensitive logins.

For a private administrative terminal **inside the workspace**, from `tango`:

```sh
ssh -t kilo 'KUBECONFIG=/etc/rancher/k3s/k3s.yaml kubectl -n t3-agent exec -it deploy/t3-agent -c agent -- bash'
```

## Network boundaries

A namespace-wide policy denies ingress by default. A second policy selects
`app=t3-agent` and permits only the matching operator pods in `tailscale`:
`ingress/t3-agent` to TCP 3773 and `svc/t3-agent-vnc` to TCP 5999. Each peer
must match the parent name, type and namespace together. T3 uses `--lan`
without `--host` to keep its private-address check; x11vnc binds the pod IPv4
address. The operator, not the agent, owns both proxies. Kubernetes nodes and
cluster admins remain trusted; NetworkPolicy isn't a host firewall.

Egress is limited to CoreDNS and public IPv4 TCP 443/22, excluding the LAN,
cluster, link-local and tailnet ranges. This still allows internet access;
do not give agents unrestricted credentials.

## Projects and credentials

Use `~/projects` inside the workspace. The `t3-agent-home` **50 GiB** request
is local-path storage, not an enforced quota or replicated backup. The private
`home` subdirectory is owned by 1000:1000 and mounted only by the installer
and agent. Deleting the claim or namespace **deletes the home**. Back up the
volume securely before destructive changes. `/tmp`, `/dev/shm`, the default
Chrome profile and any sudo-installed system packages are not persistent.

### Sign in once per provider

T3 pairing authenticates the **client**, not the model providers. Use the
[workspace shell](#desktop-and-workspace-shell) as `agent`, not `sudo`. Run
only the commands for the accounts you want. Replace `PROVIDER` with that
CLI's provider ID. Follow device or login prompts on a trusted device.

| T3 provider | Set up inside the workspace | Check inside the workspace |
| --- | --- | --- |
| Claude | `claude auth login` | `claude auth status --text` |
| Codex | `codex login --device-auth` | `codex login status` |
| Pi | `pi auth login PROVIDER --no-browser` or `pi auth login PROVIDER --api-key` | `pi auth check --provider PROVIDER` |
| Hermes (local ACP) | `hermes model` | `hermes auth status PROVIDER` and `hermes acp --check` |

Refresh **Settings → Providers** in T3 and start a new thread with the desired
model. A provider being detected, ACP starting or MCP tools appearing does not
prove that inference is authorized. If a login requires a localhost callback,
remember that the pod's loopback is not your laptop's. Use a supported device
or key flow instead of exposing another port.

For GitHub, prefer a new, read-only deploy key for one repository or an
expiring fine-grained token restricted to the selected repositories. Grant
write access only when needed. Enter tokens at a private HTTPS credential
prompt, not in remote URLs or shell history. Don't copy SSH keys, `gh` state,
model credentials or Telegram bot tokens from another installation. Any agent
running as this user can read credentials saved in the home.

### Installed tools

The [installer](../kubernetes/t3-agent/install.sh) runs as `agent` without sudo
on pod creation. It checks the T3, Hermes and upstream desktop MCP downloads
against pinned SHA-256 hashes. The npm CLIs use isolated prefixes. A normal
restart reuses the installed tools; it does not replace settings or logins.
The [hourly updater](../kubernetes/t3-agent/cli.sh) checks Claude and Codex,
tests a new binary before swapping the link and keeps the previous version.
Pi, Hermes and T3 Code are not part of that loop.

T3 Code runs in the foreground, with pairing output suppressed. Its default
Claude and Codex providers are joined by native Pi and a local `hermes acp`
provider in the [initial settings](../kubernetes/t3-agent/t3-settings.json).
Hermes can start its own loopback-only worker. Its package manager keeps a
separate set of pinned tools under `~/.hermes` (verify with `hermes pm doctor`),
without installing an extra Chromium or computer-use driver. The agent's 6 GiB
memory limit covers all sessions and their browsers. Limit simultaneous builds.

The unprivileged `screen` container has no persistent home. It runs Xvfb `:99`,
Openbox and x11vnc. Only it mounts the VNC Secret. The agent uses the shared X
socket and cookie, not the VNC password. All four CLIs have a `desktop` stdio
MCP entry and [workspace instructions](../kubernetes/t3-agent/instructions.md).
Check `claude mcp get desktop`, `codex mcp get desktop`, `pi mcp list` and
`hermes mcp get desktop --probe`. Use Playwright for routine browsing.

## Health checks

On `kilo`:

```sh
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
kubectl -n t3-agent rollout status deploy/t3-agent --timeout=60s
kubectl -n t3-agent get pods,pvc,networkpolicy,svc,ingress
kubectl -n tailscale get pods -l tailscale.com/parent-resource-ns=t3-agent -o wide
kubectl -n t3-agent exec deploy/t3-agent -c agent -- sh -ec '
  test "$(stat -c %a:%u:%g /home/agent)" = 700:1000:1000
  test "$(sudo -n id -u)" = 0
  test ! -e /var/run/secrets/kubernetes.io/serviceaccount/token
  test ! -e /run/vnc/password
  unshare -Ur true
  head -n1 /proc/self/uid_map
  xdotool getdisplaygeometry'
```

Expect **2/2** Ready, a Bound home, two Ready proxies, a **nonzero second
column** for container UID 0, and `1440 900`. From `tango` without cookies:

```sh
base=https://t3-agent.tail32b131.ts.net
curl -fsS "$base/api/auth/session" | jq -e '
  .authenticated == false and .auth.policy == "remote-reachable" and
  .auth.bootstrapMethods == ["one-time-token"]'
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$base/api/auth/websocket-ticket"
```

Expect `true` then **401**. Check a paired client can connect and VNC still
requires a password. After changing the operator or networking, verify a pod
outside the proxies cannot connect to either Service or pod port, and each
proxy can reach only its own port. From the workspace, public HTTPS should
work; private LAN, tailnet, cluster API and public HTTP should not. Don't
widen selectors to work around an operator label change.

## Host prerequisites

Only `kilo` imports [the host module](../kubernetes/t3-agent/host.nix). It does
not change host sudo policy or expose a container API. Build as the normal login
user, **not** with `sudo podman`. The NixOS user already has subordinate UID/GID
ranges. The inotify and map limits preserve kilo's existing values.

### Browser sandbox

[The generator](../kubernetes/t3-agent/seccomp.go) uses the K3s flake pin's
vendored containerd default profile for x86-64, including its `chroot` rule.
It permits the exact `unshare` and `clone` flags Chromium uses to probe user
namespaces, start its sandbox and fork renderers. It does not grant capabilities,
allow `setns` or `mount`, or change the runtime default for other containers.

The browser container must opt in with `seccompProfile.type: Localhost` and
`seccompProfile.localhostProfile: t3-agent.json`. Pin the pod to `kilo` and
set **`hostUsers: false`** independently: the seccomp profile does not remap
container root. After browser or runtime changes, check the pod's UID map,
`unshare -Ur true` and `chrome://sandbox` (PID, network and seccomp-BPF must
all report **Yes**). Playwright must opt into `chromiumSandbox: true`.

### Check the host

On tango, from the repository root:

```sh
nix build --no-link --print-out-paths \
  .#nixosConfigurations.kilo.config.virtualisation.podman.package \
  .#nixosConfigurations.kilo.config.system.build.t3AgentSeccomp
nix build --impure --no-link .#checks.x86_64-linux.fleet-config
```

On kilo, before building an image:

```sh
podman info --format 'rootless={{.Host.Security.Rootless}} driver={{.Store.GraphDriverName}}'
getsubids "$USER" && getsubids -g "$USER"
sysctl fs.inotify.max_user_watches fs.inotify.max_user_instances vm.max_map_count
sudo readlink -e /var/lib/kubelet/seccomp/t3-agent.json
```

## Build, test and import the image

The [Containerfile](../kubernetes/t3-agent/Containerfile) targets Ubuntu 26.04
on amd64. It includes development tools, Node 24, uv, Playwright, Chrome Stable,
Xvfb, Openbox and x11vnc. It verifies a temporary T3 CLI, runs `t3 browser setup`
and removes the CLI in the same layer. T3's own browser downloads on first use.
The image does **not** include T3 Code, Claude, Codex, Pi, Hermes or their logins.

The default user is `agent` (1000:1000) with **passwordless sudo inside the
container**. Never run the image privileged or with host mounts, runtime sockets
or a Kubernetes token. Sudo requires a writable root filesystem and
`allowPrivilegeEscalation: true` on the agent container. System packages installed
interactively disappear on container replacement. Mount the persistent home at
`/home/agent` and use ephemeral storage for `/tmp` (including the Chrome profile)
and a 1 GiB memory-backed `/dev/shm`.

From the repo root on tango, send **only** the build inputs to kilo:

```sh
set -o pipefail
tar -C kubernetes/t3-agent -cf - Containerfile package.json package-lock.json \
  build-image.sh smoke-image.sh | ssh -T -o BatchMode=yes kilo '
    set -eu
    stage=$(mktemp -d)
    cleanup() { rm -rf "$stage"; }
    trap cleanup EXIT
    tar -C "$stage" -xf -
    "$stage/build-image.sh" --import
  '
```

Omit `--import` to build and test without changing K3s. The helper runs rootless
Podman with the installed seccomp profile, a blank home and no network for the
[smoke test](../kubernetes/t3-agent/smoke-image.sh). It checks sudo, nested user
namespaces, desktop capture, a loopback VNC handshake and sandboxed Playwright
in headless and visible Chrome. Import uses a temporary OCI archive, then checks
both the tag and the image ID through CRI. No registry push or pod deployment.

The last line is the local tag, named after the **image config ID**, not a
registry manifest digest. Record the reviewed tag in [image.txt](../kubernetes/t3-agent/image.txt).
Use `imagePullPolicy: Never` on kilo. If the image is garbage-collected, reimport
it before restarting the pod. A clean rebuild can produce a different ID: the
Ubuntu base and direct downloads are pinned, but apt updates are not frozen.
Refresh Chrome's URL and checksum together when upgrading; no Chrome apt repo
is enabled. Use the preinstalled Chrome from Playwright instead of downloading
another browser:

```js
const { chromium } = require('playwright');
const browser = await chromium.launch({ channel: 'chrome', chromiumSandbox: true });
```

## First deployment

After importing the image and installing the seccomp profile, provision a
**fresh** namespace and Secret once on kilo. Skip this step for the existing
workspace. VNC's classic password protocol uses only eight characters. Generate
them directly into the Secret, not a manifest, command argument or Nix input.

```sh
set -euo pipefail
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
kubectl create namespace t3-agent
kubectl label namespace t3-agent pod-security.kubernetes.io/enforce=baseline
openssl rand -base64 6 | kubectl -n t3-agent create secret generic t3-agent-vnc \
  --from-file=password=/dev/stdin
```

Render and validate from tango:

```sh
manifest=$(nix build --impure --no-link --print-out-paths \
  .#nixosConfigurations.kilo.config.services.k3s.manifests.t3-agent.source)
ssh -T kilo 'KUBECONFIG=/etc/rancher/k3s/k3s.yaml kubectl apply --dry-run=server --validate=strict -f -' < "$manifest"
```

NixOS manages `t3-agent.yaml` in `/var/lib/rancher/k3s/server/manifests/`.
The initial deployment staged **only** this rendered file there atomically,
with the NetworkPolicy in place before the first pod. The Tailscale operator
must already be installed for remote access. Wait for the Ingress hostname and
`TailscaleProxyReady=True` on the VNC Service. No system switch or K3s restart
was needed. A runtime ConfigMap change rolls the deployment, but seeded
files in an existing home must be updated separately. Keep `t3-agent-vnc` out
of Git; after rotation replace the pod to reload the password.

On kilo, verify `kubectl -n t3-agent rollout status deploy/t3-agent` and check
`kubectl -n t3-agent logs deploy/t3-agent -c install`. A warm start should just
report `Workspace ready`. To test persistence when idle, create a test project
and a `/tmp` marker, delete **only** the named pod, wait for its replacement,
and check the PVC, project, tool versions and disappearance of the marker.

## Maintenance

- **Image or Chrome:** back up first. Rebuild, smoke-test, import, update
  `image.txt`, render and dry-run before changing the AddOn. Check
  `sudo k3s crictl inspecti IMAGE` on `kilo` for `ErrImageNeverPull`. Keep the
  previous image and manifest until the new ones pass the health checks.
- **Runtime:** `kubectl -n t3-agent logs deploy/t3-agent -c install` shows
  bootstrap failures. T3's startup output is deliberately discarded to avoid
  leaking links. The hourly updater checks only Claude and Codex. Changing
  bootstrap pins alone won't replace existing T3, Pi or npm executables.
  Review migrations and update existing installations and seeded settings
  explicitly. Rolling back YAML does not roll back the home.
- **VNC rotation:** schedule downtime; replacing the pod interrupts all
  sessions and loses ephemeral state. On `kilo` with the kubeconfig above,
  generate a new password directly into the Secret and reload it:

  ```sh
  set -euo pipefail
  openssl rand -base64 6 | kubectl -n t3-agent create secret generic t3-agent-vnc \
    --from-file=password=/dev/stdin --dry-run=client -o yaml | kubectl -n t3-agent replace -f -
  kubectl -n t3-agent rollout restart deploy/t3-agent
  kubectl -n t3-agent rollout status deploy/t3-agent
  ```

Disabling the Nix option or removing the AddOn file does **not** remove live
resources. For retirement, block remote access first, revoke logins, stop the
workload and preserve the claim until a verified backup exists. Never delete
the namespace as a way to restart the workspace.

## Backup and recovery

The volume is node-local with reclaim policy **Delete**. An etcd backup does
not contain this filesystem. Back up the **entire** `home/` tree, including
hidden settings, credentials, project trees, Git metadata and SQLite sidecars.
Treat the backup as a credential. Keep an encrypted copy off `kilo` and its
decryption key separately. The VNC Secret is not on the volume; regenerate it
if lost. No automatic backup is provisioned here.

1. Schedule downtime. On `kilo` pause just this AddOn and stop writes. Don't
   rebuild, reapply or restart K3s during maintenance.

   ```sh
   set -euo pipefail
   export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
   skip=/var/lib/rancher/k3s/server/manifests/t3-agent.yaml.skip
   sudo touch "$skip"
   kubectl -n t3-agent scale deployment/t3-agent --replicas=0
   kubectl -n t3-agent wait --for=delete pod -l app=t3-agent --timeout=120s
   pv=$(kubectl -n t3-agent get pvc t3-agent-home -o jsonpath='{.spec.volumeName}')
   volume=$(kubectl get pv "$pv" -o jsonpath='{.spec.local.path}')
   test "$volume" = "/var/lib/rancher/k3s/storage/${pv}_t3-agent_t3-agent-home"
   printf 'VOLUME=%s\n' "$volume"
   sudo stat -c '%F %a %u:%g %n' "$volume/home"
   ```

2. Confirm the path belongs to this claim on `kilo` and `home` is a directory
   owned by `1000:1000`, mode `700`. Use your trusted backup tool with this
   source, preserving numeric IDs, modes, symlinks and hard links. For example,
   with `age` available on `tango`, set `VOLUME` to the **verified PV directory**
   above, `RECIPIENT` to your public age recipient and `BACKUP` to a **new**
   absolute path outside the checkout. Run on `tango`:

   ```sh
   set -euo pipefail
   set -o noclobber
   umask 077
   [[ $VOLUME =~ ^/var/lib/rancher/k3s/storage/pvc-[0-9a-f-]+_t3-agent_t3-agent-home$ ]]
   [[ $BACKUP == /* && ! -e $BACKUP ]]
   ssh -T -o BatchMode=yes kilo "sudo -n tar --numeric-owner --one-file-system -C '$VOLUME' -cf - home" \
     | age -r "$RECIPIENT" > "$BACKUP.partial"
   mv -n "$BACKUP.partial" "$BACKUP"
   ```

   Verify decryption and a test restore in a private, isolated directory.
   Don't follow links, execute restored programs or unpack untrusted files as
   host root. Never restore over a live home. For recovery, keep the deployment
   stopped and the old tree intact. Restore into a separate staging directory
   on the same filesystem, verify ownership and layout, then swap in the
   verified `home/` directory under the claim root. Don't nest `home/home`.

3. On `kilo`, check the image, seccomp profile and VNC Secret are present.
   Resume only after the volume is ready:

   ```sh
   sudo rm -- /var/lib/rancher/k3s/server/manifests/t3-agent.yaml.skip
   kubectl -n t3-agent scale deployment/t3-agent --replicas=1
   kubectl -n t3-agent rollout status deployment/t3-agent --timeout=10m
   ```

   Repeat the [health checks](#health-checks) and check projects, provider
   settings and desktop access. A restored database can revive old sessions;
   restrict client access until you've reviewed sessions and revoked stale
   credentials.

## Staged installation before the next NixOS switch

The initial installation avoids upgrading K3s and the kernel just to add a
builder. Podman is in the login user's Nix profile. The kubelet profile symlink
is a root-owned Nix GC root, at the same path the module manages with tmpfiles.
The NixOS default registry policy (`pkgs.skopeo.policy`) is staged separately,
without overriding the user's or host's registry policy. `build-image.sh` selects
it automatically when the system policy is absent. For manual `podman build`
and `podman save`, use a dedicated build shell on kilo with:

```sh
export XDG_CONFIG_HOME="$HOME/.local/state/t3-agent"
test -r "$XDG_CONFIG_HOME/containers/policy.json"
```

After a reviewed switch, verify the system Podman package, `/etc/containers/policy.json`
and the tmpfiles link. Then stop using this override, remove only the staged
`podman` entry from `nix profile list` with `nix profile remove podman`, and
remove the two staging symlinks `containers/policy.json` and `policy` under
`~/.local/state/t3-agent/`. Do not remove the kubelet profile while any pod
references it: the next container start would fail.
