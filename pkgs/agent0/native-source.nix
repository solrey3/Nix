# Exact private NAR must be staged on evaluating/building hosts by the operator.
# No private Git/token fetch, moving ref, public cache upload or older fallback.
let
  info = import ./native-source-info.nix;
  checked = builtins.path { path = info.path; name = info.name; sha256 = info.narHash; };
in
assert builtins.pathExists info.path;
assert toString checked == toString info.path;
# Keep the checked STORE STRING and its dependency context. Returning info.path
# as a Nix path would copy/rename it again when interpolated into a manifest.
checked
