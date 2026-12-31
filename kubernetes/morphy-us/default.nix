{ config, lib, pkgs, ... }:

let
  cluster = config.custom.k3sCluster;

  # The application repo is private. Stage only the reviewed static build on
  # the build host; never fetch source with credentials or vendor it here.
  site = (pkgs.requireFile {
    name = "morphy-us-dist";
    hashMode = "recursive";
    hash = "sha256-uBLhQw/o9BP5NgCyLjDE3g6yFVpOuIl42gI4gShlkl8=";
    message = ''
      Stage the pinned Morphy-Us dist/ tree with `nix store add --name morphy-us-dist dist`.
      See kubernetes/morphy-us/README.md for staging on the K3s build host.
    '';
  }).overrideAttrs (_: { allowSubstitutes = false; });

  # dockerTools derives a new tag whenever the site or web server changes.
  image = pkgs.dockerTools.buildLayeredImage {
    name = "localhost/morphy-us";
    config = {
      User = "10001:10001";
      Env = [ "XDG_DATA_HOME=/data" ];
      Entrypoint = [
        "${pkgs.caddy}/bin/caddy"
        "file-server"
        "--listen"
        ":8080"
        "--root"
        "${site}"
      ];
    };
  };
  manifest = pkgs.writeText "morphy-us.yaml" (lib.replaceStrings
    [ "@NODE@" "@IMAGE@" ]
    (map builtins.toJSON [
      config.services.k3s.nodeName
      "${image.imageName}:${image.imageTag}"
    ])
    (builtins.readFile ./manifests.yaml.in));
in
{
  config = lib.mkIf (cluster.enable && cluster.deployWorkloads) {
    system.build.morphyUsSite = site;
    system.build.morphyUsImage = image;
    services.k3s.images = [ image ];
    services.k3s.manifests.morphy-us.source = manifest;
  };
}
