{ username, ... }:

{
  imports = [
    ./desktop-configuration.nix
    ../../modules/darwin/apps.nix
  ];

  # 2022 M2 MacBook Air (Mac14,2), used closed-clamshell with an external
  # display because its internal panel is broken.

  # Let tango, the deployment console, reach delta over SSH.
  users.users.${username}.openssh.authorizedKeys.keys = [
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJVzu8in7Il2n2bVoSKT8OoG+f2ecKtvOZOprTCdQKiQ budchris@tango"
  ];
}
