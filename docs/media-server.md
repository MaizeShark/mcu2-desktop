# TuneIn on the 2023 Model 3 (`--media-server`)

The Model 3 firmware 2023.12.1.1 offers a streaming service in the media app only when Tesla's
media server says so (the car's server is reachable only from a car). `--media-server` starts a
local stand-in for it, [`mediaserver/`](../mediaserver/README.md), and the car's media library talks
to that: the source menu shows **TuneIn**, with the categories of TuneIn's public directory, station
lists, search and playback.

```sh
./tesla --config tesla-m3-2023.conf start --media-server        # or MEDIA_SERVER=1 in the config
```

- Only for the 2023 Model 3 profile; other firmwares print a warning and ignore it.
- Station lists and streams come from TuneIn's public directory (`opml.radiotime.com`) and the stations'
  own servers, from this PC. Nothing is sent to Tesla. The server listens on `127.0.0.1:4567` only.
- What `./tesla start` does for it: the server (`mediaserver/media_server.py`, log `logs/RUN/mediaserver.log`)
  with the schemas carved from the chroot's own library (`mediaserver/work/desc/`, made at the first start,
  untracked: it is Tesla's schema, never commit it); a bind-mounted copy of the chroot's `/etc/hosts`
  with `mothership.vn.teslamotors.com` -> 127.0.0.1 (gone with the run); shorter token waits in `settings.conf`
  (`[tesla]` section); `qtcar-mediaserver` (the player); and from `host-connectivity.py` the values QtCar
  waits for (VPN up 12 s after the link, audio ready, media server available).
- Sound: playback needs `--audio` to be heard; without it the stream plays into nothing.
- The library fetches the server's address from the "mothership" some seconds after the link is up;
  TuneIn is in the source menu after that (a run's `mediaserver.log` shows `POST /v1/auth` and `/v1/configs`).
- Browse categories, search with the keyboard (the results page also lists the car's own sources:
  Spotify, Slacker, USB, radio), tap a station to play it. Controls -> Upgrades shows "No available upgrades". Limits (one tab, no favourites) are in [mediaserver/README.md](../mediaserver/README.md).
- The kit changed for this feature (the profile.toml key, `host-connectivity.py`): if `./tesla check` says the image was patched by another kit version, `./tesla build-image` updates it.

Status: built and seen working in the sandbox (browse, list, search, GStreamer playing a station's
stream); the real chroot with this option is untested.
