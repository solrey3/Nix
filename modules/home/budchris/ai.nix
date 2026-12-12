{ inputs, pkgs, ... }:

{
  home.packages = with pkgs; [
    claude-code
    fabric-ai
    herdr
    opencode
    pi-coding-agent
    inputs.nixpkgs-t3code.legacyPackages.${pkgs.stdenv.hostPlatform.system}.t3code
  ];
}
