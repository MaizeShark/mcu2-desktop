# Mothership endpoints of the Model 3 firmware 2023.12.1.1 (static analysis)

Everything here comes from `strings`, `objdump -d -C` and the scripts in the user-owned copy
`sandbox/rootfs-m3-2023`. No Tesla server was contacted and no firmware program was run. Where a
fact is an inference (not read directly from code) it says **inferred**. Keys, tokens, VINs and
certificates that exist in the image are not reproduced; where they exist the path is named.

## 1. How the car builds mothership URLs

`libQtCarUtils.so.1.0.0`, class `NetUtils` (one copy is also linked into `libApVizGodot`, the
standalone apps `ReleaseNotes`, `OwnersManual`, `TeslaBeats`):

| Function | URL it builds |
|---|---|
| `NetUtils::makeMothershipUrl(cmd, sub, names, values)` | `<mothership_host>:<mothership_port>/vehicles/<VIN>/<cmd>` + (`/<sub>` if `sub` is not empty) + `?names[i]=values[i]...` (as `QUrl::addQueryItem`) |
| `NetUtils::makeMothershipAssetUrl(path)` | `<mothership_host>:<mothership_port>/<path>` |
| `NetUtils::makeFirmwareUrl(path)` | same with `firmware_host`/`firmware_port` |

- `mothership_host` default `http://mothership.vn.teslamotors.com` (the scheme is part of the setting),
  `mothership_port` default **4567** (`0x11d7`); `firmware_host` default `http://firmware.vn.teslamotors.com`,
  `firmware_port` default 4567. They are `ConfigStringValue`/`ConfigIntValue`: in `settings.conf`
  they are unprefixed keys, i.e. in the **`[General]`** section (keys with a `/` go to the section of the
  prefix, e.g. `options/polling_interval` is `[options] polling_interval`). All URLs are plain
  `http://` on port 4567 (no TLS, no client certificate in these code paths; TLS/VPN is below, on the car's link).
- `<VIN>` is `VinUtils::vin()`. A car without gateway gives `nogatewaysystem` (what the stand-in logs).
- No custom request headers anywhere in these paths (no Authorization, no VIN header, no User-Agent set
  by the firmware). The identity is the VIN in the path (and the VPN the request travels over).
  `NetDownloader` sends GET without a body, POST when a body is set (`setPostData(data, bool)`;
  the bool is probably "PUT" instead of "POST", **inferred** from the `%1 PUT bytes` / `%1 POST bytes` log strings).
- `CachedRemoteFile` / `DiskCachedRemoteFile` (see 4.) use conditional GETs and keep the headers next to the file.
- The car reaches the real mothership only through its VPN; the host name is not in the image's `/etc/hosts`
  (the image maps only `firmware*.vn.teslamotors.com`, `info-server.mo`, `mes.mo`, `sim-fac.mo`, `managed-charging.sn`
  to 127.0.0.1, where the car's own `hermes_proxy` answers). The kit's `/etc/hosts` bind mount points
  `mothership.vn.teslamotors.com` to 127.0.0.1 for `--media-server`.
- `usr/tesla/UI/bin/services.cfg` has a `[Mothership]` block (`ClientHost="mothership.vn.teslamotors.com"`, `Port=4567`,
  `RequiresInternet=true`, AppArmor profile QtCarServer) for the CarServer *service* `Mothership` (methods
  `get_msgs(vin, forvehicle)`, `update_msg(vin, msgid, status, reason)`, `notify(data)`, generated
  `car_server/gen/M3/Model3-ICE/Mothership.cpp`). See "not determined".

Typical gating: requests wait for `CONN_vpnConnected` (CachedRemoteFile, FeatureConfigManager, MessageDownloader,
media token) or `CONN_connectedToInternet` (OptionsManager). The stand-in README already lists what
`host-connectivity.py` sets.

## 2. Overview table

`SI` = answered by `mediaserver/media_server.py` today. Everything not listed there gets **404** from the stand-in
(including `/status`, see 3.1). `<VIN>` = `/vehicles/<VIN>`.

| # | Path (on mothership :4567) | Method | Caller | Purpose | SI |
|---|---|---|---|---|---|
| 1 | `/status` | GET | `mothership.sh`, `profile_xfer_utility.sh`, `tesla-arcade-daemon` | reachability check, status 200 expected | no |
| 2 | `/media/media_server_configs.json` (+ `media_server_dev_configs.json`) | GET (cached file) | `libQtCarMediaV2` `TeslaMothershipConfigManager` | where the media server is | yes |
| 3 | `<VIN>/jwt_token?uuid='music'` | POST (**inferred**) | `TeslaMediaAPIAccess::getJwtToken` | token for the media server | yes (any path with `/jwt_token`) |
| 4 | `<VIN>/spotify/has_account` | GET | `SpotifyAuthManager` | does the Tesla account have a Spotify account | no |
| 5 | `<VIN>/options` | GET | `OptionsManager::checkForNewOptions` (libQtCarGUI) | data plan, Slacker credentials | no (logged only) |
| 6 | `<VIN>/feature_configuration` | POST JSON | `FeatureConfigManager` | feature/config switches | no |
| 7 | `<VIN>/messages?pending=true&status=low_power_aware` | GET | QtCarServer `MessageDownloader::doDownload` | mailbox of remote commands | no |
| 8 | `<VIN>/messages/<id>` | POST form | `MessageDownloader::transmitMessageStatus` | report result of a message | no |
| 9 | `<VIN>/vitals` | POST | QtCarServer `FactoryChargeMonitor::sendVitals`; `mothership.sh vitals` (drivenote) | vitals upload | no |
| 10 | `<VIN>/going_to_sleep` (also `going_to_low_power`, `shutting_down`) | POST | `mothership.sh` via `power-manager` `send_vitals` | vitals at sleep | no |
| 11 | `<VIN>/rate_limited_supercharger_sites` | GET | `ChargingManager::checkMothershipForRateLimits` | busy/rate limited Superchargers | no |
| 12 | `<VIN>/enroll_fleet` | GET | `AddPhoneKeyPopup::checkFleetEnrollment` | fleet key enrollment certificate | no |
| 13 | `<VIN>/vault_metadata?uuids=a,b,...` | GET | `AccountDataModel::fetchVaultMetadata` | profile vault metadata | no |
| 14 | `<VIN>/upgrades` (form: `flow`, `locale`, `payment_url`) | POST | `UpgradeControlsPanel::sendMothershipRequest` | paid upgrade flow | no |
| 15 | `<VIN>/enhanced-autopilot`, `<VIN>/supercharging`, `<VIN>/ui` (form: `product`, `day`, `night`, `display_mode`, `firmware_version`, `locale`) | POST | `RemoteWebViewPopup::sendMothershipRequest` | payment/purchase web popups | no |
| 16 | `/weather/with-aqi/` | POST form | `AirQualityManager::sendWeatherAqiRequest` | weather + air quality | no |
| 17 | `/speed/test<N>.zip` | GET | `QtCarConnMan` `WifiLinkManager::speedCheck` | Wi-Fi speed test (public hotspots) | no |
| 18 | `/stations/supercharger_sites?...` | GET | libQtCarGUI Supercharger{Closures,Congestions,AvailabilityProfiles}Model | live Supercharger data | no |
| 19 | `/stations/supercharger_sites/pricing?siteIDs=...` | GET | `SuperchargerPricingModel` | Supercharger prices | no |
| 20 | static files via `CachedRemoteFile`/`DiskCachedRemoteFile` (12 files, section 4) | GET (conditional) | GUI, TMServer, Server, MediaV2 | maps, chargers, voice list, contacts, vitals whitelist | no (3 are logged) |
| 21 | `/pseudonym/products/directives`, `/pseudonym/products/directives/complete`, `/pseudonym/vin_directives` | POST JSON | QtCarServer `ServiceDirective` | service directives | no |
| 22 | `<VIN>/applications/...` | HTTP | `tesla-arcade-daemon` (Rust) | Arcade gamer name register/authenticate | no |
| 23 | `/vdt/upload`, `/vdt/silence_files`, `/vdt/static` | HTTP | `apps/NVH/libNVH.so` | NVH diagnostic app (service) | no |
| 24 | `<VIN>/computer_profile`, `<VIN>/generate_computer_profile_key?usage=computer_replacement` | GET/POST | `profile_xfer_utility.sh` (service tool) | computer replacement | no |
| 25 | `<prodURL>/v1/{auth,configs,page-visit,report,like,music-image}` | POST protobuf | MediaV2 `TeslaMediaAPIAccess` | media server (announced by #2, not the mothership) | yes |
| F1 | firmware host: `check_for_firmware_update` (+ release-notes URL from config) | POST JSON / GET | `AboutControlsPanel`, `InternalReleaseNotesPopup` | update check | no |
| F2 | firmware host: `<VIN>/heartbeat`, `/jobs/<id>/statuses/...` | POST | `firmware-heartbeat.sh`, `sbin/smashclicker` | service/factory scripts | no |

Counts: 24 mothership paths or path families (rows 1-24; row 20 is 12 files and 18/19 have several query variants),
plus the media server (25) and 2 firmware-host families (F1/F2).

## 3. Endpoint details

### 3.1 `GET /status`
- Callers: `usr/tesla/UI/bin/mothership.sh` (curl, 15 s, `--location`, only the HTTP code is read: 200 or "No connection to
  Mothership, exiting"), `profile_xfer_utility.sh` (`curl --retry 3`), `usr/bin/tesla-arcade-daemon` (Rust, string
  `http://mothership.vn.teslamotors.com:4567/status`, used for its `IsOnline` request: "unable to determine is mothership is online").
- Response: only the status code matters. Not requested by QtCar itself.
- Stand-in: no (it answers 404). Cheap to add (200, empty body). It only matters for the arcade daemon and the scripts.

### 3.2 `GET /media/media_server_configs.json` (and `media_server_dev_configs.json`)
- `MediaV2::TeslaMothershipConfigManager` (libQtCarMediaV2): two `CachedRemoteFile`s named
  `TeslaMothershipConfigManager.public` / `.dev`, local files `<dir>/MediaServerConfig` and `MediaServerConfigDev`; signal
  `configValuesUpdated`. Conditional GET (4.). Parsed keys: `useMediaServer`, `prodURL` (map environment -> URL, no trailing slash),
  stagingURL/devURL as in the stand-in. If `useMediaServer` is false the JWT request is aborted ("Aborting JWT request because mothership config
  useMediaServer=false").
- Setting: `tesla/use_media_server_override` (default 2 = ?), see notes/session23-media-server.md.
- Stand-in: yes.

### 3.3 `POST /vehicles/<VIN>/jwt_token?uuid='music'`
- `MediaV2::TeslaMediaAPIAccess::getJwtToken(bool)`: command string `jwt_token?uuid=%1` with `'music'` (quotes included).
  Waits a random 0..`tesla/jwt_request_max_seconds` (default 300) after `CONN_vpnConnected`; refresh `tesla/jwt_token_refresh_seconds`
  (default 21600), `tesla/jwt_token_expire_seconds` (86400), `tesla/auth_wait_seconds` (60). The kit sets 8/2/5.
  Aborts when the media server URL is empty. Answer: JSON with `token`. Stand-in: yes.

### 3.4 `GET /vehicles/<VIN>/spotify/has_account`
- `SpotifyAuthManager::smEnterCheckAccountExists` (state machine), result in `spotifyHasAccountReqStateChanged`: parses the
  JSON key `has_account` (bool); on failure "spotify/has_account failed: status code ... downloaded ..." and `checkAccountFailed`;
  `has_account=false` -> "account does not exist" -> `teslaAccountDoesNotExist`. Drives whether the car can log into Spotify with the
  Tesla account (`ForceAllowSpotifyVehicleAccount` config key exists). When: when the Spotify source is entered/auth state machine runs.
  Stand-in: no (a 404 ends in `checkAccountFailed`).

### 3.5 `GET /vehicles/<VIN>/options`
- `OptionsManager::checkForNewOptions` (libQtCarGUI); `NetDownloader` GET with timeout `options/download_timeout` (5), no body.
  Skipped completely when `options/bypass_mothership=true` ("Bypassing mothership"). Waits for `CONN_connectedToInternet`
  ("deferring checkForNewOptions until connectedToInternet", reconnects via `dvConnect`).
- Response: JSON map (`TJson::Parser`, `QVariant::toMap`). Keys found: `data_plan` (`handleDataPlan`, value `none` is special;
  sets DataPlan data values, `OPTION_dataPlan`, persisted in `options_manager/new_data_plan`), `slacker` -> `username`, `password`
  (`handleSlacker`: "set current Slacker account to Tesla-provided one"). Other keys not found.
- Timing: success -> next poll in `options/polling_interval` (default 720 min = 12 h); failure -> retry in `options/retry_interval_mins` (15).
  Overrides: `options/data_plan_override`, `options/slacker_username_override`, `options/slacker_password_override`.
- Stand-in: no. The stand-in's log shows this request (`/vehicles/nogatewaysystem/options`). Answering `{}` would stop the retry loop
  cleanly; `options/bypass_mothership=true` is the settings-only alternative.

### 3.6 `POST /vehicles/<VIN>/feature_configuration`
- `FeatureConfigManager::sendMothershipRequest` (libQtCarGUI). Body: JSON (`TJson::Serializer`) with the keys `das_hw` and `autopilot`
  (built from data values), `Content-Type` set, answer via `mothershipResponse`. Waits for the VPN ("deferring checkForNewConfig until vpn connected").
- Response (`updateFeatureConfigs`, `updatePremiumConnectivityFeatureConfigs`): JSON; keys read include `searches_along_route_max`,
  `payment_needed`, `subgraph_localizer_mode`, `autopilot_stop_alerting`, `odin_hrl_daily_mb`, `cell_video_max_mb`, `speed_limit`,
  `speed_limit_chill_override`, `shorted_12v_cell_test_mode`, `conditional_logging_whitelist`, `firmware_program`, `early_access`, `wave1`,
  `enable_odin_ecu_backup`, `default_carapi_keepalive`, `managed_charging_minimum_power`, `managed_charging_hysteresis_start_threshold`,
  `managed_charging_hysteresis_stop_threshold`, `sleep_feature_1`, `enable_ethernet_bus_sleep`, `dcr_12v_threshold`,
  `vcleft_power_rationality`, `vcright_power_rationality`. They set `FEATURE_*` data values (e.g. speed limit feature, energy limit
  "setting energy limit from feature config"). Invalid JSON: "Invalid feature config JSON downloaded from Mothership".
- Timing: `gui/feature_config_update_interval` 86400 s, `..._timeout` 10 s, `..._retry_interval` 1800 s, `..._init_interval` 300 s.
  Injection without a server: `gui/feature_config_sim_json` (string) and `FeatureConfigManager::injectTestJson`; switches
  `gui/update_feature_config_map`, `gui/feature_config_force_delivered`, `..._force_not_yet_delivered`.
- Stand-in: no.

### 3.7 `GET /vehicles/<VIN>/messages?pending=true&status=low_power_aware` (the mailbox)
- QtCarServer `MessageDownloader` (`car_server/MessageDownloader.cpp`). Query names/values read from the append order of two lists:
  `pending=true`, `status=low_power_aware` (**inferred pairing**). `NetDownloader` timeout 10 s (`0x2710` ms). Triggered by
  `vpnStatusChange` (VPN up) and `doDownload()` timers; runs only inside the CarServer process.
- Response: JSON list of maps (`TJson::Parser`, "Unable to parse messages from server"), each with `id`, `command`, `args`, and for app
  notifications `app_name` and `payload` (+ `payload_size`, `payload_key`). `command` is a CarServer interface method
  (`interface->transient()` is required; logs "Process mailbox message. iface=... method="); special commands seen: `set_data_value`,
  `modify_gateway_config`, `download_vault`, `delete_vault`, `youve_got_mail` (skipped), app notifications (mailbox -> Calendar/odin/app
  notification alerts). Handled ids are stored in `/msgtrack.db` (table `messages`) so a message is processed once.
  These are remote commands: an empty list is the safe stand-in answer.
- Settings: `messagedownloader/debug_notifications`; GUI side `messages/enable_message_fetch`, `messages/fetch_timer` (5000 ms),
  `messages/max_messages` (100), `messages/chunk_size` (10). Stand-in: no.

### 3.8 `POST /vehicles/<VIN>/messages/<id>`
- `MessageDownloader::transmitMessageStatus(msgid, status, reason)`: form body `message[status]=%1&message[reason]=%2`
  (`application/x-www-form-urlencoded`, percent-encoded). No response use beyond the code (`transmitStatusDownloadComplete`).
  Stand-in: no. Verb POST/PUT not settled (see 1.).

### 3.9 `POST /vehicles/<VIN>/vitals` and 3.10 `POST /vehicles/<VIN>/<going_to_sleep|going_to_low_power|shutting_down|vitals>`
- `FactoryChargeMonitor::sendVitals` (QtCarServer): command `vitals`, body not read here.
- `usr/tesla/UI/bin/mothership.sh <cmd>` (curl): `vitals` posts the file from `http://localhost:4035/vitals?raw=true` as JSON
  (`Content-Type: application/json`) to `/vehicles/<VIN>/vitals`; the other commands post form fields `current_version=<car version>`,
  `vitals@<file>`, `wifi=true` if `LINK_linkState` is wifi, `low_power=true` when `POWER_sleepStayOnline` and `POWER_managerState=Gateway_Sleep`.
  Run by `usr/libexec/power-manager.common send_vitals` (`power-manager` calls `send_vitals going_to_sleep`, kill after 15 s) and by
  `drivenote.sh` (`vitals`). Only the HTTP code is logged ("Sent vitals to mothership. RESP <code>"). Needs `/status` = 200 first,
  and a non-empty VIN. Not needed by the UI.
- `DiagVitals` (QtCarServer) builds the vitals JSON; whitelist file from the mothership (4., `vitals/vitals_whitelist.json`).
  Stand-in: no.

### 3.11 `GET /vehicles/<VIN>/rate_limited_supercharger_sites`
- `ChargingManager::checkMothershipForRateLimits` (libQtCarGUI); command string comes from `charging_manager/rate_limit_query`
  (default `rate_limited_supercharger_sites`), no query items. Called from `ChargingManager::superchargerListUpdated`.
  Timeout `charging_manager/rate_limit_timeout` 5, retry `charging_manager/rate_limit_retry_timeout` 15; `charging_manager/rate_limit_radius_miles`.
  Response JSON handled in `rateLimitResponse` ("mothership replied to rate limited superchargers query"), feeds the Supercharger list in the UI.
  Response keys not determined. Stand-in: no.

### 3.12 `GET /vehicles/<VIN>/enroll_fleet`
- `AddPhoneKeyPopup::checkFleetEnrollment` (phone key popup). Response JSON; key `certificate` is verified ("Verified fleet enrollment
  certificate"; errors "Invalid fleet enrollment JSON/certificate/public key", "Fleet key already exists"). Timeout
  `gui/fleet_enrollment_request_timeout` (10). Only on user action (adding a key). Stand-in: no.

### 3.13 `GET /vehicles/<VIN>/vault_metadata?uuids=<id>,<id>,...`
- `AccountDataModel::fetchVaultMetadata(QStringList)` (the account/profile vault). Response handled in `handleVaultMetadataResponse`
  ("fetchVaultMetadata: response"). Timeout `vault_metadata_request/timeout` 10, `vault_metadata_request/min_retry_time` 5,
  `gui/min_vault_write_interval` 3000. Response keys not determined. Stand-in: no.

### 3.14 `POST /vehicles/<VIN>/upgrades`
- `UpgradeControlsPanel::sendMothershipRequest`: form fields `flow`, `locale`, `payment_url`. Response JSON; on success the panel does a second
  request to a "core" URL from the response (`coreResponse`, telemetry names `UpgradeMothershipSuccess/Failure`, `UpgradeCoreSuccess/Failure`).
  Timeout `upgrades/timeout` 10. On user action (Upgrades screen). Stand-in: no.

### 3.15 Purchase popups `POST /vehicles/<VIN>/<enhanced-autopilot|supercharging|ui>`
- `RemoteWebViewPopup(DisplayView*, title, endpoint, ..)` callers: `AutopilotTrialPurchasePopup` (`enhanced-autopilot`),
  `ChargerPaymentPopup` (`supercharging`), `SoftwareBundleManager::popupConfirmed` and `SoftwareBundleItemView::actionButtonPressed` (`ui`;
  also `payment_url`). The path assignment is **inferred** from the constructor call strings. Body (form): `product`, `day`, `night`
  (colour/theme), `display_mode`, `firmware_version`, `locale`. Response JSON: key `url` -> loaded in the web view ("Loading: <url>");
  otherwise "Service unavailable, please try again later". Timeout `web_popup/mothership_timeout` 10. On user action. Stand-in: no.

### 3.16 `POST /weather/with-aqi/` (note: no VIN)
- `AirQualityManager::sendWeatherAqiRequest(ElevationCoordinate)` (libQtCarGUI). Literal URL
  `http://mothership.vn.teslamotors.com:4567/weather/with-aqi/` (so it ignores `mothership_host`/`_port`!). Body (form-like):
  `longitude=%1&latitude=%2&locale=%3&lang=%4&aqi_standard=%5` with locale/lang from the UI language (`en-US`, `de-DE`, `zh-CN`, ...) and
  `aqi_standard` one of `aqi-US`, `aqi-CN`, `caqi-EU`. `NetDownloader` with `setCacheLoadControl`.
- Response: JSON map with top-level `place` (`name`, `latitude`, `longitude`), `air_quality` (`aqi`, `pollutants[]` with `name`, `level`, `color`,
  `unit`, `value`; sets `GUI_airQualityIndex`, `GUI_airQualityO3`, `GUI_airQualityPM25`), `weather_current` (`description`, `icon`, `temperature`,
  `wind_direction`, `wind_speed`, `humidity`; sets `GUI_humidityPercent`, `GUI_weatherType`), `weather_forecasts[]` (`time`, `description`, `icon`,
  `high`, `low`, `rain_probability`, `UV`, `wind_direction`, `wind_speed`, `humidity`), `crc32` (identical payload -> UI update skipped) and
  `error`. Used by the weather/air quality views (only when `VehicleUtils::supportsAirQualityAPI()` or `vapi/force_air_quality_api`).
- Timing: `aqi/driving_interval` 900 s, `aqi/stationary_interval` 1800 s, `aqi/invalidate_data_timeout` 21600 s, `aqi/distance_threshold_km` 10000,
  `aqi/request_timeout` 30. Stand-in: no. To redirect it without a binary patch the host name `mothership.vn.teslamotors.com` has to resolve to the stand-in
  (hosts file), because the URL is a literal.

### 3.17 `GET /speed/test<N>.zip`
- `WifiLinkManager::speedCheck()` (QtCarConnMan), literal URL `http://mothership.vn.teslamotors.com:4567/speed/test%1.zip`, `%1` = `wifi/file_size_mb`
  (default 1). Only for a public hotspot (`FEATURE_speedTestPublicHotspot`, "starting speed test for public hotspot"); the result (time, `DlSpeed`,
  SSID, RSSI, position) goes into a data log ("wifi-speed-check"). Stand-in: no, not needed.

### 3.18 Supercharger status `GET /stations/supercharger_sites?...` and 3.19 `.../pricing`
- libQtCarGUI models, asset URL built from the settings `ui/sc_closure_model_endpoint`, `ui/sc_congestion_model_endpoint`,
  `ui/sc_availability_profiles_endpoint` (all default `stations/supercharger_sites`) and `ui/sc_pricing_model_endpoint` (`stations/supercharger_sites/pricing`).
  Query items: `SuperchargerClosuresModel` `region`, `language`, `outages=only` (`updateStatusForRegion`); `SuperchargerCongestionsModel` `language`,
  `ids=<id,id,..>`, `congestions=only`; `SuperchargerAvailabilityProfilesModel` `language`, `ids`, `congestions,profiles=only` (**inferred**: the `only` value
  goes with the field list), `dayIds`; `SuperchargerPricingModel` `language`, `siteIDs=<..>`.
  Response parsing keys not determined (inside the model's data-ready handlers; TMServer has `TMSuperchargerClosuresModel::update`).
- Timing (seconds): closures min interval 120 (screen on 300), congestions min 120, max screen-on 300, screen-off 1800, inside the geofence 30;
  availability profiles every 43200 (12 h), delay at startup 11000 ms, 24 bins/day, 3 UTC days; pricing min 120, max 1800, inside geofence 30; request timeouts 30;
  radius/max-count `..._nearby_charger_radius` 300 / `..._max_nearby_chargers` 200. `ui/sc_*_ignore_network_state` (default true) lets them run
  without network-state checks. `isMothershipAvailable()` of each model reads a ConfigBool and a data value.
- Used by: Supercharger list (availability/congestion/closure/price badges) and trip planner. Stand-in: no.

### 3.20 Static files (`CachedRemoteFile` / `DiskCachedRemoteFile`)
All through `makeMothershipAssetUrl(path)`; `CachedRemoteFile` (libQtCarUtils) logs "starting download of <url>", sends `If-None-Match`/`If-Modified-Since` from
the stored headers (file `.headers`, `etag`, `Last-Modified`), `Accept-Encoding: gzip`, waits "for VPN" (unless `utils/cached_remote_file_ignore_vpn`;
the disk variant also waits for Wi-Fi: "Waiting for Wifi", `utils/disk_cached_remote_file_wifi_delay_secs` 1209600 s) and retries ("will retry in..."; `utils/mothershipRetryInterval`
60 s). Re-checks on a date change after a random delay up to `utils/cached_remote_file_max_delay` 14400 s; download timeout 600 s. A 304 or an unchanged
file keeps the cached copy. The file appears on disk only after the whole download succeeds (temp file, rename).

| Remote path (default) | Setting | Class (binary) | Content / use |
|---|---|---|---|
| `media/media_server_configs.json`, `media/media_server_dev_configs.json` | fixed | `TeslaMothershipConfigManager` (MediaV2) | media server config (3.2) |
| `gui/voicerec/voice_command_list_v2.json` | `speech_rec/voice_command_list_url` (`..._file_name` `voice_command_list_v2.json`) | `VoiceCommandList::load` (GUI) | voice command phrases (JSON); empty URL logs a warning |
| `gui/locale/service_contact_info.json` | `locale_manager/service_contact_info_file_name` | `ServiceContactInfoManager` (GUI) | service centre phone numbers per country |
| `gui/maps/available_map_updates.json` | `software_update/map_update_list_url` | `MapUpdateList` (GUI) | map update list for the USB/online update UI |
| `superchargers/sc_locations_v2.<ext>` (GUI) / `superchargers/sc_locations.<ext>` (TMServer); also localized variant `LocalizedSuperchargerFiles` | `nav/supercharger_remote_folder`, `nav/supercharger_remote_file_name` (`.fb` flatbuffer or `.json`; `_<lang>` suffix for localized) | `CachedKnownPlacesList` (GUI, TMServer), `DiskCachedRemoteFile` | Supercharger site database for the map/search/trip planner |
| `superchargers/sc_routing_<region>[_tm].<fb\|json>` | `nav/charger_route_file_url` (`superchargers`), `nav/charger_route_file_name` | `ChargerRouteGraph` (GUI), `TMChargerRouteGraph` (TMServer) | charger-to-charger routing graph |
| `superchargers/sc_cost.json` (+ `sc_congestion.json`, `sc_pricing.json` local names) | `nav/charger_cost_file_name` | `ChargerCostData` | Supercharger cost data for trip planning |
| `chargers/dc_locations[_v2]_<region>.<ext>` | `nav/hpcUrl` (`chargers`), `nav/hpcFileName` | `DestinationChargersList` / HPC list | destination/DC charger sites |
| `chargers/public_chargers_<region>.<ext>` | `nav/public_charger_remote_folder`, `nav/public_charger_file_name` | public charger list (GUI/TMServer) | third-party chargers (the stand-in's log shows `/chargers/public_chargers_us.json`) |
| `chargers/CHAdeMOlocations[_ja_JP].<ext>` | `chademo/baseUrl`, `chademo/filePrefix` | `ChademoChargerList` (TMServer) | CHAdeMO sites (Japan) |
| `vitals/vitals_whitelist.json` | fixed | `DiagVitals::initialize` (QtCarServer) | which data values go into vitals |
| `gui/maps/valhalla/v2/map_override_<%0>.min.pbf.gz` | `tm_server/map_overrides_url_pattern` | `TMMapDataOverridesManager` (TMServer) | map data overrides for Valhalla (selective reload) |
| `gui/nuance/manifest.json` (+ voice packages) | `nav/nuance_remote_dir` (`gui/nuance`), `nav/nuance_remote_manifest`, `nav/nuance_download_dir` | `DownloadableVoiceManager` (TMServer) | downloadable navigation voices |
| software bundle language files and `software_bundle.json` | not determined | `SoftwareBundleManager::bundleLanguageFile` (GUI) | UI strings for purchasable bundles |

`%1`/`%2` in the file names are the vehicle country code or navigation map region code (`VehicleUtils::vehicleCountryCode()`,
`navigationMapRegionCode()`) and the extension (`fb` flatbuffer, `json`); the 2023 build prefers flatbuffers (`isFlatbufferFile`) and falls back to JSON
("No readable charger routing file"). Stand-in: the first three files appear in its log; none is answered. Without them the UI uses its bundled
seed files (in `/usr/tesla/UI/...`), e.g. `Starting seed`.

### 3.21 Service directives `POST /pseudonym/...`
- QtCarServer `ServiceDirective` (classes `VinServiceDirective`, `PnymServiceDirective`): base URL `service_directive/base_url` (default
  `http://mothership.vn.teslamotors.com:4567`). Uses `QNetworkAccessManager::post`, JSON (`Content-Type: application/json`). Bodies:
  `{"pid":"<pseudonym>"}` to `/pseudonym/products/directives` (poll), `{"pid":..,"complete":true,"directive_id":N}` to
  `/pseudonym/products/directives/complete`, and `{"vin":"..","directive_id":N}` to `/pseudonym/vin_directives` (which class uses which not settled).
  The pseudonym is read from `/var/etc/.pseudonym` ("No pseudonym file. Trying again in ..."). HTTP 409 handled specially.
  Timing: `initial_wait` 5 s, `startup_wait` 60, `poll_pdirectives_time` 86400, `successful_resp_wait_time` 5, `failed_resp_wait_time` 300,
  `max_failure_back_off` 3600, `max_req_wait_time` 10, `service_directive/is_directives_disabled`. What a directive does is decided by the
  response; not parsed here. Stand-in: no, ignore (`is_directives_disabled=true` is the settings-only switch).

### 3.22 Arcade daemon (`/usr/bin/tesla-arcade-daemon`, Rust)
- Literal URLs `http://mothership.vn.teslamotors.com:4567/status` and `.../vehicles/<VIN>/applications` (+ sub paths with `/authenticate`, `/username`; request
  structs `Register`, `Authenticate`, `Username` bincode-serialised for the game client). It checks gamer name availability and registers/authenticates the
  user for Tesla Arcade; local state in `/home/tesla/.Tesla/data/TeslaArcade/...gamer-data`. The exact path order and HTTP verbs were not recovered.
  Stand-in: no. (QtCar settings `teslaarcadehostmanager/mock_default_gamer_name`, `mock_generated_gamer_name` mock it.)

### 3.23 NVH diagnostics (`apps/NVH/libNVH.so.1.0.0`)
- Literal URLs `/vdt/upload` (package upload), `/vdt/silence_files` (metadata, JSON), `/vdt/static` (static table download; `cVdtStaticURL`). Service/engineering
  app ("Adding File Metadata to Silence API", skips upload while driving). Not relevant for the UI.

### 3.24 Service tools
- `profile_xfer_utility.sh` (computer replacement): `GET /status`, `GET /vehicles/<VIN>/generate_computer_profile_key?usage=computer_replacement`
  (JSON key `encrypt_key`, 64 hex chars -> AES-128-CTR + HMAC key), then `/vehicles/<VIN>/computer_profile` (upload/download of an archive). Uses the car
  certificate (`/var/lib/car_creds/car.crt` or `/var/etc/openvpn/car.crt`; contents not read). Not an end-user flow.

### 3.25 Media server (announced by 3.2)
Not a mothership path but the stand-in's main job: `prodURL/v1/auth`, `v1/configs`, `v1/page-visit`, `v1/report`, `v1/like`, `v1/music-image`
(`TeslaMediaAPIAccess`, request types Auth, ConfigsRequest, MusicImage, PageVisitRoot/Content/RecentsFavorites/Track/Search, ReportEvent, Like),
protobuf (`tesla.media.api.v1.rpcs.*`), `Authorization` header from the JWT. See `mediaserver/README.md`. The firmware also knows the action
`UpdateMothershipMediaServerConfigAction` (server tells the car to refetch the config; `onActionUpdateMothershipConfig`).

### 3.F Firmware host (`firmware.vn.teslamotors.com:4567`)
- `AboutControlsPanel::requestCurrentServiceFirmware`: POST JSON to `check_for_firmware_update` (answer: new firmware requested / not needed).
  `InternalReleaseNotesPopup::requestCurrentReleaseNotes`: GET the URL in a config string (internal builds). `firmware-heartbeat.sh` posts
  `vehicle_hardware_configuration_string`, `package_signature`, `platform_release_name` to `/vehicles/<VIN>/heartbeat` (host `firmware`, from
  `/etc/firmware.conf`, which is not in the image); `sbin/smashclicker` posts job statuses to `/jobs/<id>/statuses/...`. `/etc/hosts` in the image
  maps `firmware.vn`, `firmware-ota.vn`, `firmware-bundles.vn` to 127.0.0.1 (the on-car updater on port 20564 `hammer`/`report`).

## 4. Settings summary (settings.conf)

| Key (section) | Default | Meaning |
|---|---|---|
| `mothership_host`, `mothership_port` (`[General]`) | `http://mothership.vn.teslamotors.com`, 4567 | base of everything built by `NetUtils` (not the literal URLs: weather, speed test, service directive default, arcade) |
| `firmware_host`, `firmware_port` | `http://firmware.vn.teslamotors.com`, 4567 | firmware host |
| `options/bypass_mothership` | false | skip `/options` |
| `options/polling_interval`, `retry_interval_mins`, `download_timeout` | 720, 15, 5 | timing of 3.5 |
| `gui/feature_config_*`, `gui/update_feature_config_map` | see 3.6 | timing and injection of 3.6 |
| `service_directive/base_url`, `.../is_directives_disabled` | mothership:4567, false | 3.21 |
| `utils/cached_remote_file_*`, `utils/disk_cached_remote_file_*`, `utils/mothershipRetryInterval` | see 3.20 | static files |
| `netdownloader/download_retry_timeout` | 1000 ms | generic retry |
| `tesla/jwt_*`, `tesla/auth_wait_seconds`, `tesla/use_media_server_override` | see 3.3 | media token |
| `charging_manager/rate_limit_*`, `ui/sc_*`, `aqi/*`, `messages/*`, `web_popup/mothership_timeout`, `upgrades/timeout` | see sections | per feature |
| `nav/*Url*`, `nav/*file_name*`, `chademo/*`, `software_update/map_update_list_url`, `speech_rec/voice_command_list_url`, `tm_server/map_overrides_url_pattern` | see 3.20 | paths of static files |

(Decoded from the static initialisers: `ConfigIntValue(QString key, int default)` constructors; immediates read from the `mov $imm,%edx` before the call.)

## 5. Other hosts the firmware contacts (short)

- Firmware/updater: `firmware.vn`, `firmware-ota.vn`, `firmware-bundles.vn.teslamotors.com` (mapped to 127.0.0.1 in the image: served by the car's own proxy/updater).
- Log upload (QtCarServer `PeriodicUploader`): `https://logupload-prod.vn.tesla.services/apps/carlogs/v2/load_log/` (+ `load_log_error/`; `-eng` variant), settings `periodic_uploader/*`.
- Telemetry (QtCarServer): `wss://telemetry-eng.vn.tesla.services` (default `telemetry/server_uri`, port 443), `telemetry/*`.
- Managed charging: `http://managed-charging.sn.tesla.services:4567/api/v1` (QtCarServer `main`, `hermes_proxy` has the same host; in `/etc/hosts` -> 127.0.0.1).
- Hermes (fleet command/stream): `etc/hermes.vars`: `wss://hermes-prd.vn.tesla.services:443`, `wss://hermes-stream-prd.vn.tesla.services:443`, `api-prd.vn.tesla.services`
  (suffix `cloud.tesla.cn` for China cars); `hermes_proxy` also knows `info-server.mo.tesla.services`, `sim-fac.mo.tesla.services:4567`; car creds in `/var/lib/car_creds` (not read).
- Connectivity checks: ConnMan `OnlineCheckServerIpV4Url = http://connman.vn.tesla.services/online/status.html` (`etc/connman/main.conf`); `usr/local/bin/check-internet`
  resolves/fetches `www.teslamotors.com`, `www.microsoft.com`, `www.baidu.com`, `www.apple.com` (run by `QtCarCheckInternet`).
- Maps/navigation: `maps-<region>.go.tesla.services`, `maps-ap-`, `maps-eu-`, `maps-kr-`, `nav-<x>-maps.tesla.cn`, `navsrv.eng.go.tesla.services` (TMServer navigation-service URLs), Google
  (`maps.googleapis.com` geocode/directions/elevation/timezone/places), Baidu, Tencent, SK/KT (Korea). Default API keys for Google/Tencent/Baidu/SKT/Olleh sit in the TMServer's
  `ConfigStringValue` defaults (`tm_server/googleApiKey`, `qqmap_key`, `BaiduServiceKey`, `sktApiKey`, `ollehmap_key`): they exist, not copied here.
- Media: `api.spotify.com/v1`, `i.scdn.co`, Slacker (`api.slacker.com`, `i.slkimg.com`), `https://%1/v1/device/auth` (`USBMicrophoneManager`, host from the device), local `127.0.0.1:9000` (`tesla-media-service`, Chromium for Apple/Spotify/Ximalaya web players).
- Web: `https://www.tesla.<tld>` (legal, support), `www.google.<tld>` (search/autocomplete, Browser), `tesla.cn`, `github.com/teslamotors/light-show`.
- Odin (`opt/odin/odin_bundle.zip`) scripts reference mothership/4567 inside service scripts; not unpacked or analysed.

## 6. What matters for running the UI without Tesla's servers

1. **Already done**: 2 and 3 (media server announcement and token), 25 (protobuf).
2. **Stops error/retry loops and log noise** (cheap): `options` (`{}`), `feature_configuration` (`{}` or the real keys), `status` (200), `messages` (`[]`),
   `rate_limited_supercharger_sites` (`[]`), `vault_metadata`, `spotify/has_account`. Or use the settings-only switches: `options/bypass_mothership`, `gui/feature_config_sim_json`,
   `service_directive/is_directives_disabled`, `messages/enable_message_fetch=false`.
3. **Visible features that need data**: weather/air quality widget (3.16), Supercharger site list and live status (3.18-3.20: `sc_locations*`, `sc_routing_*`, `sc_cost.json`,
   `stations/supercharger_sites`), public chargers and `dc_locations` (trip planner/charger search), `voice_command_list_v2.json` (voice), `available_map_updates.json` (Software map update list),
   `service_contact_info.json` (Service screen), `map_override_*.min.pbf.gz`.
4. Features that need a real account (purchase popups, upgrades, fleet enrollment, Arcade registration, vitals/messages) cannot be useful offline.
5. `mothership_host`/`mothership_port` redirect only the `NetUtils` URLs. Four sites use literal host strings (weather, speed test, service directive default, arcade daemon):
   a hosts entry for `mothership.vn.teslamotors.com` -> 127.0.0.1 (as the kit does) covers all of them, with the stand-in on port 4567.

## 7. Not determined (and what was tried)

- Response JSON keys of: rate-limited sites, vault metadata, enroll_fleet beyond `certificate`, the Supercharger status/pricing models, options beyond `data_plan`/`slacker`,
  upgrades/`core`. Tried: strings of the handler functions (only log texts found); the JSON is parsed in lambdas/`QVariantMap` walkers whose keys are built at run time or sit
  in functions I did not follow.
- HTTP verb for `transmitMessageStatus` (POST vs PUT) and for `jwt_token`: `NetDownloader::setPostData(data, bool)` flag not decoded (`NetDownloader::doDownload` not disassembled).
- Pairing of query names/values in `MessageDownloader::doDownload` (inferred from append order).
- Which of `VinServiceDirective`/`PnymServiceDirective` uses which path.
- Mapping of the three purchase popups' endpoint strings to constructor arguments (3.15).
- What the CarServer service `Mothership` (`services.cfg`, `ServiceProtocolHTTP`, methods `get_msgs`/`update_msg`/`notify`) does on the wire: whether the GUI calls
  QtCarServer over the car's own service socket (most likely, then it is local) or `ClientHost` really points requests at the mothership.
  Tried: `libQtCarServiceMgr` strings (`POST /%1/%2` JSON service calls), `Mothership.cpp` method bodies (only argument marshalling).
- Arcade daemon request paths/verbs (Rust, bincode; only fragments found).
- Default values of `Real`-typed settings (e.g. `rate_limit_radius_miles`) and units of `options/download_timeout`.
- Software-bundle remote file names; Odin script contents; `USBMicrophoneManager` host; the exact trigger of the `messages` poll in QtCarServer (VPN change, timer, or push `youve_got_mail` through hermes).
- Dynamic behaviour (what a real mothership answers, ETag values) is by definition outside static analysis.

## 8. Method

`strings -a` / `strings -el` of QtCarGUI, QtCarMediaV2, QtCarUtils, QtCarServer, QtCarTMServer, QtCarConnMan, ApVizGodot, hermes_proxy, tesla-arcade-daemon, libNVH;
call-site search for `NetUtils::makeMothershipUrl/AssetUrl/makeFirmwareUrl` and `(Disk)CachedRemoteFile` constructors by streaming `objdump -d -C`
through a script that resolves `lea` string operands; per-function listings of the strings and calls of each caller; static-initialiser decoding of
`ConfigStringValue/IntValue/BoolValue` constructors for defaults; reading `mothership.sh`, `profile_xfer_utility.sh`, `drivenote.sh`, `power-manager(.common)`,
`firmware-heartbeat.sh`, `etc/hosts`, `etc/hermes.vars`, `etc/connman/main.conf`, `bin/services.cfg`. Temporary files: the session scratchpad only.
