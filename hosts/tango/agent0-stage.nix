# Explicit Tango account/home staging profile. NOT permission to activate/start.
{ config, lib, pkgs, ... }:
{
  services.agent0.enable = true;
  # Native Agent0 replaces the legacy launcher and starts at boot. Its units are
  # never restarted by a fleet switch; Agent0's own gated activation does that.
  services.agent0.native = {
    enable = true;
    coordination = true;
    inventory = true;
    startAtBoot = true;
    reviewedControlReply = true;
    # Owner decision (2026-12-14): budchris permissions, only through the
    # owner's own whitelist.
    owner = true;
    telegramLookups = true;
  };

  # Proposed live settings edit for separately approved activation only.
  # Run as agent0, merge only reviewed keys, reject unsafe state/concurrency.
  system.activationScripts.zzzz-agent0-pi-settings = lib.mkIf (config.services.agent0.enable && !config.services.agent0.native.enable) {
    deps = [ "users" "zzz-agent0-stage-directories" ];
    supportsDryActivation = false;
    text = ''
      ${pkgs.util-linux}/bin/runuser -u agent0 -- \
        ${pkgs.python3}/bin/python3 -I -B ${./agent0-pi-settings.py} --apply
    '';
  };

  # No global tmpfiles rule/trigger change, credential file, OAuth copy or boot
  # target. This bounded snippet creates only empty dedicated directories after
  # the declared non-sudo user is activated. Existing private state is preserved.
  # Sort after existing snippets to avoid reordering their activation work.
  system.activationScripts.zzz-agent0-stage-directories = lib.mkIf (config.services.agent0.enable && !config.services.agent0.native.enable) {
    deps = [ "users" ];
    # Never embed a directory-creation branch in the dry-activate artifact.
    # The helper's standalone --check remains available for metadata inspection.
    supportsDryActivation = false;
    text = ''
      ${pkgs.python3}/bin/python3 -I -B ${./agent0-stage-directories.py}
    '';
  };
}
