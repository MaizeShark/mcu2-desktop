<div align="center">
  <h1>mcu2-desktop</h1>
  <h3>Run the Tesla Model 3 & S (MCU2) touchscreen UI on a Linux PC!</h3>
  <a href="https://discord.gg/RDzAbP6rRr">
    <img src="https://dcbadge.limes.pink/api/server/RDzAbP6rRr" alt="Discord Server">
  </a>
  <a href="https://t.me/+HiheMh96xCoxYWJi">
    <img src="https://img.shields.io/badge/Telegram-Group-A19679?style=for-the-badge&logo=telegram&logoColor=FFFFFF&labelColor=0088CC" alt="Telegram Group">
  </a>
</div>

<br/><br/>

Runs the Tesla touchscreen UI (QtCar) of the **MCU2** on a Linux PC: the Model 3's (firmware
2019.20.4.2) and the Model S/X's (2026.8.3, with its instrument cluster; the older 2025.20.6 is
sandbox-tested). The firmware runs in a
chroot, the screen is a virtual display you see and touch over VNC. Around it: fake vehicle
data with a web panel, GPS (fixed, driving a route, or a real receiver), sound, a folder as USB
music stick, a backup camera from any V4L2 source, and offline navigation.

![The Model 3 UI (2019.20.4.2): the parked car, the map with traffic, the climate bar](docs/images/model3.png)

<table>
  <tr>
    <td width="30%"><img src="docs/images/models.png" alt="The Model S/X center display (2026.8.3): the map and TuneIn playing"></td>
    <td><img src="docs/images/models-cluster.png" alt="The Model S/X instrument cluster: speedometer, the car, TuneIn's now playing"></td>
  </tr>
  <tr>
    <td>Model S/X center display (2026.8.3)</td>
    <td>Model S/X instrument cluster, on its own screen</td>
  </tr>
</table>

> **MCU2?** The Model 3's first media control unit (from its launch until about 2021): the
> Intel Atom based one, which Tesla calls "ICE". It's not the vertical-screen MCU2 of the Model S/X,
> and not the later AMD Ryzen MCU3. (Until 2026-09 this project called it MCU3 by mistake.)

## Please read first

- **No firmware here.** This repository does not contain, provide or redistribute Tesla firmware
  or any files from it, and nothing in it downloads them. You need your own dump of the firmware.
  The patch kit only holds byte patches (a few bytes each, applied to your copy) and its own
  scripts and shims. The open-source libraries it needs (Mesa, LLVM, ...) are downloaded from
  the Ubuntu archive when you build the image, not shipped here.
- **Not affiliated with Tesla.** This is an independent hobby project. It is not made, endorsed
  or supported by Tesla, Inc. "Tesla" and "Model 3" are trademarks of Tesla, Inc.
- **Only two firmwares** were ever tested and used: the Model 3's 2019.20.4.2 and the Model
  S/X's 2026.8.3 (both x86_64). The patch kit has a profile for each, checks every file it
  patches and refuses other versions. The Model S/X runs with `./tesla --config tesla-s.conf ...`
  (see [docs/setup.md](docs/setup.md)).
- **Made with an LLM.** Sessions 1 and 2 (May 2026) were done with Claude Sonnet, all later ones
  with Claude Opus 5 & 5.5 (about 2.3B tokens), guided and tested by a human. The session notes in [`notes/`](notes/)
  show how.
- **Demonstration Video** [Youtube Video](https://youtu.be/45vGXZr9VNI)

## Quick start

```sh
# once (details and Fedora: docs/setup.md)
sudo apt install xvfb x11vnc x11-utils libX11-dev curl python3 e2fsprogs cargo krdc
#   Fedora: sudo dnf install xorg-x11-server-Xvfb libX11-devel x11vnc xdpyinfo xwininfo curl python3 e2fsprogs cargo krdc
(cd tesla-touch && cargo build --release)
sudo cp tesla-touch/99-tesla-touch.rules /etc/udev/rules.d/ && sudo udevadm control --reload
./tesla build-image --fresh           # your firmware dump in mcu2-original/ -> mcu2.ext4
./tesla check                         # what's missing, with hints

# run
./tesla start --vehicle --audio --gps 37.4419,-122.1430
# Note: on first start or settings changes QtCar can restart!
./tesla stop                          # or Ctrl+C
```

Touch: left click / drag = finger, mouse wheel = pinch zoom, right click = long press.

## What works

| Feature | Switch |
|---|---|
| The UI with touch: all apps and settings, the 3D car, the browser (Chrome 73), fireplace / dog mode / HAL 9000 | always |
| On the PC's own screen, a touchscreen passed through (tested on a touch laptop with a live system) | `--native` |
| Offline navigation: routing and turn-by-turn on OpenStreetMap tiles; address search (Google, online) | maps installed |
| Vehicle data: battery, gear, speed, doors, locks, charging, lights, tires, telltales; the UI's buttons work; a web panel to change it all; the car's color and wheels | `--vehicle` |
| GPS: a position, a route to drive, or a real receiver | `--gps` |
| BeamNG.drive drives the UI: gear, speed, steering, fuel as battery, lights, doors, position, also with the game on another PC (tested with a stand-in for the game so far) | `--beamng` |
| A phone's GPS drives the UI: arrow and speed follow the phone, from its web page (nothing to install) or an Android/iOS app (sources only, untested) | `--phone` |
| Sound: chimes, turn signals, media, volume | `--audio` |
| Bluetooth with the car's own stack: pairing, phone, contacts, music from the phone | `--bluetooth` |
| Wi-Fi with the car's own stack: QtCar's Wi-Fi settings find and join networks on the PC's adapter | `--wifi` |
| The PC's cellular modem as the car's LTE: cell icon, LTE/3G, bars, operator (sandbox-tested, no real modem yet) | `--cellular` |
| A folder as USB stick with music | `--music DIR` |
| Backup camera from any V4L2 device, or the PC's webcam | `--camera DEV\|auto` |
| A bootable USB stick that starts straight into QtCar (built from your own image, for your own use) | `./tesla build-stick` |

The Model S/X (2026.8.3) has these too (its limits are below), plus its instrument cluster on a second
screen, the browser (Chromium 140), streaming web apps (TuneIn plays; services with sign-in need
Tesla's backend), Theater (YouTube, Twitch, ...), 2048/chess/backgammon and the MAME games,
fireplace, dog and camp mode (no HAL 9000 in this firmware), charging with the cluster's figures,
and the car's sound through its own audio mixer. Details per feature: [docs/features.md](docs/features.md).

`./tesla start --help` lists all options; `tesla.conf` holds your defaults.

## Documentation

| | |
|---|---|
| [docs/setup.md](docs/setup.md) | host packages, kernel modules, the image, maps |
| [docs/usage.md](docs/usage.md) | commands, options, settings, the screen, the web panel |
| [docs/features.md](docs/features.md) | each feature: what it needs, how it works, logs, limits |
| [docs/how-it-works.md](docs/how-it-works.md) | architecture, patch kit, ports, run folders |
| [docs/troubleshooting.md](docs/troubleshooting.md) | checks, log summaries, symptoms and fixes |
| [docs/media-server.md](docs/media-server.md) | TuneIn in the 2023 Model 3's media app (`--media-server`) |
| [docs/mitm.md](docs/mitm.md) | watching the car's HTTPS traffic (`--mitm-cert`, mitmproxy) |
| [docs/development.md](docs/development.md) | the sudo-free sandbox, changing the kit, conventions |
| [stick/README.md](stick/README.md) | the bootable USB stick: building, testing in qemu, using it |

What needs what, at a glance: [docs/README.md](docs/README.md#what-needs-what).

## Known limits

- **Online routing doesn't work**: it needs the car's key/credentials for Tesla's servers. Only
  offline routing inside the installed map region works.
- Streaming: the 2026 Model S/X web media stack opens in QtCar; TuneIn's public catalog browses
  and plays with `--audio`. Spotify and several other services still require a provisioned Tesla
  backend and real account sign-in. The 2019 Model 3's streaming limits differ; see
  [features.md](docs/features.md#model-sx-streaming-media-202683). USB music and the Web app work.
- Model S/X: Beach Buggy Racing 2 and the other downloadable games aren't in the firmware and
  can't be installed (Tesla's servers); `--native` is tested on X11 only (not on a Wayland desktop);
  the bootable stick is tested in qemu only.
- The car's 8 amplifier channels are mixed to stereo only approximately.
- x86-64 Linux only (on a Mac: a Linux VM).

## License

MIT, see [LICENSE](LICENSE), for the code in this repository. The libraries the patch kit
downloads keep their own licenses. The firmware you use it with is Tesla's and not covered by it.
