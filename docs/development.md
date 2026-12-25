# Development

## Repository

| Path | What |
|---|---|
| `tesla` | the command: dispatches to `tools/` |
| `tools/common.sh` | settings loading (`tesla.conf` < environment < options), messages, process and mount helpers, `teardown` |
| `tools/check.sh` | the checks (`./tesla check`, and quietly before a start) |
| `tools/start.sh` | `./tesla start`: options, mounts, services, helpers, the QtCar loop, cleanup |
| `tools/build-image.sh` | `./tesla build-image` |
| `tools/logsummary.py` | `./tesla logs`; `service_status()` is also used by `./tesla status` and the panel |
| `tools/media-touch.py` | Model S/X: touches for the offscreen media Chromium through its local DevTools; reads QtCar's touch geometry |
| `tools/browser-touch.py`, `tools/theater-control.py` | Model S/X: X11 touches for the Browser and Theater windows; Theater's tile navigation (DevTools :9225) |
| `tools/host-connectivity.py` | Model S/X: the host's internet status, audio ready and copied values into QtCar's data values |
| `tools/game-windows.py` | `--native`: takes the arcade's windows from the desktop's window manager |
| `tools/input-nodes.py` | Model 3 2023: nodes and `/dev/input/by-name` links in the chroot for the touch devices QtCar makes for its apps (owner's manual, release notes, tutorial) |
| `tools/syslog-sink.py`, `tools/cow-apply.py` | the chroot's syslog into `syslog.log`; `IMAGE_RAM`'s write-back into the image |
| `tools/build-stick.sh`, `stick/` | `./tesla build-stick` and what goes on the stick ([stick/README.md](../stick/README.md)) |
| `bluetooth/` | `hci-bridge.py`: the PC's adapter as the firmware's Broadcom UART ([bluetooth/README.md](../bluetooth/README.md)) |
| `tesla.conf.example` | all settings with their defaults |
| `start_all.sh` | alias for `./tesla start` |
| `mcu2-patchkit/` | the patch kit: `mcu2_patch.py` (the engine), `src/` (shared: `qtcar-service`, `sv` wrapper), `profiles/<firmware>/` (per firmware version: `profile.toml`, `kit.py` with the patches and files, `sources.toml`, `src/` with its shims; payload cached in the untracked `payload/<profile>/`) |
| `tesla-touch/` | the touch bridge (Rust) |
| `navigation/` | Valhalla image, tile build, map install |
| `vehicle/` | `tesla-can.py` (CAN + panel), `panel.html`, `tesla-gps.py`, `extract-can-db.py`, `can-sniff.py`, `qtcar-settings.py` |
| `sandbox.sh` | QtCar and services in rootless podman, without sudo |
| `notes/` | the session notes |

Untracked (the `.gitignore` is a whitelist): the firmware dump, images, `chroot/`, `logs/`,
`sandbox/`, `tesla.conf`, build output, `vehicle/work/`, `navigation/work/`.

## Testing without sudo: the sandbox

`sandbox/rootfs` is a user-owned copy of the rootfs (`cp -a mcu2-original sandbox/rootfs` as
your user; root-only files such as the escalator are skipped) with the kit applied
(`./tesla build-image --sandbox`; `SANDBOX_ROOT` in the config names another copy).
`./sandbox.sh` runs QtCar and services in rootless podman on Xvfb `:97`:

```sh
./sandbox.sh -t 90 -s "60 85" --touch qtcar-sim qtcar-vehicle   # 90 s, screenshots at 60 and 85 s
DISPLAY=:97 xdotool mousemove 858 203 click 1                     # tap (with --touch)
./sandbox.sh --help
```

Another firmware's copy: `./sandbox.sh --root sandbox/rootfs-s` (or `SANDBOX_ROOT`); its kit
profile sets the screens (the Model S: 1200x1920 plus the cluster on `:97.1`, QtCarCluster as a
second process), output in `sandbox/out-rootfs-s/`. For vehicle data in an S/X copy, start
`dbus qtcar-startup qtcar-dvserver qtcar-vehicle` (qtcar-startup creates `/tmp/dvaccess` and the shared
memory) with `tesla-can.py --db vehicle/work/can-db-models.json --all-zero --respond` on the host;
the profile's own database for 2025.20.6 (`can-db-models-2025.json`). `sandbox.sh` adds a sandbox-only D-Bus
policy to S/X copies (everything runs as root there).

QtCar runs under the host's gdb there (a crash leaves a backtrace in `sandbox/out/qtcar.log`),
with the browser skipped unless `--browser` (the escalator is missing). `--audio`, `--video`,
`--music DIR` pass devices and folders in. The sandbox shares the host network: stop it before
`./tesla start`. More in `CLAUDE.md`.

Files in a sandbox copy that a container user chowned (e.g. `home/tesla/.Tesla/data` to the
container's tesla) belong to one of your subordinate uids: `podman unshare chown -R 0:0 DIR`
gives them back. Directories of a subuid range you no longer have (after a reinstall) show up as
`nobody`; copy them to a new directory instead. After a `sudo` build-image the kit's payload
cache is chowned back to you, so `--sandbox` can build into it.

## Without the UI

- `./tesla start --dry-run`, `./tesla check`, `./tesla config` need no sudo.
- A single service: `podman run --rm --network host -e QCSVC_NOUSER=1 --rootfs $PWD/sandbox/rootfs /usr/local/bin/qtcar-service qtcar-vehicle`
- Data values of running services: `curl --http1.0 "http://127.0.0.1:4220/_data_get_value_request_?name=VAPI_odometer"`
- CAN traffic: `vehicle/can-sniff.py`; signals by name: `vehicle/tesla-can.py --find TEXT`.
- The firmware's own tools on the host: `mcu2-original/lib64/ld-linux-x86-64.so.2 --library-path usr/proto2/lib:usr/lib:lib <bin>`.

## Changing the patch kit

Keep changes in the kit (and `qtcar-service`, `start.sh`, `vehicle/`, `navigation/`), not as
manual edits of the image: the image must be reproducible from the dump. What belongs to one
firmware goes into its profile (`mcu2-patchkit/profiles/<name>/kit.py`), what all share into the
engine or `src/`. Binary patches are `(id, group, offset, original bytes, new bytes,
description)` entries with the file's SHA-1 before and after. Every edit of `mcu2_patch.py`,
`src/` or the profile changes the kit version, so `./tesla check` asks for a `./tesla build-image`.
The Model S/X profile's `src/media-services.sh` starts the firmware's web media jobs, and its
EGL shim renders the offscreen browser pixmap in QtCar. The host's `media-touch.py` and
`browser-touch.py` run on VNC and native displays (the firmware's Chromium input helpers run
too, but didn't reach the lower web content on their own).

## A second firmware

Each firmware has its own dump, image and sandbox copy, and a config file naming them (the
mount point stays `chroot/`, so one image runs at a time). For the Model S (2026.8.3):

```sh
cat > tesla-s.conf <<EOF
IMAGE=./mcu2s.ext4
DUMP=./mcu2s-original
SANDBOX_ROOT=./sandbox/rootfs-s
EOF
unsquashfs -no-xattrs -d sandbox/rootfs-s firmware/2026.8.3-models/2026.8.3.mcu2   # as your user
./tesla --config tesla-s.conf build-image --sandbox
```

A new firmware version: a folder in `mcu2-patchkit/profiles/`. `profiles/2025.20.6-models/kit.py` shows the
short way when the architecture is the same: run the other profile's tables (`BASE_DIR`), replace patch
offsets and payload. `can_db` in `profile.toml` gives it its own CAN database if messages differ.

## Conventions

- Shell: bash, `set -u`; the firmware side is busybox-like `sh`.
- The firmware's glibc is 2.22: preload shims must not pull newer symbol versions
  (`objdump -T x.so | grep GLIBC_`).
- Run firmware programs with a clean locale (`env -i`, `LC_ALL=C`).
- Commits: small and often; the notes of each session go to `notes/`.
- The stick: `./tesla build-stick --ssh`, then `stick/qemu.sh --headless` and
  `ssh -p 2222 mcu@localhost`; screenshots through the monitor socket (`stick/qemu.sh --help`).
