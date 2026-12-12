# Tango-only staging. Importing this module changes no host behavior by default.
{ config, inputs, lib, pkgs, ... }:
let
  cfg = config.services.agent0;
  # The qualified package set, independent of the fleet's nixpkgs updates.
  agent0Pkgs = import inputs.nixpkgs-agent0 {
    inherit (pkgs.stdenv.hostPlatform) system;
    config.allowUnfree = true;
  };
  artifacts = import ../../pkgs/agent0 { pkgs = agent0Pkgs; tangoStatusEnabled = config.services.ogAgent0Ingress.tangoStatus.enable; };
in
{
  # Qualified support definition only; no worker unit/socket/reference by default.
  imports = [ ../../pkgs/og-agent0/source-worker/module.nix ];
  options.services.agent0.enable = lib.mkEnableOption "the fenced Agent0 Tango unit draft";

  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = config.networking.hostName == "tango";
        message = "The Agent0 draft is Tango-only; other hosts require separate review.";
      }
    ];

    users.groups.agent0 = { };
    users.users.agent0 = {
      isSystemUser = true;
      group = "agent0";
      extraGroups = [ ];
      home = "/var/lib/agent0";
      createHome = false;
      shell = "${pkgs.shadow}/bin/nologin";
    };

    systemd.services.agent0 = {
      description = "Agent0 Tango orchestrator (subscription-only; no stock CLI fallback)";
      # Even fixture enablement installs no boot/poller activation edge.
      wantedBy = [ ];
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      unitConfig = {
        # Proposed release only. No activation/start authority is implied by this file.
        RefuseManualStart = false;
        StartLimitIntervalSec = 300;
        StartLimitBurst = 3;
      };
      # Runs as agent0, not a privileged provisioning hook. No auth/settings copy.
      preStart = ''
        ${pkgs.coreutils}/bin/install -d -m 0700 \
          /var/lib/agent0/claude-subscription /var/lib/agent0/pi-subscription \
          /var/lib/agent0/work
        # Exact worker initialization, settings guard and catalog check only.
        # No prompt, provider call, session or poller is opened here.
        HOME=/var/lib/agent0/pi-subscription \
          ${artifacts.piSubscription}/bin/agent0-pi-subscription \
          --no-extensions --no-mcp --no-skills --no-prompt-templates \
          --no-context-files --no-approve --offline --list-models gpt-6.2-sol >/dev/null
      '';
      serviceConfig = {
        Type = "simple";
        User = "agent0";
        Group = "agent0";
        WorkingDirectory = "/var/lib/agent0";
        StateDirectory = "agent0";
        StateDirectoryMode = "0700";
        RuntimeDirectory = "agent0";
        RuntimeDirectoryMode = "0700";
        # Keep the canonical lock inode across service stops; never unlink it.
        RuntimeDirectoryPreserve = "yes";
        UMask = "0077";
        ExecStart = "${artifacts.launcher}/bin/agent0-tango";
        # Projections only: opaque strings, NOT Nix paths/readFile contents.
        # Subscription-only first launch: no OpenRouter projection.
        # Owner-controlled encrypted provisioning is a separate operation.
        LoadCredentialEncrypted = [
          "telegram-token:/etc/credstore.encrypted/agent0/telegram-token"
          "telegram-owner-id:/etc/credstore.encrypted/agent0/telegram-owner-id"
        ];
        Restart = "on-failure";
        RestartSec = 10;
        RestartPreventExitStatus = [ 72 73 ];
        KillMode = "control-group";
        TimeoutStopSec = 90;
        NoNewPrivileges = true;
        CapabilityBoundingSet = "";
        AmbientCapabilities = "";
        ProtectSystem = "strict";
        ProtectHome = true;
        PrivateDevices = true;
        PrivateTmp = true;
        # Proc subtree overlays prevent an unprivileged child proc mount.
        # agent0 has no capabilities/sudo; global tunable/log writes remain
        # denied by kernel UID/capability checks (covered by the VM fixture).
        ProtectKernelTunables = false;
        ProtectKernelModules = true;
        ProtectKernelLogs = false;
        ProtectControlGroups = true;
        ProtectProc = "invisible";
        # Bubblewrap also reads /proc/sys/kernel/overflowuid during setup.
        # Keep kernel tunables read-only; workers receive their own proc view.
        ProcSubset = "all";
        RestrictSUIDSGID = true;
        RestrictRealtime = true;
        # Allow only the namespaces required by the unprivileged Bubblewrap
        # subscription workers. No new network or cgroup namespace is allowed.
        RestrictNamespaces = [ "user" "mnt" "pid" "ipc" "uts" ];
        LockPersonality = true;
        SystemCallArchitectures = "native";
        RestrictAddressFamilies = [ "AF_UNIX" "AF_INET" "AF_INET6" ];
        # Outbound HTTPS only in the application; forbid explicit IP listeners.
        SocketBindDeny = "any";
        # Hide host runtime sockets, then expose only private runtime/credentials
        # and the files required by the pinned adapters' fixed PATH and DNS.
        TemporaryFileSystem = [ "/run:ro" ];
        BindPaths = [ "/run/agent0" ];
        BindReadOnlyPaths = [
          "%d"
          "/run/current-system"
          "-/run/systemd/resolve/stub-resolv.conf"
          "-/run/systemd/resolve/resolv.conf"
        ];
        InaccessiblePaths = [
          "/home" "/root" "/srv"
          "-/etc/ssh" "-/etc/rancher"
          "-/var/lib/rancher" "-/var/lib/tailscale"
          "-/var/lib/og-deejay-approval"
        ];
        ReadWritePaths = [ "/var/lib/agent0" "/run/agent0" ];
        RemoveIPC = true;
        LimitCORE = 0;
        LimitFSIZE = "256M";
        MemoryMax = "2G";
        MemorySwapMax = 0;
        MemoryZSwapMax = 0;
        TasksMax = 128;
        CPUQuota = "200%";
        StandardOutput = "null";
        StandardError = "null";
      };
    };
  };
}
