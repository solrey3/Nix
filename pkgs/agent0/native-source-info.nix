# Metadata only. Private application code is never vendored/fetched publicly.
{
  revision = "d74ffe05e5ed31b75dd915b6b99ab76b1896e3e4";
  path = /nix/store/pwd0x93ii2f0wicj1lnyxj4jc4g88sc8-agent0-private-source-d74ffe05;
  name = "agent0-private-source-d74ffe05";
  narHash = "sha256-/bxVF7A2lB6zqmK0RyNb3QWCN9vWyZLU9n78iGZAflE=";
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
