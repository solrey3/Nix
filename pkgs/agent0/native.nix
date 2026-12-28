# Proposed immutable native package only; no build/login/start at evaluation.
# Private app source remains outside this public Git repository.
{ pkgs, coordinationEnabled ? true, fleetInventoryEnabled ? true, ownerEnabled ? false,
  githubEnabled ? false, researchEnabled ? false, reviewedControlReply ? false,
  preservedInstructionsFrom ? null, telegramLookupsEnabled ? false }:
let
  source = import ./native-source.nix;
  runtimeLock = builtins.fromJSON (builtins.readFile (source + "/deploy/flake.lock"));
  runtimePin = runtimeLock.nodes.nixpkgs.locked;
  runtimeNixpkgs = builtins.fetchTree {
    inherit (runtimePin) type owner repo rev narHash;
  };
  runtimePkgs = import runtimeNixpkgs.outPath { system = pkgs.stdenv.hostPlatform.system; };
  durableArtifact = import (source + "/deploy/pi-durable-package.nix") { pkgs = runtimePkgs; };
  launcher = import (source + "/deploy/native-launcher.nix") ({
    inherit pkgs durableArtifact coordinationEnabled fleetInventoryEnabled ownerEnabled;
    # fileset.root needs a filesystem path, not a contextual store string.
    # Discard context ONLY for this path view; exported source and manifest /
    # profile references retain the checked string and canonical dependency.
    source = /. + builtins.unsafeDiscardStringContext source;
    toolWorkerEnabled = true;
    inherit githubEnabled;
    # No OG or other external assignment adapter is configured.
  } // pkgs.lib.optionalAttrs researchEnabled { inherit researchEnabled; }
    // pkgs.lib.optionalAttrs reviewedControlReply { inherit reviewedControlReply; }
    // pkgs.lib.optionalAttrs telegramLookupsEnabled { inherit telegramLookupsEnabled; }
    // pkgs.lib.optionalAttrs (preservedInstructionsFrom != null) { inherit preservedInstructionsFrom; });
in
assert pkgs.nodejs_24.version == "24.21.0";
assert runtimePin.rev == "7fd4004d0511991fff3a0524856a9be09e28c5f0";
assert runtimePin.narHash == "sha256-i5qk1kLiit98rRbh1AXmWBNT9QXC/y4l5Wk/u5EdpDQ=";
assert durableArtifact.drvPath == "/nix/store/gzh0yaw0fnpwqgnd9k2m13igzmrf5s02-pi-durable-telegram-0.1.8.drv";
assert durableArtifact.outPath == "/nix/store/q3hs9xxdsm1caijdpvd3f9mgpd0r2dcr-pi-durable-telegram-0.1.8";
{
  inherit source runtimePin durableArtifact launcher;
  sourceRevision = (import ./native-source-info.nix).revision;
}
