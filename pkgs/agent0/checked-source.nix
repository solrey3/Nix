# Check each private NAR independently. No private fetcher or fallback.
info:
let
  checked = builtins.path { path = info.path; name = info.name; sha256 = info.narHash; };
in
assert builtins.pathExists info.path;
assert toString checked == toString info.path;
# Preserve the checked store string and dependency context.
checked
