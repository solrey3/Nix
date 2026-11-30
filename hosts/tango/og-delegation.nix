# Conversational inventory-only rollout; boot edges are separately owner-gated.
{ lib, ... }: {
  services.ogAgent0Ingress.enable = true;
  services.ogAgent0Ingress.tangoStatus.enable = true;
  systemd.services.agent0 = {
    wantedBy = [ "multi-user.target" ];
    requires = [ "og-agent0-ingress.service" ];
    after = [ "og-agent0-ingress.service" ];
    # Wait for receiver ExecStartPost before mount/setup. Workers exclude /run.
    serviceConfig.BindReadOnlyPaths = [ "/run/og-agent0" ];
    # First boot/rollout has one invocation per unit, never an automatic retry.
    serviceConfig.Restart = lib.mkForce "no";
  };
}
