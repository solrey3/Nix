{ pkgs }:

let
  # 1.11.0 predates --host/--public-host. Pin the upstream proxy-aware CLI.
  revision = "a6f957f279b5ae6285b0e72070719d962ba17c20";

  # Roam refuses the fleet's Node 26.14.0. Use upstream's Linux x64 build
  # (including npm) for both the offline release build and the runtime.
  nodejs = pkgs.stdenv.mkDerivation rec {
    pname = "nodejs-bin";
    version = "26.15.1";
    src = pkgs.fetchurl {
      url = "https://nodejs.org/dist/v${version}/node-v${version}-linux-x64.tar.xz";
      hash = "sha256-OC5/iklsJC/PogY9I9eQTLWwYppssFniZUjwR1EeQa4=";
    };
    nativeBuildInputs = [ pkgs.autoPatchelfHook ];
    buildInputs = [ pkgs.stdenv.cc.cc.lib ];
    dontStrip = true;
    installPhase = ''
      mkdir -p "$out"
      cp -r bin lib LICENSE "$out/"
      PATH="$out/bin:$PATH" patchShebangs "$out/lib"
    '';
    passthru.python = pkgs.python3;
    meta.platforms = [ "x86_64-linux" ];
  };

  # Keep the matching pi-env binaries for every platform. The SSH plugin
  # selects and deploys the remote machine's binary, not the server's.
  daemons = pkgs.fetchurl {
    url = "https://registry.npmjs.org/@earendil-works/pi-env/-/pi-env-1.11.0.tgz";
    hash = "sha512-ti0A3TBF1Ihuay76Lz1RXu9r0Cx/D+hXUlM39VQg7Jq/TXbjQo7mf/PrVIcsKtqTGBBcGhMg0I2q3L+rUpofRw==";
  };
  # The checkout's nix/model-catalog.json pins these exact bytes.
  catalog = pkgs.fetchurl rec {
    name = "pi-model-catalog.json";
    sha256 = "109c544c66d7ceeec93957d423b614d61b72d4973edd8f45ca67ebeb7c090fb3";
    url = "https://pi.dev/api/models/revisions/sha256-${sha256}?types=chat,image,classifier";
  };
  roam = pkgs.buildNpmPackage {
    pname = "pi-roam";
    version = builtins.substring 0 12 revision;
    src = pkgs.fetchurl {
      url = "https://codeload.github.com/earendil-works/pi/tar.gz/${revision}";
      name = "pi-${revision}.tar.gz";
      hash = "sha256-T3qNcQ2Y7fL6lpCV4ig6CxQP+kndHPsLUrygQHpCkVQ=";
    };
    inherit nodejs;
    npmDepsHash = "sha256-uoHc3qFAFSiNzi0MB74882USRcLl0bLsyrlt1akQDuU=";
    npmRebuildFlags = [ "--ignore-scripts" ];
    makeCacheWritable = true; # The release adds local workspace tarballs.
    # Preserve the upstream cross-platform pi-env executables byte-for-byte.
    dontStrip = true;
    dontPatchELF = true;
    buildPhase = ''
      node packages/ai/scripts/hydrate-model-catalog.ts ${catalog}
      tar -xzf ${daemons} -C packages/env --strip-components=1 package/bin
      npm run release:roam:local -- --out "$TMPDIR/release" --skip-test
    '';
    installPhase = ''
      mkdir -p "$out/bin" "$out/lib"
      mv "$TMPDIR/release/install/node_modules" "$out/lib/"
      ln -s ../lib/node_modules/.bin/pi-roam "$out/bin/pi-roam"
    '';
    doInstallCheck = true;
    installCheckPhase = ''
      "$out/bin/pi-roam" --help | grep -- --public-host
      daemons="$out/lib/node_modules/@earendil-works/pi-env/bin"
      "$daemons/pi-env-linux-x64/pi-env" --version
      test -x "$daemons/pi-env-linux-arm64/pi-env"
      test -x "$daemons/pi-env-darwin-arm64/pi-env"
    '';
  };

  # pi-env explicitly disables GSSAPI when offering a managed key. The
  # minimal client warns about the option even when the value is "no".
  openssh = pkgs.opensshWithKerberos;
  root = pkgs.runCommand "pi-roam-root" { } ''
    mkdir -p $out/bin $out/etc $out/data $out/tmp
    # Client tools only on PATH. Roam uses ps to identify stale SSH masters.
    for tool in ssh ssh-agent ssh-add ssh-keygen ssh-keyscan ssh-copy-id scp sftp; do
      test -x ${openssh}/bin/$tool
      ln -s ${openssh}/bin/$tool $out/bin/
    done
    $out/bin/ssh -G -T -F /dev/null -o GSSAPIAuthentication=no user@host.invalid \
      | grep -qx 'gssapiauthentication no'
    ln -s ${pkgs.procps}/bin/ps $out/bin/
    echo 'roam:x:1000:1000:Pi Roam:/data/home:/bin/bash' > $out/etc/passwd
    echo 'roam:x:1000:' > $out/etc/group
  '';
  start = pkgs.writeShellScript "pi-roam-server" ''
    set -eu
    umask 077
    mkdir -p "$HOME"
    cd "$HOME"
    # The foreground CLI prints one-time owner links on stdout. Never send
    # them to Kubernetes logs. Startup failures still go to stderr.
    exec /bin/pi-roam server "$@" >/dev/null
  '';
in
assert pkgs.stdenv.hostPlatform.system == "x86_64-linux";
pkgs.dockerTools.buildLayeredImage {
  name = "localhost/pi-roam";
  # Let dockerTools tag the image by its Nix build hash. No registry required.
  contents = [ root nodejs roam ] ++ (with pkgs; [
    bashInteractive
    coreutils
    curl
    findutils
    gitMinimal
    gnugrep
    gnused
    gnutar
    gzip
    ripgrep
    dockerTools.caCertificates
    dockerTools.usrBinEnv
  ]);
  config = {
    User = "1000:1000";
    Entrypoint = [ "${pkgs.tini}/bin/tini" "-g" "--" "${start}" ];
    Env = [
      "PATH=/bin:/usr/bin"
      "HOME=/data/home"
      "USER=roam"
      "SHELL=/bin/bash"
      "SSL_CERT_FILE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
    ];
    Labels."org.opencontainers.image.revision" = revision;
  };
}
