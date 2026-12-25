# Notes

How everything here was found out, session by session. The user guide is `../README.md`; the
component READMEs have the current details. These notes are history: later sessions supersede
earlier ones where they disagree. Up to session 7 they call the unit "MCU3" and the folders
`mcu3-*`: it's the Model 3's Intel Atom **MCU2**; renamed on 2026-09-25 (`mcu2-*`).

| Note | What |
|---|---|
| `session1-2026-05-15.md` | the first chroot: squashfs dump, Mesa swrast, the binary patches QtCar needed to start |
| `session2-2026-05-16.md` | touch (QtCar's own EvDevTouchDriver, `/dev/input/touch`), early helper scripts |
| `session3-2026-09-22-23.md` | reconstructing the image as the patch kit, tesla-touch, firmware services (`qtcar-service`), offline navigation, the start of the browser work |
| `session4-2026-09-23.md` | fake GPS, vehicle data (simulator, CAN signal database), the browser (CEF without sandbox, V8 snapshot, WebAudio crash), the sandbox tooling |
| `session5-2026-09-23.md` | telltales, presets and the web panel, per-user service homes, real GPS receivers, UI buttons, audio (AudioWeaver/audiod on snd-aloop), backup camera, videos, USB music, Spotify/TuneIn dead ends |
| `session6-2026-09-24.md` | the `./tesla` command (start/stop/status/check/logs/build-image, tesla.conf), kit version stamp, panel services, docs |
| `session7-2026-09-25.md` | all CAN signals on the panel; the arcade (BBR2 and MAME): input devices, GPU, window manager, focus, sv verbs |
| `session8-2026-09-26.md` | the bootable USB stick (`./tesla build-stick`, podman + mmdebstrap, qemu tests); the chroot's syslog; CAMERA/BLUETOOTH=auto |
| `session9-2026-09-27.md` | the Model S MCU2 firmware 2026.8.3: inventory against the Model 3's, first runs of the S UI and cluster in the sandbox |
| `session10-2026-09-27.md` | Model S online vector maps: the TileManager internet gate, missing country on the T480, and stale shared memory |
| `session11-2026-09-28.md` | Model S/X streaming stack and Theater: Chromium web apps in QtCar, touch, TuneIn playback, public video, account and proxy blockers |
| `session12-2026-09-28.md` | Model S/X T480 hardware: simulated GPS, Wi-Fi scan and ConnMan patch, reverse camera feed, Bluetooth stack and discovery |
| `session13-2026-10-21.md` | Fedora 44 (x11vnc under Wayland, pw-play --raw, Xvfb survives Ctrl+C); both firmwares tested there |
| `session14-2026-10-21.md` | Model S/X parity audit; QtCar `--emulated` (no panel loop), the escalator stub (videos, MAME), S offline navigation, clean Chromium stop |
| `session15-2026-10-27.md` | Model S/X charging (charger/BMS signals, the cluster's rate), MAME scroll wheels, USB music at /mnt/media, wiper heater; sandbox.sh and tesla-can.py fixes |
| `session16-2026-10-31.md` | A cellular modem: the car's oFono/Telit stack, what the status bar reads, the host's ModemManager as the car's LTE (`--cellular`), the stick's modem packages; sandbox SELinux fix |
| `session17-2026-11-03.md` | `--mitm-cert`: the Model 3's TLS stores (OpenSSL, Qt 4.8, CEF's NSS 3.39), a per-run CA for mitmproxy, the PKCS#11 3.2 trust pitfall |
| `session19-2026-11-06.md` | BeamNG.drive drives the UI (`--beamng`): the game's protocols, the mod, the bridge, tested with a stand-in for the game |
| `session20-2026-11-06.md` | the older Model S/X firmware 2025.20.6: a profile on top of 2026's tables, its glibc, Chromium 127's crashpad, the escalator's old framing (sandbox-tested) |
| `session20-2026-11-30.md` | the Model 3's sound on PC speakers: the AudioWeaver layout, its command port (and its LAN exposure), measuring the DSP in the sandbox, `AUDIO_TUNING` |
| `session21-2026-12-11.md` | the Model 3 firmware 2023.12.1.1: Mesa for glibc 2.34, vehicle data without the simulator, the 3D car (apviz); ICE vs MCU2 builds |
| `model3-2023-parity.md` | the 2023 Model 3 parity list |
| `streaming-services.md` | survey: how Spotify, Apple Music and co sign in, and what a local stand-in for Tesla's server could do |
| `session22-phone-gps.md` | a phone's GPS drives the UI (`--phone`): the HTTPS protocol, the bridge, web page, Android/iOS apps, what was and wasn't tested, the Bluetooth evaluation |
| `session23-2026-12-21.md` | a bug list for the Model 3 2023: doors, blinkers, climate keeper, seats, the charging cable, the car pictures, the service menu; leads |
| `session23-media-server.md` | TuneIn on the 2023 Model 3: Tesla's media API (protobuf over HTTP) read from the library, `mediaserver/` as the stand-in, how the client's pages work, what was seen in the sandbox |
| `model-s-parity.md` | the Model S/X parity list (verified / untested / missing), the agreed order and its progress |
| `voice-and-calls.md` | survey: voice commands (both firmwares' recognizers, the mic path through AudioWeaver) and hands-free call audio (SCO over HCI through the bridge); plan |
| `bluetooth-parrot.md` | survey: the "Parrot" DataValue service behind Bluetooth track metadata/cover art in `QtCarBluetooth` (both firmwares); why it's unrelated to Gracenote and where the trail goes cold (`libbsa.so`/`btd`) |
| `ideas.md` | ideas that aren't planned yet (a real HW2.5 Autopilot computer on the PC's Ethernet) |
| `next-session-prompt.md` | the prompt for the next session |
| [mothership-endpoints.md](mothership-endpoints.md) | 2026-12-21: every mothership endpoint of the 2023 Model 3 firmware (static analysis): caller, request, response, timing, stand-in status |
| [cloud-standin-prompt.md](cloud-standin-prompt.md) | 2026-12-23: the prompt for a local, wire-compatible stand-in for Tesla's whole cloud (mothership, upgrades, updates, hermes, vault/profiles, media, the phone API) |
