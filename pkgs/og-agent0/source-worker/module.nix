# REVIEW ONLY. Not imported by /srv/nixos or the generation15 landing scope.
{ config, lib, pkgs, ... }:
let
  cfg = config.services.ogSourceParityWorker;
  worker = import ./native-worker.nix { inherit pkgs; };
  emptyProc = pkgs.runCommand "source-worker-empty-proc" {} ''mkdir -p "$out"'';
  closure = pkgs.closureInfo { rootPaths = [ worker cfg.registry ] ++ cfg.capsules; };
  rootfs = pkgs.runCommand "og-source-parity-worker-rootfs" { } ''
    mkdir -p "$out/nix/store" "$out/dev" "$out/proc" "$out/sys" "$out/tmp" "$out/run" "$out/var" "$out/var/tmp" "$out/home" "$out/root" "$out/etc"
    while IFS= read -r item; do
      cp -a -- "$item" "$out/nix/store/"
    done < ${closure}/store-paths
    cp -- ${cfg.registry} "$out/registry.json"
    chmod 0444 "$out/registry.json"
  '';
  immutable = value: lib.hasPrefix "/nix/store/" (toString value);
in {
  options.services.ogSourceParityWorker = {
    enable = lib.mkEnableOption "REVIEWED isolated source-parity worker (separate commissioning required)";
    registry = lib.mkOption { type = lib.types.nullOr lib.types.path; default = null; description = "Trusted immutable manifest, no credentials. Not a caller argument."; };
    capsules = lib.mkOption { type = lib.types.listOf lib.types.path; default = []; description = "Only approved immutable CODE/EVIDENCE capsules copied into rootfs, not host state."; };
    receiverUser = lib.mkOption { type = lib.types.str; default = "budchris"; description = "Trusted receiver identity. Registry receiverUid must agree."; };
  };
  config = lib.mkIf cfg.enable {
    assertions = [
      { assertion = cfg.registry != null && immutable cfg.registry; message = "Source parity needs an explicitly registered immutable registry; no default admission."; }
      { assertion = cfg.capsules != [] && builtins.all immutable cfg.capsules; message = "Explicit code-only capsule allowlist required; no whole-store/host mounts."; }
      { assertion = cfg.receiverUser == "budchris"; message = "This reviewed Tango draft has only the existing receiver identity; broader callers require separate review."; }
    ];
    # Protected parent prevents an ordinary receiver process replacing the
    # endpoint. Same-admin root access is still NOT an independent boundary.
    systemd.tmpfiles.rules = [ "d /run/og-source-parity-worker 0755 root root -" ];
    systemd.sockets.og-source-parity-worker = {
      wantedBy = [ "sockets.target" ];
      listenStreams = [ "/run/og-source-parity-worker/worker.sock" ];
      socketConfig = {
        Accept = true; MaxConnections = 1; Backlog = 1;
        SocketUser = cfg.receiverUser; SocketMode = "0600"; DirectoryMode = "0755";
        RemoveOnStop = true;
      };
    };
    systemd.services."og-source-parity-worker@" = {
      description = "One fixed, isolated OG source-parity comparison (review draft)";
      serviceConfig = {
        ExecStart = lib.getExe worker;
        RootDirectory = rootfs;
        Type = "exec"; DynamicUser = true; Restart = "no";
        StandardInput = "socket"; StandardOutput = "inherit"; StandardError = "null";
        UMask = "0077";
        PrivateNetwork = true; PrivateDevices = true; PrivateMounts = true;
        # Keep real UID semantics for SO_PEERCRED on the inherited socket.
        PrivateUsers = false;
        ProtectSystem = "strict"; ProtectHome = true;
        ProtectKernelTunables = true; ProtectKernelModules = true; ProtectKernelLogs = true;
        ProtectControlGroups = true; ProtectClock = true; ProtectHostname = true;
        ProtectProc = "invisible"; ProcSubset = "pid";
        # Explicit empty immutable view wins over API/proc mounting. Native
        # worker never needs proc; do not rely on implicit mount ordering.
        BindReadOnlyPaths = [ "${emptyProc}:/proc" ];
        InaccessiblePaths = [ "/proc" "/sys" "/home" "/root" "/run" "/var" ];
        NoNewPrivileges = true; CapabilityBoundingSet = ""; AmbientCapabilities = "";
        RestrictAddressFamilies = [ "AF_UNIX" ]; IPAddressDeny = "any"; SocketBindDeny = "any";
        RestrictNamespaces = true; RestrictRealtime = true; RestrictSUIDSGID = true;
        LockPersonality = true; MemoryDenyWriteExecute = true;
        SystemCallArchitectures = "native";
        SystemCallFilter = [ "@system-service" "~@mount @privileged @reboot @swap @obsolete @debug @module @raw-io" "~fork vfork clone clone3" ];
        CPUQuota = "15%"; MemoryMax = "128M"; MemorySwapMax = 0; TasksMax = 1;
        LimitNOFILE = 32; LimitFSIZE = 0; LimitCORE = 0; LimitCPU = 1;
        RuntimeMaxSec = "2s"; TimeoutStopSec = "1s";
        KillMode = "control-group"; SendSIGKILL = true;
      };
    };
  };
}
