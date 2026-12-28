# Metadata only. Private application code is never vendored/fetched publicly.
{
  revision = "d74ffe05e5ed31b75dd915b6b99ab76b1896e3e4";
  path = /nix/store/pwd0x93ii2f0wicj1lnyxj4jc4g88sc8-agent0-private-source-d74ffe05;
  name = "agent0-private-source-d74ffe05";
  narHash = "sha256-/bxVF7A2lB6zqmK0RyNb3QWCN9vWyZLU9n78iGZAflE=";
  # Independently staged news fileset. Never substitute this for the controller.
  news = {
    revision = "7e0b27d4dede1f33c08817cc05d419b4f8903b8b";
    path = /nix/store/dpibgl56wkyjnzw33j52m16giygy369i-agent0-news-source-7e0b27d4;
    name = "agent0-news-source-7e0b27d4";
    narHash = "sha256-nzsRPhoHt7wZt/UBEdRxaR6Mmd1O6zFTYaif++WclC0=";
  };
  # Keep the four installed chat instructions unchanged.
  preserved = {
    revision = "292dece604ace59283d6282a6c1631eaae20d0ee";
    path = /nix/store/yph2khygj94qj5v632f3y20d0kmjwsh0-agent0-private-source-292dece6;
    name = "agent0-private-source-292dece6";
    narHash = "sha256-thph4cMkvvEhH1/Z6jqZCDKjNtTHemPmjoBxYf5TgB4=";
  };
}
