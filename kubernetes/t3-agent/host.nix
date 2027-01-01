{ config, pkgs, ... }:

let
  # Use the same pinned, vendored containerd as K3s, not a Docker profile.
  containerd = config.services.k3s.package.k3sContainerd;
  profile =
    assert pkgs.stdenv.hostPlatform.system == "x86_64-linux";
    pkgs.runCommand "t3-agent-seccomp.json"
      {
        nativeBuildInputs = [ containerd.go ];
      } ''
      export HOME="$TMPDIR" GOTOOLCHAIN=local CGO_ENABLED=0
      cd ${containerd.src}
      go run -mod=vendor ${./seccomp.go} > "$out"
    '';
in
{
  # Build as the normal user with NixOS's automatic subordinate IDs. Neither
  # the rootful API nor a user API socket is needed for local podman build.
  virtualisation.podman = {
    enable = true;
    dns.openFirewall = false;
  };
  systemd.sockets.podman.enable = false;
  systemd.user.sockets.podman.enable = false;

  # Preserve kilo's existing limits, including the higher inotify defaults.
  boot.kernel.sysctl = {
    "fs.inotify.max_user_watches" = 1048576;
    "fs.inotify.max_user_instances" = 524288;
    "vm.max_map_count" = 1048576;
  };

  # Only containers explicitly requesting Localhost/t3-agent.json use this.
  system.build.t3AgentSeccomp = profile;
  systemd.tmpfiles.rules = [
    "d /var/lib/kubelet/seccomp 0755 root root -"
    "L+ /var/lib/kubelet/seccomp/t3-agent.json - - - - ${profile}"
  ];
}
