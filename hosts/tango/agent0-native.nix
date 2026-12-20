# Native Agent0 with its isolated workspace worker. The application is private
# and pinned by hash in pkgs/agent0/native-source-info.nix; only this wiring is
# public. Default OFF; hosts/tango/agent0-stage.nix opts Tango in.
{ config, inputs, lib, pkgs, ... }:
let
  cfg = config.services.agent0.native;
  source = import ../../pkgs/agent0/native-source.nix;
  # The same qualified package set as hosts/tango/agent0.nix, so the launcher
  # and worker stay identical to the live-qualified build when the fleet's
  # nixpkgs moves.
  agent0Pkgs = import inputs.nixpkgs-agent0 {
    inherit (pkgs.stdenv.hostPlatform) system;
    config.allowUnfree = true;
  };
  toolWorker = source + "/deploy/tool-worker.nix";
  artifacts = import ../../pkgs/agent0/native.nix {
    pkgs = agent0Pkgs;
    coordinationEnabled = cfg.coordination;
    fleetInventoryEnabled = cfg.inventory;
    ownerEnabled = cfg.owner;
  };
  unitNames = [ "agent0.service" "agent0-tools.service" "agent0-tools.socket" ];
  unitFiles = map (name: { inherit name; file = pkgs.writeText name config.systemd.units.${name}.text; }) unitNames;
  manifest = pkgs.writeText "agent0-native-bundle.json" (builtins.toJSON {
    schema = 1;
    privateSource = "${source}";
    sourceRevision = artifacts.sourceRevision;
    fleetSourceInventory = cfg.inventory;
    liveFleetOperations = false;
    launcher = "${artifacts.launcher}/bin/agent0-native-chat";
    runtimeRoot = config.services.agent0Tooling.runtimeRoot;
    inherit unitNames;
    externalDelegation = false;
    github = false;
    serviceIdentityVerified = false;
    realOwnerChatToolsVerified = false;
    privacy = "Contains private application code: never upload this bundle/closure to public Git or binary caches.";
  });
  bundle = pkgs.runCommand "agent0-native-leader-bundle" { preferLocalBuild = true; allowSubstitutes = false; } ''
    mkdir -p "$out/units"
    ${lib.concatMapStringsSep "\n" (u: "cp ${u.file} \"$out/units/${u.name}\"") unitFiles}
    cp ${manifest} "$out/manifest.json"
  '';
in {
  # The worker module comes from the private source and is evaluated with the
  # qualified package set, not the fleet's.
  imports = [
    (import (source + "/deploy/news-correspondent.nix") {
      pkgs = agent0Pkgs;
      inherit (artifacts) durableArtifact;
      source = /. + builtins.unsafeDiscardStringContext source;
    })
    (lib.setDefaultModuleLocation toolWorker
      ({ config, lib, ... }@args: import toolWorker (args // { pkgs = agent0Pkgs; })))
  ];
  options.services.agent0.native = {
    enable = lib.mkEnableOption "reviewed native Agent0 with isolated workspace tools";
    coordination = lib.mkOption { type = lib.types.bool; default = true; };
    inventory = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Own immutable configured fleet source inventory only; no live-host or apply authority.";
    };
    owner = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Owner bridge: Agent0 acts as the owner's account only for entries the owner whitelists (default deny).";
    };
    startAtBoot = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Start native Agent0 at boot. Never permission to reboot.";
    };
  };
  config = lib.mkIf cfg.enable {
    assertions = [
      { assertion = config.networking.hostName == "tango" && config.services.agent0.enable;
        message = "Native Agent0 promotion is Tango-only and requires the existing bot identity/unit."; }
    ];
    # Keep the private source NAR in the system closure so boot and rebuilds do
    # not depend on an ad-hoc GC root.
    system.extraDependencies = [ source ];
    # Package-only qualification target; not part of the system toplevel.
    system.build.agent0NativeBundle = bundle;
    # No change to chat routing or to the owner whitelist.
    services.agent0News = {
      enable = true;
      publish = true;
      timer = true;
      personalReddit = true;
    };
    services.agent0Tooling = {
      enable = true;
      github.enable = lib.mkForce false; # No credential/read API route yet.
      owner.enable = cfg.owner;
    };
    # A switch must never stop the bot mid-turn: a busy stop parks it in HOLD.
    # Restarting the worker would restart the bot too (Requires=). New versions
    # take effect through Agent0's own idle-gated activation or at boot.
    systemd.services.agent0-tools.restartIfChanged = false;
    # The bot requires the owner bridge too, so the same rule applies to it.
    systemd.services.agent0-owner = lib.mkIf cfg.owner { restartIfChanged = false; };
    systemd.services.agent0 = {
      restartIfChanged = false;
      description = lib.mkForce "Agent0 native primary agent (isolated workspace; external delegates OFF)";
      wantedBy = lib.mkForce (lib.optional cfg.startAtBoot "multi-user.target");
      # Agent0 and OG are independent operators. Do not pull in or wait for OG.
      requires = lib.mkForce ([ "agent0-tools.socket" "agent0-tools.service" ]
        ++ lib.optionals cfg.owner [ "agent0-owner.socket" "agent0-owner.service" ]);
      after = lib.mkForce ([ "network-online.target" "agent0-tools.socket" "agent0-tools.service" ]
        ++ lib.optionals cfg.owner [ "agent0-owner.socket" "agent0-owner.service" ]);
      # The old Pi CLI preStart/settings initialization is not native auth or
      # startup qualification and must not rewrite existing settings here.
      preStart = lib.mkForce "";
      serviceConfig = {
        ExecStart = lib.mkForce "${artifacts.launcher}/bin/agent0-native-chat";
        Restart = lib.mkForce "no"; # No replay by automatic restart.
        # Preserve optional human CR compatibility without a required OG mount.
        BindReadOnlyPaths = lib.mkForce ([
          "%d" "/run/current-system"
          "-/run/systemd/resolve/stub-resolv.conf"
          "-/run/systemd/resolve/resolv.conf"
          "-/run/og-agent0" "/run/agent0-tools"
        ] ++ lib.optional cfg.owner "/run/agent0-owner");
      };
    };
  };
}
