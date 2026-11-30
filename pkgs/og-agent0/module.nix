# DRAFT ONLY. Not imported by a live host. Default-off; enablement adds boot ordering.
# Place reviewed code and policy alongside this module before packaging.
{ config, lib, pkgs, ... }:
let
  cfg = config.services.ogAgent0Ingress;
  app = pkgs.writeText "og-agent0-endpoint.py" (builtins.readFile ./og_agent0_endpoint.py);
  policy = pkgs.writeText "og-agent0-policy.json" (builtins.readFile ./policy.json);
  ready = pkgs.writeText "og-agent0-ready.py" (builtins.readFile ./ready.py);
in {
  imports = [ ./tango-status.nix ];
  options.services.ogAgent0Ingress.enable = lib.mkEnableOption "OG Agent0 draft-only delegation ingress";
  config = lib.mkIf cfg.enable {
    assertions = [{ assertion = config.networking.hostName == "tango";
      message = "OG Agent0 ingress requires reviewed Tango identities."; }];
    systemd.services.og-agent0-ingress = {
      description = "OG automatic registered configured-inventory lookup (no fleet executor)";
      wantedBy = [ "multi-user.target" ];
      before = [ "agent0.service" ];
      serviceConfig = {
        Type = "exec";
        User = "budchris";
        Group = "agent0"; # Existing dedicated group; no user/group declarations.
        UMask = "0077";
        RuntimeDirectory = "og-agent0";
        RuntimeDirectoryMode = "0710";
        RuntimeDirectoryPreserve = "yes";
        StateDirectory = "og-agent0";
        StateDirectoryMode = "0700";
        ExecStart = "${pkgs.python3}/bin/python3 -I -B ${app} --policy ${policy} --state /var/lib/og-agent0 --socket /run/og-agent0/delegation-v1.sock";
        ExecStartPost = "${pkgs.python3}/bin/python3 -I -B ${ready}";
        TimeoutStartSec = 30;
        Restart = "no"; # Never auto-replay/recover by restarting on failure.
        NoNewPrivileges = true;
        CapabilityBoundingSet = "";
        AmbientCapabilities = "";
        ProtectSystem = "strict";
        ProtectHome = true;
        PrivateTmp = true;
        PrivateDevices = true;
        PrivateNetwork = true;
        TemporaryFileSystem = [ "/run:ro" ];
        BindPaths = [ "/run/og-agent0" ];
        ProtectControlGroups = true;
        ProtectKernelTunables = true;
        ProtectKernelModules = true;
        ProtectKernelLogs = true;
        ProtectProc = "invisible";
        RestrictAddressFamilies = [ "AF_UNIX" ];
        RestrictNamespaces = true;
        RestrictSUIDSGID = true;
        RestrictRealtime = true;
        LockPersonality = true;
        SystemCallArchitectures = "native";
        ReadWritePaths = [ "/run/og-agent0" "/var/lib/og-agent0" ];
        InaccessiblePaths = [ "/srv" "/root" "-/etc/credstore.encrypted"
          "-/etc/og-deejay-approval" "-/var/lib/og-deejay-approval"
          "-/etc/ssh" "-/etc/rancher" "-/var/lib/rancher"
          "-/var/lib/tailscale" "-/var/lib/agent0" ];
        TasksMax = 16;
        LimitNOFILE = 64;
        LimitFSIZE = "64M";
        MemoryMax = "128M";
        CPUQuota = "25%";
        LimitCORE = 0;
        StandardOutput = "null";
        StandardError = "null";
      };
    };
  };
}
