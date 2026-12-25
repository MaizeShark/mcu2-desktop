# The phone's position (`--phone`)

A phone sends its GPS position, speed, heading and altitude to this PC, and the UI follows it: the
navigation arrow moves on the map and the speedometer shows the phone's speed, like `--gps` and
`--beamng` do with their own sources. It works with both firmwares (the Model 3 and the Model S/X).

This document is the protocol and the design. How to use it, step by step, is in
[`phone/README.md`](../phone/README.md); the option is in [usage.md](usage.md), the short feature
entry in [features.md](features.md#phone-gps).

```
phone (web page, Android app, iOS app)
   | HTTPS POST /api/v1/fix, JSON, once a second, with the pairing token
   v
phone/phone-bridge.py  --->  tesla-can.py's control port (:20180): gear, speed, odometer
 (this PC, TCP :4455)   --->  NMEA to QtCarGpsManager (:63277): position, heading, altitude
```

## Commands

```sh
./tesla start --phone                     # or PHONE=1 in tesla.conf; implies --vehicle
./tesla phone                             # the pairing link, the token and a QR code (while running or not)
./tesla phone --new-token                 # a new secret: every paired phone has to pair again
./tesla start --phone --phone-bind 0.0.0.0    # listen on every interface (default: this PC's LAN address)
```

On the phone: scan the QR code (or open the link), accept the certificate once (see
[the certificate](#the-certificate)), press Start. Nothing is installed on the phone.

## What is sent where, and who may send

- **One TCP port** (4455 by default), HTTPS. It serves the web page and takes the fixes. No UDP, no
  second port, no WebSocket: see [why HTTPS POST](#why-https-post).
- **Bind address.** `PHONE_BIND=auto` (the default) is this PC's address on the route to the
  internet (the Wi-Fi/LAN address), not `0.0.0.0`: the bridge is not on other interfaces
  (a VPN, a docker bridge). `127.0.0.1` for a cable (see [USB](#usb-cable-adb-reverse)), an address
  for one interface, `0.0.0.0` for every interface (only when you ask).
- **The pairing token** is the secret. `./tesla` makes it on first use (128 random bits, 22
  characters) and keeps it in `~/.config/tesla-mcu/phone/token` (mode 0600, outside the repository).
  Every request must carry it as `Authorization: Bearer TOKEN`; without it the answer is 401 and
  nothing else is learned. Compared in constant time. After 8 wrong tokens within a minute from one
  address, that address gets 429 for the rest of the minute, even with the right token. The token
  is shown by `./tesla phone` as a link and a QR code (needs `qrencode`; without it the link as text).
  Anyone who has the token can move the car on your screen, nothing more: the bridge only takes
  positions, it executes nothing and it doesn't answer with anything of the car's.
- **The certificate.** A browser only gives a page its position over HTTPS (or `localhost`). So the
  bridge makes a self-signed certificate (`openssl`) on first use, in the same folder
  (`key.pem`, `cert.pem`, mode 0600 for the key), with this PC's addresses and host name as
  names. The key lasts; the certificate is made again only when the address you listen on isn't
  in it. Nothing of it is ever committed. The apps check the certificate's SHA-256 fingerprint
  (in the pairing link) instead of a CA chain.
- **What it does not protect.** The token travels inside TLS, but the web page can't verify the
  certificate by itself: whoever sits between the phone and the PC on the first visit could
  present another certificate. On your own Wi-Fi that is the accepted trade-off for "no
  installation"; compare the fingerprint in the browser's certificate details with the one `./tesla phone` prints, or
  install the certificate on the phone, if you care. Requests are rate-limited (20 per second per
  client) and limited in size (16 KiB), connections in number (16 at once).

## Protocol v1

Base URL `https://HOST:PORT` (`http://` with `phone-bridge.py --no-tls`: tests, cable). All bodies are
JSON in UTF-8.

### `POST /api/v1/fix`

`Authorization: Bearer TOKEN`, `Content-Type: application/json`. The body is one fix, or
`{"fixes": [fix, ...]}` (at most 50, oldest first; useful when a sensor delivers 10 per second and
you send once a second).

| Field | Type, unit | | |
|---|---|---|---|
| `lat` | number, degrees | required | WGS84, -90..90 |
| `lon` | number, degrees | required | WGS84, -180..180 (0, 0 is refused: some devices report it for "no fix") |
| `alt` | number, metres | optional | as the OS gives it (Android and the browser: above the WGS84 ellipsoid, iOS: above sea level) |
| `acc` | number, metres | optional | horizontal accuracy (radius). A fix worse than 100 m (`--max-accuracy`) is not used |
| `vacc` | number, metres | optional | vertical accuracy (logged only) |
| `speed` | number, **m/s** | optional | over ground. Absent, `null` or negative = unknown: the bridge then works it out from the last two positions |
| `bearing` | number, degrees | optional | direction of travel, true north, clockwise, 0 <= x < 360. Absent, `null` or negative = unknown (phones don't give one when standing) |
| `t` | integer, milliseconds | recommended | Unix time in UTC **of the fix** on the phone's clock (not of sending). Android `Location.getTime()`, iOS `timestamp`, browser `position.timestamp` |
| `bat` | number, 0..100 | optional | the phone's battery in percent; shown as the car's battery with `--battery` |
| `charging` | boolean | optional | |
| `src` | string | optional | `web`, `android`, `ios`, `fake` (the log shows it) |
| `dev` | string, up to 32 of `A-Za-z0-9._-` | optional | an id of the phone, random per install; without it the sender's IP address. Several phones: see below |
| `v` | integer | optional | protocol version, 1. Greater than 1 is refused |
| `seq` | integer | optional | a counter, for debugging |

Unknown fields are ignored, so values can be added (more sensors later) without breaking old
clients. Metres, m/s and degrees are always SI as above; the bridge converts to what the UI shows.

Answer `200`:

```json
{"ok": true, "used": true, "server_time": 1766000000123, "car": "Model 3",
 "speed_ui": 52, "units": "km/h", "fix_age_ms": 180}
```

`used: false` with `reason` (`accuracy 250 m`, `old fix`, `stale`, `another phone is active`)
means: understood, not used, don't resend. Errors: `400 {"ok": false, "error": "..."}` (not
JSON, no `lat`/`lon`, out of range), `401` (wrong or missing token), `413` (too big), `429`
(too many requests, or too many wrong tokens; `Retry-After` in seconds), `404`/`405`.

### `GET /api/v1/status`

Same authorization. `{"ok": true, "car": "Model 3", "connected": true, "last_fix_age_ms": 420,
"lat": ..., "lon": ..., "speed_kmh": 52.1, "heading": 187, "fixes": 311, "rejected": {"accuracy": 4}}`.
The apps' "Test" button and the web page's connection check.

### The web page's files

`GET /` (the page), `/app.js`, `/style.css`, `/cert.pem` (the certificate, public, for installing it
on the phone). No authorization: they are static and contain no secret. The token comes in the link's
fragment (`#t=TOKEN`), which a browser never sends to a server; the page keeps it in
`localStorage` and removes it from the address bar.

### Rate

A phone's GPS gives 1 fix per second (some 5 to 10). **Send each fix as it arrives, at most 10 per
second.** The car doesn't need more: the bridge sends NMEA at 5 Hz and carries the position on
between fixes along the heading at the last speed (at most 2.5 s, only while moving), so the arrow
doesn't jump once a second.

### Timestamps

The bridge's clock is the reference for freshness, the phone's `t` only for order and age: the
bridge remembers the smallest difference "arrival - t" of the last 60 fixes as the clock offset and
calls a fix stale when it is more than 5 s older than that (`--max-age`). So the clocks don't have to
agree. A fix with a `t` older than the last accepted one (up to 5 s back) is dropped
("old fix"); further back means the phone's clock was set and the order starts over.

### Reconnect and loss

- **The phone sends only the newest fix.** A backlog is of no use to a UI; do not queue.
- Connection errors: retry with 1, 2, 4, 8 s, then every 10 s; the first success resumes at once.
  Keep sending fixes meanwhile (the newest only). A keep-alive connection is used when the client
  library does it; each request is complete in itself, so a new connection costs nothing but a
  handshake.
- **Wi-Fi and the gear (Model 3 2023):** QtCar's `WifiManager::gearChanged()` switches the car's Wi-Fi off in any
  gear but P. A phone that sends its speed over `--wifi` moves the car to D, the Wi-Fi it comes over goes down, the
  phone is lost after 15 s, the car parks, Wi-Fi returns: a cycle (the app showed "failed to connect to ... after
  5000ms"). The kit sets `wifi/on_while_driving=true` in settings.conf ("Leaving WiFi on while driving as
  configured"); it needs `./tesla build-image` once.
- **Units:** the speed is sent in the UI's unit (Settings > Display). The 2019 QtCar answers on :4220; the 2023
  Model 3's :4220 is its Spotify client, so the bridge reads `GUI_distanceUnits` from QtCar's settings database
  (`TESLA_QTCAR_DB`, set by `./tesla start`; 1 = kilometers). Before that it stayed at mph. `--units kmh|mph` forces one.
- Speed derived from positions ignores movement inside the fixes' accuracy circles (indoors a phone
  jumps tens of metres between fixes; counted as speed it flipped the car between P and D): only a
  distance beyond both circles counts, the last speed is held for 3 s, then the car stands.
- The OS gives no fix (indoors, tunnel): send nothing. **No accepted fix for 15 s
  (`--stale-after`, was 5 until 2026-12-13: a phone indoors sends one every 5-10 s) = the phone is lost:** the car stops (speed 0, gear P) at the last position,
  the log says so. The first fix after it takes over again.
- **Another phone** with another `dev` (or address) is ignored while the first one sends
  (`used: false`), and takes over after the same silence. The log shows who.

## What the bridge does with it

| Phone | UI |
|---|---|
| `lat`, `lon`, `alt` | NMEA `GGA`/`RMC`/`VTG` to GpsManager at 5 Hz (the same sentences as `tesla-gps.py`): the arrow, the map, navigation from here |
| `speed` | the car's drive state through tesla-can.py: Model 3 `DI_uiSpeed`, `DI_uiSpeedHighSpeed`, `DI_vehicleSpeed` (and `SIM_*`), Model S/X `DI_analogSpeed`, `DI_vehicleSpeed`; in the UI's own unit (km/h or mph, read from `GUI_distanceUnits` every 2 s on the Model 3; `--units kmh\|mph` fixes it). Gear D above 1 m/s (back to P below 0.5), the odometer counts the distance. The panel marks the values with a Phone badge |
| `bearing` | the arrow's direction. Without it: the direction between positions at least 5 m apart. Standing still keeps the last one |
| `bat` | with `--battery` (`PHONE_ARGS`): the car's battery level |

It uses the same signal mapping as the BeamNG bridge (`beamng/beamng-bridge.py`), which is tested
against both firmwares' signal databases.

## Why HTTPS POST

The first-class client is the browser page, so the transport has to be something a web page can
do: `fetch()` (HTTPS POST) or WebSocket. A raw TCP or UDP socket is impossible in a browser. HTTPS POST
won over WebSocket because it needs no extra framing code in a server on the standard library,
works unchanged from `HttpURLConnection` (Android) and `URLSession` (iOS), carries the answer
(`used`, the car's speed) back for free, and needs only one port and one certificate. UDP (as BeamNG
uses) would need a signature of every packet against the token to keep strangers out and can't be
used from the page. Cost: a request per fix; at 1 Hz that is nothing. A binary format would save
bytes nobody needs here: a fix is about 200 bytes of JSON.

## The certificate

On first contact the phone's browser says the connection is not private, because the certificate
is the PC's own.

- **Safari (iOS):** "Show Details", "visit this website", "Visit Website" again. Good for the
  session; Safari asks again after a while.
- **Chrome (Android):** "Advanced", "Proceed to ... (unsafe)".
- **No question ever again:** install `cert.pem` on the phone (the page offers it at `/cert.pem`).
  iOS: open it in Safari, "Allow", then Settings > General > VPN & Device Management > the profile
  > Install, and Settings > General > About > Certificate Trust Settings > switch it on.
  Android: Settings > Security > Encryption & credentials > Install a certificate > CA
  certificate. The certificate is only for this PC's addresses, but a CA you install is trusted
  for any site on that phone: remove it again if the PC changes or you stop using this
  (`./tesla phone --new-cert` makes a new key and certificate).
- Whether a browser gives the geolocation to a page whose certificate was accepted by hand
  is up to the browser. Safari and Chrome did in the cases we know of, but this was not tested
  here: see [what is untested](#what-is-untested).

If the PC's address changes (DHCP), the certificate is made again for it, and the phone has to
accept it again and the apps to pair again. A fixed address (a DHCP reservation) avoids that.

## USB cable (adb reverse)

For an Android phone on a cable, no Wi-Fi at all: `PHONE_BIND=127.0.0.1` and `PHONE_ARGS="--no-tls"`
(plain HTTP, only on this PC's loopback), on the phone side `adb reverse tcp:4455 tcp:4455`, and
open the link `./tesla phone` shows (`http://127.0.0.1:4455/#t=...`; `localhost` works the same) in
Chrome on the phone: a page from `127.0.0.1` or `localhost` is a secure context without any
certificate. The Android app takes host `localhost`, "HTTPS" off. Nothing leaves the PC and the
phone. (iOS has no equivalent without extra tools.) Not tried with a phone.

## Bluetooth

The question was whether the phone can send its position over Bluetooth, secondary to Wi-Fi.
Short answer: **it can, but not on the adapter `--bluetooth` uses, and not without a tethering
network that ends up as the same TCP path.** Nothing here is implemented as code, because every
variant needs an adapter that `./tesla start --bluetooth` has taken away.

**The constraint.** `--bluetooth` stops BlueZ and hands the PC's adapter (`BT_ADAPTER`, hci0) to the
car's own Bluetooth stack in the chroot through the HCI user channel (`bluetooth/hci-bridge.py`).
That channel is exclusive: while it is open, the host's BlueZ has no adapter, so nothing on the PC
side (a GATT server, an RFCOMM listener, a PAN connection, a scanner) can use it. Each of the
variants below needs a PC-side Bluetooth role, so each needs either **a second adapter** (a USB
dongle, BlueZ keeps `hci1` while `BT_ADAPTER=hci0` goes to the car) or **no `--bluetooth` in the
same run**. The car's own stack in the chroot has no way to get a location from a phone
(nothing in the firmware's phone profiles carries one; not surveyed in depth).

| Variant | Android | iOS | PC side | Verdict |
|---|---|---|---|---|
| **Bluetooth PAN** (the phone's Bluetooth tethering; the PC connects as the PANU client) | yes (Settings > Hotspot & tethering > Bluetooth tethering) | yes (Personal Hotspot, Bluetooth pairing) | BlueZ + NetworkManager (`nmcli connection add type bluetooth bt-type panu ...`) gives a `bnep0` network with an address | **Recommended.** The position then travels exactly as over Wi-Fi: HTTPS POST to this PC's address on that network. No new code and no new protocol: `PHONE_BIND=<the PC's address on bnep0>` or `0.0.0.0`. Cost: tethering uses the phone's data connection for its own internet (the PC isn't online through it unless you route it), and about 1 mA more. Needs a free adapter (see above) |
| **BLE GATT, the PC as peripheral** (a service with one writable characteristic; the phone is the central and writes the fix) | yes | yes (CoreBluetooth central, background mode `bluetooth-central`) | BlueZ GATT server over D-Bus (`python3-dbus`/`dbus-next`, or `bluezero`) | Feasible and the lowest power, but new code on both sides, a binary format that fits one ATT write (a 20-byte payload by default: lat/lon as int32 of 1e-7 degrees, speed in cm/s, bearing in 0.1 degrees, accuracy in dm, t, battery; 24 bytes with MTU 27+), pairing without a shared secret, and a web page can't use it on iOS (no Web Bluetooth in Safari). Not built |
| **BLE GATT, the phone as peripheral** (the app advertises, the PC connects and subscribes) | yes (app) | yes, with limits | BlueZ central (`bleak` from PyPI, not in the standard library) | Worse than the above: iOS apps in the background advertise only under restrictions, and the PC must stay connected to a phone it can't discover again when the address changes. Not built |
| **RFCOMM / SPP** (a serial profile) | yes (`createRfcommSocketToServiceRecord`) | **no**: iOS lets only MFi accessories use SPP | the standard library has RFCOMM sockets (`socket.AF_BLUETOOTH`), but the service record needs a BlueZ `Profile1` registration over D-Bus | Android only, which defeats "both phones"; it's a serial pipe that would carry the same JSON lines. Not built |

So: **Wi-Fi first, and for Bluetooth the phone's tethering (PAN) with a second adapter or a run
without `--bluetooth`**; BLE GATT with the PC as peripheral is the right design if a phone must
send without any IP network at all, and the layout above is the starting point. An Android
phone on a cable has `adb reverse` ([above](#usb-cable-adb-reverse)), and USB tethering
(Android: Settings > Hotspot & tethering > USB tethering; iPhone: Personal Hotspot over USB)
gives the same IP path without Bluetooth at all.

## What is tested, and what is not

- **Tested** (`phone/test_bridge.py`, no sudo, no car): the fix format and its refusals; the
  tracker (speed and heading as given and derived, hysteresis, dead reckoning, the lost phone,
  old and stale fixes, clock offsets, a second phone); the HTTPS server (token, 401, lockout 429,
  size 413, bad JSON, the page and certificate downloads); the certificate and token files; a
  drive through the real bridge process into a fake tesla-can.py control port and an NMEA
  parser (position, speed, heading, gear, odometer, P after the phone is gone, Model S/X signals);
  `fake-phone.py` over TLS with the certificate pinned by fingerprint.
- **The web page** was also run once in headless Chromium (Playwright) against the real bridge:
  the token from the link's fragment, the geolocation permission, `watchPosition`, the POST, the
  answer (speed 36 km/h for positions 10 m apart), the position in the NMEA. Wake Lock is refused
  in a headless browser, so that part was not seen working.
- **Android app:** compiles; its transport code ran on a JVM against the real bridge. On a Pixel 7a
  (cable, `adb reverse`, HTTP) pairing by link, "Test the connection", Start/Stop and the foreground
  service ran, and mock fixes arrived at the bridge as a speed (see the session notes for how).
- **Not tested at all:** a real phone with any of the three; iOS Safari and Chrome Android's
  behavior with the hand-accepted certificate (geolocation given or not); Wake Lock; the iOS
  app (never compiled); the QR code (no `qrencode` here); `./tesla start --phone` in the real
  chroot (needs sudo: the UI actually moving); Bluetooth variants (nothing built).
