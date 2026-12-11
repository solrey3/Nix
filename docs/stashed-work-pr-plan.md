# Stashed work: PR recovery plan

## Current cleanup handoff

The remaining uncommitted work is now being captured on
`cleanup/uncommitted-work` for a single draft review PR. The focused-PR sequence
below is the historical recovery plan, not a claim that those PRs were opened.
This snapshot includes workload sources and an opt-in Nix module, but no host
activation or new Tango SSH authorization. Review those changes separately;
merging this snapshot is not approval to rebuild or deploy.

Fresh offline validation: 29 unit tests passed (GitHub/runtime provisioning,
Fabric fallback, Nextcloud), recovered Python sources and Deejay Node syntax
passed, and the five changed/new Nix entry points parsed successfully.
Credential-pattern matches were reviewed as format checks and dummy fixtures;
no vault-backed scan was run. The offline manifest assertions passed with
PyYAML from the Nix store; kubeconform and ShellCheck remain unavailable locally.
No live service, cluster, vault, or provider operations were performed.

## Recovery checkpoint

- Updated local main to origin/main at `59ce1cc`.
- Recovery branch: `review/stashed-work-pr-plan`.
- Original backup: `stash@{0}` (`WIP before switching to main`); do not drop it until recovery is verified.
- All 17 tracked-path conflicts are resolved. Three formerly untracked tailnet files already exist on main; comparison found the two YAML files identical and the stashed runbook older than main's Jellyfin LAN-access and cluster-grant warnings. Retained main's versions. Their stashed versions remain in `stash@{0}^3`.
- This is an inventory/plan, not validation or deployment approval. No PRs have been opened and no workloads have been changed.

## Reconciliation rules

Preserve current main's centralized fleet/host settings, rendered homelab manifest, Oscar display fixes, Quebec power/screenshot/keyring fixes, and Jellyfin LAN compatibility. Do not resolve wholesale in favor of the older stash.

Sway retirement, desktop defaults, shared AI/editor tooling, and private Tailscale web access have already landed in main in some form. Compare exact behavior before carrying forward residual hunks; do not reopen duplicate PRs. In particular, the stash's ClusterIP-only Jellyfin change predates the merged LAN-access restoration.

## Proposed PRs

| Order | Scope | Files / review notes | Required validation |
| --- | --- | --- | --- |
| 1 | Radio bookmarks and Alpha instructions | `docs/radio.md`, `playlists/radio.m3u`, one README link; no automatic playback or deployment | Validate playlist entries and documented MPD paths; network checks optional and separately reported |
| 2 | Deejay source snapshot | `services/deejay/`; keep standalone and inactive; review local AGENTS instructions before edits | Node syntax check, Python parse, secret scan; do not start the service |
| 3 | Wallpaper recolor and consistency | SVG/PNG assets and removal of unused old assets; main already wires the shared PNG with desktop/Plasma gating, so no module changes are needed | Check PNG/SVG correspondence, host gating and all wallpaper references before deleting old assets; Nix evaluation |
| 4 | Hermes base deployment | Standalone flake/lock, base manifests and README under `kubernetes/hermes/`; keep manual/opt-in | Pinned-image/license/security review, manifest rendering, non-root/read-only runtime checks; distinguish historical runbook claims from fresh tests |
| 5 | Hermes Nextcloud integration | `kubernetes/hermes/nextcloud/`, kustomization and associated manifest/docs changes; based on PR 4 | Unit tests, credential-handling review, no live writes; ensure base PR does not reference missing Nextcloud resources |
| 6 | Pi agent workload/runtime | `kubernetes/pi-agent/`, `docs/pi-agent*.md`; separate operator-only manifests from auto-applied resources | Read local AGENTS, run offline tests and secret scanner after inspecting their behavior; review image licensing/private registry, RBAC, network policy, PVC/backup and provider billing |
| 7 | Pi fleet integration and Tango authority | `piAgent.enable` option/manifest registration, kilo opt-in, dedicated source-bound Tango key; based on PR 6 | Evaluate kilo and Tango; explicitly review fleet-admin SSH authority, credential prerequisites and rollback; merging must not be treated as approval to rebuild/deploy |
| 8 | Residual fleet fixes / dependency pins, only if still needed | Possible NAS hostname change via current fleet options; SSH-key/editor/package remnants; `flake.lock` separately | Compare with main first. Split unrelated SSH authorization, NAS behavior and dependency updates into independent PRs only where a real delta remains |

## Next actions

1. Completed conflict reconciliation; see disposition and validation below.
2. Completed comparison of the three colliding tailnet files; retained current main's newer behavior.
3. Added Python cache ignores; the stashed `.pyc` remains locally but is excluded from commits. Credential-pattern scan passed; vault-backed scanning and full review of operator-local details remain pending.
4. Verify no conflict markers or broken references remain. Run relevant offline tests and Nix evaluation; report anything not run.
5. Create focused branches from current main, cherry-picking or reconstructing only each PR's reviewed scope. Keep this recovery branch and original stash until all scopes are accounted for.
6. Open small PRs with test evidence, dependencies, and explicit no-deployment notes. Merge independent low-risk documentation/source work first, then reviewed deployment sources, then activation/authority wiring.

## Reconciliation disposition

- Kept main's desktop defaults (including Charlie i3), display/power/screenshot fixes, current flake pins, Darwin apps, extracted tmux module, fleet-configurable users, and rendered homelab manifest. These supersede the older stashed versions.
- AI/editor tooling and Juliet/India SSH authorization already match the stash's intent on main; no duplicate PR needed. Retained Quebec's existing system-level Pi package rather than treating the older removal as a necessary cleanup.
- Corrected the Hyprland availability documentation to include Oscar/Papa but not Charlie.
- Recovered radio README link, radio docs and playlist, Deejay, Hermes, Pi runtime, kilo opt-in and Tango key.
- Recovered Pi manifest registration around the current rendered homelab logic, without replacing it with the old static manifest.
- Recovered the cluster NFS `.local` intent via `nas.lanHost`, preserving configurable export and mount roots. This remains a separate fleet-fix scope for review (rather than changing the global NAS default).
- Kept recolored SVG/PNG and removed unused `tokyo-night` assets; repository search found no remaining references to the removed files. PNG/SVG dimensions both equal 3840×2560; exact render/pixel comparison remains pending.

## Validation performed during recovery

- Offline tests: Pi GitHub provisioning 8/8, runtime provisioning 7/7, Fabric fallback 8/8, Hermes Nextcloud client 6/6: **29 passed**. External calls are mocked in these tests; no real model, vault or cluster request was made.
- Deejay Node syntax and all recovered Python sources parse successfully.
- Nix parser checks passed for k3s module, kilo/Tango host files and both standalone flakes.
- Targeted offline Nix evaluation passed: kilo registers `homelab`, `pi-agent`, `pi-agent-rbac`, `tailnet-web`, `tailscale-operator`; Jukebox NFS device is `illmatic.local:/volume1/Jukebox`; Tango evaluates with 9 authorized key entries. These are targeted evaluations, not complete system builds.
- Nine unique HTTPS playlist entries verified structurally; no live stream check was repeated.
- Credential-pattern scan across recovered/modified text found no matches. It is not exhaustive and does not replace a vault-backed leak scan. The supplied scanner reads real vault/auth material, so it was not run during this offline pass.
- Full `tests.sh`, kubeconform, ShellCheck, image builds, SVG rendering, and live checks remain pending. PyYAML/kubeconform/ShellCheck/librsvg were unavailable in PATH; attempting an offline Nix tool shell failed because required store/bootstrap dependencies were unavailable. No full validation success is claimed.
- No unresolved Git entries or whitespace errors remain. No deployment or service restart performed.

## First focused branch

`feat/radio-bookmarks` contains only the README link, `docs/radio.md`, and `playlists/radio.m3u`, based directly on current main. Prepared locally; not pushed and no GitHub PR opened yet. The remaining recovery work stays on `review/stashed-work-pr-plan` with the original stash intact.
