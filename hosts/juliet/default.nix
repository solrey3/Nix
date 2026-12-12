{ inputs, lib, pkgs, username, ... }:

{
  imports = [ ../../modules/darwin/apps.nix ];

  # Match this installation without changing the shared Darwin group ID.
  ids.gids.nixbld = lib.mkForce 350;

  home-manager.users.${username} = { config, ... }:
    let
      t3code = inputs.nixpkgs-t3code.legacyPackages.${pkgs.stdenv.hostPlatform.system}.t3code;
      home = config.home.homeDirectory;
      # Hermes is a self-updating git install outside Nix; T3's local ACP
      # provider takes an executable without arguments.
      hermes-acp = pkgs.writeShellScriptBin "hermes-acp" ''
        exec "$HOME/.local/bin/hermes" acp "$@"
      '';
    in
    {
      home.packages = [ hermes-acp ];

      launchd.agents.t3code = {
        enable = true;
        config = {
          # Tailscale Serve proxies the tailnet HTTPS address to this loopback port.
          ProgramArguments = [ (lib.getExe' t3code "t3") "serve" "--host" "127.0.0.1" "--port" "3773" ];
          WorkingDirectory = home;
          RunAtLoad = true;
          KeepAlive.SuccessfulExit = false;
          ThrottleInterval = 5;
          # Hermes runs its tools with this PATH, so it needs the user's Nix tools.
          EnvironmentVariables.PATH = lib.concatStringsSep ":" [
            "${home}/.local/bin"
            "/etc/profiles/per-user/${username}/bin"
            "/run/current-system/sw/bin"
            "/nix/var/nix/profiles/default/bin"
            "/usr/local/bin"
            "/usr/bin"
            "/bin"
            "/usr/sbin"
            "/sbin"
          ];
          # Foreground startup output can include a one-time pairing link.
          StandardOutPath = "/dev/null";
          StandardErrorPath = "${home}/Library/Logs/t3code.log";
        };
      };
    };

  # 2024 base M4 Mac mini (Mac16,10).
}
