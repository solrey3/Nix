# Metadata only. Private application code is never vendored/fetched publicly.
{
  revision = "30d4567dbcabeabe62eff9b192d14ae2067d52ec";
  path = /nix/store/rjb5c4yfr1m0rcwnc0al7sprdh70ikhq-agent0-private-source-30d4567d;
  name = "agent0-private-source-30d4567d";
  narHash = "sha256-LAmgcekfgu+k5feHJ3MFdrbBmTA9II3CTfhUVKZHRdM=";
  # Independently staged news fileset. Never substitute this for the controller.
  news = {
    revision = "120fd8866549b2e35779833f15f391d548c7bebe";
    path = /nix/store/yq0h8s21ypj4890nvzwp1f9wycppcs28-agent0-news-source-120fd886;
    name = "agent0-news-source-120fd886";
    narHash = "sha256-XgutamQvuCSmTSri9WBlqS/evUTGlNlOiC8bkpkEtis=";
  };
  # Keep the four installed chat instructions unchanged.
  preserved = {
    revision = "292dece604ace59283d6282a6c1631eaae20d0ee";
    path = /nix/store/yph2khygj94qj5v632f3y20d0kmjwsh0-agent0-private-source-292dece6;
    name = "agent0-private-source-292dece6";
    narHash = "sha256-thph4cMkvvEhH1/Z6jqZCDKjNtTHemPmjoBxYf5TgB4=";
  };
}
