# mediaserver/: a stand-in for Tesla's media server (Model 3, firmware 2023.12.1.1)

The 2023 Model 3's media app (QtCar's `libQtCarMediaV2`) shows a streaming service only when Tesla's
media server announces it. This is a local server that does that for **TuneIn**: the source menu
gets a TuneIn entry, you can browse its categories and station lists, search, and play a station
(GStreamer in `qtcar-mediaserver`). The station data comes from TuneIn's public directory
(`opml.radiotime.com`, no account); Tesla's servers are never contacted.

Start it with `./tesla start --media-server` (`MEDIA_SERVER=1` in `tesla.conf`, Model 3 2023 only;
the other firmwares ignore it with a warning), or by hand (below). Details: [docs/media-server.md](../docs/media-server.md),
notes: `notes/session23-media-server.md`.

## Files

| File | What |
|---|---|
| `media_server.py` | the HTTP server on `127.0.0.1:4567` (loopback only): `/media/media_server_configs.json`, the token request, `/v1/*` protobuf calls, `/stream/<guide id>` (redirect to the station's current stream). `--rootfs ROOT` carves the schemas from `ROOT`'s library first |
| `tesla_api.py` | the messages: auth, configs (one `ServerMediaService`: TuneIn), pages (root page with tabs, category pages, station lists), page visits for stations (track + source) and search |
| `tunein.py` | TuneIn's OPML API (Browse, Search, Tune, Describe) with a cache on disk (`work/cache/`) and a rate limit; generic User-Agent, no location or account |
| `pbschema.py` | protobuf without the library: finds the car's `FileDescriptorProto`s in `libQtCarMediaV2.so` and converts messages to and from dicts |
| `test_mediaserver.py` | tests that run without the firmware and without internet (`python3 mediaserver/test_mediaserver.py`) |
| `work/` | untracked: `desc/` (the car's descriptors, generated from your own image: **Tesla's schema, never commit**), `cache/` |

## Running it by hand (sandbox)

```sh
python3 mediaserver/media_server.py --rootfs sandbox/rootfs-m3-2023      # carves work/desc once, then serves :4567
SANDBOX_HOSTS="mothership.vn.teslamotors.com:127.0.0.1" ./sandbox.sh --root sandbox/rootfs-m3-2023 -t 600 --touch \
    dbus escalator-stub qtcar-startup qtcar-vehicle qtcar-mediaserver
```

The container shares the host network, so the car's "mothership" host name only has to point at
127.0.0.1 (`SANDBOX_HOSTS`). The sandbox has no ConnMan: QtCar must be told over D-Bus that the PC
is online and that audio and the media server are ready (`./tesla start` does this with
`tools/host-connectivity.py`): `LINK_linkState=wifi`, `LINK_wifiState=online`, `CONN_wifiConnected`,
`CONN_connectedToInternet`, then `CONN_vpnConnected` (which starts the token request), and for
playback `GUI_audioReady`, `MEDIA_simAudioReady` and `MEDIA_simMediaServerAvailable`, all true. The
settings.conf keys `[tesla] jwt_request_max_seconds=8 auth_wait_seconds=2 auth_retry_seconds=5`
shorten the library's waits (`./tesla start` writes them).

## How the car's media library talks to the server

1. After `CONN_vpnConnected` it fetches `GET http://mothership.vn.teslamotors.com:4567/media/media_server_configs.json`
   (the 2023 firmware's mothership port), whose `useMediaServer` and `prodURL` say where the media server is.
2. It asks for a token (`POST /vehicles/nogatewaysystem/jwt_token?uuid='music'`, the answer's `token` is
   a dummy here), then `POST <prodURL>/v1/auth`, `/v1/configs`. Requests are protobuf
   (`application/x-protobuf`, `tesla.media.api.v1.rpcs.*`), `Authorization: Basic` with the access token.
3. `configs` carries the cold config (the services: TuneIn) and an `entity_payload_container`: pages,
   lists and entities the UI shows. The client caches them by key and does not re-ask for what it has;
   a new config version makes it reset every page, so the version is the server's start time and the
   payload keys carry a format number (`ROOT_PAGE`, `NODE_PAGE` in `tesla_api.py`: bump it when a page's
   layout changes, the client keeps old ones).
4. Browsing: the root page is a `left_tabs_page`. A category is a `grouping`; tapping it sends
   `/v1/page-visit` with the grouping's id, and the server answers with the lists for the page's
   (generic) layout: six tiled and six vertical slots, filled with the category's sections.
5. Playing: selecting a station sends a page-visit for the `track_id`; the answer is the `track` and a
   `track_source` (playable, `url`, `playback_options{gstreamer}`). The URL is this server's
   `/stream/<guide id>`, a 302 to the station's current stream (resolved through `Tune.ashx`, playlists
   expanded) that `qtcar-mediaserver` plays.
6. Search: the search field sends a page-visit with the query; the answer is a `search_result` with a shelf
   whose list holds the matching stations, plus an empty shelf per built-in source (Spotify, Slacker, USB,
   radio). The client searches those itself but shows only the sources the answer's shelves name
   (`MediaSearchSession::newSearchResults`); with TuneIn's shelf alone, Spotify's results were dropped.
   When TuneIn can't be reached the answer still comes, with an empty TuneIn shelf.
7. Upgrades: Controls -> Upgrades posts to `/vehicles/<VIN>/payment_url` (`{"flow":"upgrades"}`) and loads
   the URL in the answer; `/upgrades.json` has empty lists ("No available upgrades or subscriptions").

## Limits

- Only TuneIn. Other services (Tidal, Karaoke, Spotify's own server) are not part of it.
- Station artwork is TuneIn's own image URLs, which the car's UI fetches itself (from TuneIn's CDN). The
  source menu's icon is the firmware's own TuneIn launcher icon, which `media_server.py` serves from the
  image (`/icon/tunein.png`, read from `--rootfs`; `asset://` URLs are not loaded there).
- The root page has one tab (Browse); Local Radio, Music, Talk, Sports, By Location, By Language and
  Podcasts are categories in it. Section titles inside a category page are missing (the client's shelf
  titles are static). The list shows "--:--" as a duration: stations have none.
- "Local" radio follows TuneIn's idea of where this PC is (its public IP): nothing is sent from the
  car's position.
- Now-playing text is what GStreamer reads from the stream's tags (a third line in the player bar when the
  stream has them); the server sends none. No like/report handling (the calls are answered empty), no favourites.
- The client remembers the root page's key: a run that follows a change of `ROOT_PAGE` shows "Loading..." until
  TuneIn is picked again in the source menu.
- Not tested in the real chroot (`./tesla start --media-server` was only dry-run there): the sandbox is
  where this was built and seen working.
