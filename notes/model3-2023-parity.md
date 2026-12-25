# Model 3 2023.12.1.1: parity with 2019.20.4.2

"sandbox" = seen working in the podman sandbox; "real" = also in the real chroot (the user's run).

| Feature | State |
|---|---|
| UI, touch | real (2026-12-11) |
| Vehicle data (range, temperature, doors, climate requests, car look) | real (2026-12-11) |
| 3D car (apviz) | real (2026-12-11) |
| Turn signals, charging cable / Supercharger on the 3D car, still car pictures (tire pressure, Software) | sandbox (2026-12-21) |
| Service mode menu (service-ui, Chromium odin, touch); no odin-engine | sandbox (2026-12-21) |
| Web panel | untested with this database |
| Driving, charging presets | untested |
| GPS | sandbox |
| Online map | sandbox |
| Offline navigation | sandbox: long press, pin, route line, turn list |
| Sound, `AUDIO_TUNING` | sandbox (ALSA file sink): AudioWeaver + audiod, flat tuning, left/right |
| USB music | missing |
| TuneIn (`--media-server`, `mediaserver/`) | sandbox: source menu, categories, station lists, search, playing a station; real chroot untested |
| Browser (Tesla's Chromium 110) | sandbox: HTTPS pages, keyboard, toolbar touch |
| Theater | sandbox: menu, YouTube, touch, swipe to close |
| Music web apps | sandbox: the app loads and talks to ChromiumAdapter; Apple Music hidden by the kit (`no-apple-music`, QtCar's own `VehicleUtils::appleMusicAllowed()` -> false): its developer token only comes from Tesla's car-only server, the built-in ones expired 2023-08-06 |
| Backup camera | untested |
| Fireplace, dog, camp videos | missing |
| Arcade | missing; Toybox TRAX: opens, touch (kit `trax-touch-autorange`) in the sandbox, sound untested |
| Bluetooth | sandbox with a fake controller: stack up, QtCar searches for devices; pairing, calls, music need the real adapter |
| Spotify, premium connectivity | Spotify in the source menu (kit: `spotify/enable=1`), native sign-in screen; sign-in itself untested. Premium connectivity on (`GTW_connectivityPackage`), cell features on |
| Voice commands | sandbox: `voice/speech-grpc.py` (gRPC Media/Speech stand-in, whisper.cpp), command -> transcript -> navigation search; real mic untested |
| Cellular, `--mitm-cert`, BeamNG | untested |
| `MAX_FPS` | missing (lives on branch `qtcar-fps-cap`) |
| USB stick with this firmware | missing |
| Wi-Fi | kit patch for connmand (AppArmor hat) as on the S/X; services start in the sandbox; joining a network only on the laptop (never on the PC): untested |
