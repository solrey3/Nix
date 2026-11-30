# Candidate only: deployed ACL/inventory carry-forwards plus reviewed tracking code.
# Source investigation stays explicitly DEFAULT OFF; no registration/commissioning.
# Commit a4e5e1be87f081eabb0c85b341789a98cd081254; base Git tree f688e918cac0f29bc6319c0180be58c47c928060.
# No old client-hardening.patch, private fetcher or credential-bearing input.
let
 source=/nix/store/5lg10s5w1bl1ln2wcddkfn75nqr3g6s2-agent0-source-a4e5e1b-source-tracking-default-off;
 checked=builtins.path {path=source;name="agent0-source-a4e5e1b-source-tracking-default-off";sha256="sha256-eiv9bIlpaurY1g4FWIZkD71NH3nmzowIWSB1tD6qYuw=";};
in assert builtins.pathExists checked;source
