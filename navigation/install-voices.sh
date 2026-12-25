#!/bin/bash
# Install the navigation voices (spoken turn instructions) from a Tesla map package into a rootfs.
#
#   sudo navigation/install-voices.sh <rootfs> <map package> [LANG ...]
#
# The car's NuanceServer (qtcar-nuanceserver) speaks the guidance offline with Nuance Vocalizer and
# looks for its voices in /opt/navigon/tm/nuance (settings.conf nuance/voice_engine_install_path): the
# car's map partition, which this project fills with OSM tiles instead. Tesla's map packages
# (e.g. NA-2022.28-14046.map, a squashfs) carry them in tm/nuance/: common/ plus one folder per
# language (NA: enu = en-US, frc = fr-CA, spm = es-MX; about 180 MB each). LANG picks folders
# (default: all in the package). The voices are Nuance's: never commit or share them.
#
# Writes /opt/navigon/tm/nuance/VOICES (package and languages), which ./tesla start checks before it
# starts qtcar-nuanceserver. install-maps.sh leaves the folder alone (it replaces two-letter folders).
set -euo pipefail
ROOT=$(realpath "${1:?usage: $0 <rootfs> <map package> [LANG ...]}")
PKG=$(realpath "${2:?usage: $0 <rootfs> <map package> [LANG ...]}")
shift 2
[ -f "$ROOT/usr/tesla/UI/bin/NuanceServer" ] || { echo "$ROOT has no NuanceServer (not an MCU rootfs?)"; exit 1; }
[ -f "$PKG" ] || { echo "no map package at $PKG"; exit 1; }
command -v unsquashfs >/dev/null || { echo "unsquashfs is missing (package squashfs-tools)"; exit 1; }

have=$(unsquashfs -l "$PKG" 2>/dev/null | sed -n 's#^squashfs-root/tm/nuance/\([^/]*\)$#\1#p')
[ -n "$have" ] || { echo "$PKG has no voices (tm/nuance)"; exit 1; }
langs=("$@")
[ ${#langs[@]} -gt 0 ] || mapfile -t langs < <(grep -vx common <<<"$have")
for l in "${langs[@]}"; do
    grep -qx "$l" <<<"$have" || { echo "no voice '$l' in $(basename "$PKG") (has: $(grep -vx common <<<"$have" | tr '\n' ' '))"; exit 1; }
done

DEST=$ROOT/opt/navigon/tm/nuance
STAMP="$(basename "$PKG") ${langs[*]}"
if [ "$(cat "$DEST/VOICES" 2>/dev/null)" = "$STAMP" ]; then
    echo "Voices up to date ($STAMP)"
    exit 0
fi
paths=(tm/nuance/common)
for l in "${langs[@]}"; do paths+=("tm/nuance/$l"); done
tmp=$(mktemp -d "$ROOT/opt/navigon/.voices.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
echo "Installing the voices ${langs[*]} from $(basename "$PKG") to /opt/navigon/tm/nuance"
unsquashfs -q -n -d "$tmp/x" "$PKG" "${paths[@]}" >/dev/null
rm -rf "$DEST"
mkdir -p "$(dirname "$DEST")"
mv "$tmp/x/tm/nuance" "$DEST"
echo "$STAMP" > "$DEST/VOICES"
chmod -R a+rX "$DEST"
[ "$(id -u)" = 0 ] && chown -R 0:0 "$DEST"
echo "Done ($(du -sh "$DEST" | cut -f1)). ./tesla start --audio now starts qtcar-nuanceserver."
