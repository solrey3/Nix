{ config, hostname, inputs, lib, modulesPath, pkgs, ... }:

{
  imports = [
    (modulesPath + "/profiles/qemu-guest.nix")
    inputs.disko.nixosModules.disko
    ./disk-config.nix
    ./agent0.nix
    ./agent0-stage.nix
    ./agent0-native.nix
    ../../pkgs/og-agent0/module.nix
    ./og-delegation.nix
    ./og-cr.nix
    ../../modules/nixos/users/budchris.nix
    ../../modules/nixos/tailscale.nix
  ];

  custom.fleet.headless = true;

  networking = {
    hostName = hostname;
    networkmanager.enable = lib.mkForce false;
    useDHCP = false;
    useNetworkd = true;
  };

  # DigitalOcean provisioned this droplet with static public, anchor, and VPC
  # addresses. DHCP is not available on either virtio interface.
  systemd.network = {
    enable = true;
    networks = {
      "10-public" = {
        matchConfig.MACAddress = "a6:e3:09:93:83:67";
        address = [
          "143.198.8.152/20"
          "10.17.0.6/16"
        ];
        routes = [
          {
            Destination = "0.0.0.0/0";
            Gateway = "143.198.0.1";
          }
        ];
        linkConfig.RequiredForOnline = "routable";
      };
      "20-vpc" = {
        matchConfig.MACAddress = "32:49:f0:8e:a2:ea";
        address = [ "10.108.0.3/20" ];
        dns = [ "10.108.15.254" ];
        domains = [ "~." ];
        linkConfig.RequiredForOnline = "routable";
      };
    };
  };

  services = {
    resolved.enable = true;
    avahi.enable = lib.mkForce false;
  };

  users.users.${config.custom.fleet.primaryUser} = {
    openssh.authorizedKeys.keys = [
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILluiwZ/efnUYTmrf0lci6jIeQwYK7RbgcxGUIthlJYe tango-install"
    ];
    linger = true;
  };

  home-manager.users.${config.custom.fleet.primaryUser}.systemd.user.services = {
    t3code =
      let
        t3code = inputs.nixpkgs-t3code.legacyPackages.${pkgs.stdenv.hostPlatform.system}.t3code;
      in
      {
        Unit.Description = "T3 Code server";
        Service = {
          # Tailscale Serve already proxies to this loopback address.
          ExecStart = "${lib.getExe' t3code "t3"} serve --host 127.0.0.1 --port 3773";
          WorkingDirectory = "%h";
          Restart = "on-failure";
          RestartSec = "5s";
          # Foreground startup output can include a one-time pairing link.
          StandardOutput = "null";
        };
        Install.WantedBy = [ "default.target" ];
      };

    # Pi's `hermes` provider reaches juliet's loopback-only Hermes API server
    # here; its bearer key stays in ~/.config/hermes/api-key outside Nix.
    hermes-tunnel = {
      Unit = {
        Description = "SSH tunnel to Hermes Agent API on juliet (localhost:8642)";
        After = [ "network-online.target" ];
      };
      Service = {
        ExecStart = "${lib.getExe' pkgs.openssh "ssh"} -N -T -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -L 127.0.0.1:8642:127.0.0.1:8642 juliet";
        Restart = "always";
        RestartSec = "5s";
      };
      Install.WantedBy = [ "default.target" ];
    };
  };

  boot = {
    initrd.availableKernelModules = [
      "ata_piix"
      "uhci_hcd"
      "virtio_pci"
      "virtio_scsi"
      "virtio_blk"
      "virtio_net"
    ];
    # Disko contributes /dev/vda to GRUB's mirrored boot device list.
    loader.grub.enable = true;
  };

  services.qemuGuest.enable = true;
  services.fstrim.enable = true;

  environment.systemPackages = with pkgs; [
    fastfetch
    git
    jq
    inputs.deploy-rs.packages.${pkgs.system}.default
    pi-coding-agent
    tmux
  ];

  system.stateVersion = "25.11";
}
