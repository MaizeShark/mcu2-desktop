# Session 23: TuneIn on the 2023 Model 3 (`mediaserver/`)

Branch `media-server-m3-2023`. Question: why has the 2023 Model 3 no TuneIn, and can it be cloned?
Answer: the media library (`libQtCarMediaV2`) lists a service only when Tesla's media server announces it,
and what the service shows (pages, lists, stations) is protobuf the server sends. That is a plain HTTP
protocol with a schema inside the library, so it can be answered locally; the content comes from TuneIn's
public directory instead of Tesla's licensing.

## What was found

- The library embeds 82 serialized `FileDescriptorProto`s (`tesla-media-api/v1/...`). `mediaserver/pbschema.py`
  finds them in the image at run time (never committed) and encodes/decodes without the protobuf library.
- Bootstrap (all logged by the library with `media_api_debug_log=true` in `settings.conf [tesla]`):
  wait for `CONN_vpnConnected` -> `GET mothership:4567/media/media_server_configs.json`
  (`useMediaServer`, `prodURL` as a map of environment -> URL, no trailing slash) -> `POST .../jwt_token?uuid='music'`
  (answer key `token`) -> `POST /v1/auth` -> `POST /v1/configs` -> page visits.
  The token request waits a random 0..`jwt_request_max_seconds` (default 2): with a wait of 0 s the VPN event
  can come before the mothership config is loaded and the token request aborts, so auth never runs
  (hence 8 and retries in the sandbox runs).
- A service is a `ServerMediaService` in the cold config; its pages are `entity_payload_container` payloads
  keyed by name. The client caches by key and keeps them: a new config version resets every page (and drops
  a navigation in progress), so the version is constant per server run; changed page layouts need new keys.
- The root page must be a `left_tabs_page` (a `top_tabs_page` stays on "Loading..."); tabs with a `should_show`
  condition that evaluates false are hidden; a tab's endpoint is a `service_page_model_endpoint`.
- Lists: a `list` payload (total_item_count) plus one `list_item` payload per item (`list_id`, `index`,
  `content{entity_id, play_in_list}`); tiled/vertical shelves need `items_to_fetch_initially` and
  `max_rows_displayed`, or they show "min-max [0,0)". Items are `grouping` (a category) or `track` payloads.
- A category tap is a page-visit with the grouping's id and the page key from `GroupingConfigs.page_key`;
  one generic page model with six tiled and six vertical list slots (`t0..t5`, `v0..v5`) serves every category,
  the response lists use `ListEntityID{list_key, entity_id{grouping_id}}`, unused slots are empty lists.
- Playing a station: `MediaPlaybackSleepManager` wakes playback only when the media server is available,
  there is internet, audio is ready and the display is on (data values `MEDIA_simMediaServerAvailable`,
  `GUI_audioReady`/`MEDIA_simAudioReady` here); then a page-visit for the `track_id` is expected to
  return a `TrackEntity` and a `TrackSourceEntity{playable, url, playback_options{gstreamer}}`; the
  separate `qtcar-mediaserver` (GStreamer playbin) plays the URL (a redirect is fine).
- Search: page-visit with `search_page_id.search_query`; the answer is a `search_result` entity with shelves and the
  lists; which tabs show results comes from the track configs' `appears_on_search_tabs`. The client got those
  with the configs: changing them needs a client restart (a server restart alone showed "No results").

## Seen in the sandbox (2026-12-21)

Screenshots were taken from Xvfb in the run; none are committed (they show the firmware's UI).

- TuneIn in the source menu; Browse page with TuneIn's seven categories; Music -> genre tiles with Back;
  Country -> a list of real stations.
- Tapping a station: the track page-visit, `GET /stream/<id>` -> 302 to the station's stream, GStreamer
  `Loaded -> Buffering -> Buffered -> Playing` (MP3, 128 kbit/s), the player bar shows the station name and subtitle.
- Final code re-run: browse, search, a search result played ("One Jazz", a third player-bar line from the stream's tags).
- Search "jazz": top result, songs/podcasts/stations/radio shelves with artwork (TuneIn's images, fetched by the UI).

## Not done / open

- Real chroot run with `./tesla start --media-server` (the start.sh changes were checked with `--dry-run` and
  `bash -n` only; the `/etc/hosts` bind mount, `settings_conf`, `host-connectivity.py --set-after` are untested).
- Service icon, like/report, favourites, the tabs the
  client has for Local Radio/Music/etc. (one Browse tab here).
- The search results are repeated in the Songs/Podcasts/Stations/Radio shelves (`appears_on_search_tabs`
  lists all four); stations only would be tidier (untested: needs a client restart per try).
- Auth tokens persist in the rootfs' `home/tesla/.Tesla/data/media/`.

## The source menu's icon (2026-12-21, main session)
`ServerMediaService.icon` and `MediaServiceEntity.icon` (UIImage: light/dark, normal/active URLs) feed
`MediaSourceUtils::addTeslaSource`. An `asset://` URL stayed blank; an http URL is fetched through NetDownloader
(`GET /icon/tunein.png`) and shown in the source dropdown and its button. The server sends the image's own
`app/launcher/icon_tunein.png`. Seen in the sandbox. In the same test the configs request came only after
`CONN_vpnConnected` was switched off and on again once (the startup race above).

## Built-in sources (2026-12-21)
`MediaServiceConfig.media_services` is the whole source menu: a `oneof` of `server_media_service` and the
built-ins (`built_in_spotify_media_service`, `..._bluetooth_...`, `..._terrestrial_radio_...`, `built_in_usb_media`,
Slacker, the old built-in TuneIn). With only TuneIn listed, Spotify, Bluetooth and Radio disappeared (seen on a
friend's PC). The stand-in now lists radio, Spotify, TuneIn, Bluetooth and USB; the sandbox's menu shows Spotify,
TuneIn, Radio, Apple Music (web app, not from this list) and Bluetooth.

## The bottom bar's icon (2026-12-21)
The bottom bar (recent sources) takes a source's launcher icon from `MediaSourceUtils`' tables, keyed by the source
type: `TuneIn` (like `Tidal`, `SiriusXM`), not `tunein`. The stand-in's service id is now `TuneIn`; the source
menu keeps its icon from `/icon/tunein.png`. Seen in the sandbox (TuneIn's icon next to Spotify's).

## Search and Slacker (2026-12-22)
- The friend: searching from Spotify returned only TuneIn results. QtCar searches every source on its own
  (`MediaMasterSourceController::search`: Tesla sources once through the media server, the others through their own
  controllers) and puts the results into shelves by type; with `appears_on_search_tabs` = stations, radio, podcasts,
  songs our stations filled the Songs and Podcasts shelves too (sandbox screenshot: "Songs" full of TuneIn stations).
  Now only stations and radio; Songs/Podcasts stay for Spotify. Spotify's own search is untested (no account in the
  sandbox); the Top Result can still be a station.
- "Streaming" (Slacker) had vanished from the source menu like Spotify before: `built_in_slacker_media_service` added
  to the config's list. Menu now: Spotify, Bluetooth, TuneIn, Apple Music, Streaming, Radio.
- Test harness note: the sandbox's network namespace has no internet; fill `mediaserver/work/cache` for the query from
  the host first (`tunein.TuneIn(cache).search("jazz")`), else the stand-in fails with "Network is unreachable".
