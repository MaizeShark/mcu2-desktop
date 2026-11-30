# The "Parrot" Bluetooth media/metadata layer: survey (2026-11-11)

Static analysis only (strings + symbols in `QtCarBluetooth`, `libQtCarMediaV2.so`, `btd`,
`libbsa.so`), both firmwares, nothing run or patched. This is how Bluetooth-connected phones
get song metadata and cover art into QtCar, and why Gracenote (see the CAN signal survey in
session notes/chat — `MCU_networkUsageGracenote` is dead, S/X-only telemetry) has nothing to
do with it.

## What "Parrot" is

It's a whole extra QtCar **service**, not just a helper class. `services.cfg`:

```
[Parrot]
ClientIP="192.168.90.100"
Port=4090
DataPort=4091
StartConfig=qtcar-parrot
```

— same loopback-service convention as `QtCarTMServer`, `QtCarVehicle`, etc. (CLAUDE.md's
4160/4220/4030/4190 family). There's no separate `qtcar-parrot` binary anywhere in the dump;
`QtCarBluetooth` itself contains every `Parrot*`/`ParrotManager`/`ParrotImpl`/
`ParrotDataPublisher` symbol, so one process hosts both the `[Bluetooth]` and `[Parrot]`
service endpoints. Generated code, per platform:

- Model 3: `../../../bluetooth/gen/M3/Model3-ICE/Parrot.cpp`
- Model S/X: `../../../bluetooth/gen/SX/ModelS-ICE/Parrot.cpp`

i.e. it's codegen'd from a shared schema for both platforms, same as the CAN/VAPI DataValue
tables. "Parrot" is almost certainly Tesla's own internal name for this layer (not a literal
network protocol spec to look up) — the symbol names read like a bespoke abstraction for "the
currently connected phone's hands-free + media source," built **on top of** the real Bluetooth
daemon:

```
phone  <--BT (HFP/A2DP/AVRCP)-->  BCM4349 (UART)  <--BSA-->  btd  <--?-->  BluetoothManager  <-->  ParrotManager/ParrotImpl
                                                                                                        |
                                                                                                  ParrotDataPublisher
                                                                                                        |
                                                                                            PARROT_* DataValue bus (4090/4091)
                                                                                                        |
                                  libQtCarMediaV2.so (MediaV2::BluetoothSourceController)   CenterDisplayService::getCoverArt
                                                        |                                              |
                                                 GUI (newCoverArtURI/currentPlayableCoverArtChanged, source_bluetooth.png)
```

`ParrotManager::ParrotManager(BluetoothManager*)` takes the lower-level `BluetoothManager` as
a constructor argument — Parrot is the business-logic layer, `BluetoothManager`/`btd` is the
one actually talking to the Broadcom chip. `btd` here has **no** `org.bluez`/`MediaPlayer1`/
`Image1` strings at all — it's Broadcom's own BSA server (matches `bluetooth/hci-bridge.py`'s
existing description of the chip as "the firmware's Broadcom UART"), not stock BlueZ, so this
isn't a BlueZ-D-Bus integration.

## The DataValue fields (`PARROT_*`)

Current track/source state, polled/pushed over the DataValue bus like `VAPI_*`/`LOC_*`:

```
PARROT_currentTitle         PARROT_currentArtist        PARROT_currentAlbum
PARROT_currentGenre         PARROT_currentComposer       PARROT_currentTrackNumber
PARROT_currentDuration      PARROT_currentPosition       PARROT_currentArtwork
PARROT_playerState          PARROT_playerActivity        PARROT_selectedAudioSource
PARROT_desiredAudioSource   PARROT_loopbackGoal          PARROT_loopbackState
PARROT_loopbackAudioActive  PARROT_microphoneMuted       PARROT_phoneRxAudioGain
PARROT_phoneTxAudioGain     PARROT_version               PARROT_reflashed
PARROT_flashCount           PARROT_factoryResetCount
```

`currentTitle/Artist/Album/Genre/TrackNumber/Duration` line up almost exactly with a standard
AVRCP/media-player "Track" metadata set (same shape BlueZ's `MediaPlayer1.Track` dict uses) —
`currentArtwork` is the one field with no AVRCP-core equivalent (cover art needs either AVRCP
1.6's optional BIP image-transfer extension, or a vendor side-channel; nothing in this dump
shows which one `btd`/BSA actually implements — that logic is sealed inside `libbsa.so`/`btd`,
which export no readable protocol strings for it beyond bare `"AVRCP"`/connect-state messages).
So: **where the artwork bytes come from, over the air, is not visible from strings/symbols
alone** — only that by the time it reaches QtCar, it's already sitting in `PARROT_currentArtwork`
for `CenterDisplayService::getCoverArt`/`getCoverArtCompleted` (in `QtCarBluetooth`) and the
media server's `MediaV2::BluetoothSourceController` (in `libQtCarMediaV2.so`) to hand to the
GUI as `newCoverArtURI()` → `currentPlayableCoverArtChanged()`.

Transport controls mirror AVRCP's standard command set 1:1: `playerPlay/Pause/Stop/
NextTrack/PreviousTrack/FastForward/Rewind/SetVolume/SetMute/TogglePause`, plus
`selectAudioSource`/`muteMicrophone` (likely for picking between HFP call audio and A2DP
media when both are active) and a diagnostic `enableLoopback`/`ParrotLoopbackGoal`/
`ParrotLoopbackStatus` trio (self-test audio loopback, probably a factory/cert test mode).
`PARROT_version`/`reflashed`/`flashCount`/`factoryResetCount` read like they're tracking a
component with its own firmware state — consistent with (but not proof of) the Bluetooth
combo chip's profile firmware being a licensed stack rather than something Tesla wrote from
scratch; the name "Parrot" may or may not be a reference to the French automotive-Bluetooth
vendor of that name — nothing in the dump confirms or denies it (no copyright/license string
anywhere names a vendor), so treat that specific link as unconfirmed.

`compatBtdStatusToParrotManager(QString)` is the glue: translates whatever status strings
`btd`/`BluetoothManager` reports into Parrot's own state machine.

## What this means for the earlier cover-art answer

Confirms what was said: no Gracenote, no internet lookup. For Bluetooth, QtCar's own code only
ever *republishes* whatever metadata+artwork the Parrot layer already has (from the BT stack
talking to the phone); for USB it's `USBTagReader`'s embedded-tag extraction with a generic
icon fallback. Both are local-only.

## It really is AVRCP 1.6 Cover Art, correctly gated (decompiled 2026-11-11)

Ghidra decompile of `libbsa.so`'s `lgbt_pm_av_get_image_handle` (the function behind
`CenterDisplayService::getCoverArt`) — resolves the "open question" above. In order:

1. Looks up the connected device's AVRCP record in BSA's own connection table.
2. `if (*(ushort*)(dev+0x12) < 0x106) { ...logs "AVRCP version of the connected remote device
   is too low"...; return 9; }` — hard version gate at **AVRCP 1.6** (`0x0106`) exactly.
3. `if ((dev[0x10] & 0x20) == 0) { ...logs "The cover art feature is not supported by the
   connected remote device"...; return 9; }` — separate gate on a **feature bit**, independent
   of the version check.
4. Only once both pass: `BSA_AvkGetElementAttrCmd` requesting media attribute **ID `8`** —
   AVRCP 1.6's `DefaultCoverArt` attribute — to get an image handle, which then gets pulled over
   OBEX (matches the `BSA_MCE_OBEX_GET_RSP_EVT`/`PUT_RSP_EVT` strings noted above). So: real,
   spec-correct AVRCP 1.6 Cover Art, not a vendor side-channel.

Traced where the two gate fields (`dev+0x10` features, `dev+0x12` version) come from: both are
written verbatim, as a single struct write, inside the `BSA_AVK_RC_OPEN_EVT`/`RC_PEER_OPEN_EVT`
callback handler in `lgbt_pm_av_callback` (`*(short*)(dev+0x10) = event[1]; *(short*)(dev+0x12)
= event[2];`) — i.e. straight from BSA's own AVRCP-connect/SDP handshake with the phone, at
connect time. `hci-bridge.py` has no influence here: it only forwards raw HCI link-layer
packets; this SDP/AVCTP exchange and the two gate values are entirely between BSA (the car's
own software, running in the chroot) and whatever the connecting phone's own AVRCP SDP record
advertises — identical to how it'd behave on real Tesla hardware.

No named constant for the `0x20` feature bit survived in this stripped library (searched for
`AVRC_SUPF`/`BSA_AVK_FEAT`/`SupportedFeatures` strings — nothing), so its exact mapping to the
AVRCP spec's SDP `SupportedFeatures` (attribute `0x0311`) bit layout wasn't confirmed by name.
**Superseded below: this version-gate/feature-bit check never actually runs on this firmware,
because `btd` never calls the function that contains it.**

## Confirmed: `btd` never requests Cover Art at all, for any phone (2026-11-11)

Tested against two real runs that both failed to show Bluetooth cover art (an iPhone XS, then
a Pixel 7a/Android 17 — `logs/20261111-210522`). The Pixel run's `btd.log`: AVRCP connects,
`pm_av_metadata_ind` delivers real title/artist/album text fine ("Enjoy the Silence"/Depeche
Mode), `ParrotManager` picks it up (`trackMetadataChanged`). The only AVRCP error logged is
`pm_av_get_player_list error 9` — AVRCP **Browsing**'s player list, unrelated to cover art.
Nothing about cover art is logged at all — no attempt, no failure.

Decompiled why: `btd`'s dynamic imports from `libbsa.so` are exactly five `lgbt_pm_av_*`
entries — `init`, `deinit`, `command`, `get_player_list`, `get_play_status`.
**`lgbt_pm_av_get_image_handle` (the version+feature-bit-gated cover-art function above) is not
one of them.** Checked whether the generic `lgbt_pm_av_command` could reach it indirectly by
opcode (in case `btd` triggers it that way): decompiled it — it only accepts command codes 0–6
(play/pause/stop/next/prev/fast-forward/rewind, mapped to AV/C passthrough key codes) and calls
a different BSA function, `BSA_AvkRemoteCmd`. There's no path from anything `btd` can send to
`get_image_handle`.

**So: `btd` on this 2019.20.4.2 Model 3 build never requests AVRCP Cover Art, unconditionally —
not gated on the phone's version or feature bits, because that check-and-request code is simply
never reached.** This explains both the iPhone XS and Pixel 7a failures with one cause, and
isn't phone-dependent — a real Model 3 on this exact firmware build would behave identically.
(Earlier revision of this note guessed a phone-side feature-bit gap; that's superseded — the
gate is real code in `libbsa.so`, but dead from `btd`'s side on this firmware.)

## Model S/X genuinely has it — confirmed from a real run, not a wiring gap (2026-11-11)

`logs/20261111-211652` (Model S/X profile, a Pixel 7a/Android 17 connected over Bluetooth, same
kind of test as the Model 3 one above): `qtcar-bluetooth.log` shows real, repeated
`[ParrotManager] INFO coverArtDownloaded /var/run/btd/cover-art_24952fc63c4c_1.jpeg` lines —
actual JPEGs, actually downloaded. So cover art is a real, working feature on the Model S/X
profile here, over classic Bluetooth AVRCP, with a phone doing nothing special.

That filename format (`cover-art_<bdaddr>_<n>.jpeg`) only appears, as a literal string, in
Model S/X's `libbsa.so` — confirming the whole fetch-and-save happens inside the BSA library's
own code, not in any Tesla-authored GUI layer. Checked **why Model 3 can't do the same thing**,
properly this time (`nm -D`, not just import lists):

- Model S/X's `libbsa.so` exports a function Model 3's **completely lacks**:
  `BSA_AvkCacGetImg`/`app_avk_cac_get_img` ("CAC" = Cover Art Client) — the actual AVRCP BIP/OBEX
  image-download call. Model 3's library only has `BSA_AvkGetElementAttrCmd` (gets a handle
  *string*, attribute 8) — there is no function anywhere in Model 3's `libbsa.so` capable of
  turning that handle into image bytes. It's not disabled or unwired, it's simply not present.
- Model S/X's `btd` binary imports `dlsym` and contains the literal strings `cover-art-`/
  `cover-art*`/`*cover-art*` (glob patterns, presumably for finding/cleaning up the saved files).
  Model 3's `btd` has **neither** — no `dlsym` import, no cover-art string of any kind.

**Conclusion, revised from the section above:** this was never a "forgot to call one function"
situation. Tesla's 2019 Model 3 `btd` genuinely never had cover-art support written into it —
no code for it exists in that binary at all, and the AVRCP-side half that does exist
(`lgbt_pm_av_get_image_handle`, gated on AVRCP ≥ 1.6 + a feature bit, detailed above) is vendor
library capability Tesla's Model 3 integration simply never called into. Tesla's later Model S/X
`btd` build has real, additional, deliberately-written glue code for it (`dlsym`-resolving the
BSA functions, managing the downloaded files), backed by a `libbsa.so` build that actually has
the download function. Both pieces are genuinely absent on Model 3's side, not just the call.

**Why no patch attempt**: a real fix needs *both* new integration code in Model 3's `btd` (or an
`LD_PRELOAD` shim reimplementing that glue — this project's established pattern for this kind of
fix) *and* a `libbsa.so` build that actually exports `BSA_AvkCacGetImg`, which Model 3's doesn't.
That means grafting in Model S/X's library capability somehow, with unverified protocol/ABI
compatibility against Model 3's own `bsa_server` (the two platforms' `libbsa.so` builds are
different files entirely — confirmed by SHA-256 — so nothing guarantees their wire protocol to
`bsa_server` matches). Got as far as trying to locate the actual `bsa_server` binary to check
that directly and couldn't: it's **absent from both `mcu2-original/usr/bin/` and
`mcu2s-original/usr/bin/` on this machine** (only present in the already-built
`sandbox/rootfs-s/usr/bin/bsa_server`, root-owned 0700 in that copy) even though the startup
script (`etc/sv/bsa_server/run`) expects it there and real runs clearly use it successfully. Not
resolved here — possibly the same class of issue as the tracked "`./tesla check` notices a dump
extracted without root" item, worth checking against that rather than re-diagnosing from
scratch. Given the real risk of breaking Model 3's already-working Bluetooth (phonebook, HFP,
basic AVRCP) for an unverified payoff, decided not to attempt a binary patch or library graft.
Documenting as a known, explained limitation instead.

## Not done here

- Why `mcu2-original`/`mcu2s-original`'s `usr/bin/` lack `bsa_server` on this machine, while the
  sandbox copies have it — unresolved; see above, likely worth cross-checking against the
  tracked dump/root-extraction issue rather than treating as new.
- No SDP capture from a phone to see what it reports for `SupportedFeatures`/profile version —
  moot now (Model 3's gap is structural, not phone-dependent), but still useful context if the
  library-graft route is ever revisited.
- `kafel/QtCarBluetooth.kafel` (S/X seccomp profile) wasn't reviewed — might hint at what
  syscalls/sockets the process actually uses (e.g. a specific device node) but wasn't checked.
- No disassembly of `BSA_AvkCacGetImg`/the OBEX BIP wire exchange itself (image-properties
  request, handle format, actual GET) — stopped at "the function exists on S/X and doesn't on
  Model 3," didn't trace its internals.
