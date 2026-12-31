{ lib, pkgs }:

let
  image = lib.removeSuffix "\n" (builtins.readFile ./image.txt);
  runtime = builtins.toJSON (lib.genAttrs [
    "agent.sh"
    "cli.sh"
    "desktop"
    "install.sh"
    "instructions.md"
    "screen.sh"
    "t3-settings.json"
  ]
    (file: builtins.readFile (./. + "/${file}")));
in
assert builtins.match "localhost/t3-agent:[0-9a-f]{64}" image != null;
pkgs.writeText "t3-agent.yaml" (lib.replaceStrings
  [ "@IMAGE@" "@RUNTIME@" "@CHECKSUM@" ]
  [ (builtins.toJSON image) runtime (builtins.toJSON (builtins.hashString "sha256" runtime)) ]
  (builtins.readFile ./manifests.yaml.in))
