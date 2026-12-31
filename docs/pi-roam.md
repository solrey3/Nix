# Pi Roam on k3s

[Pi Roam](https://pi.dev/roam) is an alpha browser workspace, separate from the
[Telegram Pi agent](pi-agent.md). The [upstream guide](https://docs.earendil.com/pi/latest/roam)
and [server README](https://github.com/earendil-works/pi/tree/main/apps/roam)
cover the apps, plugins and reverse proxy requirements.

## Sign in

From a private terminal on `tango`, generate a fresh owner link:

```sh
/srv/nixos/scripts/pi-roam-login
```

The helper uses SSH to `kilo`, reads the Ingress hostname and runs
`pi-roam login --link --public-host HOST` inside the running container. Open
the **HTTPS** link in a current browser on Tailscale. It grants owner access,
works once within 10 minutes, and replaces any previous unused link. Do not paste it into chat, logs or bookmarks. Bookmark only
<https://pi-roam.tail32b131.ts.net/>. The server's startup links are discarded.
For another device use **Your settings → Sign-ins and security → Sign in another
device**. For another person use a scoped invite, not the owner link.

Choose a model provider on Home or in **Settings → + New → Model provider**.
No existing model logins, SSH keys or Git credentials are imported. Radius is
not required; leave its remote access off. **This device** is the container,
not `kilo` or `tango`. Use folders under `/data/home` for persistent projects.

## SSH

Use **short names** such as `tango` and `kilo`, port **22**. The list is
`custom.k3sCluster.piRoam.sshHosts` in [kilo's configuration](../hosts/kilo/default.nix).
These names resolve inside Roam to per-machine cluster Services, **not** the
LAN or the machine's numeric Tailscale IP. Full MagicDNS names are for the
proxy, not the Roam client. The destination must be online and running SSH.

1. In **Settings → New → Machines → SSH host**, enter the short name and a
   remote account. Choose **Pi's key** and authorize only the displayed public
   key for that account. Prefer a separate, unprivileged account. Access to
   `budchris` on `tango`, for example, would grant fleet administration.
2. **Test connection**. Compare the fingerprint with the host's own public key
   via a trusted console (e.g. `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`)
   before trusting it. Save after a successful test. Roam installs pi-env on
   supported targets; it stores its SSH credentials in its vault.
The terminal's `ssh USER@tango` uses the container user's own OpenSSH
credentials, not the plugin's vault. Neither method imports keys from the
host or the Telegram agent. The route alone does not authorize a login.

**If you see `Permission denied (publickey)`**, compare the key in the current
Roam form with the remote account's `~/.ssh/authorized_keys`. The comment
`pi-roam-ssh` is the same for every managed key. Unsaved keys live in memory
for only 15 minutes and are lost on server restart. Reopen the form after a
restart, authorize the current public key, test and save within that window.
On a key-only server, run Roam's displayed install command on the destination
as the target user; leave **Install it with the password** unchecked.

A separate `pi-roam-ssh.yaml` AddOn configures one [Tailscale egress
ProxyGroup](https://tailscale.com/docs/kubernetes-operator/egress) with
`tag:k8s` and one TCP 22 mapping per allowed name. Destinations see the
operator-managed `pi-roam-ssh-0` identity, not `kilo` or the HTTPS proxy.
Tailnet grants must allow that traffic. Reserve the group for Roam's SSH
Services only. NetworkPolicies on both sides restrict the connection to Roam
and this proxy's translated TCP ports (10000–10999 in operator 1.104.2).
Recheck that range and the proxy labels before upgrading the operator.

Check on `kilo` with `KUBECONFIG=/etc/rancher/k3s/k3s.yaml`:

```sh
kubectl get proxygroup pi-roam-ssh
kubectl -n pi-roam get svc
kubectl -n pi-roam exec deploy/pi-roam -c pi-roam -- ssh-keyscan -T 10 -t ed25519 tango | ssh-keygen -lf -
```

The last command checks the route, not trust or authentication. After changing
`sshHosts`, deploy the rendered SSH AddOn and verify removed Services are gone.
To disable all routes remove the AddOn file, delete its ExternalName Services
and ProxyGroup, then delete its two `pi-roam-ssh` policies. Removing a file
alone does not remove live objects. Revoke remote authorized keys separately.

`pi-roam` is an HTTPS Ingress, not an SSH server. For an administrative shell
inside the container from `tango`, use the existing SSH route through `kilo`:

```sh
ssh -t kilo 'KUBECONFIG=/etc/rancher/k3s/k3s.yaml kubectl -n pi-roam exec -it deploy/pi-roam -c pi-roam -- bash -l'
```

## Deployment

`custom.k3sCluster.piRoam.enable` is enabled on `kilo` only. Nix builds the
Linux x64 image from pinned source, Node, npm dependencies, model catalog and
pi-env, using upstream's `release:roam:local`. The 1.11.0 release predates
`--host` and `--public-host`; see [the pinned source](https://github.com/earendil-works/pi/tree/a6f957f279b5ae6285b0e72070719d962ba17c20/apps/roam).
The image is tagged by Nix, not pushed to a registry. `services.k3s.images`
preloads it on the same node as the PVC. The separate `pi-roam.yaml` AddOn
comes from `kubernetes/pi-roam/manifests.yaml.in`; do not apply the template.

Build and inspect just these artifacts from the repo root:

```sh
nix build .#nixosConfigurations.kilo.config.system.build.piRoamImage -o /tmp/roam-image
nix build .#nixosConfigurations.kilo.config.services.k3s.manifests.pi-roam.source -o /tmp/roam.yaml
nix build .#nixosConfigurations.kilo.config.services.k3s.manifests.pi-roam-ssh.source -o /tmp/roam-ssh.yaml
```

For the initial deployment without a full NixOS switch, the verified tarball
was installed on `kilo` at `/var/lib/rancher/k3s/agent/images/pi-roam.tar.gz`,
then the rendered manifest at `/var/lib/rancher/k3s/server/manifests/pi-roam.yaml`.
SSH uses `pi-roam-ssh.yaml` in the same manifests directory after the Roam
namespace and operator CRDs exist. Do not apply the SSH templates separately.
K3s watches both directories. Stage files outside the watched directories and
rename into place only after verifying their checksums. Confirm the exact tag
with `sudo k3s crictl inspecti IMAGE` before replacing the manifest. Once a
NixOS switch has provisioned the image through `agent/images/nixos/`, the
manually staged tarball is redundant.

The existing [Tailscale operator](tailnet-web.md) terminates HTTPS and forwards
HTTP and `/chord` WebSockets to a ClusterIP. `--public-host` admits the exact
MagicDNS name on each start, not a public tunnel. No Funnel, NodePort or LAN
listener. Tailnet grants still apply; Roam's sign-in is separate. The network
policy selects only the matching operator proxy for ingress. Egress is limited
to CoreDNS, public IPv4 TCP 443 and the dedicated SSH proxy described above.
Cluster administrators and the local node remain trusted. Roam can execute
code as the container user; trust plugins and collaborators accordingly.

Check from a tailnet client:

```sh
ssh kilo 'export KUBECONFIG=/etc/rancher/k3s/k3s.yaml; kubectl -n pi-roam get deploy,pod,pvc,svc,ingress; kubectl -n pi-roam exec deploy/pi-roam -- pi-roam status'
curl -fsS -o /dev/null -w '%{http_code}\n' https://pi-roam.tail32b131.ts.net/
```

## Storage and maintenance

One replica, `Recreate`, non-root, no Kubernetes token or host mounts. The
10 GiB `pi-roam-data` local-path claim is **not HA**. Deleting the namespace
or claim can delete the data. Monitor disk usage; the request is not a quota.
Before upgrades, review upstream migrations and make an encrypted off-node
backup of the entire `home/` directory on the PVC (mounted at `/data/home`),
including SQLite sidecars and the hidden vault key beside the Roam data
directory. Roam's own app backups omit that key; keep the recovery key
separately. An image rollback does not roll back data.

To stop before an offline backup, run on `kilo`:

```sh
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
sudo touch /var/lib/rancher/k3s/server/manifests/pi-roam.yaml.skip
kubectl -n pi-roam scale deployment/pi-roam --replicas=0
kubectl -n pi-roam wait --for=delete pod -l app=pi-roam --timeout=120s
```

After the backup, remove only `pi-roam.yaml.skip`, scale to one and check
`kubectl -n pi-roam rollout status deployment/pi-roam`. Do not rebuild the
host or reapply the manifest during maintenance. Disabling the Nix option alone
does not remove already-created Kubernetes objects.
