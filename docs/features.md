# Features

Each section: what it does, how to switch it on, what it needs, how it works, where to look when
it doesn't, and its limits. The overview table is in [README.md](README.md#what-needs-what).

## The UI and touch

Always on. QtCar, the firmware's UI, runs in the chroot on a virtual X display with a software
OpenGL renderer (Mesa 18 with LLVM 6, from the patch kit). All apps and settings open, the car is drawn
in 3D, the map shows online tiles.

- Needs: the patched image, Xvfb, x11vnc, `tesla-touch`, a VNC viewer.
- How: `tesla-touch` creates a virtual multitouch device (`/dev/uinput`) and bind-mounts its
  event node as `/dev/input/touch` into the chroot, where QtCar's own touch driver reads it. It
  follows the X pointer of the virtual display, so VNC clicks become touches. Details:
  [`tesla-touch/README.md`](../tesla-touch/README.md).
- Logs: `qtcar.log` (QtCar; many ERROR lines are normal: services and hardware that aren't
  there), `touch.err`.
- Limits: the "touchscreen unresponsive" alert can show without touch. The UI assumes a car that
  answers; without `--vehicle` it shows "no car" states.

**Driver profile picture**: there is no Tesla account here (no sign-in on the car: account
profiles and their pictures come from Tesla's servers through the phone app), so the car only has
local profiles, and the top bar shows their picture, `usr/tesla/UI/assets/{day,night}/profile/local_profile_pic.png`.
`./tesla build-image --profile-picture FILE` (`PROFILE_PICTURE` in tesla.conf) replaces it with any
picture, cropped to a centered square, made round and 40x40 (`tools/profile-picture.py`, Pillow or
ImageMagick); the firmware's own is kept as `.orig`, and `--profile-picture default` puts it back.
All firmwares but the 2019 Model 3 have it. Tested in the sandbox (2023 Model 3).

**Native screen** (`--native`): the same on the PC's own screen, scaled to fit with black bars,
with a real touchscreen passed through (see [usage.md](usage.md#on-the-pcs-own-screen-native)).

## Model 3 Browser (2019.20.4.2)

On the 2019 Model 3 image, the Web app is Tesla's Chromium Embedded Framework build (Chrome 73).

- How: the kit preloads `cef_nosandbox.so` (the Chromium sandbox can't work in the chroot),
  installs the missing V8 snapshot files and patches WebAudio's `createOscillator()` to return
  null (it crashed the renderer: Tesla's build has no FFT). DevTools: `curl http://127.0.0.1:9222/json`.
  Touches: QtCar replays them on its own uinput touchscreen (`tesla-uinput`) and the X server
  delivers them to the browser's (invisible) window, as on the car. With `--native` the preloaded
  `egl_pixmap_shim.so` keeps that window away from the desktop's window manager (on top, opacity
  0, no focus). Over VNC, Xvfb doesn't read that touchscreen: the shim sends taps as clicks and
  drags as wheel steps instead, and the udev rule keeps the desktop from taking it (else the
  desktop's pointer jumped with every touch in the browser).
- Limits: an old browser; pages that need a newer one fail. Pages that create a WebAudio
  oscillator lose that feature. Over VNC there are no multi-touch gestures (pinch zoom).

## Videos: fireplace, dog mode, HAL 9000

Always on (Toybox and the climate screen). QtCar asks its privileged helper (the escalator) to
start them with runit's `sv`; the kit's `/sbin/sv` wrapper starts `/usr/bin/tvideo` on QtCar's
display instead. Sound with `--audio`.

On a desktop (`--native` with a window manager) the window manager would place tvideo's window
itself, often behind QtCar's full-screen window: the video plays (its `sv-*.log` says "start
playback") but the screen stays at the car's view. The kit's `qtcar-service` writes each video
window's place (`/tmp/video-windows/<name>`, e.g. dog mode at 158,200 on the 2023 Model 3) and
`tools/game-windows.py --videos` takes the window back from the window manager, puts it there and
keeps it on top, as for the arcade. Without a window manager (VNC, the stick) nothing changes.
Tested on XFCE (Fedora, the user's laptop, `--native --native-scale stretch`, GPU): dog mode at its place,
the fireplace over the whole screen (XFCE had cut it to its work area). The video player decodes in
software: with the GPU, GStreamer took VA-API's decoders and the window stayed empty (1x1).

**XFCE's compositor** is switched off while `./tesla start --native` runs and back on at the end
(`XFWM_COMPOSITING` in the run's `state`): it drew QtCar's full-screen window directly, and windows above
it (TRAX, the videos) didn't show.

**TRAX** (Toybox, 2023 Model 3) is a program of its own (`TeslaBeats`) that QtCar shows in its app area.
Behind a window manager QtCar may not find its window: `game-windows.py --app` puts it at QtCar's place
(`/tmp/games/tidk/teslabeats/tidk.vars`: 0,50 1920x1150). The kit's `trax-touch-full-width` lets it take
touches over its whole width (it dropped everything right of x 1200, "invalid touch"). With the GPU it
needs `/dev/dri` (`GPU_UIDS`). Tested on the laptop: songs, Add Track (piano), notes on the whole roll.
Its sound can stutter: it asks for real-time priority and the ALSA sequencer, which the chroot refuses
("renice failed", "cannot open sequencer"); not looked at yet.

Model S/X 2026.8.3: fireplace, dog mode and camp mode (no HAL 9000 in this firmware). The car's
escalator never runs here; the profile's `escalator-stub` answers QtCar's requests on
`/tmp/escalator` from a fixed table (start/stop of the videos and MAME go to the `sv` wrapper,
display and backlight requests get an "ok", everything else is refused and logged in
`escalator-stub.log`). The fireplace and the dog screen work from the UI (the user's runs,
sessions 14-15); camp mode takes the same path (stub, the S's GStreamer `tvideo`) but wasn't
tried from the UI. Their sounds need `--audio`. QtCar waits for its audio system before the videos and games ("Audio Initializing"): `./tesla
start` keeps `GUI_audioReady` true for the S. Dog mode also needs the car's HVAC to report
nominal (`HVAC_systemNominal`, from CAN): "Climate Keeper Unavailable" until the vehicle data has it.

The S's dog screen ("My driver will be back soon", the temperature, the dog) needs `--vehicle`:
it's a state of QtCar's display state machine, which `./tesla start` turns on for the S with
vehicle data (`[display_state] enable_display_state_manager`; without vehicle data it kept the
display off, so it stays off then). Switch Dog on in the climate panel, then the web panel's
Car tab, Drive, **Driver** off: the driver leaves and the drive rail turns off, the screen
changes to the dog screen. Driver on again: back to the normal screen, dog mode off. Without dog
mode, Driver off puts the screen in standby ("Accessory": off after 30 minutes, a touch wakes it).

## Offline navigation

On when maps are installed (`--no-nav` switches it off).

- Needs: map tiles built with [`navigation/`](../navigation/README.md) (podman, an OSM extract),
  installed by `./tesla build-image`. One region at a time.
- How: QtCar asks `QtCarTMServer` (service `qtcar-tmserver`) for routes, which asks Tesla's
  modified Valhalla 2.4.3 (`valhalla`, HTTP on :8002) on the tiles in
  `/opt/navigon/tm/<region>/valhalla`. The kit and `install-maps.sh` set the settings QtCar
  needs (`[nav] forcePremiumNav`, the map region).
- Logs: `valhalla.log`, `qtcar-tmserver.log`.
- Spoken guidance (Model 3 2023): the car speaks turn instructions offline with Nuance Vocalizer
  (`NuanceServer`, service `qtcar-nuanceserver`, port 4500), whose voices live on the car's map
  partition, not in the firmware. A Tesla map package (a `.map` file, squashfs) carries them in
  `tm/nuance/` (NA: en-US "ava", fr-CA, es-MX; about 180 MB each): `./tesla build-image --voices FILE`
  (`NAV_VOICES=FILE`, `NAV_VOICE_LANGS="enu"` for one) copies them into the image
  (`navigation/install-voices.sh`, `/opt/navigon/tm/nuance`), and `./tesla start --audio` then starts
  `qtcar-nuanceserver`. Sandbox: it starts and loads the voice ("Nuance initialized", "Using voice: ava");
  spoken output on the real chroot is untested. A language without a voice in the package stays silent.
  The voices are Nuance's: never commit or share them.
- Limits: **online routing doesn't work** (it needs the car's credentials / key for Tesla's
  servers), so only places inside the installed region can be routed to. Address search and
  geocoding go to Google online and work, and so do the traffic layer and the Superchargers on
  the map (Model 3, confirmed 2026-10-27).

The 2026.8.3 Model S/X firmware has the same Valhalla 2.4.3, and the same tiles work (built with
elevation since 2026-10-22: without it the S draws no route line; `navigation/README.md`): its
`valhalla_run_route` routed Palo Alto to San Francisco on them, and in the sandbox QtCar found the
maps and the nav map server (session 14). `./tesla --config tesla-s.conf build-image` installs
them; `NAV=0` in `tesla-s.conf` (from before) switches navigation off. A routed destination in
the S's UI is not tested yet. Its on-screen map uses online vector tiles. QtCar needs both an internet-available signal and a country for Google's
`region_code` request parameter. Without `--wifi`, `./tesla start` probes the host's internet access and sends it
through QtCar's `LINK_linkState`, `LINK_wifiState`, and `CONN_connectedToInternet` data values.
CenterDisplay then updates `GUI_canUseInternet` for maps; MediaV2 independently uses
`LINK_wifiState=online` to report internet availability to media sources, and ChromiumAdapter
uses `CONN_wifiConnected=true` to clear the web apps' connectivity gate. The earlier
TileManager binary patch is retired by
`./tesla build-image`; existing images need that update to restore the original bytes. The probe
and data-value updates are logged in `logs/latest/host-connectivity.log`. With `--vehicle`, the
fake gateway's parked preset supplies `US` as
the car country. Without `--vehicle`, a fresh image can have `map/MapCountry` unset: tile requests
then receive HTTP 400. While QtCar is stopped and the image is mounted at `chroot/`, seed it with:

```sh
sudo python3 vehicle/qtcar-settings.py chroot/home/tesla/.Tesla/data/QtCarSettings.db \
    VAPI_countryCode=21843 VAPI_priorCountryCode=21843 map/MapCountry=US
```

Choose a different two-letter country if appropriate; the numeric value is its two ASCII bytes
read as a big-endian integer. This is separate from Valhalla's offline routing tiles.

## Model S/X streaming media (2026.8.3)

`./tesla --config tesla-s.conf start` starts the firmware's `media-webapp-server`, Chromium
session bus, `chromium-adapter`, `chromium-app-input` and `chromium-app` alongside
`qtcar-spotifyserver`. The web server binds only to `127.0.0.1:9000`; Chromium's debugging
interface binds only to `127.0.0.1:9223`. The browser window renders into QtCar's media panel
through the kit's EGL pixmap shim. `tools/media-touch.py` forwards touches to that offscreen
window on both native and VNC displays; the firmware's input helper alone did not deliver native
touches to the lower web content. The bridge sends events without waiting for a DevTools reply
after each tap. The input helper's virtual device is named `game-chromium-touch` on both native
and VNC displays so the installed udev rule keeps the host desktop from treating it as a
touchscreen. Native startup
passes QtCar's X display and Xauthority to the media jobs, including on a rotated screen.
Check `./tesla status`, `logs/latest/{chromium-app,chromium-adapter,
media-webapp-server,chromium-app-input,media-touch}.log` and
`logs/latest/host-connectivity.log` when a source does not open.

The T480 VNC test opened TuneIn's public catalog, browsed its Music category by touch, and
played a station. A later native T480 run mapped the browser window on `:0`, opened source
pages, and the user confirmed that the touch bridge made TuneIn's lower web content interactive.
With `--audio`, the browser wrote nonzero stereo PCM to the firmware's
`virtual` loopback card and the host forwarded it to PulseAudio. Other sources reached these
states without an account:

| Source | Open / browse | Play |
|---|---|---|
| TuneIn | Public catalog and station categories work | Public station reached `playing`; PCM captured |
| Spotify | Login page opens but says “Connection failed” | Blocked before sign-in |
| Apple Music | Page opens; developer-token request fails, “Something went wrong” | Blocked before sign-in |
| Amazon Music | QR sign-in page opens | Needs a real account and QR sign-in |
| Audible | Sign-in page with a QR code opens | Needs a real account and QR sign-in |
| Apple Podcasts | Login page opens; “Failed to begin login process” | Blocked before sign-in |
| YouTube Music | Google activation page opens, but stays there after external sign-in | Token polling is blocked by the absent local Tesla music proxy |

Spotify's page requests `/vehicles/spotify/device_code` from the firmware's mothership proxy on
port 9002. The test image has no running proxy, provisioned car certificate/key, selected driver
profile (`GUI_currentProfileUUID` is empty), or saved media credentials. The firmware does ship
`hermes_proxy`, but its music proxy requires the car credentials to reach Tesla's backend.
SpotifyServer itself reported wireless connectivity and `SPOTIFY_sdkHasConnectivity=true`, then
`LoggedOut`/`NeedAcceptTC` and “no credentials saved.” A real Tesla backend path, driver profile
and the user's own Spotify sign-in are required to continue. No account tokens or passwords are
supplied by the kit.

YouTube Music similarly polls `/vehicles/youtube_music/auth_token` on the local Tesla music
proxy at port 9002. In a native T480 run, the user completed external Google activation twice,
but Chromium logged `Failed to fetch` for this poll and stayed on the login page. The test image
has no listener on port 9002 or provisioned car credentials; repeating the external sign-in
does not complete the in-car session.

## Model S/X Browser (2026.8.3)

The separate Browser app uses the firmware's Chromium 140, its own session bus and
`chromium-input` service. The patch kit starts all three jobs with the base services. DevTools
listens on `127.0.0.1:9224`. Browser needs no Tesla car credential for ordinary public pages.
On the T480, a fresh VNC run rendered Browser in QtCar, loaded `https://example.org/`, followed
its link by touch, and scrolled a long local test page. `tools/browser-touch.py` forwards touches
to the offscreen X11 window so both page content and the address bar receive them. Native GPU
rendering also needs the EGL shim's X pixmap copy path; the GPU's direct EGL import returned a
black Browser view despite QtCar receiving a first frame. The T480 user confirmed the rebuilt
native Browser and its on-screen keyboard work. While QtCar's keyboard is visible, its rectangle
is excluded from Browser touch forwarding; otherwise those taps can blur the address field.
Check `logs/latest/{chromium,chromium-input,dbus-session-chromium,browser-touch}.log` for startup
or input faults. Rendering uses the same EGL pixmap shim as the media window.

## Model S/X Theater (2026.8.3)

The Theater tiles use a third Chromium instance, separate from Browser and the music web apps.
The patch kit starts its session bus, input helper and persistent offscreen `Theater` window before
QtCar. This lets QtCar attach to the window when it first discovers app windows. On tile selection,
`tools/theater-control.py` reads QtCar's selected homepage policy and navigates that window through
Chromium's localhost DevTools port 9225; dismissing Theater returns it to `about:blank`.
`tools/browser-touch.py` forwards Theater taps to the offscreen window. The bundled firmware's
escalator command cannot launch this instance in the chroot, so a `Failed to execute
start-tesla-chromium-fullscreen` line can coexist with a working Theater page. The policy and
runtime directories are created by the kit. The window hides Chromium's normal toolbar.

On the T480 native display with `--audio`, live tests reached:

| Tile | Observed result |
|---|---|
| YouTube | Public site opens; consent can be dismissed by touch. |
| Tutorials | Opens Tesla's YouTube playlist; a public video played visibly. |
| Netflix | Public landing page, catalog previews and sign-in entry open; account playback and DRM untested. |
| Hulu | The tile's `hulu.com/app` URL redirects to a Disney+ public landing page in the test region; account playback untested. |
| Twitch | Public live catalog opens; a stream played visibly after touch. |
| TikTok | Public feed and video content render; sustained playback untested. |

Swipe down from the top Theater handle to dismiss it. For a blank or stuck view, check
`./tesla status` for `dbus-session-chromium-fullscreen`, `chromium-fullscreen-input`,
`chromium-fullscreen`, `theater-touch` and `theater-control`; inspect their logs and
`qtcar.log` for `AppWindow TheaterView, first frame received`. Theater uses the
`audio-browser` loopback path with `--audio`, but its audible output was not separately
confirmed in these tests. Theater's YouTube site is distinct from the YouTube Music source,
whose sign-in still needs the Tesla music proxy.

## Service mode (Model 3 2023.12.1.1)

Service mode's red frame comes from QtCar; its menu (Vehicle Info, Driver Assist, ..., Service Alerts,
Touch Check) is a web page in a fourth Chromium instance (window `ChromiumOdin`), served on
`localhost:8000` by the firmware's `/opt/odin/service-ui`. When service mode starts, QtCar asks the
escalator for it; the kit's `escalator-stub` then starts `qtcar-carserver` (the data values the pages read
over D-Bus), `service-ui` and the Chromium with its session bus and touch input, and stops them again
on exit. `tools/browser-touch.py` forwards touches to it (`logs/latest/service-touch.log`); DevTools on
`127.0.0.1:9226`. Pages that run diagnostics need Tesla's `odin-engine` (`/odin/tasks` answers 500): not
started. Seen in the sandbox with service mode switched on through `GUI_serviceMode`; the long press on
"Model 3" (Controls > Software) didn't open the prompt there.

With `--native` on a desktop (XFCE) the menu needs two things the car's QtCar does as its own window manager.
`tools/game-windows.py` takes the window from the desktop's window manager (`--top ChromiumOdin`; inside its
frame it stayed white). QtCar then has to hear that the window was mapped, or it never connects it: the menu
isn't drawn at QtCar's place and taps on it go to the screen below (the map). Under another window manager
QtCar's request for those events is refused, so the image's `qtcar_wm_shim.so` (preloaded into QtCar) and
game-windows (`--adopt ChromiumOdin`) hand it exactly that one map request; QtCar sees no other window, as
before. Tested on the laptop (XFCE): menu, taps, second entry, dog mode and TRAX alongside. Needs
`./tesla build-image`.

## Arcade

Always on (launcher -> Arcade): Beach Buggy Racing 2 (Tesla's own port, "cobalt") and the MAME
classics (Asteroids, Missile Command, Centipede, Lunar Lander, ...). 2048 is part of QtCar.

- How: QtCar asks the escalator to start the game (`sv up mame`, `start-tesla-game-cobalt`); the
  kit's `/sbin/sv` wrapper runs it through `qtcar-service` instead of runit, and stops it again on
  EXIT (`sv DOWN mame`, `sv force-stop cobalt`).
- **Beach Buggy Racing 2** draws its own window at QtCar's game area (0,60 1920x1140) and reads
  four evdev devices: `game-touch` (made by `input_to_virtual` from the touchscreen, mapped into
  the game window), `game-steering` and `game-scroll-left/-right` (made by `qtcar-vehicle` while
  the game runs, from the steering angle, the brake pedal and the scroll wheels). On the car you
  steer with the wheel and brake with the pedal; the car accelerates by itself. Here they come
  from CAN signals: needs `--vehicle`, and the panel's **Arcade controls** (slider, keys, a
  gamepad) set them. Touch works without it (on-screen arrows and pedals).
- **MAME** games: QtCar shows the game's picture itself and sends the keys with XTest to MAME's
  window, which stays below QtCar: COIN/START in the top bar, the rest with the scroll wheels
  (`GUI_steeringWheelControlsMode` TeslAtari), i.e. the panel's scroll wheel buttons.
- Native screen: the car has no window manager. `tools/game-windows.py` (started by `./tesla
  start`) takes the game windows back from the desktop's: BBR2 at QtCar's place and on top, MAME
  below QtCar with the keyboard focus. It also hides the mouse cursor while the run lasts when a
  touchscreen is used (QtCar moves it with the steering wheel, for the trackball games);
  `--cursor` / `--no-cursor` (`CURSOR=`) decide it yourself.
- Speed: both render on the GPU with `--native` on Intel (the game users get `/dev/dri` too). In
  software (VNC, other GPUs) BBR2 needs 6+ cores and runs slowly; taps can get lost.
- Sound: through the media channel (`tplug-media`), like the media player; with `--audio`. The
  backup camera's ffmpeg is off while a game runs: game + camera made audiod fall behind (pump
  errors, audible dropouts). A few can still come while the game loads.
- Logs: in the image, `/run/qtcar-sv/cobalt.log`, `mame.log`; `/tmp/games/cobalt-input.log`.
  `game-windows.log` in the run folder.
- Model S/X 2026.8.3: MAME (`mametesla`, 9 ROMs) starts through the escalator stub and ran in
  the user's run (over VNC without its mouse grab). Its keys are the steering wheel's scroll
  wheels: the panel's Arcade tab sets the S's `STW_status`, and the games take them (the user's
  run, 2026-10-27). 2048, chess and backgammon (built into the
  firmware) start through the stub and `qtcar-service` with the settings QtCar writes for them
  (`tidk.vars`). They need QtCar to see its own screen as the center display (the S shim maps the
  car's display name `:0` to QtCar's), MIT-SHM (`mit_shm = "root"`: Xvfb runs as root) and a patch
  of their compiled-in touch transform; 2048 plays in the sandbox. Beach Buggy
  Racing 2 and the other downloadable games are not in the firmware dump, and "Install" can't
  fetch them: the packages come from Tesla's update servers, which need the car's credentials.
- Limits: the MAME games aren't really usable on a desktop (the desktop's panel over QtCar's top
  bar, windows in odd places); Beach Buggy Racing 2 and 2048 are the ones to play. On the Model 3
  VNC mode (Xvfb) is barely tested with the games (the S's MAME ran over VNC).

## Vehicle data and the web panel

`--vehicle` (`VEHICLE=1`). The UI sees a car: configuration (Model 3, color, wheels, map
region), battery and range, gear and speed, doors, trunk and frunk, locks, charge port and
charging, lights, outside temperature, tire pressures, telltales.

- Needs: python3; the CAN signal database, which `./tesla start` extracts from the firmware once
  (`vehicle/work/can-db.json`, needs `pip install --user unicorn pyelftools`).
- How: Tesla's own vehicle simulator (`QtCarSimService`, service `qtcar-sim`) plays the gateway
  and sends a simulated car's CAN frames as UDP. `vehicle/tesla-can.py` sits in between (merge
  mode): it writes its own signals into the simulator's frames (gear, speed, odometer, charge
  current, telltales, anything set on the panel) and forwards them to `qtcar-vehicle`, which turns
  them into the values QtCar shows. It also answers the UI's buttons: frunk, trunk, lock, charge
  port, lights, fog lights, wipers.
- Panel: http://localhost:8099/ (see [usage.md](usage.md#the-web-panel)).
- The car's look: `--color`, `--wheels`, `--performance` (the names differ per car: `./tesla start
  --help`). QtCar reads it at startup. Model S/X: paint, 19" and 21" wheels (the firmware has no
  S pictures of the Model X's 20" and 22" wheels), Standard/Ludicrous; the cluster too.
- Logs: `qtcar-sim.log`, `qtcar-vehicle.log`, `can.log` (what tesla-can.py sends and answers).
  Climate: power, fan speed, air distribution, recirculation and A/C are answered like the car's
  climate controller would; seat heaters and temperatures work in the UI (nothing heats). Model
  S/X: the same, plus defrost, steering wheel heat, rear defrost and the wiper heater.
  A tire below 2.2 bar (preset `tire-low`, the panel's sliders) shows the TPMS warning (with the
  drive rail on).
  While charging, tesla-can.py fills the battery at the set charge current (`BMS_packCurrent` into
  a 75 kWh pack at 360 V): energy/range added, time remaining, complete at 100%.
- Model S/X: no simulator; `tesla-can.py` sends all of the gateway's messages itself and the
  panel sets the ECUs' own signals: doors, frunk, trunk, lock, charge port and charging, gear and
  speed, battery, lamps (the car picture's), turn signals, hazards, parking brake, belt, outside
  temperature, tire pressures. It answers the UI's lock, frunk, trunk, charge port, light switch,
  fog light and parking brake buttons. Charging: the panel's Charging state, the station's current
  and voltage; the car draws the UI's charge current (up to the station's), the battery fills,
  Stop/Start Charging works, and the session ends at the UI's charge limit. The cluster shows
  time remaining, energy added, kW and mi/hr (the center display's Charging tab has no session
  figures on this firmware).
- Model 3 2023.12.1.1 (no simulator): charging sets the charger's figures as data values (no CAN message of this
  firmware carries them): AC 11 kW, 3 x 16 A at 230 V; supercharging about 100 kW. The panel's **Screens** section
  shows the full-screen charging view and the dog mode screen ("My driver will be back soon", with climate keeper on
  dog) and goes back to the normal screen; the car would pick these itself, but the kit turns QtCar's display state
  manager off on the Model 3.
- Limits: the charger values on the charging screen (A, V) are the simulator's. Details: [`vehicle/README.md`](../vehicle/README.md).

## BeamNG.drive

`--beamng` (`BEAMNG=1`): the UI shows the car you drive in BeamNG.drive, on both firmwares: gear, speed,
odometer, steering (Model 3), pedals, fuel or an EV's charge as the battery, drive power, lights, turn
signals, hazards, parking brake, doors, trunk, hood, outside temperature, tire pressures, and the
position moves on the map.

- Needs: `./tesla beamng-mod` once (start the game once before, it creates its user folder). Without
  the mod, the game's stock OutGauge and MotionSim give a part of it.
- How: a small mod in the game sends the state to `beamng/beamng-bridge.py`, which sets the signals
  through tesla-can.py's control port and sends NMEA to GpsManager. `--beamng` implies `--vehicle`,
  and replaces `tesla-gps.py`: `--gps LAT,LON` says where the game's world origin is on the map
  (default Palo Alto; other GPS options are refused).
- The game on another PC in the network: `./tesla beamng-mod --zip-only --target THIS_PC`, copy the zip
  into the game's `mods/`, and `./tesla start --beamng-bind 0.0.0.0` (`BEAMNG_BIND=`). `./tesla check`
  warns if firewalld seems to block 4444/udp.
- The panel keeps working: a change holds until the game changes that value (BeamNG badge).
- Logs: `beamng.log` (sender's address, connected, vehicle, game gone).
- Limits: tested with a stand-in for the game (`beamng/fake-game.py`) and in the sandbox, not yet in the
  game itself (`beamng/README.md` lists what to check on the first drive). Game roads don't match
  the map's. The Model S/X has no steering angle signal. Details:
  [`beamng/README.md`](../beamng/README.md).

## Phone GPS

`--phone` (`PHONE=1`): the UI follows a phone. Its position moves the arrow on the map (navigation
routes from there), its speed is the speedometer (in the UI's unit), the heading turns the arrow,
the altitude goes into the GPS data, with both firmwares.

- Needs: `openssl` (the certificate); `qrencode` for the QR code (optional). A phone on the same
  network as this PC. Nothing is installed on the phone for the web page.
- How: `./tesla start --phone` starts `phone/phone-bridge.py`, an HTTPS server on this PC's LAN address,
  port 4455. `./tesla phone` shows the pairing link and a QR code; scanning it opens the web page, which
  reads the phone's GPS (browser Geolocation) and POSTs it once a second. The bridge sends NMEA to
  GpsManager and the drive state (gear, speed, odometer) through tesla-can.py's control port, like
  `--beamng`; `--phone` implies `--vehicle` and replaces `tesla-gps.py` (`--gps LAT,LON` is where the
  car stands before the first fix).
- Security: a shared token (made on first use, in `~/.config/tesla-mcu/phone`), a self-signed
  certificate, and the bridge listens on the LAN address only unless `--phone-bind 0.0.0.0`. The
  protocol and what it does and doesn't protect: [phone.md](phone.md).
- No fix for 5 s: the car stops at the last position (gear P, speed 0).
- Limits: a browser delivers positions only while its page is in front with the screen on (the web
  page keeps the screen on with the Wake Lock API). The Android and iOS apps in `phone/` run in the
  background but are written without an SDK to test them on a phone: the Android one compiles, the
  iOS one was never compiled. Bluetooth: only through the phone's tethering, with an adapter that
  `--bluetooth` doesn't use ([phone.md](phone.md#bluetooth)). Tested with `phone/fake-phone.py`
  and `phone/test_bridge.py`, not with a phone yet. Details: [`phone/README.md`](../phone/README.md).

## GPS

`--gps SPEC` (`GPS=`):

| SPEC | |
|---|---|
| `37.4419,-122.1430` | stand at a fixed position |
| `"--pos 37.4419,-122.1430 --heading 90"` | ... facing east |
| `"--pos A --to B [--speedup 3] [--loop]"` | drive a route from A to B (routed on the installed maps) |
| `"--gpx track.gpx"`, `"--path 'A B C'"` | drive a GPX track, or straight lines |
| `"--uart /dev/ttyACM0 --baud 9600"` | pass a real GPS receiver's NMEA through |

- Needs: `qtcar-gpsmanager` (started automatically); routes: maps; a receiver: read access to the
  device (group `dialout`).
- How: `vehicle/tesla-gps.py` sends NMEA sentences over UDP to GpsManager (port 63277), which
  publishes the position to QtCar. With `--vehicle`, driving also sets gear D, speed and odometer
  (a real receiver only counts as moving above 1 m/s). Without `--vehicle` the map uses the raw
  GPS position (`GUI_smoothGPSUpdates=false`).
- Logs: `gps.log` (every 30 s with a receiver: sentences, fix status, satellites, whether
  GpsManager has a fix), `qtcar-gpsmanager.log`. `./tesla logs` summarizes it.
- Limits: a receiver indoors often has no fix (RMC status V).
- The clock: the car takes its time zone from the GPS position through Google's time zone API
  (with Tesla's key), so here it doesn't follow the position. `./tesla start` sets QtCar's stored
  zone (`GUI_timeZoneId`) to `TIMEZONE` (default auto = this PC's; both firmwares shipped with
  America/Los_Angeles). The cluster takes it over from QtCar a few seconds after the start.
- Model S/X 2026.8.3: a T480 VNC run with `--gps 37.4419,-122.1430` logged a complete
  NMEA sentence, `LOC_geoValidFix=true` and QtCar switching to raw GPS. No physical GPS
  receiver was attached to the T480, so receiver passthrough remains untested there.

## Sound

`--audio` (`AUDIO=1`): the car's sound (chimes, media, navigation voice, Bluetooth music), mixed
by AudioWeaver; on the Model S/X also Chromium web media, Browser and games through it.

- Needs: the `snd-aloop` kernel module (cards `model3` and `virtual`), `arecord`, `sox`, a host
  player (`pw-play`, `pacat` or `aplay`).
- Model 3: the car's sound card is replaced by a loopback card. The apps write into shared-memory
  channels, AudioWeaver (the car's DSP software) mixes them, audiod plays the result on the
  loopback card as the 8 channels of the car's amplifier. On the host, `arecord | sox | pw-play`
  records the other end, mixes the 8 channels to stereo (`AUDIO_REMIX`) and plays it.
- Model 3 2023, slow PCs (`AUDIO_LITE`, `--audio-lite on|full`): AudioWeaver, the car's whole DSP, needs
  1.5-1.9 billion CPU cycles a second (the car gives it its own cores). A PC whose clock is held low (a
  15 W laptop under full load sits at 1.6 GHz) cannot finish a 4 ms block in time, and audiod fills the
  gaps with silence: 25-90 % holes, "crunchy" sound. `tools/awe-tune.py --lite` lightens the layout over its
  command port (`set_module_state`): `on` bypasses the limiters' filters (and, under the flat tuning, the speaker
  EQ and compressors, which are off then anyway), `full` also mutes the telephone, eCall, pedestrian-speaker
  and test parts (kept with `--voice`). Measured in the sandbox: 335 ms/s of CPU for AudioWeaver's two busy
  threads -> 243 (`on`, flat) -> 164 (`full`, flat). `lean` does not lighten the layout but replaces it with
  the one the firmware ships as `model3-rc.aws` (71 modules instead of 762: sources, volume and mutes, chimes,
  a plain speaker upmix and the routing to the amplifier; no speaker EQ, limiters, loudness or speed EQ, no
  telephone processing): 74 ms/s, and a music-like mix stayed 1 % silent with the CPU held to 3 cores' worth
  of 1 ms slices where the full layout had 15-70 %. The volume, mute and chime controls of audiod still work
  (its reads of the missing modules just fail). Every speaker channel carries the same full-range signal there, so the host mix-down uses 0.25 per channel instead of 0.5 (`AUDIO_REMIX` default); with 0.5 it clipped. It needs `./tesla build-image` once (the service script picks the
  layout). Off by default; try `lean`, or `on` then `full`.
- Model 3 tuning (`AUDIO_TUNING`, `--audio-tuning`, `./tesla audio-tuning T` while it runs):
  AudioWeaver tunes the 8 channels for the car's speakers: speaker EQ and crossovers,
  compressors, a cabin EQ, and delays that time-align the speakers (tweeters 1.4 ms ... rear
  doors 4.1 ms). Added up to stereo, the delays cancel each other: hollow, phasey mids
  (notches down to −20 dB). `tools/awe-tune.py` sets those stages over AudioWeaver's
  command port while it runs, and again after AudioWeaver restarts (`awe-tune.log`):

  | Tuning | What | Response (pink noise, measured) |
  |---|---|---|
  | `flat` (default) | delays 0; speaker EQ, compressors, cabin EQ off | within ±2.5 dB, 30 Hz–16 kHz |
  | `cabin` | the car's speaker and cabin EQ, delays 0 | +6 dB at 80 Hz, +8 dB at 12 kHz, no notches |
  | `car` | the firmware as on the car | +12 dB at 80 Hz, +10 dB at 12 kHz, notches to −20 dB |

  In every tuning: Tesla's stereo upmix, the limiters, the UI's equalizer, the loudness
  compensation (more bass and treble at low volume), the speed-dependent EQ (louder and more
  bass as the car drives faster), the chimes.
- Logs: `audio.log` (the host side: clipping, restarts), `audiod.log`, `audioweaver.log`,
  `qtcar-audiod.log`, `awe-tune.log`. `./tesla logs` counts pump errors and clipped samples and
  shows the tuning.
- Kernels with a coarse timer tick (Debian: 250 Hz; Ubuntu uses 1000 Hz) made the loopback card
  run in 4 ms jumps and the audio stutter badly. Then `./tesla start` clocks the `model3` card
  from a dummy sound card on a high-resolution timer (`snd-dummy` "hrclock", snd-aloop's
  `timer_source`), automatically; the log says "the model3 card runs on a high-resolution clock".
- PulseAudio/PipeWire must not adopt the loopback cards: install `tools/99-tesla-sound.rules`
  (`./tesla check` warns). Without PipeWire, the host side plays through `pacat` or `aplay`.
- Model S/X (2026-10-22): the firmware's `audiod` has AudioWeaver built in. The kit points its
  amplifier PCM (`auc`, the car's card `modelsxinfo2`) at the same `model3` loopback card, and
  `./tesla start --audio` runs `audiod` with its runit options. AudioWeaver mixes the apps' tplug
  channels (chimes, turn signal, navigation voice, media player) and the `virtual` card's
  loopbacks (Chromium web media on subdevice 2, Browser 3, games 4, Bluetooth A2DP 0) into amp M,
  and amp S, which the host records (16 channels: 1-8 amp M, 9-16 amp S) and mixes to stereo
  (S default `AUDIO_REMIX`: left M4 + S4, right M2 + M6, the center M8 on both; the odd channels
  stay silent; measured with test tones in the sandbox). The media sources' bridges
  (`alsaloop-chromium` for web media, `media1bridge` for the media server's player, `a2dpbridge`
  for Bluetooth) start when audiod asks the escalator, i.e. the profile's `escalator-stub`. The
  radio's input (the car's Ethernet AVB stream) is a silent loopback. The amplifier outputs are
  quiet, so the host mix adds 18 dB (with a limiter): a UI volume around 40 % is normal loudness.
  Chimes (lock, turn signal) play at fixed levels as in the car; with the UI at 100 % the music
  drowns them, as it would in the car.
  Sandbox-tested: a tone into Chromium's loopback reaches the stereo mix on the right side.
  Earlier runs (sessions 11-13) captured the `virtual` subdevices directly, without the car's sounds.
- Limits: the Model 3 stereo mix of the 8 amplifier channels is approximate. The 2019 Model 3's
  TuneIn still needs its media backend. The radio needs its tuner hardware (silent here);
  Bluetooth music needs `--bluetooth` and an adapter.

## Voice commands (Model 3)

`--voice` (`VOICE=1`): the car's voice commands ("navigate to ...", "call ...", "play ..."),
recognized on this PC. `./tesla voice` starts one (the recognizer listens until a pause;
`./tesla voice stop` ends it early). With `--audio` the PC's default microphone is the car's.

- Needs: whisper.cpp and a model, built once by `voice/build-whisper.sh [MODEL]` (no sudo; with
  CUDA when the toolkit is there, `GPU=cpu` / `GPU=vulkan` otherwise), and `ffmpeg`.
  `VOICE_MODEL` picks the model (`auto`: the largest in `voice/work/models`).
- How: the firmware's `QtCarSpeechRecognizer` streams the command (AMR, 8 kHz) to Google's old
  speech API, with an API key built into the firmware. The kit's `voice` patches point those URLs
  at `voice/voice-server.py` on 127.0.0.1:8097 instead (nothing goes to Google, not even without
  `--voice`), and let it start without internet. The server decodes the audio and hands it to
  whisper.cpp (`whisper-server`, kept running with the model loaded). QtCar turns the text into
  the command itself, as on the car.
- The end of a command: the car's speech detector took the PC's background noise for speech and
  recorded until its limit (18 s). The voice server listens along as the audio streams in and
  answers once the speech has ended (0.8 s back at the noise floor), which ends the recording:
  about a second after you stop talking. Nothing heard in 6 s: "try again". Tunable:
  `voice-server.py --vad-db` (how far above the noise speech is, default 10 dB), `--vad-end-ms`.
- The microphone: `pw-record` → channels 1-3 of the car's A2B microphone input (loopback
  subdevice 2) → AudioWeaver → the recognizer. It records while the run lasts (the desktop shows
  the microphone in use); only what the recognizer asks for leaves AudioWeaver.
- Logs: `voice.log` (each command: length, text, time), `qtcar-speechrecognizer.log`,
  `microphone.log`.
- Tested in the sandbox (2026-11-04) with a recorded command: recognized, QtCar searched the
  destination and showed it with Navigate/Call. On the PC (RTX 4060, large-v3-turbo with CUDA):
  0.2-0.4 s per command; the microphone path works. Open: the steering wheel's voice button
  (`STW_rightTop`, the right scroll wheel tilted left) reaches QtCar but didn't start a command
  in the sandbox; `./tesla voice` starts one.
- Model 3 2023.12.1.1: its recognizer is a gRPC client of Tesla's media server
  (`/tesla.media.api.v1.services.media.Media/Speech`, Ogg Opus 16 kHz from the car's own speech detector; no Google
  URLs). `./tesla start --voice` points it at `voice/speech-grpc.py` on 127.0.0.1:8096 (settings.conf `[speech_rec]
  grpc_server`, `use_ssl=false`), which uses the same end-of-speech detection and whisper.cpp and answers with the
  transcript plus, for English commands it knows ("navigate to", "play", ...), the action. Needs once
  `voice/setup-speech-grpc.sh` (the `h2` package into `voice/work/venv`, no sudo) and the car's message schemas, which
  it carves from the image (as `--media-server` does, into the untracked `mediaserver/work/desc`). The recognizer only
  starts a command while it thinks the car is online: `host-connectivity.py` also tells it directly (port 4280).
  Without it: "connection error". Sandbox-tested (2026-12-22) with a recorded command fed in as the car's microphone:
  transcript on screen, "navigate to San Francisco" opened the navigation search. Real chroot and microphone untested.
- The Model S/X 2026 firmware recognizes commands on Tesla's server (gRPC); not supported
  (`notes/voice-and-calls.md`).

## Bluetooth

`--bluetooth` (`BLUETOOTH=1`): the car's own Bluetooth stack (Broadcom's BSA and Tesla's `btd`
from the firmware) runs on the PC's adapter. On the 2019 Model 3 profile, pairing a phone, the
phone app (contacts, call lists), and media control work; with `--audio` the phone's music plays
through the car's audio.
`BLUETOOTH=auto` turns it on at a start when `BT_ADAPTER` exists (the stick's default).

- Needs: a Bluetooth adapter (`BT_ADAPTER=hci0`), python3. BlueZ (`bluetooth.service`) is
  stopped while it runs and gets the adapter back at `./tesla stop`.
- How: `bluetooth/hci-bridge.py` hands the adapter's raw HCI channel to the firmware's stack as
  if it were its serial Broadcom chip. Details: [`bluetooth/README.md`](../bluetooth/README.md).
- Music: select the Bluetooth source in the Media app ("Phone").
- Logs: `bsa_server.log`, `btd.log`, `qtcar-bluetooth.log`, `bt-bridge.log`, `a2dpbridge.log`.
- Limits: tested with an Intel AX210 and two Android phones. The music connection sometimes
  needs a second attempt (the car reconnects by itself). Calls are untested.
- BSA (`bsa_server`) can terminate itself; its service loop restarts it, and `bt-watch` then
  restarts btd, which otherwise fails every search with `cm_inquiry_start error 5` (Bluetooth
  stays at "Searching"). Both cars; on the Model 3 (Intel adapter, 2026-10-27) a paired Pixel 7a
  connected only after `bt-watch` restarted btd.
- Model S/X 2026.8.3: QtCarBluetooth must run as firmware user `qtbt` to own its D-Bus names.
  Its newer LGIT/BSA stack expects Broadcom vendor setup. On the T480's Intel adapter the
  bridge acknowledges those commands locally, without sending them to Intel hardware. In an
  T480 test, BSA, btd and QtCarBluetooth started, a D-Bus discovery request issued an HCI
  inquiry, and a rooted Pixel 7a paired with both HFP and A2DP. Bluetooth music reached the
  laptop speakers with `--audio`; calls remain untested. BSA can terminate itself on this
  Intel adapter. `bt-watch` detects its replacement and restarts the otherwise stale btd
  connection; a forced BSA restart recovered both phone profiles automatically. The underlying
  BSA termination remains unexplained, so uninterrupted long-term pairing is not confirmed.
  Since the S's car sound runs through its audiod (2026-10-22), Bluetooth music goes through it
  too: audiod asks the escalator stub for `a2dpbridge` and mixes the phone's stream (A2DP input of
  AudioWeaver) with the other sources. Tested 2026-10-27 on the Fedora PC's USB adapter with the
  Pixel 7a: HFP and A2DP connected, QtCar showed the phone's player, the user heard the music.
  `BT_EMULATE_VENDOR_SUCCESS=0` disables the local acknowledgements
  for diagnosis; `BT_TRACE=1` records HCI packets in `bt-bridge.log` (which may include device
  addresses). The bridge does not emulate command-specific Broadcom response data.

## Wi-Fi

`--wifi` (`WIFI=1`, `WIFI_ADAPTER=auto`): the car's own Wi-Fi stack runs on the PC's adapter:
`wpa_supplicant` (D-Bus only) and `connmand` from the firmware, and QtCarConnMan
(`qtcar-connman`), which QtCar's Wi-Fi settings talk to. Networks are found, joined and saved in
QtCar (saved in the image, `/var/lib/connman`); the PC is then online through them.
- While it runs NetworkManager doesn't manage the adapter (`nmcli device set DEV managed no`),
  and the adapter is renamed to `wlan0`: QtCarConnMan only knows that name. `./tesla stop`
  gives both back.
- connmand manages only `wlan0` (`-i wlan0`, `-r`: no DNS proxy; the chroot's resolv.conf gets
  the network's DNS servers). The car's `wifi-power` (GPIOs, PCI device removal) is a stub.
- Limits: wpa_supplicant 2.6 (WPA2, no WPA3). The connection only exists while QtCar runs.
- Logs: `wpa_supplicant.log`, `connman.log`, `qtcar-connman.log`.
- DNS: connmand writes the chroot's resolv.conf with the network's servers; without a network
  it leaves it without one, and the `DNS` servers go in (see DNS).
- Model S/X 2026.8.3: the patch kit lets ConnMan's worker continue when the car-only AppArmor
  hat is unavailable in a desktop chroot. Its broker/worker split remains active. On the T480,
  ConnMan exposed powered Wi-Fi to QtCarConnMan and discovered seven service paths while Ethernet
  kept SSH connected. No network was joined, so authentication, DHCP and DNS are unverified.
- Model 3 2023.12.1.1: the same patch for its connmand (`connman-no-car-apparmor-hat`, one byte: the
  success test after the "changehat" write becomes unconditional; needs `./tesla build-image` once).
  In the sandbox (no adapter) connmand and qtcar-connman start and stay up; joining a network is untested.

## DNS

`DNS=host` (default; `--dns "SERVERS"|host`): the chroot resolves names through this PC's
resolvers. `tools/host-dns.py` (log `dns.log`) writes them into the chroot's resolv.conf (Model 3:
`/var/run/connman/resolv.conf`, S/X: `/etc/resolv.conf`) at the start and checks every 2 s:
when the PC changes networks (Wi-Fi, the modem, a VPN), the chroot follows. The chroot shares the
PC's network, so systemd-resolved's `127.0.0.53` works inside it too. `DNS="1.1.1.1 9.9.9.9"`:
those servers instead.
- Before 2026-10-31 the kit's fixed 8.8.8.8 was used: networks that only let their own DNS
  server through (some home routers, company networks) left QtCar without names (no map, no
  browser) unless the PC ran a VPN. The Model 3's `/startup.sh` only writes 8.8.8.8 when the file
  has no server (older kits wrote it at each QtCar start; the helper puts it back within 2 s).
- Between networks (no server in the PC's resolv.conf) the last servers stay; at the start then
  8.8.8.8. `./tesla check` shows which servers the chroot will get.
- With `--wifi` the car's ConnMan writes the file with the joined network's servers, and without
  a network only its header (`main.conf` has no fallback servers): over the PC's modem QtCar
  then had no names (search, directions, the browser "offline"; cached map tiles and the PC itself
  still worked, a restart helped because older kits' `startup.sh` wrote 8.8.8.8). The helper runs
  with `--fill` then: the `DNS` servers go in only while ConnMan's file has none, and at the start
  (before connmand; a leftover could be an old network's server). Tested against simulated
  ConnMan writes, not yet on a real `--wifi` + modem run.
- glibc 2.22 (the firmware's) only reads resolv.conf when a program starts or calls res_init;
  Qt calls it before its lookups, Chromium watches the file.

## Cellular

`--cellular` (`CELLULAR=0`; `auto`: on when ModemManager has a modem, the stick's default): this
PC's cellular modem appears as the car's LTE. The host connects it, not the firmware:
ModemManager (QMI, MBIM, AT/PPP modems) and NetworkManager, e.g.
`nmcli connection add type gsm ifname '*' con-name cellular gsm.auto-config yes` (the APN from
mobile-broadband-provider-info; or `gsm.apn APN`). The chroot shares the host's network, so
QtCar is online through it like through any other route.
- While the host's default route goes through a modem's interface (its net port, or the
  connected bearer's, e.g. `wwan0` or `ppp0`), `tools/host-connectivity.py --cellular` reads the
  modem with `mmcli` every 15 s and publishes what the car's QtCarConnMan publishes from its own
  modem: `LINK_linkState=cellular` (the status bar's cell icon instead of Wi-Fi),
  `CONN_cellConnected` (without it the icon is crossed out), `CONN_cellSystemMode` (the label:
  LTE, 3G, E; 5G shows as LTE, the UIs have no 5G label), `CONN_cellSignalBars` (0-5, from
  ModemManager's signal quality: 0/1 the dot, 5 all four bars), `CONN_cellOperator`, and on the
  S/X the `CONN_cellNetwork` enum (LTE, 5GNSA, ...). When the route moves to Wi-Fi or Ethernet
  (NetworkManager prefers them), the cell values are withdrawn. Under a VPN (WireGuard, OpenVPN,
  Tailscale: a `wireguard`/`tun` interface on the route) the modem counts if the main table's
  default route, which the tunnel runs over, is the modem's; the log then says "(VPN wg0)".
- Unplugged and plugged in again: the values are withdrawn and come back with the next cycle;
  while the probe fails it runs every 3 s instead of 15 s. Each change of the published values
  is logged ("cellular values: ...").
- Model 3: through QtCar's HTTP data values (:4220), only while online over the modem. Its
  `OPTION_dataPlan` is `Full` already, so QtCar keeps internet on the cellular link.
- Model S/X: through D-Bus like the Wi-Fi presentation (see Offline navigation). CenterDisplay
  gives a cellular link internet only with the car's data plan (Premium Connectivity,
  `OPTION_dataPlan`, `None` here): the bridge sets it to `Full` (QtCar keeps it in
  QtCarSettings.db) and back to the previous value when the modem goes. MediaV2 and
  ChromiumAdapter only look at the Wi-Fi values, so `LINK_wifiState` and `CONN_wifiConnected`
  stay online too; the status bar shows the cell icon.
- The 2023 Model 3 shows the LTE icon only for a few seconds: its status bar keeps it only for a weak
  signal (one bar or less) or a slow network (E, 3G) and hides it otherwise
  (`NetworkStatusBarItem::updateVisibility`). That is the firmware, not a lost connection.
- The 2023 Model 3's service menu (Infotainment > Connectivity, Cell and Modem panels) reads its values through
  QtCarServer, which takes them over from CenterDisplay. `--cellular` also sets `LINK_cellState`,
  `CONN_cellPSState`, `CONN_registrationStatus` (registered/roaming/denied/unknown), `CONN_cellModel`,
  `CONN_IMEIisValid`, `CONN_SIMisValid`, `CONN_cellSimSelection` (1, "Removable") and
  `CONN_cellRoamingDisallowed` from ModemManager (the page shows no IMEI or operator itself). Firmwares
  without these values ignore them. Tested on the laptop with a fake `mmcli`.
- With `--wifi` the car's ConnMan owns the link values; cellular values are then only published
  while the PC is online over the modem (`--cellular-only`). A tester's run (2026-11-01): LTE
  -> Wi-Fi -> LTE switches the icons, but back on LTE QtCar was offline: ConnMan had left the
  chroot without a DNS server (see DNS, `--fill`).
- `./tesla check` lists the modems (`mmcli`). Log: `host-connectivity.log` ("host online over a
  modem: Quectel EM12-G on wwan0: Telekom.de, LTE, signal 4/5 (72 %)").
- Tested (2026-10-31) in the sandbox for both firmwares with a simulated ModemManager (fake
  `mmcli`/`ip`): icon, LTE/3G label, bars, operator, back to Wi-Fi or "no service". Not yet
  with a real modem.
- Why not the car's own stack: the firmware's oFono (1.17) talks to the car's Telit LE940B6 (S/X
  also a Quectel AG525R-GL) over Ethernet (AT commands on 192.168.90.60:50950, data on VLAN 20),
  not USB; its stock USB plugins have no QMI or MBIM, and QtCarConnMan only reads the modem
  `/tesla` with Tesla's `org.ofono.Tesla.Diagnostics` interface.

## TuneIn on the 2023 Model 3

`--media-server` (`MEDIA_SERVER=`): the 2023 firmware shows a streaming service only when Tesla's
media server announces it. `mediaserver/` is a local stand-in (protobuf over HTTP on 127.0.0.1:4567,
schemas carved from the image's own library) that announces TuneIn and answers its pages from TuneIn's
public directory: categories, station lists, search, and playing a station through the firmware's
`qtcar-mediaserver`. Sandbox-tested; not yet in the real chroot. Setup, what it changes and the limits:
[media-server.md](media-server.md).

Apple Music is left out of the 2023 Model 3's source menu (the kit's `no-apple-music` patch): it is a web
app that needs a MusicKit developer token from Tesla's server, which only answers real cars, and the
tokens built into it expired in August 2023, so it only ever showed its loading spinner.

The same server answers two more of the car's requests to the "mothership": Controls -> Upgrades
(`POST /vehicles/<VIN>/payment_url`, then the list it points at) shows "No available upgrades or
subscriptions" instead of "Service Unavailable", and the media search lists Spotify, Slacker, USB and
radio next to TuneIn (the client shows only the sources the server's search answer names; with TuneIn
alone, Spotify's own results were dropped). Spotify's results need a signed-in Spotify (untested here).

## MITM CA

`--mitm-cert FILE` (`MITM_CERT=`): the car trusts this CA certificate during the run, so an
intercepting proxy (mitmproxy) can read its HTTPS traffic. Per run, nothing goes into the image:
a copy of `/etc/ssl/certs` with the CA (OpenSSL, Qt, curl) is bind-mounted over the original, and
the browser's NSS database (`/home/tesla/.pki/nssdb`) is a tmpfs with a database that trusts it
(made with the host's `certutil`). It is also appended to the firmware's pinned Tesla CA anchors
(`/etc/ca.crt`, `/etc/tesla_motors-ca.crt`, `/etc/hermes-eng-ca/*`), so Tesla's own clients accept
a certificate it signs; those calls still do mutual TLS with the car's client certificate (not in
the dump), so you see the attempt and, where the endpoint doesn't require that certificate, the
request. Model 3 tested (curl, OpenSSL, the browser in the sandbox; the pinned append with
`openssl verify`); Model S/X untested. Setup with mitmproxy, the NAT rules for the car's users,
seeing the backend's requests, and the limits: [mitm.md](mitm.md).

## USB music

`--music DIR` (`MUSIC=`): a folder shows up as a USB stick (Media -> USB) and plays with
`--audio`.

- How: the folder is bind-mounted read-only at `/home/tesla/media/usb-music` in the chroot, where
  the kit points QtCar's USB search (`[usb] media_path`). QtCar indexes it like a stick.
- Logs: `qtcar.log` (USBAccess, USBDeviceIndexer), `qtcar-mediaserver.log` (playback).
- Model S/X 2026.8.3: the firmware looks for sticks in `/mnt/media/usb-*` (where its mounterd
  mounts them; `[usb] media_path` doesn't apply), so `./tesla start` mounts the folder at
  `/mnt/media/usb-music`. QtCar indexes it at the start; the Media app's source list has USB
  (songs, artists, albums, folders with their tags) once the car's audio runs (`--audio`), and
  the media server plays the files through the car's audio (the user's run, 2026-10-27). The
  media server's own session bus and gvfs (firmware jobs) aren't needed for this.

## Backup camera

`--camera DEV` (`CAMERA=`): the picture of any V4L2 camera is shown in R (shift into R on the
panel), e.g. a phone through `scrcpy --video-source=camera --v4l2-sink=/dev/video10 --no-video-playback`.
`--camera auto` (`CAMERA=auto`) takes the first webcam at each start: the capture node of a UVC
device whose name doesn't say IR (a laptop's IR camera offers MJPG/YUYV too).

- Needs: `ffmpeg`, `v4l2loopback` with a second device for QtCar (`/dev/video32`, `CAMERA_DEV`):
  `sudo modprobe v4l2loopback devices=2 video_nr=10,32 exclusive_caps=1,1`.
- How: QtCar reads 32-bit BGRX frames from `[bkcam] deviceId` (set at start, with
  `forceFeedGood`, since no camera module reports the feed as good). ffmpeg converts the source
  (any format) into that device. It's off while an arcade game runs (together they overloaded the
  laptop: audible dropouts), like the car's dashcam in game mode.
- Logs: `camera.log` (ffmpeg, and when it was off for a game).
- Limits: the source must deliver frames; ffmpeg retries every 2 s until it does.
- Model S/X 2026.8.3: the desktop image has no physical backup camera deserializer. A checked
  patch makes `CameraDevice::deserializer_ready()` accept the V4L2 loopback source. On the T480,
  `/dev/video2` through ffmpeg reached QtCar in R; the log reported the first valid frame in
  1 ms, and the reverse view showed the webcam image under parking lines. The webcam's covered
  view was red during that test. `reinit-buc` can still log an escalator error without blocking
  capture.
