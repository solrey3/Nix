{
  description = "Standalone Nix-built Hermes gateway image for the homelab";

  inputs = {
    hermes-agent.url = "github:NousResearch/hermes-agent/e06df9c2eae6901f4c88f464e0ae6e753c0428b8";
    nixpkgs.follows = "hermes-agent/nixpkgs";
  };

  outputs = { self, nixpkgs, hermes-agent, ... }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      hermes = hermes-agent.packages.${system}.messaging;
      tools = with pkgs; [ bashInteractive coreutils cacert curl git openssh ripgrep jq tini ];
      entrypoint = pkgs.writeShellScriptBin "hermes-container-start" ''
        set -euo pipefail
        umask 077
        : "''${OPENROUTER_API_KEY:?Provision OPENROUTER_API_KEY in hermes-env}"
        : "''${TELEGRAM_BOT_TOKEN:?Provision a dedicated TELEGRAM_BOT_TOKEN in hermes-env}"
        : "''${TELEGRAM_ALLOWED_USERS:?Provision TELEGRAM_ALLOWED_USERS in hermes-env}"
        if [[ ! "$TELEGRAM_ALLOWED_USERS" =~ ^[0-9]+(,[0-9]+)*$ ]]; then
          echo "TELEGRAM_ALLOWED_USERS must contain comma-separated numeric user IDs" >&2
          exit 1
        fi
        export GATEWAY_ALLOW_ALL_USERS=false TELEGRAM_ALLOW_ALL_USERS=false
        mkdir -p "$HERMES_HOME" "$HOME" /data/workspace
        # Declarative replacement on startup; runtime edits are deliberately not merged.
        cp /config/config.yaml "$HERMES_HOME/config.yaml.new"
        mv "$HERMES_HOME/config.yaml.new" "$HERMES_HOME/config.yaml"
        cd /data/workspace
        exec ${hermes}/bin/hermes gateway run
      '';
      root = pkgs.runCommand "hermes-container-root" { } ''
        mkdir -p $out/etc $out/tmp $out/data $out/config
        chmod 1777 $out/tmp
        printf 'hermes:x:1000:1000:Hermes:/data/home:/bin/bash\n' > $out/etc/passwd
        printf 'hermes:x:1000:\n' > $out/etc/group
      '';
    in {
      packages.${system} = {
        default = self.packages.${system}.image;
        inherit hermes;
        image = pkgs.dockerTools.buildLayeredImage {
          name = "hermes-agent";
          tag = "e06df9c2eae6";
          contents = [ root entrypoint hermes ] ++ tools;
          fakeRootCommands = ''
            chmod 1777 ./tmp
            chown 1000:1000 ./data
          '';
          config = {
            User = "1000:1000";
            Entrypoint = [ "${pkgs.tini}/bin/tini" "-g" "--" "${entrypoint}/bin/hermes-container-start" ];
            Env = [
              "PATH=/bin"
              "HOME=/data/home"
              "HERMES_HOME=/data/.hermes"
              "SSL_CERT_FILE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
              "NIX_SSL_CERT_FILE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
            ];
            WorkingDir = "/data";
          };
        };
      };
    };
}
