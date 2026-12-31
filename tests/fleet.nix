{ self, pkgs }:

let
  alternate = self.nixosConfigurations.kilo.extendModules {
    modules = [{
      custom.fleet = {
        primaryUser = "testuser";
        headless = true;
        nas = {
          lanHost = "nas.example";
          exportRoot = "/exports";
          mountRoot = "/srv/media \"test\"";
        };
      };
      custom.k3sCluster = {
        endpointHost = "control.example";
        tailnetDomain = "test.ts.net";
        piRoam.sshHosts = pkgs.lib.mkForce [ "test-peer" ];
        workloadSelector = { "homelab/storage" = "media"; };
        mediaUID = 2000;
        mediaGID = 200;
        serviceURLs.jellyfin = "https://media.example/?a=1&b=\"two\"";
      };
    }];
  };
  workstation = self.nixosConfigurations.oscar.extendModules {
    modules = [{
      custom.fleet.primaryUser = "testuser";
      users.users.testuser.home = "/srv/test-home";
      custom.vpnApps.interface = "test-vpn";
    }];
  };
  endpointOnly = self.nixosConfigurations.kilo.extendModules {
    modules = [{
      custom.k3sCluster.endpointHost = "control.example";
      custom.k3sCluster.piRoam.sshHosts = pkgs.lib.mkForce [ ];
      custom.k3sCluster.t3Agent.enable = pkgs.lib.mkForce false;
    }];
  };
  kilo = self.nixosConfigurations.kilo.config;
  roamImage = kilo.system.build.piRoamImage;
  agentProfile = kilo.system.build.t3AgentSeccomp;
  cfg = alternate.config;
  workstationCfg = workstation.config;
  lib = pkgs.lib;
  desktopDefaults = {
    alpha = "none+i3";
    charlie = "none+i3";
    foxtrot = "none+i3";
    golf = "none+i3";
    november = "none+i3";
    bravo = "hyprland";
    oscar = "hyprland";
    papa = "hyprland";
    quebec = "hyprland";
    india = "plasma";
  };
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
assert lib.all
  (host:
  let config = self.nixosConfigurations.${host}.config;
  in config.services.displayManager.defaultSession == desktopDefaults.${host}
    && (if desktopDefaults.${host} == "none+i3"
  then config.services.xserver.windowManager.i3.enable
  else if desktopDefaults.${host} == "hyprland"
  then config.programs.hyprland.enable
  else config.services.desktopManager.plasma6.enable)
  )
  (builtins.attrNames desktopDefaults);
assert lib.all
  (host:
  self.nixosConfigurations.${host}.config.services.desktopManager.plasma6.enable == (host == "india")
  )
  (builtins.attrNames self.nixosConfigurations);
assert lib.all
  (host:
  !self.nixosConfigurations.${host}.config.programs.sway.enable
  )
  (builtins.attrNames self.nixosConfigurations);
assert kilo.virtualisation.podman.enable && !kilo.virtualisation.podman.dns.openFirewall;
assert !kilo.systemd.sockets.podman.enable && !kilo.systemd.user.sockets.podman.enable;
assert kilo.security.allowUserNamespaces && kilo.users.users.${kilo.custom.fleet.primaryUser}.autoSubUidGidRange;
assert kilo.boot.kernel.sysctl."fs.inotify.max_user_watches" >= 524288;
assert kilo.boot.kernel.sysctl."fs.inotify.max_user_instances" >= 1024;
assert kilo.boot.kernel.sysctl."vm.max_map_count" >= 1048576;
assert builtins.elem "L+ /var/lib/kubelet/seccomp/t3-agent.json - - - - ${agentProfile}" kilo.systemd.tmpfiles.rules;
assert lib.all
  (host:
  let node = self.nixosConfigurations.${host}.config;
  in !node.virtualisation.podman.enable && !(node.system.build ? t3AgentSeccomp)
    && !(node.services.k3s.manifests ? t3-agent)
  )
  [ "lima" "mike" ];
assert !(endpointOnly.config.services.k3s.manifests ? t3-agent);
# A different media selector must not move the local image or the home PVC.
assert cfg.services.k3s.manifests.t3-agent.source == kilo.services.k3s.manifests.t3-agent.source;
assert builtins.elem roamImage kilo.services.k3s.images;
assert !(self.nixosConfigurations.lima.config.services.k3s.manifests ? pi-roam);
assert !(endpointOnly.config.services.k3s.manifests ? pi-roam-ssh);
assert cfg.services.k3s.serverAddr == ""; # Bootstrap does not join itself.
assert endpointOnly.config.custom.k3sCluster.workloadSelector == { "kubernetes.io/hostname" = "kilo"; };
assert builtins.elem "--tls-san=control.example" cfg.services.k3s.extraFlags;
assert cfg.custom.k3sCluster.serverAddress == "https://control.example:6443";
assert cfg.fileSystems."/srv/media \"test\"/Jukebox".device == "nas.example:/exports/Jukebox";
assert cfg.home-manager.users.testuser.home.username == "testuser";
assert cfg.home-manager.users.testuser.home.homeDirectory == cfg.users.users.testuser.home;
assert builtins.elem "testuser" cfg.nix.settings.trusted-users;
assert lib.hasInfix "testuser ALL=" workstationCfg.security.sudo.extraConfig;
assert lib.hasInfix ''oifname != "test-vpn" drop'' workstationCfg.networking.nftables.tables.vpn-apps-filter.content;
assert workstationCfg.home-manager.users.testuser.home.homeDirectory == "/srv/test-home";
assert self.nixosConfigurations.quebec.config.services.logind.settings.Login.HandleLidSwitch == "suspend";
assert self.nixosConfigurations.quebec.config.services.logind.settings.Login.HandleLidSwitchDocked == "ignore";
assert !(self.nixosConfigurations.quebec.config.services.pipewire.wireplumber.extraConfig ? "10-disable-suspend");
assert lib.hasInfix "timeout = 1800"
  self.nixosConfigurations.quebec.config.home-manager.users.budchris.xdg.configFile."hypr/hypridle.conf".text;
assert !(lib.hasInfix "timeout = 1800"
  self.nixosConfigurations.bravo.config.home-manager.users.budchris.xdg.configFile."hypr/hypridle.conf".text);
assert lib.hasInfix "id -u" self.nixosConfigurations.alpha.config.systemd.services.mpd-audio-runtime.script;
assert !(lib.hasInfix "/run/user/1000" self.nixosConfigurations.alpha.config.systemd.services.mpd-audio-runtime.script);
pkgs.runCommand "fleet-config-tests" { nativeBuildInputs = [ python pkgs.jq ]; } ''
  python ${./check_fleet.py} \
    ${self.nixosConfigurations.kilo.config.services.k3s.manifests.homelab.source} \
    ${cfg.services.k3s.manifests.homelab.source} \
    ${cfg.services.k3s.manifests.tailnet-web.source} \
    ${cfg.services.k3s.manifests.tailscale-operator.source} \
    ${kilo.services.k3s.manifests.pi-roam.source} \
    ${cfg.services.k3s.manifests.pi-roam.source} \
    ${roamImage.imageName}:${roamImage.imageTag} \
    ${kilo.services.k3s.manifests.pi-roam-ssh.source} \
    ${cfg.services.k3s.manifests.pi-roam-ssh.source} \
    ${agentProfile} \
    ${kilo.services.k3s.manifests.t3-agent.source} \
    ${../kubernetes/t3-agent/image.txt}
  python ${./check_t3_agent_pair.py} ${../scripts/t3-agent-pair}
  cp ${../reorganize_tv_for_jellyfin.py} reorganize_tv_for_jellyfin.py
  mkdir tests
  cp ${./test_tv_root.py} tests/test_tv_root.py
  python -m unittest discover -s tests -v
  touch "$out"
''
