{ ... }:

{
  imports = [
    ./hardware-configuration.nix
    ../../modules/nixos/beelink-k3s-node.nix
    ../../kubernetes/morphy-us
  ];

  custom.k3sCluster = {
    role = "bootstrap";
    piRoam = {
      enable = true;
      # Explicit MagicDNS targets, not a blanket route to the tailnet.
      sshHosts = [
        "alpha"
        "bravo"
        "delta"
        "glkvm"
        "illmatic"
        "juliet"
        "kilo"
        "oscar"
        "panza"
        "quebec"
        "steamdeck"
        "tango"
      ];
    };
  };
}
