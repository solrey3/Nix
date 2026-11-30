{ pkgs }:
pkgs.stdenv.mkDerivation {
  pname = "og-source-parity-native";
  version = "0.1-review";
  src = ./native_worker.c;
  dontUnpack = true;
  buildInputs = [ pkgs.openssl ];
  strictDeps = true;
  hardeningEnable = [ "pic" "bindnow" "relro" "fortify" "stackprotector" ];
  buildPhase = ''
    $CC -std=c11 -O2 -fPIE -pie -Wall -Wextra -Werror -Wno-deprecated-declarations \
      "$src" -o source-parity-native -lcrypto
  '';
  installPhase = ''
    mkdir -p "$out/bin"
    install -m 0555 source-parity-native "$out/bin/og-source-parity-native"
  '';
  meta.mainProgram = "og-source-parity-native";
}
