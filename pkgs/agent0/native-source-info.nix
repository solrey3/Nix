# Metadata only. Private application code is never vendored/fetched publicly.
{
  revision = "ffdb78c5cb30fd0e1c5ede55afbf56d057a5695f";
  path = /nix/store/w5fvr9l50cz93vxfxggxh9lp175nmfp0-agent0-private-source-ffdb78c5;
  name = "agent0-private-source-ffdb78c5";
  narHash = "sha256-tGT0z7mjEp9kVs5gK6nT1Vn+DNJuDbnXMIVYRPbv6As=";
  # Independently staged news fileset. Never substitute this for the controller.
  news = {
    revision = "30c5c756e544a9e2d10bd8cd64e5faf11ead6eda";
    path = /nix/store/cl5fhylfqxsmnaqm2mq1r9vqcrm32kvg-agent0-news-source-8c832c11;
    name = "agent0-news-source-8c832c11";
    narHash = "sha256-+8VyK83q7hPt2Kzk4gz0vjkUNfk/NwhZx/xWRAm1fZ8=";
  };
  # Keep the four installed chat instructions unchanged.
  preserved = {
    revision = "292dece604ace59283d6282a6c1631eaae20d0ee";
    path = /nix/store/yph2khygj94qj5v632f3y20d0kmjwsh0-agent0-private-source-292dece6;
    name = "agent0-private-source-292dece6";
    narHash = "sha256-thph4cMkvvEhH1/Z6jqZCDKjNtTHemPmjoBxYf5TgB4=";
  };
}
