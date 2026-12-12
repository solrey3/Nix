{ lib, ... }:

{
  imports = [ ../../modules/darwin/apps.nix ];

  # Match this installation without changing the shared Darwin group ID.
  ids.gids.nixbld = lib.mkForce 350;

  # 2024 base M4 Mac mini (Mac16,10).
}
