# Native Agent0 on tango

Agent0's application repository is private. This public repository holds only the
wiring and a hash pin of the private source in `native-source-info.nix`: revision,
store path and NAR hash. Do not vendor the application. Never upload the source, the
bundle or their closures to public Git, CI artifacts or binary caches.

## Evaluating and building

- **Pinned source.** It must already be in the local Nix store of the host that
  evaluates tango, which is tango itself. There is no fetcher, so a missing or
  different NAR fails evaluation.
- **Preserved instructions.** The `preserved` pin keeps the four chat
  instruction files at their reviewed version. Both controller inputs must
  be staged locally and appear in the private schema-2 bundle manifest.
  This profile requires the receipt and disables access modes. Do not remove
  `preserved` as part of a news update.
- **News only.** The optional `news` pin selects a separate checked module and
  payload for both news oneshots. Stage the private Git archive of the news
  skill directory, news module, native editor imports and model policy at the
  indicated revision. The system retains this NAR separately from the native
  bundle. A missing or mismatched staged NAR fails evaluation. Without a
  `news` pin the previous behavior applies: use `preserved` if present, else
  the primary source. Compare both oneshots, the unchanged timer, archive
  helper and controller against the reviewed base. Never combine a pending
  controller transition with a news activation. Roll back news by restoring
  only its reviewed inputs, never by downgrading the controller or replaying
  a dispatch.
- **Impure evaluation.** `nixosConfigurations.tango` needs `--impure`, as it already
  does for `og-cr.nix`.
- **Package set.** `nixpkgs-agent0` supplies the launcher's and the worker's packages,
  so both stay identical to the qualified build when the fleet's nixpkgs moves.

## What a switch does

- **No restarts.** `agent0.service` and `agent0-tools.service` set
  `restartIfChanged = false`, so a switch never stops or restarts them.
  - Stopping the bot mid-turn parks it in HOLD.
  - Restarting the worker also restarts the bot.
  - A new pin takes effect through Agent0's own idle-gated activation, or at the next
    boot. This does not prevent starting a stopped dependency of an active target.
- **Private receipt.** With `reviewedControlReply` enabled, the bot additionally
  requires a local operator receipt. The unit condition prevents a switch from
  launching the stopped controller before the receipt exists. The launcher
  independently validates it. The file is not part of this flake or the store.
  Never manufacture one to make a switch succeed. Preserve it across compatible
  releases; an earlier launcher may refuse the retained history. The condition
  checks existence, not authenticity or format compatibility. A volatile
  override can mask the pinned startup path until reboot. Before boot selection,
  require independent verification of the protected persistent decision, an
  idle clean shutdown plan, and the exact unit and launcher for the next boot.
  A package build or a running process under an override proves none of these.
- **Boot.** `startAtBoot` adds the bot to `multi-user.target`. The bot pulls in its
  worker socket and service.
- **Legacy parts unused.** Native mode does not use the legacy launcher, its
  pre-start or the two legacy activation scripts.
- **OG.** OG's units are unchanged. Agent0 no longer requires or waits for
  `og-agent0-ingress`.

## Updating the pin and rolling back

- **Pin.** Move `native-source-info.nix` only to a reviewed, qualified revision, and
  stage its NAR on tango first.
- **Rollback.** Keep the previous generation. A previous launcher may reject
  the retained history or receipt format. Without a verified compatible
  controller, keep the bot stopped for review rather than automatically starting
  an older one. Do not rewind mutable state to fit a generation.
