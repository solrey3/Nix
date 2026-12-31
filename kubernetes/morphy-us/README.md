# Morphy-Us on kilo

The target is <https://morphy-us.tail32b131.ts.net/>. The existing Tailscale
operator terminates TLS. There is no application login: tailnet policy controls
access. The certificate hostname is public in certificate transparency logs,
not the service. No Funnel, LAN listener, PVC, application credentials or
server-side chess engine. A NetworkPolicy permits only the matching standalone
operator proxy to reach Caddy and denies pod egress. Training data stays in the
client browser, scoped to its origin. Export and restore it via Settings when
moving between origins or devices.

## Build and verify a release

The app repository is private. Do **not** vendor the source or built site in
this repository, publish the image, or send these artifacts to public caches.
Only the recursive hash of the reviewed site is pinned in `default.nix`.
From a clean private application checkout on tango (Node 24):

```sh
npm ci && npm test && npm run build
site=$(nix store add --name morphy-us-dist dist)
nix hash path "$site"
```

For an update, review the output and change `hash` in `default.nix` to match.
Preserve the reviewed `dist/` including its engine and licenses. From the
fleet repository, build the pinned site, image and standalone AddOn. The
`result-*` links are ignored by Git and keep the artifacts alive locally.

```sh
cd /srv/nixos
out=kubernetes/morphy-us
nix build .#nixosConfigurations.kilo.config.system.build.morphyUsSite -o "$out/result-site"
test "$(readlink -f "$out/result-site")" = "$site"
nix build .#nixosConfigurations.kilo.config.system.build.morphyUsImage -o "$out/result-image"
nix build .#nixosConfigurations.kilo.config.services.k3s.manifests.morphy-us.source -o "$out/result-manifest"
ssh kilo 'KUBECONFIG=/etc/rancher/k3s/k3s.yaml kubectl apply --dry-run=client --validate=strict -f -' < "$out/result-manifest"
```

## Deployment

Kilo builds its own NixOS closure. Before deploying a release to kilo, stage
the pinned site there too. No GitHub credential or registry login is needed:

```sh
site=$(readlink -f /srv/nixos/kubernetes/morphy-us/result-site)
nix copy --to ssh://kilo "$site"
ssh kilo "mkdir -p ~/.local/state/morphy-us && nix-store --realise '$site' --add-root ~/.local/state/morphy-us/site"
```

The kilo module adds the Nix-tagged image to `services.k3s.images` and the
rendered manifest to `services.k3s.manifests`. A normal reviewed kilo switch
installs both. The pod is pinned to the node with that image and never pulls.
Do not apply the template or the private repository's generic Docker manifest.

For a targeted rollout without switching the rest of the host, use the same
K3s staging procedure as [Pi Roam](../../docs/pi-roam.md#deployment). Copy
and verify the **contents** of `result-image` and `result-manifest`, not the
local symlinks. Atomically install the image archive on kilo under
`/var/lib/rancher/k3s/agent/images/morphy-us.tar.gz` first. Verify its exact
tag with `sudo k3s crictl inspecti IMAGE` before atomically installing the
rendered AddOn at `/var/lib/rancher/k3s/server/manifests/morphy-us.yaml`.
Keep previous versions outside the watched directories for rollback. Once the
NixOS-managed preload is in place the manually staged archive is redundant.

```sh
ssh kilo 'export KUBECONFIG=/etc/rancher/k3s/k3s.yaml; kubectl -n morphy-us rollout status deploy/morphy-us --timeout=120s && kubectl -n morphy-us get ingress'
curl -fsSI https://morphy-us.tail32b131.ts.net/
curl -fsSI https://morphy-us.tail32b131.ts.net/engine/stockfish-19-lite-single.wasm
```

Wait for the Ingress address and certificate. Verify HTTPS without disabling
certificate checks and confirm `application/wasm`. Roll back by restoring the
previous site hash, image and matching manifest together. Removing a K3s
manifest file by itself does not delete the deployed Kubernetes objects.
