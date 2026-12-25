# Session 22: a phone's GPS drives the UI (`--phone`)

Branch `phone-gps`. Goal: a phone (Android, iOS) sends position, speed, heading, altitude to the PC
that runs `./tesla`, the way `--beamng` feeds the UI. Modelled on the BeamNG bridge.

## What exists

- `docs/phone.md`: the protocol (HTTPS POST of JSON fixes, bearer token, fields and units, rate, timestamps,
  reconnect), security, certificate handling, the Bluetooth evaluation.
- `phone/phone-bridge.py`: stdlib-only HTTPS server (own thread per connection, TLS handshake in the
  thread, 16 connections, 16 KiB bodies, 20 requests/s/client, lockout after 8 wrong tokens in a minute).
  `Tracker` turns fixes into the UI's state (speed as given or derived from positions, heading as given or
  from positions >= 5 m apart, hysteresis 1.0/0.5 m/s, dead reckoning up to 2.5 s, stale after 5 s,
  accuracy filter, clock-offset based age check, one active phone at a time). Output: NMEA at 5 Hz through
  `tesla-gps.py`'s `nmea_sentences`, drive state through `beamng-bridge.py`'s `Bridge` and its Model 3 /
  Model S/X maps (loaded as a module, so the signal names stay the ones its tests check against the
  firmware databases; `GONE_AFTER` is set to infinity there, the tracker owns staleness).
  `--pair` prints link, fingerprint, token and a QR code (`qrencode`, or the `qrcode` module).
- Token, key, certificate: `~/.config/tesla-mcu/phone/` (0700, key and token 0600; `PHONE_STATE_DIR`).
  EC P-256 key kept, certificate made again only when the listen address isn't in its names.
- `phone/web/`: the zero-install page (Geolocation `watchPosition`, Wake Lock, token from the link's
  fragment, newest-fix-only sending with backoff).
- `phone/android/` (Kotlin, AGP 9.5.1, no dependencies, foreground service of type location) and
  `phone/ios/` (SwiftUI, CoreLocation background mode; XcodeGen project file).
- `fake-phone.py` (circle / GPX, derived-speed mode, silence, certificate pinning) and `test_bridge.py` (30 tests).
- `./tesla`: `--phone`, `--no-phone`, `--phone-bind` (`PHONE`, `PHONE_BIND=auto`, `PHONE_ARGS`), `./tesla phone`,
  `./tesla check` (openssl, qrencode, firewalld, bind, conflicts with `--beamng`), panel badge "Phone",
  `phone.log` in the run summary, `/phone/` in `.gitignore`'s whitelist.

## Decisions

- HTTPS POST over WebSocket/UDP/TCP: the browser page is the first-class client (no raw sockets there),
  one port and one certificate; see `docs/phone.md`.
- Default bind `auto` = the address on the default route (not 0.0.0.0).
- The apps pin the certificate's SHA-256 (from the pairing link), so no CA install is needed; the
  browser page has to click through the warning (or install `cert.pem`).
- `./tesla` implies `--vehicle` (speed needs tesla-can.py) and refuses `--phone` with `--beamng`.

## Tested

- `python3 phone/test_bridge.py` (30 tests, ~20 s, no sudo, own ports on 127.0.0.1, fake control port).
- `./tesla start --phone --dry-run --force`, `./tesla check --phone`, `./tesla phone` with a scratch state dir.
- The web page in headless Chromium (Playwright, mocked geolocation) against the real bridge.
- The Android transport code (Sender/Pinning/Http) on a JVM against the real bridge: pinning right/wrong,
  token wrong, sending. Android APK builds (`assembleDebug`, `assembleRelease`, offline).

## Not tested

- Any real phone: iOS Safari / Chrome Android and the hand-accepted certificate (does Geolocation work?), Wake Lock.
- Android over HTTPS with the pin, with a real GPS fix, screen off for long (the AVD in `~/Android/Sdk` crashes at start here; the cable path ran on a real phone, see below).
- iOS app: no Xcode; never compiled.
- QR code (no `qrencode` here); `./tesla start --phone` in the real chroot with the UI moving (needs sudo).
- Bluetooth: evaluation only (`docs/phone.md#bluetooth`): every PC-side variant needs an adapter that
  `--bluetooth` has taken, so it needs a second adapter or a run without `--bluetooth`; PAN tethering is the
  recommended path and needs no code.

## Open

- The speed unit on the Model S/X can't be read from QtCar (same as `--beamng`): `PHONE_ARGS="--units kmh"`.
- Firewall: `4455/tcp` isn't opened by anything here.
- Ideas: BLE GATT server (layout in `docs/phone.md`), the app scanning the QR code, Fused provider on Android,
  more values in the fix (the protocol ignores unknown fields).

## Android app on a real phone (2026-12-13, after the merge)

A Pixel 7a (Android 17, rooted test phone) on USB to the laptop. APK: `gradle --offline assembleDebug` in `phone/android`
(Gradle 9.9.1 from `~/.gradle/wrapper/dists`, `ANDROID_HOME=~/Android/Sdk`), `adb install -r`. Bridge on the laptop:
`phone/phone-bridge.py --listen 127.0.0.1:4455 --no-tls --no-gps --no-can`, `adb reverse tcp:4455 tcp:4455`; the pairing link
(`--pair`) opened with `adb shell am start -a android.intent.action.VIEW -d <link> dev.teslamcu.phone`, `pm grant` for
ACCESS_FINE_LOCATION and POST_NOTIFICATIONS. Results: paired, "connected to the bridge (Model 3)", Start -> "Waiting for a fix".
No GPS indoors, so mock fixes: `adb shell appops set com.android.shell android:mock_location allow`, `cmd location providers
add-test-provider gps`, `set-test-provider-enabled gps true`, then `set-test-provider-location gps --location LAT,LON --accuracy 5`
once a second (no `--speed` option in this Android). 0.00009 deg of latitude a second -> the app said "sent, the car shows 20 mph",
the bridge logged "phone connected" and, with no fix for 5 s, "the phone is lost, the car stops". Cleaned up afterwards
(`remove-test-provider`, the appop back to default). The phone was on USB only (Wi-Fi off): the HTTPS/Wi-Fi path is still open.


## 2026-12-13: first runs over the laptop's Wi-Fi (Model 3 2023)

- Park/drive flapping, "failed to connect" in the app every ~15 s: the car's own Wi-Fi manager switches Wi-Fi off
  when the gear leaves P (`WifiManager::gearChanged`, qtcar-connman log: `WLChecking -> WLPoweringOff because 'wifi
  power off was requested'` 7 ms after `VAPI_shiftState now 'D'`). The phone's first fix made the car move, so the
  link it came over dropped. Kit: `wifi/on_while_driving=true` (the key is in libQtCarGUI next to "Leaving WiFi on
  while driving as configured").
- Indoors a phone's accuracy circle is tens of metres: speed from positions now ignores movement inside it; lost
  after 15 s, not 5.
- mph vs km/h: `ui_metric()` asks QtCar's :4220, which on the 2023 Model 3 is the Spotify client; so the unit stayed
  mph although the UI was set to kilometers. The value is also in `QtCarSettings.db` (`DataValues/GUI_distanceUnits`,
  QVariant int, 1 = kilometers: read from the laptop's image, and the UI log shows `'Kilometers' (was 'Miles')` when
  the user switched). BeamNG's bridge has the same fallback.
- Pairing link: never loopback; `--wifi` joins the network after the link is printed.

## 2026-12-13: red BRAKE and airbag telltales, the park brake (Model 3 2023)

- With the all-zero CAN baseline QtCar lit the red (!) BRAKE telltale (`VAPI_telltaleBrakes` Red: `VCFRONT_brakeFluidLevel`
  0 = SNA gives `VAPI_brakeFluidLow`) and the red airbag (`VAPI_telltaleAirbag`: `RCM_armStatus` UNARMED). The parked
  preset now sets NORMAL and RCM_ARMED (and the passenger airbag lamp request to INDICATOR_OFF).
- The panel's "Parking brake / applied" set `VAPI_parkBrakeApplied` (EPBL/EPBR_systemStatus PARKED) but the UI's red
  P telltale comes from `EPBL_telltale`/`EPBR_telltale` (ParkBrakeStatusMessage reads byte 1 bits 4-6): `SIM_parkBrakeApplied`
  sets LAMP_RED_ON/LAMP_OFF too. `EPBL_uiParkAvailable` (the on-screen park button) is set in the preset.
- Method (sandbox, no screenshots needed): tesla-can on :18080 with `--all-zero`, `./sandbox.sh --root sandbox/rootfs-m3-2023 dbus qtcar-vehicle`,
  read `VAPI_*` on :4030, POST `{"values": {...}}` to :18080 and read again. Which CAN signal feeds a VAPI value: `objdump -d` of
  libQtCarVAPI, functions that reference `<VAPI_name>` (`XxxMessage::processMessage`).
