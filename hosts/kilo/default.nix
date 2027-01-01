{ ... }:

{
  imports = [
    ./hardware-configuration.nix
    ../../modules/nixos/beelink-k3s-node.nix
    ../../kubernetes/morphy-us
    ../../kubernetes/t3-agent/host.nix
  ];

  custom.k3sCluster = {
    role = "bootstrap";
    t3Agent.enable = true;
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
