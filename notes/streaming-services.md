# Streaming services: what each asks for (survey, 2026-12-11; nothing built)

Web apps live in `/opt/media-webapp`; the car's server for them is
`mothership.vn.teslamotors.com:9002` (reachable only from a car). No keys or IDs here on purpose.

| Service | Model 3 2023 | S/X 2026 |
|---|---|---|
| Spotify | native `SpotifyServer` (Spotify's embedded SDK, login by password or stored blob); the web app signs in at `accounts.spotify.com` directly, with credentials built into it | web app: QR sign-in (OAuth device code); in a car the three token requests go through mothership `/vehicles/spotify/{device_code,access_token,refresh_token}`, outside a car the app's own code calls `accounts.spotify.com` with its client ID; `SpotifyServer` takes an OAuth token |
| Apple Music | developer token from mothership | same |
| YouTube Music | not present | mothership `attestation` and `auth_token` (not read further) |
| TuneIn, SiriusXM, Ximalaya, other CN services | mothership for some | mothership: refresh, registration, app config |

- Done for TuneIn on the Model 3 2023 (session 23, `mediaserver/`): the media server is a separate call from mothership's
  `/media/media_server_configs.json`; see `session23-media-server.md`.
- A local stand-in for mothership is possible: map the name to 127.0.0.1 in the chroot's hosts file
  and listen on :9002.
- Spotify S/X: the stand-in would forward the three requests to Spotify as the app does outside a
  car. That signs in the user's own account, with Spotify seeing Tesla's client. Open: whether to
  do it (the user's decision). The ID would be read from the image at run time, never committed.
- Apple Music: the token is signed with a private key only Tesla's server has. A user's own MusicKit
  key (paid Apple developer account) could sign one; untested.
- Model 3 2023, Spotify in the source menu (session 21): `MediaSourceConfiguration::isSpotifyEnabled()`
  is true when config `spotify/enable` is 1, or when it is 2 (the default) and the country isn't CN/MO and
  `FEATURE_streamingRadioEnabled` is on. That flag is set by `FeatureConfigManager` from Tesla's server
  (`POST mothership.vn.teslamotors.com:4567/vehicles/<vin>/feature_configuration`, key
  `streaming_radio_disabled`; the request waits for `CONN_vpnConnected`). Premium connectivity
  (`GTW_connectivityPackage`) switches on the cell video/browser/game/streaming-media features but not this
  one, and the flag isn't a free switch (QtCar restarts and the value goes back). A local answer
  (`{"streaming_radio_disabled": false}`, also nested under `feature_configuration`) was parsed
  ("Feature config updated from server") but didn't move the flag; the code that applies it wasn't found.
  `gui/feature_config_sim_json` is declared but never read. The kit now writes `[spotify] enable=1`, and
  Spotify appears with its native sign-in (username and password, SDK 3.166.72). Whether Spotify still
  accepts that login for the embedded SDK is untested (needs an account).
- The same sandbox run showed what QtCar asks Tesla's server for: supercharger sites (:4567
  `/stations/...`), `options`, `media/media_server_configs.json`, `gui/voicerec/...`, `service_centers.json`,
  weather. `SANDBOX_HOSTS="mothership.vn.teslamotors.com:127.0.0.1" ./sandbox.sh ...` points the name at
  a stand-in on the host.
- Model 3 2023 Spotify sign-in (session 21): works once the SpotifyServer is told the car is online (see
  `notes/session21-2026-12-11.md`); the SDK's password login still works with a normal account (tested with a
  throwaway account in the sandbox). Not tested: playback sound, accounts without a password (Facebook/Google).
