"""Kit profile: Model 3 MCU2, firmware 2023.12.1.1 (the tables mcu2_patch.py applies).

A newer Buildroot system (glibc 2.34) than the 2019 Model 3's, like the S/X firmware, with the
Model 3's UI and ports. Loaded by mcu2_patch.py, which provides: KIT, PROFILE_DIR, TESLA_UID,
shared_src(name). Every table is optional.
"""
import os

# shares the escalator stub with the 2026 S/X profile (its files also go into the kit version)
BASE_DIR = os.path.join(os.path.dirname(PROFILE_DIR), '2026.8.3-models')

# ---------------------------------------------------------------------------
# Binary patches
# ---------------------------------------------------------------------------
BINARIES = [
    {
        'path': 'usr/sbin/connmand',
        'sha1_orig': '479f10f852b25851061b9c7e5b17258283a4ef1a',
        'patches': [
            # Same as the S/X firmware's (profiles/2026.8.3-models): the car's connmand writes
            # "changehat" to /proc/self/attr/current. A desktop chroot has no matching AppArmor hat,
            # the write fails and ConnMan exits before it can expose Wi-Fi. In this build .text is at
            # its file offset; the function (0x923db) compares the write's return value with 0x21
            # and calls the fatal-error routine otherwise: always take the success branch (je -> jmp).
            ('connman-no-car-apparmor-hat', 'wifi', 0x9256b,
             '742e', 'eb2e',
             'continue when the car-specific AppArmor hat cannot be entered'),
        ],
    },
    {
        'path': 'usr/tesla/UI/bin/QtCar',
        'sha1_orig': 'f4a8e53b19b98995ef1dee8b2371fa6b516fea2a',
        'patches': [
            # Apple Music is a web app (opt/media-webapp) that needs a MusicKit developer token from
            # Tesla's car-only server (mothership:9002/vehicles/apple_music/developer_token); the tokens
            # built into it expired 2023-08-06 ("Initialized with an expired token"), so the source loads
            # forever. VehicleUtils::appleMusicAllowed() -> return 0, and MediaMasterSourceController::
            # createSources() leaves the source out. The executable's own copy (0x52f590, file offset =
            # address) is the one in use; libQtCarGUI's (0x2552ee0) is shadowed by it.
            ('no-apple-music', 'media', 0x52f590,
             '555348', '31c0c3',
             'leave Apple Music out of the media sources (its developer token only comes from a car)'),
        ],
    },
    {
        'path': 'usr/tesla/UI/standalone_apps/TeslaBeats/TeslaBeats',
        'sha1_orig': 'f846423a020a2dca7194acd0166aa8324d69444d',
        'patches': [
            # TRAX reads the touchscreen itself: "evdev:/dev/input/touch" + ",offsetX:%d,offsetY:%d" (its own
            # fields, 0 here), no range: the car panel's raw units. Our touchscreen reports screen coordinates,
            # and QtCar shows the game window below its 50 px status bar (TIDK_WINDOW_TOP): the format becomes
            # ",autorange,offsetY:50" (no conversion; the arguments go unused). A bare word before it would be
            # taken for the device path. Sandbox: the BPM buttons react where they are drawn.
            ('trax-touch-autorange', 'games', 0x1173dd6,
             '2c6f6666736574583a25642c6f6666736574593a256400', '2c6175746f72616e67652c6f6666736574593a35300000',
             'TRAX reads the touchscreen in screen coordinates, as QtCar does'),
            # Its touch handler drops a touch with x >= a width it keeps (1200: TouchDevice "invalid touch
            # (1720,822)") although it lays itself out over QtCar's whole app area (1920 wide): only the left
            # two thirds took touches (the user's laptop, XFCE, 2026-12-23). The x check (comisd 0xa0(%rdi);
            # jae) becomes a nop; x > 0, y > 0 and the y check stay.
            ('trax-touch-full-width', 'games', 0x76d9bf,
             '0f83cb000000', '660f1f440000',
             'TRAX takes touches over its whole width, not only the left 1200 pixels'),
        ],
    },
]

# ---------------------------------------------------------------------------
# Files the kit adds (sources.toml; cached in payload/2023.12.1.1-model3/): (group, path, mode, sha1)
# ---------------------------------------------------------------------------
# Mesa 20.3.5 with llvmpipe and LLVM 11 (Debian 11): the firmware's own Mesa 19.0.6 only has i965,
# nothing that draws without Intel hardware. In its own folder next to the firmware's.
PAYLOAD_FILES = [
    ('mesa', 'opt/mesa/lib/dri/i965_dri.so', 0o644, 'b58633b980d3e7fa1b7a11c14394e9b575ddf78c'),
    ('mesa', 'opt/mesa/lib/dri/swrast_dri.so', 0o644, '5fdfb0cf2599d38f0113d6cab847ec56bf82d7e9'),
    ('mesa', 'opt/mesa/lib/libEGL.so.1', 0o644, 'd75eb564d7a0c8647a68a3a092dae11d9cdfb2eb'),
    ('mesa', 'opt/mesa/lib/libEGL_mesa.so.0', 0o644, '1aef95d793377ba3b0565cb4b7ea4ab2dd2c8e4e'),
    ('mesa', 'opt/mesa/lib/libGL.so.1', 0o644, 'c1ae8e2833fb8e1fefe7c29e94350319c52dfca1'),
    ('mesa', 'opt/mesa/lib/libGLESv2.so.2', 0o644, '974f20ae2cc9a16d8b09e36e6da3ccf43c58679f'),
    ('mesa', 'opt/mesa/lib/libGLX.so.0', 0o644, '6018804e7918fd334ecd9137f5a6d8e8aa58965e'),
    ('mesa', 'opt/mesa/lib/libGLX_mesa.so.0', 0o644, '78a5881ac996db32b42237b2f4888fe962a4be24'),
    ('mesa', 'opt/mesa/lib/libGLdispatch.so.0', 0o644, '8cf28716031ac6bb69e4013b01dcadf619589a05'),
    ('mesa', 'opt/mesa/lib/libLLVM-11.so.1', 0o644, 'bcc70cc5849dd8a623cfc6a7539be6edbeb547eb'),
    ('mesa', 'opt/mesa/lib/libbsd.so.0', 0o644, '552bccfd2fcc754b8e99bc96139487be32a46fae'),
    ('mesa', 'opt/mesa/lib/libdrm_amdgpu.so.1', 0o644, '5721a8ccf5208e51cd0a8cdd5e34753f2d64558c'),
    ('mesa', 'opt/mesa/lib/libdrm_nouveau.so.2', 0o644, '624a778f52b963eb504e2d0bde310eaa6688412c'),
    ('mesa', 'opt/mesa/lib/libdrm_radeon.so.1', 0o644, 'a40039b361a8badecadb168a626025cda54296be'),
    ('mesa', 'opt/mesa/lib/libedit.so.2', 0o644, '0a314040f5dab8f7de474ba5b265c7e0bc7c75de'),
    ('mesa', 'opt/mesa/lib/libelf.so.1', 0o644, '854d55a979d70e0c1d3dd75b95366c59418f952f'),
    ('mesa', 'opt/mesa/lib/libffi.so.7', 0o644, '316a940002f53cfa6e965f16b57c4ae7d253cdd2'),
    ('mesa', 'opt/mesa/lib/libgbm.so.1', 0o644, '357f4a65aedd2ac3056c5543ae40fa778492fb3e'),
    ('mesa', 'opt/mesa/lib/libglapi.so.0', 0o644, '640b6355b53c7118fa09e99b34783cec09fe70b5'),
    ('mesa', 'opt/mesa/lib/libmd.so.0', 0o644, '89003f12abaae82339f633f26ff2a57b9922e48f'),
    ('mesa', 'opt/mesa/lib/libsensors.so.5', 0o644, 'b348afcbd5aecb7e6047ca9d1ea41c408f646422'),
    ('mesa', 'opt/mesa/lib/libtinfo.so.6', 0o644, '53cd388b174f9774430a2701d1cedc8e59284ac9'),
    ('mesa', 'opt/mesa/lib/libwayland-client.so.0', 0o644, 'e478e1a50a6c5754d8f305618e6c04ed18dc8061'),
    ('mesa', 'opt/mesa/lib/libwayland-server.so.0', 0o644, '1be6577cac9a760a36ac8b2476c7431054cb1fb3'),
    ('mesa', 'opt/mesa/lib/libz3.so.4', 0o644, '0a591749e44a14713732d40a445abd7e433d396d'),
    ('mesa', 'opt/mesa/lib/libzstd.so.1', 0o644, 'a5826880db6f1b81558c9ba463b2cebee80d76eb'),
    # answers QtCar's escalator requests from a fixed table (../2026.8.3-models/src/escalator-stub.c);
    # the car's /usr/bin/escalator is never started
    ('system', 'usr/local/bin/escalator-stub', 0o755, '-'),
    # QtCar shows apviz (the car picture) and the media apps by importing their X pixmaps as EGL
    # images, which llvmpipe on Xvfb can't: the shim copies them (../2026.8.3-models/src)
    ('system', 'usr/lib/egl_media_pixmap_shim.so', 0o755, '-'),
    # the charging cable / Supercharger on the 3D car: drawn by apviz, but this QtCar never says which
    ('system', 'usr/lib/viz_charger_shim.so', 0o755, '-'),
    # its Godot windows out of a desktop window manager's hands
    ('system', 'usr/lib/viz_window_shim.so', 0o755, '-'),
    # QtCar's window-manager request on the root window, under a desktop's window manager (service menu)
    ('system', 'usr/lib/qtcar_wm_shim.so', 0o755, '-'),
    # the owner's manual (its own CEF app) without Chromium's sandbox, which can't work in the chroot
    ('system', 'usr/lib/cef_nosandbox_any.so', 0o755, '-'),
    # the service menu's page server (service-ui) on the chroot's network
    ('system', 'usr/lib/bind_car_net.so', 0o755, '-'),
    # keeps AudioWeaver's command servers (0.0.0.0:15001-15009) on loopback, as on 2019: the chroot
    # shares the PC's network. Preloaded by qtcar-service for AudioWeaver only.
    ('audio', 'usr/lib/bind_loopback.so', 0o755, '-'),
    # The firmware's chrome_crashpad_handler is a no-op and Chromium 110 traps when its handshake
    # closes (as on the S/X): Debian 11's of the same version, with the two libraries it needs
    ('media', 'usr/lib/tesla-chromium/chrome_crashpad_handler', 0o755, '8efe576936363c900aab383a81a97e8abbded5a2'),
    ('media', 'usr/lib/tesla-chromium/libjsoncpp.so.24', 0o644, '59416e3db63a21e8fb7234132598c5adb4bf3a82'),
    ('media', 'usr/lib/tesla-chromium/libdouble-conversion.so.3', 0o644, '062d5bb1721d88ca58e31c31abaf2a04c71ceae3'),
]

# the DRI driver names Mesa 20.3's Gallium megadriver answers to
SYMLINKS = [('mesa', f'opt/mesa/lib/dri/{n}_dri.so', 'swrast_dri.so')
            for n in ('kms_swrast', 'iris', 'radeonsi', 'r600', 'r300', 'nouveau', 'virtio_gpu', 'vmwgfx', 'zink')]
# the services' syslog: ./tesla start listens at the chroot's /tmp/log (tools/syslog-sink.py)
SYMLINKS += [('system', 'dev/log', '../tmp/log')]

MESA_ENV = '''# mcu2-patchkit: the kit's Mesa (Debian 11, 20.3.5 with llvmpipe) for QtCar.
# Sourced by startup.sh and sandbox.sh; software rendering also needs LIBGL_ALWAYS_SOFTWARE=1.
export LD_LIBRARY_PATH=/opt/mesa/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
export LIBGL_DRIVERS_PATH=/opt/mesa/lib/dri
export __EGL_VENDOR_LIBRARY_FILENAMES=/opt/mesa/egl_vendor.d/50_mesa.json
'''

EGL_VENDOR = '''{
    "file_format_version" : "1.0.0",
    "ICD" : {
        "library_path" : "/opt/mesa/lib/libEGL_mesa.so.0"
    }
}
'''

# ./tesla start runs this in the chroot as root, in QtCar's restart loop. chpst (runit) instead of su:
# the users' shell is /bin/false. The group handling is the S/X profile's (dvshm first).
STARTUP_SH = r'''#!/bin/sh
# /startup.sh (mcu2-patchkit, profile 2023.12.1.1-model3), run by ./tesla start as root in the chroot.
#   QTCAR_DISPLAY    X display
#   QTCAR_XAUTHORITY X cookie file (native screen)
#   QTCAR_SIZE       QtCar's size (the car: 1920x1200)
#   QTCAR_ARGS       more QtCar options
#   QTCAR_GL         software (the kit's llvmpipe) or hardware; QTCAR_GL_DRIVER: i965/iris
export PATH=/bin:/usr/bin:/sbin:/usr/sbin:/usr/local/bin
. /etc/tesla.env
export LD_LIBRARY_PATH=/usr/tesla/UI/lib:/usr/lib:/lib:/usr/lib/engines-3
export LC_ALL=C LANG=C LANGUAGE=C QT_X11_NO_MITSHM=1 QT_NO_GLIB=1
export DISPLAY=${QTCAR_DISPLAY:-:1} XAUTHORITY=${QTCAR_XAUTHORITY:-/root/.Xauthority}

if [ "$QTCAR_GL" = hardware ]; then
    case "$QTCAR_GL_DRIVER" in
        ""|i965) ;;     # Intel: the firmware's Mesa (19.0.6, i965)
        *) . /opt/mesa/env.sh; export MESA_LOADER_DRIVER_OVERRIDE=$QTCAR_GL_DRIVER ;;
    esac
else
    . /opt/mesa/env.sh
    export LIBGL_ALWAYS_SOFTWARE=1
fi

# what the car's qtcar-startup job prepares: the services' data value sockets (/tmp/dvaccess)
mkdir -p /home/tesla/.Tesla/car /home/tesla/.Tesla/cache /home/tesla/.Tesla/data /home/tesla/.Tesla/tmp
chown -h tesla:tesla /home/tesla /home/tesla/.Tesla /home/tesla/.Tesla/car /home/tesla/.Tesla/cache \
    /home/tesla/.Tesla/data /home/tesla/.Tesla/tmp
mkdir -p /tmp/dvaccess /tmp/dbus_dvaccess /var/run/cdtickwatchdog /var/run/uptime
chmod 770 /tmp/dvaccess /tmp/dbus_dvaccess
chown -h tesla:dvaccess /tmp/dvaccess

# user:group:its supplementary groups (as minijail on the car; chpst -u user sets none). dvshm as
# primary group: the shared memory data values (DVSM_*) are SysV objects of mode 660.
with_groups() {
    awk -F: -v u="$1" '
        {n = split($4, m, ","); for (i = 1; i <= n; i++) if (m[i] == u) g[++k] = $1}
        END {p = u; for (i = 1; i <= k; i++) if (g[i] == "dvshm") p = "dvshm"
             printf "%s:%s", u, p; if (p != u) printf ":%s", u
             for (i = 1; i <= k; i++) if (g[i] != p) printf ":%s", g[i]}' /etc/group
}

# QtCar writes the Chromium instances' policies (Theater's URL), the touch rectangles of their
# windows and the games' settings there; the car's runit setup makes them
for p in chromium chromium-app chromium-fullscreen; do mkdir -p /run/chromium/policies/$p; done
mkdir -p /opt/games/run/tidk/chromium-fullscreen /opt/games/run/i2v
chown tesla:input-to-virtual /opt/games/run/tidk /opt/games/run/i2v && chmod 2775 /opt/games/run/tidk /opt/games/run/i2v
chown tesla:tesla /run/chromium/policies/chromium /run/chromium/policies/chromium-app \
    /run/chromium/policies/chromium-fullscreen /opt/games/run/tidk/chromium-fullscreen

cd /usr/tesla/UI/bin || exit 1
export HOME=/home/tesla
[ "$QTCAR_GL" = hardware ] && export EGL_MEDIA_PIXMAP_FORCE=1
export LD_PRELOAD=/usr/lib/egl_media_pixmap_shim.so:/usr/lib/viz_charger_shim.so:/usr/lib/qtcar_wm_shim.so${LD_PRELOAD:+:$LD_PRELOAD}
exec chpst -u "$(with_groups tesla)" ./QtCar -graphicssystem raster --cid --size ${QTCAR_SIZE:-1920x1200} \
    --touch evdev,autorange $QTCAR_ARGS
'''

# (group, path, content, mode[, owner uid])
TEXT_FILES = [
    ('mesa', 'opt/mesa/env.sh', MESA_ENV, 0o644),
    ('mesa', 'opt/mesa/egl_vendor.d/50_mesa.json', EGL_VENDOR, 0o644),
    ('system', 'startup.sh', STARTUP_SH, 0o755),
    # the car's resolver is its own dnsmasq on 127.0.0.1; the chroot shares the host's network
    ('system', 'etc/resolv.conf', 'nameserver 8.8.8.8\n', 0o644),
    # the firmware's services (qtcar-vehicle, ...) the way their runit jobs run them, see ../../src
    ('system', 'usr/local/bin/qtcar-service', shared_src('qtcar-service.sh'), 0o755),
    # the browser and web apps' Chromium instances, as for the S/X (qtcar-service runs them with it)
    ('media', 'usr/local/bin/tesla-media-service',
     open(BASE_DIR + '/src/media-services.sh').read(), 0o755),
    # no runit in the chroot: "sv start ..." from the escalator etc. goes to qtcar-service
    ('system', 'sbin/sv', shared_src('sv-wrapper.sh'), 0o755),
]

# (path, owner uid or None): directories QtCar writes to, mount points of ./tesla start
DIRECTORIES = [
    ('home/tesla/.Tesla/car', TESLA_UID),
    ('home/tesla/.Tesla/data', TESLA_UID),
    ('dev/input', None),
    ('dev/shm', None),
    ('sys/fs/cgroup/net_cls', None),
    ('var/lock', None),
]

# Car config keys the kit sets in settings.conf (merged: other keys stay)
SETTINGS_KEYS = {
    'General': {'VAPI_carType': '3'},
    # QtCar's display state machine switches the screen off without the car's data; off, always on
    'display_state': {'enable_display_state_manager': 'false'},
    # a PC's kernel gives no AppArmor label for the services' data value sockets (SO_PEERSEC)
    'service_data_listener': {'sec_prof_check': 'false'},
    # audio-type asks the gateway (gw-diag), which isn't there, and then says "premium"
    'audiod': {'audio_type': 'base'},
    # Spotify in the source menu: MediaSourceConfiguration::isSpotifyEnabled() wants
    # FEATURE_streamingRadioEnabled, which Tesla's server switches on (feature_configuration), and
    # there is no server here. 1 = always on (the default 2 = depends on country and that flag).
    'spotify': {'enable': '1'},
    # WifiManager::gearChanged() switches the car's Wi-Fi off in any gear but P. A phone sending its
    # position over Wi-Fi moves the car out of P, and the Wi-Fi it comes over goes down (the phone is lost,
    # the car parks, Wi-Fi comes back, every 15 s). "Leaving WiFi on while driving as configured".
    'wifi': {'on_while_driving': 'true'},
    # no key fob or phone key here: VAPI_activeKeySHA1 is all zeros, and QtCar offers to link this "Unknown key"
    # to a profile ("... will automatically select <profile>") on every profile change. A key in this list counts
    # as declined (ProfileSuggestionCard::updateVisibility); the suggestions off as well.
    'gui': {'rejected_profile_suggestion_keys_list': '00000000', 'clear_rejected_keys_on_startup': 'false',
            'enable_profile_linking_suggestions': 'false'},
}
SETTINGS_FILES = [('home/tesla/.Tesla/car/settings.conf', TESLA_UID)]

# No "model3" sound card on a PC: ./tesla start loads snd-aloop as card "model3". The car's PCM
# devices 0 (base amp) and 2 (A2B), device = $DEVICE in the firmware's auc, become subdevices of
# loopback device 0, and ./tesla start plays what lands there from loopback device 1 on the host.
ASOUND_MARK = '# --- mcu2-patchkit: sound card on a PC ---'
ASOUND_BLOCK = ASOUND_MARK + '''
pcm.!auc {
        @args [ DEVICE CHANNELS ]
        @args.DEVICE.type integer
        @args.CHANNELS.type integer

        type hw
        # AudioWeaver runs with AWE_NO_CARD (qtcar-service): it must not open the card, audiod does
        card { @func getenv vars [ AWE_NO_CARD ] default model3 }
        device 0
        subdevice $DEVICE
        rate 48000
        channels $CHANNELS
}
# AudioWeaver opens the eCall channels at 48 kHz (AWE_CmdLine.ini), but awe_tplug8 is 8 kHz:
# "can't set sample rate requested=48000 got=8000", and AWE exits (100). Resample.
pcm.!awe_in_ecallrx { type plug slave.pcm "awe_tplug8:ecallrx,1" }
pcm.!awe_out_ecalltx { type plug slave.pcm "awe_tplug8:ecalltx,1" }
# --- end mcu2-patchkit ---
'''

# AudioWeaver only (qtcar-service sets ALSA_CONFIG_PATH and AWE_NO_CARD). On the car it runs
# without /dev/snd, so audiod (which feeds it) owns the sound card; the card name in ASOUND_BLOCK comes from
# AWE_NO_CARD for it. Not a second `pcm.!auc` here: ALSA loads /etc/asound.conf after this file and
# merges the firmware's `card model3` (a string) into it ("card is not a string": no ALSA config at all).
ASOUND_AWE = '# mcu2-patchkit: AudioWeaver only, see ASOUND_BLOCK (AWE_NO_CARD)\n'

# chpst, not su: the passwd stays the firmware's
TESLA_SHELL = False

GROUPS = {
    'media': 'the Browser and web apps (Tesla\'s Chromium instances) without minijail and runit',
    'audio': "asound.conf: the car's sound card on a snd-aloop card; AudioWeaver's command ports on loopback",
    'mesa': 'Mesa 20.3.5 with llvmpipe + glvnd + LLVM 11 (Debian 11) in /opt/mesa',
    'system': '/startup.sh, settings.conf, directories, DNS, /dev/log, the escalator stub',
    'wifi': 'ConnMan without the car-specific AppArmor hat',
    'games': "Toybox apps that read the touchscreen themselves (TRAX): screen coordinates, as QtCar's",
}

GLIBC = (2, 34)

BUILDABLE = {
    'usr/local/bin/escalator-stub': ('../2026.8.3-models/src/escalator-stub.c', ['-O2', '-Wall', '-DAPVIZ']),
    'usr/lib/bind_loopback.so': ('../2019.20.4.2-model3/src/bind_loopback.c', ['-shared', '-fPIC', '-O2']),
    'usr/lib/viz_charger_shim.so': ('src/viz_charger_shim.c', ['-shared', '-fPIC', '-O2']),
    'usr/lib/bind_car_net.so': ('src/bind_car_net.c', ['-shared', '-fPIC', '-O2']),
    'usr/lib/viz_window_shim.so': ('src/viz_window_shim.c', ['-shared', '-fPIC', '-O2']),
    'usr/lib/qtcar_wm_shim.so': ('src/qtcar_wm_shim.c', ['-shared', '-fPIC', '-O2']),
    'usr/lib/cef_nosandbox_any.so': ('src/cef_nosandbox_any.c', ['-shared', '-fPIC', '-O2']),
    'usr/lib/egl_media_pixmap_shim.so': ('../2026.8.3-models/src/egl_media_pixmap_shim.c', ['-shared', '-fPIC', '-O2']),
}
