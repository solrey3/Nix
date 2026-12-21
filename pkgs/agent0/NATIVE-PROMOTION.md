# Native Agent0 on tango

Agent0's application repository is private. This public repository holds only the
wiring and a hash pin of the private source in `native-source-info.nix`: revision,
store path and NAR hash. Do not vendor the application. Never upload the source, the
bundle or their closures to public Git, CI artifacts or binary caches.

## Evaluating and building

- **Pinned source.** It must already be in the local Nix store of the host that
  evaluates tango, which is tango itself. There is no fetcher, so a missing or
  different NAR fails evaluation.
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
  releases; an earlier launcher may refuse the retained history.
- **Boot.** `startAtBoot` adds the bot to `multi-user.target`. The bot pulls in its
  worker socket and service.
- **Legacy parts unused.** Native mode does not use the legacy launcher, its
  pre-start or the two legacy activation scripts.
- **OG.** OG's units are unchanged. Agent0 no longer requires or waits for
  `og-agent0-ingress`.

## Updating the pin and rolling back

- **Pin.** Move `native-source-info.nix` only to a reviewed, qualified revision, and
  stage its NAR on tango first.
- **Rollback.** Generations from before this change start the legacy bot at boot. Do
  not boot or roll back to one of them without first reviewing Agent0's state.
