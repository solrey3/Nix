{ inputs, pkgs, ... }:

{
  programs.codex = {
    enable = true;
    package = pkgs.codex; # The fleet's pinned nixos-unstable package.
    mutableSettings = true;
    settings = {
      approval_policy = "on-request";
      sandbox_mode = "workspace-write";
    };
  };

  home.packages = with pkgs; [
    claude-code
    fabric-ai
    herdr
    opencode
    pi-coding-agent
    inputs.nixpkgs-t3code.legacyPackages.${pkgs.stdenv.hostPlatform.system}.t3code
  ];
}
