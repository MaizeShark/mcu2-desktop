# Prompt: a local Tesla cloud (wire-compatible stand-in for Tesla's backend)

Continue in `~/TeslaMCU`, branch `firmware-2023.12.1.1-model3` (make a new branch `cloud` from it).
Read `CLAUDE.md`, `README.md`, `docs/` (above all `features.md`, `media-server.md`, `mitm.md`,
`phone.md`), `notes/README.md`, `notes/mothership-endpoints.md` (the static map of every endpoint the
2023 Model 3 firmware calls: **start here**), `notes/session21-*.md`, `notes/session23-*.md` and
`mediaserver/README.md` first, in full.

## Goal

Not a mock that shows canned screens: a program that **behaves like Tesla's cloud**, so the
unmodified firmware in the chroot (and, as far as possible, a phone app) works the way it does with
the real backend. One coherent backend with its own state: what the car reports, the phone sees;
what the phone commands, the car does; what is bought in the Upgrades screen, the car has afterwards;
profile changes on one side show up on the other; everything survives a restart.

It replaces `mediaserver/` (fold it in, keep `--media-server` working as an alias) and becomes
`cloud/` with `./tesla start --cloud` (`CLOUD=1` in tesla.conf).

## Scope: every connection the car makes to Tesla

Take each one from `notes/mothership-endpoints.md`. Where that note says "not determined", find
out from the firmware (below) before writing the handler.

1. **Mothership** (`mothership.vn.teslamotors.com:4567`, plain HTTP, VIN in the path): all rows of
   its table:
   - `status`, `options`, `feature_configuration`;
   - the `messages` mailbox and its status reports. This is how the cloud sends commands to the
     car, so it is the path for phone commands too, together with hermes;
   - `vitals`, `going_to_sleep`, `vault_metadata`, `spotify/has_account`, `enroll_fleet`;
   - `rate_limited_supercharger_sites`, `stations/supercharger_sites` (+ pricing), `weather/with-aqi`, `speed/test*.zip`;
   - the `CachedRemoteFile` static files (Supercharger lists, `voice_command_list_v2.json`,
     `available_map_updates.json`, `service_contact_info.json`, ...);
   - service directives, the Arcade daemon's registration, and the computer-profile endpoints
     (answer them sensibly or mark them as service-only).
2. **Upgrades and purchases**: `payment_url`/`upgrades` and the purchase popups (`enhanced-autopilot`,
   `supercharging`, `ui`). Serve a real shop page: catalogue, "buy", a subscription and a trial,
   with state. A purchase changes the **emulated** car's feature flags/config through the same paths
   the real cloud uses: `feature_configuration`, `options`, a mailbox message. Find which one by
   reading the code; don't write the flag straight into QtCarSettings.db. No payment of any kind.
3. **Software updates** (the firmware host: `check_for_firmware_update`, release notes, heartbeat;
   `firmware-ota`/`firmware-bundles`):
   - answer the update check;
   - show release notes;
   - support the "download/install" flow as far as the car's updater goes without Tesla's signatures.
   Find out exactly where signature checks stop it and document that limit. Never forge or strip
   signatures, and never touch `mcu2-original/`.
4. **Hermes** (`etc/hermes.vars`: `hermes-prd`/`hermes-stream-prd`/`api-prd` over `wss`, mutual TLS):
   - the car's live command channel and data stream;
   - a server the car's `hermes_client` connects to: a local CA trusted inside the chroot for that
     run (the `--mitm-cert` machinery), names mapped to 127.0.0.1;
   - the car's client certificate is accepted, not verified. Don't copy, print or commit the car's
     credentials (`/var/lib/car_creds`); the stand-in must never need them.
   - The message format: from the firmware (`hermes_client`, `hermes_proxy`, QtCarServer's
     handlers) and from Tesla's public `teslamotors/vehicle-command` and `teslamotors/fleet-telemetry`
     repositories (protobuf definitions, signed commands).
5. **Media**: the existing stand-in (TuneIn, search, Upgrades answer) plus the music proxy on :9002
   (`/vehicles/spotify/device_code`, `/vehicles/youtube_music/auth_token`). The streaming services'
   own sign-ins stay the user's own: no scraped tokens (see Rules).
6. **Profiles and the account (vault)**:
   - `vaultd`: the account's driver profiles, name, picture, synced settings (seat, mirrors,
     climate, favourites, media);
   - `vault_metadata`, `download_vault`/`delete_vault` messages;
   - a local "Tesla account" (name, picture, e-mail as plain local data) that the car shows signed in.
7. **Telemetry, logs, managed charging**: `telemetry-eng` (wss), `logupload-prod`, `managed-charging`.
   Accept and store them (the phone side reads vehicle state from here). Nothing leaves the PC.
8. **Connectivity checks**: ConnMan's online check and `check-internet`. Only if the cloud needs
   them answered locally; `host-connectivity.py` already handles the car's status.

## The phone side

An API that behaves like Tesla's **Fleet API / Owner API** for the emulated car:
- sign-in (the OAuth flow, against local accounts);
- `vehicles`, `vehicle_data`;
- `wake_up`;
- commands (lock, climate, charge, honk/flash, trunk, sentry, navigation share, media, ...);
- streaming.

Each command must reach the car the way the real cloud does it (hermes/mailbox) and act on the
emulated vehicle: tesla-can.py's signals, QtCar's data values. The result goes back to the phone.

References:
- Tesla's public Fleet API documentation;
- `teslamotors/vehicle-command` (end-to-end signed commands, the BLE protocol);
- `teslamotors/fleet-telemetry`;
- community references such as `timdorr/tesla-api`, for the older Owner API.

Getting a phone to use it:
- First choice: clients that accept a custom server URL (third-party Tesla apps, TeslaMate, the
  `tesla-control` CLI from vehicle-command) and a small web app of our own in the panel.
- The official Tesla Android app on the user's own phone: much of that is already known, see "Prior
  work: the Android app" below. Report what is still open to the user **before** doing anything
  to the app. Never repackage, patch or redistribute Tesla's app without the user's explicit OK.
- Phone key over Bluetooth (the vehicle-command BLE protocol, `--bluetooth`): a later milestone.

## Prior work: the Android app (June 2026, before this project)

The user already intercepted and decompiled the official app (4.55.5, EU) and made it show a fake
car. The files are in the backup of the user's home folder (ask the user for its path; folders below
are relative to that home folder). Read them first; treat captures and logs in them as private data
(they hold the user's account tokens: never copy, print or commit any of it).
- `Source/mitmrouter/tesla_spoof.py`: a mitmproxy addon (mitmproxy 12, `logging`). It appends a fake
  Model 3 to `GET owner-api.teslamotors.com/api/1/products`, answers `/api/1/vehicles/{id|VIN}` and
  `.../vehicle_data`, `.../wake_up` with canned data (online) and every `.../command/*` with
  `{"response":{"result":true,"reason":""}}`. Its JSON shapes are a start for the products and
  vehicle_data answers.
- `Source/mitmrouter/` (`mitmrouter.sh`): a transparent Wi-Fi AP for interception. Not on this PC
  (no network changes); the USB route below needs none.
- `Rev-Eng/Tesla/tesla-mitm.sh`: start/stop of the USB route: `adb reverse tcp:8080 tcp:8080`,
  `mitmdump -p 8080 -s tesla_spoof.py`, `adb shell settings put global http_proxy 127.0.0.1:8080`
  (stop clears `http_proxy` and the `global_http_proxy_*` keys).
- `Rev-Eng/Tesla/MobileApp/`: the APKs (base + splits), apktool output in `base/`, and
  `base/flow.md` (the share-to-car flow, from `com.tesla.share.ShareActivity` to
  `POST /api/1/vehicles/{id}/command/share`, 10 s timeout, the error mapping).
  `Rev-Eng/Tesla/tesla-mitm.{log,flows}`: a capture (private, see above).
- The notes of that earlier work (kept privately, not in this repository).

What it found:
- The phone (rooted, Magisk) trusts the mitmproxy CA as a system CA (a Magisk module that mounts
  over the conscrypt APEX's cacerts at boot). The app's owner-API client does **not** pin
  certificates.
- Sign-in at `auth.tesla.com` hangs behind the proxy (attestation): log in without the proxy first.
  So the official app signs in with a real Tesla account; a local account works only for the other
  clients. Ask the user before building anything that relies on their real sign-in, and pass the
  sign-in through untouched, never stored.
- The car list comes only from `GET /api/1/products?orders=true` (`ownership.tesla.com/.../product-cards`
  is marketing). The product's `id` is the `{vehicle_id}` of the command URLs; keep them equal. The
  app then reads `GET /api/1/vehicles/<VIN>/vehicle_data?endpoints=charge_state;climate_state;...`
  by VIN, not id. Without an answer the car stays "connecting".
- Other calls seen: `/api/1/users/app_config`, `/users/orders`, `/users/keys` (POST, the phone key),
  `/subscriptions`, `/notification_preferences`, `/diagnostics`, `/logs`,
  `/energy_sites/rate_tariffs`; `ownership.tesla.com/mobile-app/...` (supported-products, update-app
  assets, guest cards, appointments); a GraphQL gateway for charging; `signaling.vn.teslamotors.com/v1/mobile`
  (likely the live stream). The fake product says `"command_signing": "allowed"`; newer apps may
  send signed commands (vehicle-command's `signed_command`): check what this version sends.
- So the official app can see the emulated car through a proxy on the phone that sends
  `owner-api.teslamotors.com` (and the hosts above, as needed) to this stand-in, everything else to
  Tesla. That changes nothing in the app itself.

## How to find out what "exactly the same" means

1. The firmware is the specification. For each endpoint, read the request and the **response
   parser**:
   - `objdump -d -C` on `libQtCarGUI`, `QtCarServer`, `libQtCarMediaV2`, `libQtCarUtils`,
     `hermes_*`, `vaultd`, the updater; the protobuf descriptors carved at run time (as
     `mediaserver/pbschema.py` does).
   - Note which keys and values the parser reads and what it does with them.
   - Mark every fact as read from code or **inferred**.
   - Extend `notes/mothership-endpoints.md` with what you find.
2. Public references (above) for the protocols Tesla documents.
3. Test every handler against the real firmware in the sandbox:
   - `sandbox/rootfs-m3-2023-test`;
   - the harness in `notes/session21`/`session23`: podman, Xvfb, tesla-touch, screenshots, `post`
     to the panel, data values on :4070/:4030.
   - A handler is done when the firmware accepts its answer without errors in its log and the UI
     shows the expected result. Keep screenshots of each as evidence.
4. Tests: unit tests per endpoint, plus an end-to-end test: phone command -> cloud -> car -> state
   back to the phone.

Never record traffic from Tesla's real servers with the car's credentials, and never connect to
Tesla's servers as this car.

## Architecture

- `cloud/` (Python 3, stdlib + what `mediaserver/` already uses):
  - one process, one HTTP/WebSocket server per address the firmware expects;
  - one module per area (mothership, firmware, hermes, media, vault, shop, telemetry, fleet API);
  - shared state in SQLite under `cloud/work/` (untracked, like `mediaserver/work/`).
- Binding:
  - the car-side servers bind 127.0.0.1;
  - the phone API binds only when asked (`CLOUD_BIND`, like `PHONE_BIND`), always with sign-in;
  - nothing is open to the LAN by default.
- The kit:
  - the hosts entries and settings (`mothership_host`, hermes URLs) in the patch kit's
    2023.12.1.1 profile, active only with `--cloud`;
  - the local CA through the `--mitm-cert` path (per-run, not baked into the image).
- `./tesla`:
  - `--cloud` and `CLOUD_*` settings in `tools/common.sh`, `check.sh`, `start.sh`,
    `tesla.conf.example`;
  - `./tesla cloud ...` for accounts, profiles, shop state and pending messages;
  - logs to `logs/<run>/cloud.log`, summarised by `./tesla logs`.
- Docs: `docs/cloud.md` (what works and what can't), `features.md`, `usage.md`, the README of
  `cloud/`, the session notes.

## Order (each one tested in the sandbox, committed, pushed to origin)

1. Mothership basics: status, options, feature_configuration, messages (empty), vitals sinks. The
   firmware's error/retry loops stop.
2. Profiles/vault + a local account: the car shows a signed-in profile with a name and picture.
3. Upgrades shop with state; a purchase changes the emulated car.
4. Supercharger/weather/static files (data generated locally or from open data, not copied from Tesla).
5. Hermes: the car connects and stays connected; telemetry stored.
6. Fleet/Owner API for the phone: sign-in, vehicle_data, the first commands end-to-end.
7. Software update flow as far as signatures allow.
8. The official app through the phone proxy (see "Prior work"), after the user's OK; BLE phone key.

## Rules (from the project, keep all)

- Never commit or share firmware, extracted binaries, keys, certificates, VINs, tokens, credentials
  or private details. No real Tesla account data anywhere.
- No scraped or leaked third-party tokens: for example, Apple's web-player token stays unused.
  Streaming services work with the user's own keys or sign-ins only.
- This is for the emulated car on this PC only. Never point it at a real vehicle or a real Tesla
  account, never use the firmware's car credentials to talk to Tesla, and don't build anything
  that unlocks paid features on real cars.
- You can't sudo; the user runs `build-image`/`start`. Stop the sandbox before the user runs
  `./tesla start`. No network changes on the PC (no `--wifi`). Stop only the programs you started.
- Subagents: at most 5, Sonnet preferred.
- Commits end with the Co-Authored-By line. Push to `origin` often; to `github` only when asked.
- Work through the order until it's done. Update `docs/` and the session notes as you go. Put a
  question for the user in its own last paragraph.
