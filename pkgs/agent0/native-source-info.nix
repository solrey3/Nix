# Metadata only. Private application code is never vendored/fetched publicly.
{
  revision = "30d4567dbcabeabe62eff9b192d14ae2067d52ec";
  path = /nix/store/rjb5c4yfr1m0rcwnc0al7sprdh70ikhq-agent0-private-source-30d4567d;
  name = "agent0-private-source-30d4567d";
  narHash = "sha256-LAmgcekfgu+k5feHJ3MFdrbBmTA9II3CTfhUVKZHRdM=";
  # Independently staged news fileset. Never substitute this for the controller.
  news = {
    revision = "8a81e7d98e0db2659995bf5d32f88f3264e9d1ca";
    path = /nix/store/5ixp6dvb6zcw8yymwbw4xvr234685nxy-agent0-news-source-8a81e7d9;
    name = "agent0-news-source-8a81e7d9";
    narHash = "sha256-VBCu3gzKgNNmK+dNAxK1Bz/HAiR7JiBzotIjjdLbsyc=";
  };
  # Keep the four installed chat instructions unchanged.
  preserved = {
    revision = "292dece604ace59283d6282a6c1631eaae20d0ee";
    path = /nix/store/yph2khygj94qj5v632f3y20d0kmjwsh0-agent0-private-source-292dece6;
    name = "agent0-private-source-292dece6";
    narHash = "sha256-thph4cMkvvEhH1/Z6jqZCDKjNtTHemPmjoBxYf5TgB4=";
  };
}
