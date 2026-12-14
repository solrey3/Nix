# Owner-commissioned CR submit/status channel. Nix generates the two unit changes.
# No systemd control-directory overrides, credentials, accounts or provider policy.
{ config, lib, pkgs, ... }:
let
 receiver = builtins.storePath "/nix/store/dpzdb7q1fcyn495hawbjl9i76x8dxixs-candidate";
 launcher = builtins.storePath "/nix/store/wh19l7bnphr55j373wjaxg41x59i91nk-agent0-tango-cr";
 parent = builtins.storePath "/nix/store/6p6lpz156dgpbqqldv3lzmqf79jnysrs-parent-candidate";
 main = builtins.storePath "/nix/store/7ydsipw9wd9pakzrdzscsw9726p25lym-agent0-cr-main.mjs";
 # Same store path as tango-status.nix's inventory policy; interpolating it keeps
 # it in the system closure so garbage collection cannot remove it.
 policy = pkgs.writeText "og-agent0-policy.json" (builtins.readFile ../../pkgs/og-agent0/policy.json);
in {
 # Source imports used by --add artifacts need explicit closure retention.
 system.extraDependencies = [ receiver launcher parent main ];
 # The native launcher replaces this one when services.agent0.native is enabled.
 systemd.services.agent0.serviceConfig.ExecStart = lib.mkIf (!config.services.agent0.native.enable) (lib.mkForce "${launcher}");
 systemd.services.og-agent0-ingress.serviceConfig = {
  # Existing status module uses mkForce; this reviewed override selects only its
  # executable/state list, not a higher-priority systemd control file.
  ExecStart = lib.mkOverride 40 "${pkgs.python3}/bin/python3 -I -B ${receiver}/combined_main.py --policy ${policy} --state /var/lib/og-agent0 --socket /run/og-agent0/delegation-v1.sock --status-state /var/lib/og-agent0-tango-status --cr-state /var/lib/og-agent0-cr";
  StateDirectory = lib.mkOverride 40 [ "og-agent0" "og-agent0-tango-status" "og-agent0-cr" ];
  ReadWritePaths = lib.mkAfter [ "/var/lib/og-agent0-cr" ];
 };
}
