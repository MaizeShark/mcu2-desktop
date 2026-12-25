# phone

A phone's GPS position, speed, heading and altitude drive the Tesla UI: the arrow moves on the map
and the speedometer shows the phone's speed. Both firmwares (Model 3 and Model S/X). It runs next
to `vehicle/tesla-can.py`, like `beamng/`. Protocol, pairing, security and the Bluetooth
evaluation: [`docs/phone.md`](../docs/phone.md).

```
phone  --HTTPS POST /api/v1/fix, JSON, 1 Hz, token-->  phone-bridge.py  --> tesla-can.py's control port (:20180)
(web page | Android app | iOS app)                     (this PC, :4455)  --> NMEA to QtCarGpsManager (:63277)
```

| File | What |
|---|---|
| `phone-bridge.py` | the PC's part: HTTPS server (page + API), token and certificate, fixes -> NMEA + drive state |
| `web/` | the zero-install page: Geolocation API (`watchPosition`), Wake Lock, sends the fixes |
| `android/` | Kotlin app (Gradle): a foreground location service, settings screen. Builds here, never ran on a phone |
| `ios/` | Swift/SwiftUI app: CoreLocation with the background location mode. **Never compiled** |
| `fake-phone.py` | stands in for a phone: drives in a circle or along a GPX track |
| `test_bridge.py` | the tests (no sudo, no car, no phone) |

## Use

```sh
sudo dnf install qrencode                # once; optional, for the QR code (Debian: apt install qrencode)
./tesla start --phone                    # or PHONE=1 in tesla.conf; shows the link and the QR code
./tesla phone                            # shows them again (also without a running start)
```

1. The phone and this PC in the same network (Wi-Fi). The PC's firewall has to let `4455/tcp` in
   (`./tesla check` says so; nothing here changes the firewall: `sudo firewall-cmd --add-port=4455/tcp`).
2. Scan the QR code with the phone's camera (or type the link). The browser warns about the
   certificate (it is this PC's own): accept it once (iPhone: Show Details, visit this website;
   Android Chrome: Advanced, Proceed).
3. Allow the location, press **Start**. The page keeps the screen on and shows what it sends;
   `logs/latest/phone.log` shows `phone connected`.
4. Drive. The arrow follows, the speedometer shows the speed. 5 s without a fix = the car stops
   at the last position.

A browser only gives positions while its page is in front with the screen on. For a drive with
the screen locked use an app (`android/`, `ios/`), which keeps running in the background.

Options: `--phone-bind ADDR` (`PHONE_BIND`: `auto` = this PC's LAN address, `127.0.0.1` for a
cable, `0.0.0.0` every interface), `PHONE_ARGS` (`--units kmh|mph`, `--battery`, `--max-accuracy M`,
`--stale-after S`, see `phone-bridge.py --help`), `./tesla phone --new-token` / `--new-cert`.
The token and the certificate live in `~/.config/tesla-mcu/phone/` (outside the repository).

## Without ./tesla

```sh
phone/phone-bridge.py --pair                                  # the link, token, fingerprint, QR code
phone/phone-bridge.py --listen 127.0.0.1:4455                 # a cable (adb reverse tcp:4455 tcp:4455)
phone/phone-bridge.py --control 127.0.0.1:20180 --gps-target 127.0.0.1:63277   # (the defaults)
```

## Testing without a phone

```sh
python3 phone/test_bridge.py                        # fixes, tracker, server, token limits, a drive through the real process
phone/fake-phone.py --circle 37.4419,-122.1430 --radius 150 --speed-kmh 40 --insecure   # with ./tesla start --phone running
phone/fake-phone.py --gpx track.gpx --speed-kmh 50 --target https://192.0.2.5:4455 --fingerprint AB:CD:..  # another PC's bridge
phone/fake-phone.py --circle 48.1,11.5 --no-speed --no-bearing --silence 10:8   # the bridge derives speed and heading; a tunnel
```

`test_bridge.py` starts the real `phone-bridge.py` on a free port of 127.0.0.1 with its own
temporary token and certificate, a fake tesla-can.py control port and an NMEA sink, so it
touches none of the car's ports (4030, 4160, 4190, 4220, ...) and the sandbox can keep
running. It checks: the fix format and its refusals, speed and heading as given and as derived,
dead reckoning, the lost phone, old and stale fixes, a second phone, the token (401, lockout 429,
size 413), the certificate (made once, again for another address, the key stays), the NMEA
checksums, a drive in a circle (position within a few metres, speed, heading, gear D, then P
after the phone is gone), the Model S/X signal names.

## What is verified, what is not

- Verified here: everything in `test_bridge.py`; `./tesla start --phone --dry-run` and `./tesla check`;
  the Android code compiles to an installable APK; its HTTPS client (certificate pinning, token,
  newest-fix-only sending with backoff) ran on a JVM against the real bridge (pinning right and wrong, wrong token, sending).
- **Not verified**: the web page in a real browser (Geolocation, Wake Lock, the certificate
  warning's behavior on iOS Safari and Chrome Android); the Android app with a real GPS fix, over HTTPS and with the screen off
  (the cable path with mock fixes ran on a Pixel 7a); the iOS app (not compiled at all);
  the QR code (`qrencode` is not installed on the development machine); the UI actually moving
  with `./tesla start --phone` in the real chroot (needs sudo; the bridge's output was only
  checked against a fake tesla-can.py and an NMEA parser). The first drive with a phone is the real test.
