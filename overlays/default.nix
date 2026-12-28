# Add custom overlays here.
#
# Example:
# final: prev: {
#   my-package = prev.callPackage ../pkgs/my-package { };
# }

final: prev: {
  aether = final.callPackage ../pkgs/aether { };
  tensaku = final.callPackage ../pkgs/tensaku { };
}
