# Metadata only. Private application code is never vendored/fetched publicly.
{
  revision = "30d4567dbcabeabe62eff9b192d14ae2067d52ec";
  path = /nix/store/rjb5c4yfr1m0rcwnc0al7sprdh70ikhq-agent0-private-source-30d4567d;
  name = "agent0-private-source-30d4567d";
  narHash = "sha256-LAmgcekfgu+k5feHJ3MFdrbBmTA9II3CTfhUVKZHRdM=";
  # Independently staged news fileset. Never substitute this for the controller.
  news = {
    revision = "85298aea11bf2cebf2c1c1a7d2f0dd0b561f5e58";
    path = /nix/store/apr2a84vxax401098lxklw8k0ah3561m-agent0-news-source-85298aea;
    name = "agent0-news-source-85298aea";
    narHash = "sha256-97JIQOPqMW0dcOqDCSGWu0whwOwCD4XX6lzWcJ5QSRo=";
  };
  # Keep the four installed chat instructions unchanged.
  preserved = {
    revision = "292dece604ace59283d6282a6c1631eaae20d0ee";
    path = /nix/store/yph2khygj94qj5v632f3y20d0kmjwsh0-agent0-private-source-292dece6;
    name = "agent0-private-source-292dece6";
    narHash = "sha256-thph4cMkvvEhH1/Z6jqZCDKjNtTHemPmjoBxYf5TgB4=";
  };
}
