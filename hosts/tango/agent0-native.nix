# Native Agent0 with its isolated workspace worker. The application is private
# and pinned by hash in pkgs/agent0/native-source-info.nix; only this wiring is
# public. Default OFF; hosts/tango/agent0-stage.nix opts Tango in.
{ config, inputs, lib, pkgs, ... }:
let
  cfg = config.services.agent0.native;
  source = import ../../pkgs/agent0/native-source.nix;
  pins = import ../../pkgs/agent0/native-source-info.nix;
  # Keep non-controller releases independent. No lookup of live system paths.
  preserved = pins ? preserved;
  previous = import ../../pkgs/agent0/checked-source.nix pins.preserved;
  newsSource = if pins ? news then import ../../pkgs/agent0/checked-source.nix pins.news
    else if preserved then previous else source;
  # The same qualified package set as hosts/tango/agent0.nix, so the launcher
  # and worker stay identical to the live-qualified build when the fleet's
  # nixpkgs moves.
  agent0Pkgs = import inputs.nixpkgs-agent0 {
    inherit (pkgs.stdenv.hostPlatform) system;
    config.allowUnfree = true;
  };
  toolWorker = source + "/deploy/tool-worker.nix";
  hasAccessServices = builtins.pathExists (source + "/deploy/access-services.nix");
  researchEnabled = cfg.publicReference == "native";
  githubEnabled = cfg.repositoryMetadata == "native";
  exposed = lib.optional researchEnabled "agent0-research" ++ lib.optional githubEnabled "agent0-github";
  ingress = map (name: "${name}.socket") exposed;
  mode = description: lib.mkOption {
    type = lib.types.enum ([ "off" ] ++ lib.optionals (!preserved) [ "canary" "native" ]);
    default = "off";
    inherit description;
  };
  artifacts = import ../../pkgs/agent0/native.nix {
    inherit researchEnabled githubEnabled;
    reviewedControlReply = cfg.reviewedControlReply;
    telegramLookupsEnabled = cfg.telegramLookups;
    preservedInstructionsFrom = if preserved then previous else null;
    pkgs = agent0Pkgs;
    coordinationEnabled = cfg.coordination;
    fleetInventoryEnabled = cfg.inventory;
    ownerEnabled = cfg.owner;
  };
  # Optional package-only qualification target. Never imported into a service
  # PATH or placed in the system closure by this option.
  qualification = import (source + "/deploy/specialist-tools.nix") {
    pkgs = agent0Pkgs;
    fleetPkgs = pkgs;
  };
  networkProfileNames = [
    "web"
    "github"
    "browser"
    "fleet"
    "credentials"
    "aws"
    "azure"
    "gcloud"
    "oracle"
    "digitalocean"
  ];
  networkProfileRefs = lib.genAttrs networkProfileNames (
    name: map (package: toString (lib.getBin package)) qualification.profiles.${name}
  );
  accessUnits = lib.optionals (cfg.publicReference != "off") [ "agent0-research" "agent0-research-dns" "agent0-research-https" ]
    ++ lib.optional (cfg.repositoryMetadata != "off") "agent0-github";
  unitNames = [ "agent0.service" "agent0-tools.service" "agent0-tools.socket" ]
    ++ lib.concatMap (name: [ "${name}.socket" "${name}@.service" ]) accessUnits;
  unitFiles = map (name: { inherit name; file = pkgs.writeText name config.systemd.units.${name}.text; }) unitNames;
  manifest = pkgs.writeText "agent0-native-bundle.json" (builtins.toJSON ({
    schema = if preserved then 2 else 1;
    privateSource = "${source}";
    sourceRevision = artifacts.sourceRevision;
    fleetSourceInventory = cfg.inventory;
    liveFleetOperations = false;
    launcher = "${artifacts.launcher}/bin/agent0-native-chat";
    runtimeRoot = config.services.agent0Tooling.runtimeRoot;
    inherit unitNames;
    externalDelegation = false;
    github = githubEnabled;
    research = researchEnabled;
    telegramLookups = cfg.telegramLookups;
    serviceIdentityVerified = false;
    realOwnerChatToolsVerified = false;
    privacy = "Contains private application code: never upload this bundle/closure to public Git or binary caches.";
  } // lib.optionalAttrs preserved {
    preservedSource = "${previous}";
    preservedRevision = pins.preserved.revision;
  }));
  bundle = pkgs.runCommand "agent0-native-leader-bundle" { preferLocalBuild = true; allowSubstitutes = false; } ''
    mkdir -p "$out/units"
    ${lib.concatMapStringsSep "\n" (u: "cp ${u.file} \"$out/units/${u.name}\"") unitFiles}
    cp ${manifest} "$out/manifest.json"
  '';
in {
  # The worker module comes from the private source and is evaluated with the
  # qualified package set, not the fleet's.
  # The private source includes the existing reminder logic, never a calendar.
  imports = [
    (source + "/deploy/agent0-collections.nix")
    (source + "/deploy/health.nix")
    (import (newsSource + "/deploy/news-correspondent.nix") {
      pkgs = agent0Pkgs;
      inherit (artifacts) durableArtifact;
      source = /. + builtins.unsafeDiscardStringContext newsSource;
    })
    (lib.setDefaultModuleLocation toolWorker
      ({ config, lib, ... }@args: import toolWorker (args // { pkgs = agent0Pkgs; })))
  ] ++ lib.optional hasAccessServices (import (source + "/deploy/access-services.nix") {
    pkgs = agent0Pkgs;
    research = cfg.enable && cfg.publicReference != "off";
    github = cfg.enable && cfg.repositoryMetadata != "off";
  });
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
    networkToolQualification = lib.mkEnableOption "standalone Agent0 network tool and one-shot research packages (requires reviewed private source; no service or tool registration)";
    researchNamespaceDraft = lib.mkEnableOption "the inert research namespace review bundle (no runtime wiring)";
    publicReference = mode "Pinned public reference: off, socket-only canary, or fresh native chats";
    repositoryMetadata = mode "Read-only repository metadata: off, socket-only canary, or fresh native chats";
    telegramLookups = lib.mkEnableOption "private Telegram shortcuts through the existing owner bridge, subject to exact approval";
    reviewedControlReply = lib.mkEnableOption "require one private root-owned control reply receipt before native startup";
    startAtBoot = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Start native Agent0 at boot. Never permission to reboot.";
    };
  };
  config = lib.mkIf cfg.enable {
    assertions = [
      { assertion = !cfg.telegramLookups || (cfg.owner && cfg.reviewedControlReply);
        message = "Telegram lookups require the owner bridge and control receipt."; }
      { assertion = !preserved || (cfg.reviewedControlReply && accessUnits == [ ]);
        message = "The preserved-instructions profile requires its receipt and no access services."; }
      { assertion = accessUnits == [ ] || hasAccessServices;
        message = "Agent0 access requires the reviewed service source and separately staged namespaces."; }
      { assertion = config.networking.hostName == "tango" && config.services.agent0.enable;
        message = "Native Agent0 promotion is Tango-only and requires the existing bot identity/unit."; }
    ];
    services.agent0Health = { enable = true; telegram = true; };
    # Local operator tools only. Do not extend the bot or worker PATH.
    users.users.${config.custom.fleet.primaryUser}.packages = [
      (import (source + "/deploy/research-tools.nix") { inherit pkgs; })
    ];
    # Keep the private source NAR in the system closure for boot and rebuilds.
    system.extraDependencies = [ source ] ++ lib.optional preserved previous
      ++ lib.optional (pins ? news) newsSource;
    # Package-only qualification target; not part of the system toplevel.
    # system.build is lazy: omit the key itself when disabled, rather than
    # leaving a key whose value fails when a caller tries to inspect it.
    system.build = { agent0NativeBundle = bundle; } // lib.optionalAttrs cfg.networkToolQualification {
      agent0ResearchOnce = import (source + "/deploy/research-once.nix") { pkgs = agent0Pkgs; };
      agent0ResearchSupervisorOffline = import (source + "/deploy/research-supervisor.nix") { pkgs = agent0Pkgs; };
      agent0ResearchEgressFixtures = import (source + "/deploy/research-egress-fixtures.nix") { pkgs = agent0Pkgs; };
      agent0NetworkToolProfiles = pkgs.writeText "agent0-network-tool-profiles.json" (
        builtins.toJSON networkProfileRefs
      );
    } // lib.optionalAttrs cfg.researchNamespaceDraft {
      agent0ResearchNamespaceDraft = import (source + "/deploy/research-namespace-draft.nix") { pkgs = agent0Pkgs; };
    };
    # No change to chat routing or to the owner whitelist.
    services.agent0News = {
      enable = true;
      publish = true;
      timer = true;
    };
    services.agent0Tooling = {
      enable = true;
      github.enable = lib.mkForce false; # Never enable the legacy long-running gh worker.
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
      # A switch reasserts multi-user.target even when restartIfChanged is false.
      # Skip automatic start of a stopped controller until the cold transaction
      # has committed. The controller also validates the file and its binding.
      unitConfig.ConditionPathExists = lib.mkIf cfg.reviewedControlReply
        "/var/lib/agent0-recovery/telegram-control-v2.sha256";
      description = lib.mkForce "Agent0 native primary agent (isolated workspace; external delegates OFF)";
      wantedBy = lib.mkForce (lib.optional cfg.startAtBoot "multi-user.target");
      # Agent0 and OG are independent operators. Do not pull in or wait for OG.
      requires = lib.mkForce ([ "agent0-tools.socket" "agent0-tools.service" ] ++ ingress
        ++ lib.optionals cfg.owner [ "agent0-owner.socket" "agent0-owner.service" ]);
      after = lib.mkForce ([ "network-online.target" "agent0-tools.socket" "agent0-tools.service" ] ++ ingress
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
        ] ++ lib.optional cfg.owner "/run/agent0-owner" ++ map (name: "/run/${name}") exposed);
      };
    };
  };
}
