# CLAUDE.md

Runs the Tesla Model 3 MCU UI (QtCar, firmware 2019.20.4.2, x86_64) in a chroot on a Linux PC,
shown over VNC. Read `README.md`, `docs/` (the user documentation: setup, usage, features,
how it works, troubleshooting, development) and `notes/README.md` (index of the session notes:
how everything here came about) first. Component details are in each folder's README. Keep
`docs/` up to date when behavior changes. Don't call the mount point anything but `chroot/`.

State (end of session 6, 2026-09-24): QtCar, touch, all firmware services, offline navigation,
fake GPS/vehicle data with a web panel, the browser, sound (AudioWeaver + audiod on snd-aloop),
USB music from a folder, the backup camera (v4l2loopback) and the fireplace/dog mode/HAL videos
all work in the real chroot. Session 6 replaced `start_all.sh` by the `./tesla` command
(start/stop/status/check/logs/config/build-image, `tesla.conf`). Session 7 (2026-09-25): every CAN
signal on the web panel, and the arcade (Beach Buggy Racing 2, MAME) playable, tested with
`--native` on the laptop. Session 8 (2026-09-26): `./tesla build-stick`, a bootable USB stick
(Debian 13 live, persistence, boots into `--native`), tested in qemu, not yet on hardware.
Details: `notes/session6-*.md`, `notes/session7-*.md`, `notes/session8-*.md`.
Sessions 9-13 (2026-09-27..10-21): the Model S/X firmware 2026.8.3 (UI and cluster, online maps,
streaming web apps, Browser, Theater, Wi-Fi, camera, Bluetooth on the T480), Fedora 44.
Session 14 (2026-10-21): Model S/X parity audit and plan in `notes/model-s-parity.md` (items done
there are marked); S QtCar runs `--emulated`, the S profile's `escalator-stub` replaces the car's
escalator, S offline navigation, Chromium stops cleanly.
Session 15 (2026-10-27): S charge model (cluster figures), MAME scroll wheels, USB music
(/mnt/media/usb-*), wiper heater; the sandbox needs `dbus qtcar-dvserver qtcar-vehicle` for
vehicle data in the S QtCar. `model-s` merged into `main` 2026-10-27. After it (GitHub issues
#1, #2, #5): `bt-watch` for the Model 3 too, `./tesla check` notices a dump extracted without
root, Wi-Fi settings in `tesla.conf.example`, the stick's GRUB finds its partition without the
label. Work list: `notes/model-s-parity.md`.
Session 16 (2026-10-31; branch `cellular-modem`, in `main` since 2026-11-04): `--cellular` (`CELLULAR`), the PC's modem
(ModemManager/NetworkManager) shown as the car's LTE by `host-connectivity.py`; the stick gets
ModemManager. Sandbox-tested with a fake mmcli; also under a VPN. `DNS=host` (`tools/host-dns.py`):
the chroot's resolv.conf follows the PC's instead of the fixed 8.8.8.8 (`notes/session16-*.md`).
Session 17 (2026-11-03): `--mitm-cert` (`MITM_CERT`), a CA trusted for one run (bind-mounted
`/etc/ssl/certs` copy + tmpfs NSS DB for CEF; `docs/mitm.md`, `notes/session17-*.md`).
Session 18 (2026-11-04): voice commands on the Model 3 (`--voice`, `./tesla voice`): the kit points
the speech recognizer's Google URLs at `voice/voice-server.py` (whisper.cpp, CUDA; its own end-of-speech
detection), the PC's mic into AudioWeaver's A2B mic inputs. Calls (HFP audio) surveyed, not built:
`notes/voice-and-calls.md`.
Session 19 (2026-11-06): BeamNG.drive drives the UI (`--beamng`, `BEAMNG_BIND`, `./tesla beamng-mod`), also
with the game on another PC: `beamng/` (a protocol mod, the bridge to tesla-can.py's control port). Tested with
`beamng/fake-game.py` in the sandbox, on the Model 3 in the user's game, and over Wi-Fi with fake-game.py on a phone (S/X and the game itself on a second PC not yet); never start the game yourself, only the user does.
Session 20 (2026-11-06): the older S/X firmware 2025.20.6 (`profiles/2025.20.6-models/`, on top of the 2026 tables; `tesla-s2025.conf`, `mcu2s-2025-original/`, `sandbox/rootfs-s2025/`): runs in the real chroot; navigation's position (all firmwares), TuneIn and Browser touch fixed after the first run (`notes/session20-*.md`).
Session 20 (2026-11-30): the Model 3's sound on PC speakers: AudioWeaver's speaker delays and EQ, added up to
stereo, caused comb filtering; `AUDIO_TUNING=flat|cabin|car` (`tools/awe-tune.py` over AudioWeaver's text command
port 15001, `./tesla audio-tuning`), measured in the sandbox (ALSA file sink on a FIFO). The kit's `bind_loopback.so`
keeps AudioWeaver's ports (were 0.0.0.0) on loopback. Tested in the real chroot (`notes/session20-*.md`).
Session 21 (2026-12-11; branch `firmware-2023.12.1.1-model3`): the Model 3 firmware 2023.12.1.1
(`profiles/2023.12.1.1-model3/`; `tesla-m3-2023.conf`, `mcu2-m3-2023-original/`, `sandbox/rootfs-m3-2023/`):
UI, touch, vehicle data and the 3D car (apviz) in the real chroot; maps, sound, the Browser and
Theater so far only in the sandbox (`notes/session21-*.md`, `notes/model3-2023-parity.md`). Never commit or share any of it (its
firmware contains key files).

Session 23 (2026-12-21; branch `media-server-m3-2023`): TuneIn in the 2023 Model 3's media app (`--media-server`,
`MEDIA_SERVER`, `mediaserver/`): a stand-in for Tesla's media server (protobuf over HTTP on 127.0.0.1:4567, schemas carved
from the image's own library at run time into untracked `mediaserver/work/`), sandbox-tested: source menu, browse, search,
playback; real chroot untested (`notes/session23-*.md`, `docs/media-server.md`).

Naming: the unit is the Model 3's **MCU2** (Intel Atom, Tesla's "ICE"), not the MCU3 (AMD).
Until 2026-09-25 the project called it MCU3 (repo mcu3-desktop, `mcu3-*` folders); the session
notes up to 7 still do. Old names keep working: image `mcu3-new.ext4`, dump `mcu3-original/`,
kit stamp `/etc/mcu3-patchkit`, the kit's old asound.conf marker.

## Layout
- `mcu2-original/`: pristine firmware dump, root-owned. Never modify it and never commit it.
  The firmware files as delivered are in `firmware/<version>-<car>/`.
- `mcu2.ext4`, mounted at `chroot/`: the image `./tesla start`
  runs (`IMAGE`/`CHROOT` in tesla.conf). `./tesla` refuses to mount it a second time elsewhere.
- `mcu2-patchkit/mcu2_patch.py`: turns a rootfs into the working state. Idempotent, `--check`, `--list`,
  `-q`. Per firmware a profile (`profiles/2019.20.4.2-model3/`, `profiles/2026.8.3-models/`:
  `profile.toml`, `kit.py` with the tables, `sources.toml`, `src/`), detected from the rootfs
  (customerVersion.txt + UI_PLATFORM). Writes a version stamp (`/etc/mcu2-patchkit`, with
  `profile=`) that `./tesla check` compares. `./tesla build-image` (kit + maps) wraps it;
  `--sandbox` updates `SANDBOX_ROOT` (default `sandbox/rootfs`) without sudo.
  - `src/qtcar-service.sh` starts the firmware's `qtcar-*` services and `valhalla` inside the chroot.
- The Model S firmware (session 9; on `main` since 2026-10-27): `firmware/2026.8.3-models/2026.8.3.mcu2` (the
  partition as delivered), `mcu2s-original/` (pristine, root-owned), `sandbox/rootfs-s/` (user
  copy), `tesla-s.conf` (`IMAGE=./mcu2s.ext4`, `DUMP=`, `SANDBOX_ROOT=`): `./tesla --config
  tesla-s.conf ...`. Never commit or share any of it.
- The older S/X firmware 2025.20.6: `firmware/2025.20.6-models/`, `mcu2s-2025-original/`, `sandbox/rootfs-s2025/`, `tesla-s2025.conf`, `mcu2s2025.ext4`. The other files in that firmware folder are BIOS images and MCU1 (Tegra) dumps: unused and private. Never commit or share any of it. S/X checks in `tools/` use `is_sx`, not a profile name.
- `tesla-touch/`: Rust mouse→multitouch bridge (`cargo build --release`).
- `navigation/`: Valhalla 2.4.3 podman image, `build-tiles.sh`, `install-maps.sh`.
- `vehicle/`: fake GPS (`tesla-gps.py`) and vehicle data (`tesla-can.py`, CAN signal DB from the
  firmware via `extract-can-db.py` into `vehicle/work/`, untracked), web panel (`panel.html`).
- `tesla` + `tools/`: the user-facing command. `tools/common.sh` (config loading, teardown),
  `game-windows.py` (takes the arcade's windows from a desktop window manager),
  `check.sh` (preflight checks), `start.sh` (what `start_all.sh` did), `logsummary.py` (also
  `service_status()` for `./tesla status` and the panel), `build-image.sh`. Settings:
  `tesla.conf` (untracked, from `tesla.conf.example`) < environment < options.
  `./tesla start --dry-run` and `./tesla check` run without sudo. `start_all.sh` = alias.
  Model S/X helpers: `media-touch.py`, `browser-touch.py`, `theater-control.py` (touches and
  Theater for the offscreen Chromium windows), `host-connectivity.py` (internet status, audio
  ready, copied values, `--cellular`: the modem as the car's LTE), `host-dns.py` (`DNS=host`).
  Model 3: `awe-tune.py` (`AUDIO_TUNING`: AudioWeaver's stages over its command port 15001).
  Also `syslog-sink.py` (the chroot's syslog),
  `cow-apply.py` (`IMAGE_RAM`'s write-back).
- `voice/`: `build-whisper.sh` (whisper.cpp + model into `voice/work/`, untracked), `voice-server.py`
  (the stand-in for Google's speech API on :8097, whisper-server on :8098), `speech-grpc.py` (the 2023 Model 3's:
  gRPC Media/Speech on :8096, needs `setup-speech-grpc.sh`).
- `beamng/`: `mod/` (the game's part, a Lua protocol module), `beamng-bridge.py` (packets -> signals through
  tesla-can.py's control port, position -> NMEA), `install-mod.py`, `fake-game.py`, `test_bridge.py`.
- `bluetooth/hci-bridge.py`: the PC's adapter (HCI user channel) as the firmware's Broadcom UART
  for `--bluetooth`; `bt-watch` in start.sh restarts btd when BSA restarts itself.
- Logs go to `logs/<time>/` (`logs/latest`, `logs/current` while running; `events.log`, `config`,
  `pids`, `state`), the first thing to read when the user reports a problem: `./tesla logs RUN`
  summarizes it (restarts, `journalctl -k` segfaults, audio, GPS; the user is in group adm).
- `stick/` + `tools/build-stick.sh`: `./tesla build-stick` builds a bootable USB stick image in
  rootless podman (no sudo); `stick/qemu.sh` boots it (OVMF, KVM, ssh on 2222 with `--ssh`).
  Output in `stick/work/` (contains the firmware: never commit, never share). See stick/README.md.
- `sandbox.sh`: QtCar + services in the sudo-free podman sandbox (see below).
- `sandbox/rootfs`: a user-owned copy of the rootfs with the kit and maps applied, for testing
  without sudo (see below). Untracked.

## Git
- `.gitignore` is a **whitelist** (`/*` then `!/...`). A new top-level file or folder has to be
  added there to be tracked. Firmware, images, `logs/`, `sandbox/` and `navigation/work/` stay out.
- Remotes: `origin` is the maintainer's own git server (frequent pushes are fine), `github` is
  the public repository https://github.com/MaizeShark/mcu2-desktop (push only when asked: major
  updates). Since 2026-10-27 `github` gets one squashed commit per release, not origin's history:
  `git commit-tree main^{tree} -p github/main -m "..."`, then push that commit to `github main`
  (`--force-with-lease` only if replacing one). Origin keeps the full history.
- Public repository: never commit firmware files, binaries (`mcu2-patchkit/payload/` is
  downloaded/built by the kit), keys or credentials found in the firmware, or private details
  (addresses, local network). Check before a push to `github`.
- End commit messages with the Co-Authored-By line.

## Testing without sudo
You can't sudo; the user runs sudo commands. Unprivileged user namespaces and bwrap are blocked by
AppArmor, but rootless podman works with the user-owned copy:

```sh
podman run --rm --timeout 20 --network host -e QCSVC_NOUSER=1 --rootfs $PWD/sandbox/rootfs \
    /usr/local/bin/qtcar-service qtcar-tmserver
```

- QtCar itself: `./sandbox.sh [-t SECONDS] [-s "SHOT_TIMES"] [--touch] [SERVICE...]` runs QtCar
  (under the host's gdb, browser creation skipped, since without escalator CEF kills it after
  ~20 s) plus services on Xvfb :97; logs and screenshots in `sandbox/out/`. `--touch` runs
  tesla-touch on :97 without root (the user has an ACL on /dev/uinput); tap with
  `DISPLAY=:97 xdotool mousemove X Y click 1`.
  In the sandbox QtCar reads `/root/.Tesla/...` instead of `/home/tesla/...`.
  `--root sandbox/rootfs-s` runs the Model S firmware: its profile gives Xvfb :97 two screens
  (1200x1920 + the cluster 1920x720 on :97.1, QtCarCluster), the kit's Mesa, `--ipc host`;
  output in `sandbox/out-rootfs-s/` (`shot_T.png`, `shot_T-cluster.png`, `cluster.log`). `--browser` keeps
  the browser (a sandbox-only stub fakes escalator and cgroups; CEF child crashes print a
  backtrace to qtcar.log), `-x FILE` adds gdb commands. QtCar remembers whether the Web app was
  open, so check the log for "select app: web" before tapping it (launcher 480,1140; Web 842,980).
- Data values of running services: `curl --http1.0 "http://127.0.0.1:4220/_data_get_value_request_?name=VAPI_odometer"`
  (QtCar 4220, GpsManager 4160, qtcar-vehicle 4030, simulator 4190; `_data_set_value_request_?name=..&value=..`).
- CEF in the sandbox: `CEF_REMOTE_DEBUGGING_PORT=9222 ./sandbox.sh --browser ...`, then
  `curl http://127.0.0.1:9222/json` shows the loaded pages. `CEF_EXTRA_ARGS` adds Chromium switches.
  The real chroot has DevTools on 9222 too (startup.sh).
- The host's gdb works inside the container (`sandbox.sh` does it: host `/` mounted at `/host`,
  run with the host's loader). Attaching from outside (`podman unshare gdb -p`) is blocked.
- Crashes in processes you can't run under gdb (CEF children): the sandbox stub's SIGSEGV handler
  prints `backtrace()` + libcef's load base. Kernel log `libX.so[OFFSET,...]`: OFFSET is the file
  offset (= VA for these libraries). libcef is stripped; identify functions by the strings they
  reference (the annotated-objdump approach in notes/session4) and by their callers.
- The firmware has `strace` (use it inside the container). Host tools such as
  `valhalla_run_route` also run directly:
  `mcu2-original/lib64/ld-linux-x86-64.so.2 --library-path usr/proto2/lib:usr/lib:lib <bin>`.
- For disassembly, `objdump -d -C` on the libraries in `usr/tesla/UI/lib` works well
  (`libQtCarGUI`, `libQtCarUIFramework`).
- After changing files in `sandbox/rootfs`, podman sometimes sees the old state for a moment.
  Re-run before drawing conclusions.

## Gotchas already paid for
- Don't run the chroot's programs with the host's `LANG`/`LC_*` (they come through sudo): C++
  locale errors. Use `env -i` or `LC_ALL=C`.
- Services need loopback broadcast: no `--gw`/`--ip` options, as `qtcar-service` does it.
- QtCar stores feature flags in `/home/tesla/.Tesla/data/QtCarSettings.db` (table `data`, keys
  `DataValues/FEATURE_*`), and they survive config changes.
- `settings.conf` gets merged, never overwritten: the kit and `install-maps.sh` both write keys to it.
- QtCar persists `VAPI_*` (car config), `LOC_estimatedGPSValid` and more in that DB too; stale
  values there explain many "works once, not again" effects. `vehicle/qtcar-settings.py` edits it.
- `Logger::logAssert` crashes on purpose outside "prod" mode (kernel log `libQtCarUtils[b4703]`);
  the kit's `utils-assert-nonfatal` makes it log only.
- S/X software rendering needs MIT-SHM, and the X server must be able to attach the segments of
  QtCar's (and the games', Chromium's) users: the S profile's `mit_shm = "root"` runs Xvfb as root;
  the stick's Xorg runs as root (xserver-xorg-legacy). Without it: black screens ("Failed to attach
  to x11 shm") or interlaced half frames (the built-in games without MIT-SHM).
- S/X QtCar takes `--key value` options into RuntimeEnv: `--emulated` = Tesla's desktop mode
  (display devices count as powered/trained, asserts don't crash, "dev" mode); `/var/run/is-development`
  = a development car. Readers: `RuntimeEnv::instance()` + the field offset (session 14 notes).
- QtCar's executable has its own copies of some libQtCarGUI functions (e.g.
  `ChromiumManager::initializeCef`), and those win. Check a backtrace before patching the library.
- Preload shims run against glibc 2.22: pin `dlsym` to `GLIBC_2.2.5` (on 2.22 it's in libdl, which
  not every process loads; only lazy binding keeps unused hooks from failing), and avoid functions
  that pick up newer versions (`atoi`/`strtol` -> `__isoc23_strtol@GLIBC_2.38`). Check with
  `objdump -T x.so | grep GLIBC_`.
- The escalator can exit on its own; `startup.sh` respawns it. Without it CEF init crashes QtCar.
  (Model 3 only. The S/X image never runs the car's escalator: it can reboot the machine, format
  USB drives and write GPIOs; its `escalator-stub` answers QtCar instead, `src/escalator-stub.c`.)
- The sandbox and the real chroot share the host network (same service ports: 4160, 4220, 4030,
  4190, 1234, ...). Stop the sandbox (`podman ps`, `podman kill`) before the user runs
  `./tesla start` (it refuses to start while the ports are taken). A chroot service that ignores
  SIGTERM (a GpsManager did) keeps its ports; `./tesla start`/`stop` SIGKILL leftovers.
  "Failed to listen on port ..." in a service log = check this.
- Three positions: the arrow is raw GPS `LOC_geoLocation`, GpsManager's `LOC_estimatedLocation` only follows GPS with speed, routes start at TMServer's `NAV_vehicleLocation` (stored as `INAV_vehicleLocation`, moves after 30 m). A parked car needs `RawGpsKeeper` and the seed in `start.sh`.
- Shell: zsh with aliases (`rm -i`, `cp -i`, `t`). Use `command rm/cp`, and don't use `pkill -f`
  with patterns that match your own command line (same for `grep` over `/proc/*/cmdline`: use
  `'na[m]e'`). `grep` is ugrep.
