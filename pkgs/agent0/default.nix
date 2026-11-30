# Packaging/qualification hold only. No source fetch, CLI invocation or login.
{ pkgs, tangoStatusEnabled ? false }:
let
  source = import ./source.nix;
  claude = pkgs.claude-code;
  pi = pkgs.pi-coding-agent;
  claudeSubscription = import (source + "/deploy/subscription-child.nix") {
    inherit pkgs;
    name = "agent0-claude-subscription";
    executable = pkgs.lib.getExe claude;
    home = "/var/lib/agent0/claude-subscription";
    workdir = "/var/lib/agent0/work";
  };
  piSettingsCheck = pkgs.writeText "agent0-pi-settings-check.mjs" (builtins.replaceStrings
    [ "@piRoot@" ] [ "${pi}/lib/node_modules/pi-monorepo" ]
    (builtins.readFile ./pi-settings-check.mjs));
  piGuarded = pkgs.writeShellScript "agent0-pi-guarded" ''
    set -eu
    ${pkgs.nodejs_24}/bin/node ${piSettingsCheck}
    exec ${pkgs.lib.getExe pi} "$@"
  '';
  piSubscription = import (source + "/deploy/subscription-child.nix") {
    inherit pkgs;
    name = "agent0-pi-subscription";
    executable = piGuarded;
    home = "/var/lib/agent0/pi-subscription";
    workdir = "/var/lib/agent0/work";
  };
  # Reuse the tested standalone runtime lock, not Tango's host package set.
  # This is a public, hash-checked Nixpkgs input; no private fetch credentials.
  runtimeLock = builtins.fromJSON (builtins.readFile (source + "/deploy/flake.lock"));
  runtimePin = runtimeLock.nodes.nixpkgs.locked;
  runtimeNixpkgs = builtins.fetchTree {
    inherit (runtimePin) type owner repo rev narHash;
  };
  runtimePkgs = import runtimeNixpkgs.outPath { system = pkgs.stdenv.hostPlatform.system; };
  durableArtifact = import (source + "/deploy/pi-durable-package.nix") { pkgs = runtimePkgs; };
  # These paths are service-owned, never the operator's qualification homes.
  executorModule = pkgs.writeText "agent0-tango-executor.mjs" ''
    import { createHostExecutor } from '${source}/deploy/host-executor.mjs';
    // Reviewed evidence manifest SHA256: ${builtins.hashFile "sha256" ./qualification-evidence.json}

    export default function ({ stateDir, credentialsDir }) {
      if (stateDir !== '/var/lib/agent0') throw new Error('Agent0 state path mismatch');
      return Object.freeze({ ...createHostExecutor({
        // Proposed records, bound to qualification-evidence.json hash above.
        // Activation/start remain blocked pending owner single-poller confirmation
        // and verification of the applied settings inside the wrapped environment.
        routeRecords: ${builtins.toJSON (builtins.fromJSON (builtins.readFile ./subscription-routes.json))},
        launchProfile: 'subscription-only',
        credentialsDir,
        claude: {
          executable: '${claudeSubscription}/bin/agent0-claude-subscription',
          home: '/var/lib/agent0/claude-subscription',
          fallbackHome: '/var/lib/agent0/claude-openrouter',
          workdir: '/var/lib/agent0/work',
        },
        pi: {
          executable: '${piSubscription}/bin/agent0-pi-subscription',
          home: '/var/lib/agent0/pi-subscription',
          fallbackHome: '/var/lib/agent0/pi-openrouter',
          workdir: '/var/lib/agent0/work',
        },
      }), inventoryBaseSha: '${(builtins.fromJSON (builtins.readFile ../og-agent0/policy.json)).baseSha}',
        conversationalTelegram: true, tangoStatusEnabled: ${builtins.toJSON tangoStatusEnabled},
        sourceInvestigationEnabled: false });
    }
  '';
in
assert claude.version == "2.1.308";
assert pi.version == "1.4.0";
assert pkgs.nodejs_24.version == "24.21.0";
assert runtimePin.rev == "7fd4004d0511991fff3a0524856a9be09e28c5f0";
assert runtimePin.narHash == "sha256-i5qk1kLiit98rRbh1AXmWBNT9QXC/y4l5Wk/u5EdpDQ=";
assert durableArtifact.drvPath == "/nix/store/gzh0yaw0fnpwqgnd9k2m13igzmrf5s02-pi-durable-telegram-0.1.8.drv";
{
  inherit source durableArtifact executorModule claude pi runtimePin claudeSubscription piSubscription piSettingsCheck piGuarded;
  launcher = import (source + "/deploy/tango-launcher-package.nix") {
    inherit pkgs source durableArtifact executorModule;
  };
}
