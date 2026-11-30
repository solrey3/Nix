# Production Tango-only wiring. No test marker, signals, faults or startup reads.
{config,lib,pkgs,...}:
let
 cfg=config.services.ogAgent0Ingress;
 native=builtins.storePath "/nix/store/31y49jjd9jc1sx90qgc4d8gk3h111npk-tango-status-native-1";
 broker=builtins.path {path=./status-broker;name="og-tango-status-broker-production";};
 # Keep the stock package list/config derivation (and user reload trigger)
 # byte-identical. Only the system config includes this exact policy file.
 policy=pkgs.writeText "og-tango-status-system-policy.conf" (builtins.readFile ./status-broker-policy.conf);
 stockConfig=pkgs.makeDBusConf.override {
  inherit (config.services.dbus) apparmor;
  dbus=config.services.dbus.dbusPackage;
  suidHelper="${config.security.wrapperDir}/dbus-daemon-launch-helper";
  serviceDirectories=config.services.dbus.packages;
 };
 systemOnlyConfig=pkgs.runCommand "og-tango-status-system-only-dbus-config" {} ''
  mkdir -p "$out"
  substitute ${stockConfig}/system.conf "$out/system.conf" \
   --replace-fail '</busconfig>' '<include>${policy}</include></busconfig>'
  ln -s ${stockConfig}/session.conf "$out/session.conf"
 '';
 bundle=builtins.path {path=./combined;name="og-agent0-combined-production";};
 inventoryPolicy=pkgs.writeText "og-agent0-policy.json" (builtins.readFile ./policy.json);
in {
 options.services.ogAgent0Ingress.tangoStatus.enable=lib.mkEnableOption "fixed Tango two-unit service state through a separate broker";
 config=lib.mkIf cfg.tangoStatus.enable {
  assertions=[
   {assertion=config.services.dbus.implementation=="broker";message="System-only Tango policy requires the reviewed dbus-broker implementation.";}
   {assertion=cfg.enable && config.services.agent0.enable && config.networking.hostName=="tango";message="Tango status requires the reviewed receiver and Agent0 together on Tango.";}
   {assertion=config.users.groups.agent0.gid==null || config.users.groups.agent0.gid==992;message="Tango status requires live verified agent0 GID992.";}
   {assertion=builtins.hashFile "sha256" (native+"/bin/tango-status-native")=="64e5ac2ec6ba5de5507bcc152ce1d49ae2c464582a36ee478071ba028e414c46";message="Native helper artifact mismatch.";}
  ];
  users.users.og-tango-status={isSystemUser=true;uid=994;group="agent0";extraGroups=[];home="/var/empty";createHome=false;shell="${pkgs.shadow}/bin/nologin";};
  environment.etc."dbus-1".source=lib.mkForce systemOnlyConfig;
  systemd.services.dbus-broker.restartTriggers=lib.mkForce [systemOnlyConfig];
  systemd.services.og-tango-status-broker={
   description="Fixed read-only Tango service-state broker";
   wantedBy=["multi-user.target"];requires=["dbus.service"];after=["dbus.service"];before=["og-agent0-ingress.service"];
   serviceConfig={
    Type="exec";User="og-tango-status";Group="agent0";UMask="0077";
    RuntimeDirectory="og-tango-status-broker";RuntimeDirectoryMode="0710";RuntimeDirectoryPreserve="yes";
    ExecStart="${pkgs.python3}/bin/python3 -I -B ${broker}/broker_main.py ${native}/bin/tango-status-native";
    ExecStartPost="${pkgs.python3}/bin/python3 -I -B ${broker}/broker_ready.py";TimeoutStartSec=30;
    Restart="no";KillMode="control-group";TimeoutStopSec=5;
    MemoryMax="64M";MemorySwapMax=0;TasksMax=8;LimitNOFILE=32;LimitCORE=0;LimitFSIZE="1M";CPUQuota="15%";
    NoNewPrivileges=true;CapabilityBoundingSet="";AmbientCapabilities="";ProtectSystem="strict";ProtectHome=true;
    PrivateTmp=true;PrivateNetwork=true;PrivateDevices=true;TemporaryFileSystem=["/run:ro"];
    BindPaths=["/run/og-tango-status-broker"];BindReadOnlyPaths=["/run/dbus/system_bus_socket"];
    RestrictAddressFamilies=["AF_UNIX"];RestrictNamespaces=true;RestrictSUIDSGID=true;RestrictRealtime=true;
    ProtectControlGroups=true;ProtectKernelModules=true;ProtectKernelTunables=true;ProtectKernelLogs=true;
    InaccessiblePaths=["/root" "/home" "-/var/lib/agent0" "-/var/lib/og-agent0" "-/var/lib/og-agent0-tango-status" "-/etc/credstore.encrypted"];
    StandardOutput="null";StandardError="null";
   };
  };
  systemd.services.og-agent0-ingress={
   requires=["og-tango-status-broker.service"];after=["og-tango-status-broker.service"];
   serviceConfig={
    ExecStart=lib.mkForce "${pkgs.python3}/bin/python3 -I -B ${bundle}/combined_main.py --policy ${inventoryPolicy} --state /var/lib/og-agent0 --socket /run/og-agent0/delegation-v1.sock --status-state /var/lib/og-agent0-tango-status";
    StateDirectory=lib.mkForce ["og-agent0" "og-agent0-tango-status"];
    BindReadOnlyPaths=["/run/og-tango-status-broker"];
    ReadWritePaths=["/var/lib/og-agent0-tango-status"];
   };
  };
 };
}
