{
  description = "Minimal pinned pi-durable-telegram image (no host installer)";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/7fd4004d0511991fff3a0524856a9be09e28c5f0";

  outputs = { self, nixpkgs }: let
    system = "x86_64-linux";
    # Claude Code is permitted for this local build, NOT for public redistribution.
    # Do not broaden this predicate or publish the resulting closure publicly.
    pkgs = import nixpkgs {
      inherit system;
      config.allowUnfreePredicate = package: nixpkgs.lib.getName package == "claude-code";
    };
    revision = "06362c91db1c0c16cfa6878a9507e5a7f26cc1b7";
    # Reviewed private producer is vendored locally; NEVER fetch private Git with
    # credentials in Nix strings/store paths. Updating this pin requires review.
    sourceEntries = builtins.readDir ./.;
    producerSource = assert sourceEntries."producer-source.lock.json" == "regular";
      assert builtins.hashFile "sha256" ./producer-source.lock.json == "b56d0f92d27d97fc905f3da8bed3305639a918dfa0cd51edd8f08805b410c203";
      builtins.fromJSON (builtins.readFile ./producer-source.lock.json);
    expectedProducerFiles = {
      "skills/web-search/SKILL.md" = "agent/skills/web-search/SKILL.md";
      "skills/news-correspondent/SKILL.md" = "agent/skills/news-correspondent/SKILL.md";
      "skills/wiki-ingest/SKILL.md" = "agent/skills/wiki-ingest/SKILL.md";
      "skills/nba-scores/SKILL.md" = "agent/skills/nba-scores/SKILL.md";
      "skills/nba-standings/SKILL.md" = "agent/skills/nba-standings/SKILL.md";
      "web-tools/brave-search.mjs" = "producer/lib/brave-search.mjs";
    };
    producerFilesIn = relative:
      let entries = builtins.readDir (./. + "/${relative}"); in
      builtins.concatLists (map (name:
        let file = "${relative}/${name}"; kind = entries.${name}; in
        if kind == "directory" then producerFilesIn file
        else if kind == "regular" then [ file ]
        else throw "Producer assets must not contain symlinks or special files"
      ) (builtins.attrNames entries));
    producerSourceVerified =
      assert producerSource.schemaVersion == 1;
      assert producerSource.repository == "solrey3/pi";
      assert producerSource.revision == "b62b144f430699344f4abeb7f095aeec593756e8";
      assert sourceEntries.skills == "directory" && sourceEntries."web-tools" == "directory";
      assert builtins.sort builtins.lessThan (map (file: file.localPath) producerSource.files)
        == builtins.attrNames expectedProducerFiles;
      assert builtins.sort builtins.lessThan ((producerFilesIn "skills") ++ (producerFilesIn "web-tools"))
        == builtins.attrNames expectedProducerFiles;
      assert builtins.all (file:
        file.repositoryPath == expectedProducerFiles.${file.localPath}
        && builtins.hashFile "sha256" (./. + "/${file.localPath}") == file.sha256
      ) producerSource.files;
      true;
    producerRevision = assert producerSourceVerified; producerSource.revision;
    agent = pkgs.buildNpmPackage {
      pname = "pi-durable-telegram";
      version = "0.1.8";
      src = pkgs.fetchzip {
        url = "https://github.com/smixs/pi-durable-telegram/archive/${revision}.tar.gz";
        hash = "sha256-73zytgh1fg2RGHIsypKMcus5c05mMBkvgUL9nHnx2Ck=";
      };
      nodejs = pkgs.nodejs_24;
      npmDepsHash = "sha256-f6NJdvm4bI8+qm25oZY68FPmkOpbWYV0nQd0Y5jlqNE=";
      npmFlags = [ "--ignore-scripts" ];
      npmBuildScript = "build";
      doCheck = true;
      checkPhase = ''
        runHook preCheck
        npm test
        runHook postCheck
      '';
      # Dependencies have no required native runtime builds. Do not execute
      # dependency lifecycle hooks; TypeScript compilation is explicit above.
      meta.license = pkgs.lib.licenses.mit;
    };
    # Match the live server minor; nixpkgs' default kubectl is too new.
    kubectlDownload = pkgs.fetchurl {
      url = "https://dl.k8s.io/release/v1.35.6/bin/linux/amd64/kubectl";
      sha256 = "5d11e2ba01ea68ffd053f56e27738e2b4330013ee67f7e46c6da6c585d3c9926";
    };
    kubectlBinary = pkgs.runCommand "kubectl-1.35.6" {} ''
      install -Dm0555 ${kubectlDownload} $out/bin/kubectl
    '';
    kubectl = pkgs.writeShellScriptBin "kubectl" ''
      exec ${kubectlBinary}/bin/kubectl --kubeconfig=/etc/pi-agent/kubeconfig "$@"
    '';
    gitClient = pkgs.gitMinimal.override { withSsh = false; };
    gitConfig = pkgs.writeText "pi-agent-gitconfig" ''
      [user]
        name = solrey3
        email = 1338405+solrey3@users.noreply.github.com
      [credential "https://github.com"]
        helper =
        helper = !/bin/gh auth git-credential
      [credential]
        interactive = false
      [http]
        sslVerify = true
        sslCAInfo = ${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt
      [url "https://github.com/"]
        insteadOf = git@github.com:
      [protocol "ssh"]
        allow = never
    '';
    tailnetStart = pkgs.writeShellScriptBin "pi-agent-tailnet-start" (builtins.readFile ./tailnet-start.sh);
    tailnetReady = pkgs.writeShellScriptBin "pi-agent-tailnet-ready" (builtins.readFile ./tailnet-ready.sh);
    sshConnect = pkgs.writeShellScriptBin "pi-agent-ssh-connect" (builtins.readFile ./ssh-connect.sh);
    prepareSsh = pkgs.writeShellScriptBin "pi-agent-prepare-ssh" (builtins.readFile ./prepare-ssh.sh);
    sshClient = pkgs.writeShellScriptBin "ssh" ''
      exec ${pkgs.openssh}/bin/ssh -F /etc/pi-agent/ssh_config "$@"
    '';
    entrypoint = pkgs.writeShellScriptBin "pi-agent-start" ''
      set -euo pipefail
      umask 077
      test -d /data
      mkdir -p /data/state /data/workspace /data/auth /data/home
      chmod 700 /data/state /data/workspace /data/auth /data/home
      mkdir -p /data/home/.config /data/home/.local /data/home/.cache
      if [[ ! -O /data/home/.config ]]; then
        echo 'Operator must repair PVC home/.config ownership to UID 1000 before this upgrade' >&2
        exit 2
      fi
      chmod 700 /data/home/.config /data/home/.local /data/home/.cache
      test -r /data/auth/auth.json || {
        echo 'Dedicated provider login required; see docs/pi-agent.md' >&2
        exit 4
      }
      test "$(stat -c %u /data/auth/auth.json)" = "$(id -u)"
      chmod 600 /data/auth/auth.json
      /bin/pi-agent-prepare-ssh
      cd /data/workspace
      exec ${agent}/bin/pi-durable-telegram run
    '';
    root = assert producerSourceVerified; pkgs.runCommand "pi-agent-root" {} ''
      mkdir -p $out/etc/pi-agent $out/etc/ssl $out/tmp $out/data
      chmod 1777 $out/tmp
      printf 'pi-agent:x:1000:1000:Pi agent:/data/home:/bin/bash\n' > $out/etc/passwd
      printf 'pi-agent:x:1000:\n' > $out/etc/group
      cp ${./AGENTS.md} $out/etc/pi-agent/AGENTS.md
      cp -R ${./skills} $out/etc/pi-agent/skills
      cp -R ${./web-tools} $out/etc/pi-agent/web-tools
      cp ${gitConfig} $out/etc/gitconfig
      cp ${./ssh_config} $out/etc/pi-agent/ssh_config
      cp ${./ssh_known_hosts} $out/etc/pi-agent/ssh_known_hosts
      ln -s ${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt $out/etc/ssl/cert.pem
    '';
  in {
    checks.${system}.producer-source = assert producerSourceVerified;
      pkgs.runCommand "pi-producer-source-${builtins.substring 0 12 producerRevision}" {} ''
        mkdir -p $out
        cp ${./producer-source.lock.json} $out/producer-source.lock.json
      '';
    devShells.${system}.default = pkgs.mkShell {
      packages = with pkgs; [
        podman skopeo kubeconform age shellcheck nodejs_24
        (python3.withPackages (p: [ p.pyyaml ]))
      ];
    };
    packages.${system} = {
      inherit agent;
      default = self.packages.${system}.image;
      image = pkgs.dockerTools.buildLayeredImage {
        # Local/private-only candidate; existing public deployment remains unchanged.
        name = "pi-agent-tools-private";
        tag = "0.1.8-${builtins.substring 0 12 revision}";
        contents = [ root entrypoint agent kubectl gitClient tailnetStart tailnetReady sshConnect prepareSsh
          (pkgs.lib.hiPrio sshClient) (pkgs.lib.lowPrio pkgs.openssh)
        ] ++ (with pkgs; [
          nodejs_24 bashInteractive coreutils gnutar cacert curl jq ripgrep tini gh
          tailscale fabric-ai claude-code opencode
          wget yt-dlp ffmpeg just util-linux stow gnused gawk unzip zip rsync openssl
        ]);
        fakeRootCommands = ''
          chmod 1777 ./tmp
          chown 1000:1000 ./data
        '';
        config = {
          User = "1000:1000";
          Entrypoint = [ "${pkgs.tini}/bin/tini" "-g" "--" "${entrypoint}/bin/pi-agent-start" ];
          WorkingDir = "/data";
          Env = [
            "PATH=/bin"
            "HOME=/data/home"
            "USER=pi-agent"
            "SHELL=/bin/bash"
            "TMPDIR=/tmp"
            "SSL_CERT_FILE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
            "NODE_EXTRA_CA_CERTS=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
          ];
          Labels = {
            "org.opencontainers.image.source" = "https://github.com/solrey3/Nix";
            "org.opencontainers.image.version" = "0.1.8";
            "org.opencontainers.image.revision" = revision;
            "org.opencontainers.image.licenses" = "MIT AND LicenseRef-Proprietary";
            "io.homelab.publication" = "private-required-license-review";
            "io.homelab.producer.revision" = producerRevision;
          };
        };
      };
    };
  };
}
