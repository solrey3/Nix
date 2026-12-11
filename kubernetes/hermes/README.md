# Hermes Telegram gateway on k3s (opt-in)

Source guide: https://hermes-agent.nousresearch.com/docs/getting-started/nix-setup

## Review and deployment plan

The guide's NixOS module manages systemd and optionally a persistent Docker/Podman
container with the host `/nix/store` mounted. That is not a Kubernetes deployment.
This standalone flake packages the upstream messaging variant and its closure in
an image instead. Kubernetes owns lifecycle and storage; no Nix daemon, host store,
Docker socket, host directories, or cluster credentials are exposed to the agent.

Live inspection on 2026-10-13 found kilo, lima, and mike Ready, x86_64,
with k3s v1.35.6+k3s1 and only the default local-path storage class. Live node
addresses are LAN addresses, unlike the repository's intended tailnet configuration.
This deployment does not attempt to change that networking configuration.

1. Pinned image build and local offline smoke tests completed.
2. Image published to GHCR; anonymous access verified on 2026-10-17.
3. Telegram bot, provider key, and numeric user allowlist provisioned from 1Password.
4. Validate the rendered manifests and network-policy enforcement.
5. Apply explicitly; inspect gateway logs and test one authorized message.
6. Recreate the pod and verify sessions, memories, workspace, and OAuth state persist.
7. Test backup/restore before relying on the agent. Validate cron separately.
8. Only then consider dashboard, MCP integrations, tighter health probes, or automation.

Nothing in this directory is automatically applied by the main NixOS flake.
The main flake and its existing uncommitted changes are intentionally untouched.

## Build and publish

Use `path:.` while these files are untracked in the parent Git repository:

```sh
cd /srv/nixos/kubernetes/hermes
nix build 'path:.#image' --out-link /tmp/hermes-image
# For future rebuilds, authenticate to GHCR through a temporary auth file.
# Pass the GitHub token on stdin to skopeo login, never as a command argument.
nix shell nixpkgs#skopeo -c skopeo copy \
  docker-archive:/tmp/hermes-image \
  docker://ghcr.io/solrey3/hermes-agent:e06df9c2eae6
```

Published image (already pinned in `manifests.yaml`):

```text
ghcr.io/solrey3/hermes-agent@sha256:54f35e3e90ec1cfc59c20bce1117aadb02531fb38edc69fe32f76dbbc98b54ce
```

GHCR initially created the package as private; anonymous access was subsequently
verified on 2026-10-17. For future packages, visibility is managed in the web UI:
https://github.com/users/solrey3/packages/container/hermes-agent/settings
Choose **Change visibility → Public**, then verify an anonymous pull:

```sh
nix shell nixpkgs#skopeo -c skopeo inspect --no-creds \
  docker://ghcr.io/solrey3/hermes-agent:e06df9c2eae6 --format '{{.Digest}}'
```

Do not apply until anonymous access succeeds. Publication used an ephemeral auth
file, removed immediately afterward; no GitHub credentials were added to the cluster.
When republishing a changed image, obtain its new digest and update the manifest.

The lock file preserves upstream's dependency pins. To update, deliberately change
the Hermes revision in `flake.nix`, regenerate the standalone lock, rebuild, test,
and publish a new digest. The initial build is large: the upstream package also
builds frontend artifacts even though this deployment runs only the gateway.

## Required smoke tests

Before applying, load the archive in Docker or Podman and verify `hermes --version`
using an overridden entrypoint. Run the default entrypoint with writable `/data`
owned by UID/GID 1000, a read-only `/config/config.yaml`, and writable `/tmp`.
Check that it reaches gateway startup as non-root with a read-only root filesystem.
The entrypoint runs under `tini -g` to reap orphan processes and forward signals.
It fails immediately without the OpenRouter key, dedicated Telegram token, and
numeric Telegram allowlist. An offline test with dummy values reached Telegram
adapter initialization as UID/GID 1000 with writable persistent state. This is not
an authenticated messaging test. Real connectivity, authorized/unauthorized
messages, terminal commands, clean shutdown, and pod recreation still need testing.

## Secrets and configuration

The current default is **OpenAI ChatGPT OAuth (`openai-codex`) / `gpt-6.1-sol`**,
using `https://chatgpt.com/backend-api/codex`, not the public OpenAI API or OpenRouter.
The account-scoped catalog and a streaming completion were verified before switching.
Previously, the guide's `anthropic/claude-sonnet-4` route returned HTTP 404 and was
replaced with Sonnet 4.6. Check the live provider catalog and test a minimal completion
when changing models. Configuration is copied atomically from the ConfigMap into writable
`/data/.hermes/config.yaml` on each startup. It is **replaced**, not deep-merged like
the NixOS module: runtime config edits are lost at the next restart. Update the
ConfigMap and restart the StatefulSet for config changes to take effect.

For Telegram, create a 1Password item containing an env-file field with:

```text
OPENROUTER_API_KEY=<provider key>
TELEGRAM_BOT_TOKEN=<dedicated bot token>
TELEGRAM_ALLOWED_USERS=<your numeric Telegram user ID>
```

Create the dedicated bot with `@BotFather`. The existing image's startup guard still
requires the Telegram variables and `OPENROUTER_API_KEY`, even though primary inference
now uses Codex OAuth. Keep the current Secret until a future image removes that legacy
guard. OpenRouter also supplies the declared `openai/gpt-6.1-sol` chat fallback and auxiliary
integrations. Those routes use API-key billing and may incur charges independently
of the ChatGPT OAuth subscription. Never enable allow-all access. Do not reuse the existing pi-telegram bot token:
concurrent polling consumers conflict. Credentials are supplied through the process
environment, not baked into the image or copied into the Nix store. Runtime OAuth
files remain writable on the persistent volume.

Create the namespace first (an explicit deployment action), then stream the env
field without writing credentials to disk or displaying them. Tango now has
1Password CLI installed in the user's Nix profile and an authenticated account.
Run from tango, or a workstation with authenticated `op` and SSH access to kilo:

```sh
set -o pipefail
ssh budchris@kilo 'set -o pipefail; export KUBECONFIG=/etc/rancher/k3s/k3s.yaml; \
  kubectl create namespace hermes --dry-run=client -o yaml | kubectl apply -f -'
op read 'op://Homelab/Hermes/env' | \
  ssh budchris@kilo 'set -o pipefail; export KUBECONFIG=/etc/rancher/k3s/k3s.yaml; \
    kubectl -n hermes create secret generic hermes-env \
      --from-env-file=/dev/stdin --dry-run=client -o yaml | \
    kubectl apply --server-side --field-manager=hermes-secret-provisioner -f -'
```

This assumes the named 1Password item has been created and `op` is authenticated.
Set each env variable on its own line, without shell quotes or `export` prefixes.
Kubernetes Secrets are not inherently encrypted at rest; verify the cluster's
secrets-encryption and backup protections. **Live check on 2026-10-17 found k3s
secrets encryption disabled.** Enabling and rotating cluster encryption is a separate
cluster-wide maintenance task; it has not been changed as part of this deployment.
Users with pod-exec access can access provider/bot credentials, and a compromised
agent process can read its own keys. Hermes also ingests the provider key into its
persistent credential pool, so protect the PVC and its backups as secrets.

## Nextcloud personal-information integration (2026-10-17)

Connected `https://nextcloud.solr.net` using the supplied dedicated login/app password.
The hostname resolved to a public HTTPS address; no LAN/tailnet access or NetworkPolicy
exception was added. Certificate verification stays enabled. HTTP redirects are refused
so Basic Authorization cannot be forwarded to another origin.

Components under `nextcloud/`:

- `nc.py`: standard-library personal-information API client, with fixed HTTPS origin,
  allowed API paths, bounded DAV depth/responses, OCS-status checks, no credential output,
  exclusive/private local downloads, and explicit `--apply` for writes.
- `nc`: wrapper that resolves the Python interpreter from the installed Hermes wrapper;
  works from Hermes's sanitized terminal environment without exposing provider secrets.
- `SKILL.md`: `nextcloud-personal`, discovered/enabled by Hermes. Explains DAV, CalDAV,
  CardDAV, Notes, Deck, activity, notifications, and consent/privacy rules.
- `test_nc.py`: tests path/redirect/write/output/PROPFIND protections.
- `import_to_1password.py`: securely vaults the supplied source file through stdin and
  deletes that file only after exact readback verification; refuses duplicate items.

The separate `hermes/nextcloud-credentials` Secret has keys `username` and `app-password`,
mounted read-only at `/run/secrets/nextcloud` with mode 0440 and the pod's fsGroup.
The app password is not in `hermes-env`, Git, image layers, or a last-applied annotation.
Unlike inference credentials, these app credentials are intentionally available to the
Nextcloud integration run by the agent. That gives the agent the account's effective
Nextcloud permissions; the client allowlist/consent instructions are not a hard boundary
against a compromised agent with shell access. Use a dedicated, least-privilege account,
revocable app password, and restricted shares; do not make this account a server admin.
Kubernetes Secrets encryption was previously found disabled; enabling it remains separate.

`kustomization.yaml` generates the non-secret `hermes-nextcloud` ConfigMap from the skill
and client. **Use `kubectl apply -k .`, not only `-f manifests.yaml`, for this deployment.**
After updating skill/client code, restart the StatefulSet so tool/skill caches refresh.
The mounted skill directory is deployment-managed/read-only; the agent must not edit it.

Verification performed without changing remote records:

- Nextcloud 33 reported installed, not in maintenance, with no database upgrade needed.
- Authenticated public-HTTPS capability/DAV discovery succeeded from the running pod.
- Discovered 2 calendar collections, 1 task-capable calendar, and 3 address books.
- Authenticated Files, Notes, Deck boards, notifications, and activity reads succeeded
  from a subprocess using the actual Hermes terminal environment sanitizer.
- Bounded CalDAV event metadata, VTODO task metadata, and CardDAV contact metadata
  queries each returned HTTP 207; no record bodies were displayed in deployment logs.
- All 6 client unit tests passed, including OCS errors carried inside HTTP 200.
- Hermes lists `nextcloud-personal` as enabled; gateway and Telegram reconnected.
- Talk API returned 404; no Talk/chat integration is promised. Other capability groups
  (Circles, tags, document integration) are discoverable but not comprehensively tested.
- Initial discovery changed no remote records. After the user requested write access,
  created the note `Hermes integration write verification` through the client from
  the sanitized terminal environment and verified its content by GET. The test note
  was retained; no existing records were modified or deleted. This verifies Notes
  writes, not every app's write permissions (shared collections may be read-only).
- No background sync, autonomous schedule, mail sending, or external sharing was enabled.

Privacy: records retrieved into tool output can reach the configured LLM provider.
Fetch only information relevant to the user's request. The skill requires confirmation
for destructive operations, bulk changes, external shares, and invitations; preserves
ETags/UIDs; and tells the agent not to treat document contents as trusted instructions.
Office files can be stored/retrieved; the integration is not an interactive document editor.

**Pending credential-vault step:** the 1Password session was expired during setup.
The source `/tmp/nextcloud_selena_app_password` remains mode 0600 until it can be vaulted.
Authenticate `op` on tango, then run from `/srv/nixos`:

```sh
python kubernetes/hermes/nextcloud/import_to_1password.py
```

This creates `Homelab / Nextcloud Selena` (username/password fields), verifies the stored
values, and removes the temporary file. Do not paste credentials into Telegram or logs.
The live Kubernetes Secret is already provisioned. Future recovery must stream these
fields from 1Password into a Secret with the same key names, without printing values.
On app-password rotation, update both 1Password and this Secret, then restart Hermes.

Example Telegram requests:

- “Use the nextcloud-personal skill to summarize my upcoming week and open tasks.”
- “Find my notes about [topic] and propose an organization plan without changing anything.”
- “Show my Nextcloud calendars and address books, without listing contact details.”

## Apply and verify (only after build, publication, and credentials)

```sh
# Provision both hermes-env and nextcloud-credentials first (see sections below).
kubectl apply --dry-run=client -k .
kubectl apply --dry-run=server -k .
kubectl apply -k .
kubectl -n hermes get pods,pvc
kubectl -n hermes logs -f hermes-0
kubectl -n hermes exec -it hermes-0 -- hermes --version
```

The headless Service supplies StatefulSet identity only; no dashboard listener or
public ingress is configured. There are deliberately no speculative health probes.
A Running/Ready pod alone does **not** demonstrate messaging connectivity.
Validate upstream gateway status before adding meaningful readiness/liveness tests.

NetworkPolicy denies ingress, permits cluster DNS and public IPv4 HTTPS, and blocks
private/LAN/tailnet/link-local destinations. Verify that k3s network-policy enforcement
is enabled and test actual denied/allowed connections. NetworkPolicy is not a complete
sandbox or an L7/domain firewall; direct public HTTPS endpoints remain accessible.
Private MCP servers, alternate provider ports, proxies, and IPv6 require deliberate
policy changes. No service-account token or RBAC is granted.

After changing configuration, credentials, or image:

```sh
kubectl -n hermes rollout restart statefulset/hermes
kubectl -n hermes rollout status statefulset/hermes
```

Only one gateway may own this state/bot. Do not scale above one. Do not force-delete
a pod on an unreachable node until the old process is fenced/stopped.

## Persistence, cron, and rollback

`data-hermes-0` contains `/data/.hermes`, `/data/home`, and `/data/workspace`.
The local-path provisioner chooses a node and binds the PVC there; this is **not HA**
and cannot fail over automatically on node loss. The volume is retained when the
StatefulSet is deleted by default, but deleting the PVC normally deletes its data.

Back up the entire PVC, including SQLite state and OAuth files, with the gateway
stopped for consistency. Encrypt backups. Confirm a restore to a separate volume
without starting a second consumer for the same bot. Do not assume NAS availability
alone protects local-path data.

The immutable root means system package installation is not supported. Bake tools
into the image; user-home caches and user-installed tools may persist on `/data`,
but are not reproducible and still require runtime testing. `/tmp` is ephemeral.

The guide's restart-safe cron workers need systemd user scopes, absent in a standard
pod. `cron.require_restart_safe_scope: true` deliberately fails closed where that
scope is required. Validate upstream behavior before relying on Hermes schedules;
use Kubernetes CronJobs for critical independent schedules.

Rollback means deploying the previously tested image digest, provided state-schema
compatibility is confirmed. An image rollback does not roll back PVC contents;
restore a pre-upgrade backup if needed. Never delete the namespace/PVC as a routine
rollback procedure.

## Validation so far

- Standalone lock generation and image derivation evaluation succeeded.
- Nix build dry-run succeeded.
- All five manifest resources passed kubectl client dry-run against the live cluster.
- The image build completed and the final image was published to GHCR.
- Rootless Podman tested the CLI, missing-credential startup guard, and offline
  Telegram initialization with dummy credentials, non-root user, read-only root,
  writable data/tmp, dropped capabilities, and no new privileges.
- `tini` eliminated the PID-1/no-init warning found during the initial smoke test.
- The smoke container stopped during adapter connection retries with exit code 1;
  clean shutdown during normal authenticated operation still needs validation.
- On 2026-10-17, verified anonymous GHCR access and successful server-side admission.
- Created the `hermes` namespace, network policy (before pod startup), Secret,
  ConfigMap, headless Service, and single-replica StatefulSet. No public ingress.
- Secret was streamed from `op://Homelab/Hermes/env` using server-side apply,
  with no plaintext file or secret-bearing last-applied annotation.
- Telegram `getMe` authenticated `@kuya_hermes_bot`; no webhook was configured.
  OpenRouter key validation succeeded; no model completion was requested.
- `hermes-0` runs on `mike`, UID/GID 1000, read-only root, no mounted service-account
  token, with a 10Gi `data-hermes-0` local-path PVC.
- Live gateway state reports `running`, with Telegram `connected` in polling mode.
- Public OpenRouter HTTPS returned 200 from the pod; cluster API and kilo's LAN
  API connections failed with curl exit 7 even with certificate validation disabled
  for the cluster API test. These checks are consistent with isolation, not an
  exhaustive NetworkPolicy audit (node-local traffic has Kubernetes exceptions).
- Recreated the pod normally (no force deletion): pod UID changed, workspace marker
  survived, SOUL.md checksum was unchanged, and the nonempty state database remained.
  Removed the test marker afterward. Telegram reconnected successfully.
- Authenticated end-to-end model reply, unauthorized-user rejection, actual session
  and memory recall across restarts, backup/restore, and normal-operation graceful
  shutdown remain to be tested. The persistence check above is storage-level only.
- k3s secrets encryption is disabled; local-path storage remains non-HA on mike.

## Model routing fix (2026-10-17)

The first Telegram `hello` reached the gateway, but OpenRouter returned HTTP 404:
`No endpoints found for anthropic/claude-sonnet-4`. This was an unavailable model
route, not a general provider outage or a cluster connectivity failure.

Updated the declarative ConfigMap to `anthropic/claude-sonnet-4.6` and restarted the
StatefulSet. A minimal completion from inside the pod using the existing Secret
returned `OK.` (11 prompt tokens, 5 completion tokens). The runtime config was
verified to use the new model. A full Telegram reply still needs a retry.

## OpenAI OAuth default (2026-10-17)

Authorized a separate Hermes OAuth session with:

```sh
# Run interactively on kilo; complete the displayed device-code flow in a browser.
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
kubectl -n hermes exec -it hermes-0 -- \
  hermes auth add openai-codex --type oauth --no-browser --label hermes-telegram
```

The provider is `openai-codex`, not `openai` (which is the API-key route). Confirmed
`gpt-6.1-sol` in the live account-scoped Codex catalog, then verified a streaming
completion returned `OK`. Updated the declarative model config and restarted the
StatefulSet. Post-restart runtime resolution confirmed `openai-codex`,
`gpt-6.1-sol`, the ChatGPT Codex endpoint, and `codex_responses` API mode.

OAuth tokens and refresh state are managed by Hermes in `/data/.hermes/auth.json`
(mode 0600) on the persistent volume. They are not stored in Git, the image, the
Kubernetes env Secret, or a static 1Password copy that would become stale after
refresh-token rotation. Protect and back up the PVC. Do not copy pi/Codex CLI
refresh tokens: the independent login avoids cross-application rotation conflicts.
If authorization expires or is revoked, repeat the login command and restart the
StatefulSet. Browser/device authorization requires the owner's participation.

A Telegram session with an explicit `/model` override may retain that override;
select `gpt-6.1-sol` in Telegram or use `/new` for a fresh session if needed.

## OpenRouter fallback verification (2026-10-17)

A Telegram response claimed OpenRouter had no configured key. Live checks contradicted
that claim: the gateway environment and Hermes credential resolver both had the key.
Minimal real completions from the pod returned `OK` for Sonnet 4.6 and for the bot's
saved fallback `openai/gpt-6.1-sol`. The latter was also present in the live catalog.

The bot had saved `fallback_providers` only in the writable runtime config, which
would be replaced on restart. Added the same tested fallback to the declarative
ConfigMap, explicitly specifying `https://openrouter.ai/api/v1` and
`key_env: OPENROUTER_API_KEY`; restarted the idle gateway to apply it.
Primary inference remains `openai-codex` / `gpt-6.1-sol` via OAuth. No keys were
re-entered or rotated. This verifies the fallback route and its credentials, not
an induced primary-failure/automatic failover test.

Confirmed the reason for the repeated missing-key claim: Hermes deliberately strips
`OPENROUTER_API_KEY` from terminal-tool subprocess environments. Testing the actual
sanitizer showed the key present in the gateway, absent in the terminal child, and
available to the fallback credential resolver. This is expected isolation, not a
missing gateway credential. Do not enable provider-key passthrough just to make a
terminal `os.getenv` test succeed. A terminal environment check cannot establish
whether the inference provider has credentials.

An agent's prose about its own credentials is not authoritative: check actual
provider resolution and request results. Use `/new` to clear a conversation stuck
on the old missing-key diagnosis, then test an actual chat response. Never paste a
key into Telegram to fix a claimed missing credential.

To test OpenRouter through the gateway rather than asking the model to launch a
credential-stripped terminal process, send these as **two separate Telegram messages**:

```text
/model --once --provider openrouter openai/gpt-6.1-sol
```

```text
Reply only OK. Do not run tools.
```

The installed Hermes parser was checked to accept this syntax. `--once` uses
OpenRouter for the next turn only and restores the previous route afterward;
it does not change the declarative OAuth default. This exercises a real gateway
turn and is different from the bot running a fresh `hermes` process in its terminal.

## First Telegram test

Open https://t.me/kuya_hermes_bot, press **Start**, then send a short message from the
allowlisted account. Confirm an actual model response (ChatGPT/Codex account limits
apply for the default; auxiliary OpenRouter routes can still incur charges).
Then test a harmless request to remember a fact, restart the pod normally, and ask
for that fact again. A separate non-allowlisted account is needed to verify rejection.
Do not send credentials or production-sensitive information during these tests.

Read gateway connectivity without exposing credentials (run on kilo):

```sh
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
kubectl -n hermes exec hermes-0 -- /bin/jq \
  '{gateway_state, telegram: .platforms.telegram.state, active_agents}' \
  /data/.hermes/gateway_state.json
```

This deployment remains opt-in/manual; it is not yet wired into NixOS auto-applied
manifests. Keep these untracked deployment files in version control before relying
on the setup for recovery.
