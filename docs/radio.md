# Radio on Alpha

Station bookmarks live in [`playlists/radio.m3u`](../playlists/radio.m3u).
These are direct MP3 streams, usable with MPD (no NixOS changes required).
All nine endpoints returned HTTP 200 with an audio/mpeg content type when
checked on 2026-10-17; the newly discovered streams were also checked for
received audio bytes. Discovery: Radio Browser directory, followed by direct
endpoint checks.

| Station | Stream |
| --- | --- |
| KCRW (main broadcast) | https://streams.kcrw.com/kcrw_mp3 |
| KCRW Eclectic 24 (music) | https://streams.kcrw.com/e24_mp3 |
| 90.5 The Night (WBJB) | https://ice.wbjb.net/905-MP3-High |
| The Current | https://current.stream.publicradio.org/current.mp3 |
| Purple Current | https://purplecurrent.stream.publicradio.org/purplecurrent.mp3 |
| KEXP | https://kexp-mp3-128.streamguys1.com/kexp128.mp3 |
| XPN2 (WXPN HD2) | https://wxpn.xpn.org/xpn2mp3hi |
| WFUV | https://onair.wfuv.org/onair-hi |
| Vocalo | https://stream.wbez.org/vocalo128 |

The previously suggested Eclectic 24 URLs using `kcrweclectic24_mp3` or
`kcrw_eclectic24_mp3` return 404; use `e24_mp3` instead.

## Play a station

From a machine that can reach Alpha:

```bash
nix shell nixpkgs#mpc-cli
export MPD_HOST=alpha.local  # use alpha over Tailscale if .local does not resolve

# WARNING: replaces the current queue.
mpc clear
mpc add https://streams.kcrw.com/kcrw_mp3
mpc play
```

To bookmark just that station as an MPD stored playlist, run `mpc save KCRW`
while it is the only entry in the queue (fails if the playlist already exists).
Stored playlists live in `/mnt/illmatic/Jukebox/Playlists` on Alpha and can be
selected in `rmpc`.

To make the entire station list available there, copy `playlists/radio.m3u`
to `/mnt/illmatic/Jukebox/Playlists/radio.m3u` on Alpha. This does not alter
playback. The repository file is a bookmark list, not automatically deployed
by the flake.
