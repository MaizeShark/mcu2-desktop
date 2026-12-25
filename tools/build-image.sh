# ./tesla build-image (sourced by ./tesla): create or update the patched image.

build_usage() {
    cat <<EOF
${B}./tesla build-image$R0 [options] [-- patch kit options]

Brings the image ($IMAGE) up to date: applies the patch kit (mcu2-patchkit/mcu2_patch.py,
only what's missing) and installs the offline maps built by navigation/build-tiles.sh.

  (no options)     update the image: kit + maps (needs sudo; not while ./tesla start runs)
  --check          only show what an update would change
  --fresh          build a new image from the firmware dump in $DUMP (copy, kit,
                   maps). The old image is kept as $(basename "$IMAGE").old. Settings QtCar
                   stored in the old image (car config, favorites, ...) start over.
  --size SIZE      size of a --fresh image (default: the dump + 2.5 GB, at least 6G); without
                   --fresh it grows the image to SIZE first (e.g. 10G; keeps everything in it)
  --maps REGION    install these maps (navigation/work/tiles-REGION), e.g. US or EU
  --no-maps        leave the maps alone
  --voices FILE    install the navigation voices from this Tesla map package (NAV_VOICES in
                   tesla.conf; NAV_VOICE_LANGS picks languages, e.g. "enu"; default all)
  --profile-picture FILE
                   the driver profile picture in the top bar (PROFILE_PICTURE in tesla.conf; any
                   picture, made round and 40x40; "default" puts the car's own back)
  --sandbox        update $SANDBOX_ROOT instead (no sudo; for ./sandbox.sh)
  -- ...           options for mcu2_patch.py, e.g. -- --skip cef --vin 5YJ3...

What the kit does: mcu2-patchkit/README.md; mcu2_patch.py --list lists every patch.
EOF
}

# tiles_version REGION: the version install-maps.sh gives these tiles
tiles_version() {
    echo "OSM-$1-$(date -r "navigation/work/tiles-$1/valhalla" +%Y%m%d)"
}

# pick_maps ROOT: the region to install, or nothing if the maps are up to date / none are built
pick_maps() {
    local root=$1 have region regions=()
    have=$(cat "$root/opt/navigon/VERSION" 2>/dev/null)
    for d in navigation/work/tiles-*/valhalla; do [ -d "$d" ] && regions+=("$(basename "$(dirname "$d")" | sed 's/^tiles-//')"); done
    if [ -n "$MAPS" ]; then
        [ -d "navigation/work/tiles-$MAPS/valhalla" ] || die "no tiles for $MAPS in navigation/work/tiles-$MAPS (navigation/build-tiles.sh)"
        [ "$(tiles_version "$MAPS")" = "$have" ] || echo "$MAPS"
        return
    fi
    [ ${#regions[@]} -gt 0 ] || return 0
    # the installed region, if newer tiles for it exist
    region=$(sed -n 's/^OSM-\([A-Z]*\)-.*/\1/p' <<<"$have")
    if [ -n "$region" ]; then
        if [ -d "navigation/work/tiles-$region/valhalla" ] && [ "$(tiles_version "$region")" != "$have" ]; then
            echo "$region"
        fi
        return
    fi
    [ ${#regions[@]} = 1 ] && echo "${regions[0]}" && return
    warn "maps for several regions built (${regions[*]}); pick one: --maps REGION" >&2
}

# install_profile_picture ROOT SUDO: PROFILE_PICTURE as the local profile's picture (what the car
# shows without a Tesla account; tools/profile-picture.py), or "default": the car's own back. The
# firmware's picture is kept next to it as .orig.
install_profile_picture() {
    local root=$1 sudo=$2 tmp="" m f ok=0
    step "Profile picture"
    for m in day night; do
        f=$root/usr/tesla/UI/assets/$m/profile/local_profile_pic.png
        [ -f "$f" ] || continue
        if [ "$PROFILE_PICTURE" = default ]; then
            [ -f "$f.orig" ] && $sudo mv -f "$f.orig" "$f" && ok=1
            continue
        fi
        if [ -z "$tmp" ]; then
            tmp=$(mktemp --suffix .png) || return
            python3 tools/profile-picture.py "$PROFILE_PICTURE" "$tmp" || { command rm -f "$tmp"; warn "the profile picture was not installed"; return; }
        fi
        [ -f "$f.orig" ] || $sudo cp -p "$f" "$f.orig"
        $sudo install -m 644 "$tmp" "$f" && ok=1
    done
    [ -n "$tmp" ] && command rm -f "$tmp"
    if [ "$PROFILE_PICTURE" = default ]; then
        info "$( [ $ok = 1 ] && echo "the car's own picture is back" || echo "the car's own picture (unchanged)")"
    elif [ $ok = 1 ]; then
        info "installed: $(basename "$PROFILE_PICTURE")"
    else
        info "this firmware has no local profile picture"
    fi
}

# update_root ROOT SUDO: kit + maps into a mounted rootfs
update_root() {
    local root=$1 sudo=$2 region kit_rc
    step "Patch kit"
    $sudo python3 "$KIT" "$root" -q "${KIT_ARGS[@]}" | sed 's/^/    /'
    kit_rc=${PIPESTATUS[0]}
    # the kit's download/build cache stays the user's (else a later --sandbox can't add to it)
    [ -z "$sudo" ] || sudo chown -R "$(id -u):$(id -g)" "$TESLA_DIR/mcu2-patchkit/payload" 2>/dev/null
    [ "$kit_rc" = 0 ] || die "the patch kit reported errors (above)"
    if [ -n "$NAV_VOICES" ]; then
        step "Navigation voices"
        # shellcheck disable=SC2086
        $sudo navigation/install-voices.sh "$root" "$NAV_VOICES" $NAV_VOICE_LANGS | sed 's/^/    /'
        [ "${PIPESTATUS[0]}" = 0 ] || warn "the voices were not installed (above)"
    fi
    [ -n "$PROFILE_PICTURE" ] && install_profile_picture "$root" "$sudo"
    [ "$MAPS" = none ] && return
    step "Maps"
    if [ "$(profile_info "$root" maps)" != true ]; then
        info "not for this firmware yet (profile $(profile_info "$root" profile))"
        return
    fi
    region=$(pick_maps "$root")
    if [ -n "$region" ]; then
        $sudo navigation/install-maps.sh "$root" "$region" | sed 's/^/    /'
    else
        local have
        have=$(cat "$root/opt/navigon/VERSION" 2>/dev/null)
        info "${have:-no maps installed}${have:+, up to date}$( [ -z "$have" ] && echo '; build some: navigation/README.md')"
    fi
}

check_root() {
    local root=$1 sudo=$2 region have
    step "Patch kit (what an update would change)"
    $sudo python3 "$KIT" "$root" --check -q "${KIT_ARGS[@]}" | sed 's/^/    /'
    [ "$MAPS" = none ] && return
    step "Maps"
    [ "$(profile_info "$root" maps)" = true ] || { info "not for this firmware yet"; return; }
    have=$(cat "$root/opt/navigon/VERSION" 2>/dev/null)
    region=$(pick_maps "$root")
    if [ -n "$region" ]; then
        info "would install $(tiles_version "$region") (installed: ${have:-none})"
    else
        info "${have:-no maps installed}${have:+, up to date}"
    fi
}

# with_image FUNC: mount the image if needed, run FUNC ROOT sudo, unmount again
with_image() {
    local mounted=0 rc
    if ! image_mounted >/dev/null; then
        [ -f "$IMAGE" ] || die "no image at $IMAGE; build one: ./tesla build-image --fresh"
        [ -z "$(image_mounted_elsewhere)" ] ||
            die "$IMAGE is mounted at $(image_mounted_elsewhere | head -1); unmount it first (sudo umount ...)"
        sudo mkdir -p "$CHROOT"
        sudo mount -o loop "$IMAGE" "$CHROOT" || die "couldn't mount $IMAGE"
        mounted=1
    fi
    ( "$@" "$CHROOT" sudo )
    rc=$?
    [ "$mounted" = 1 ] && unmount_image
    return $rc
}

# grow_image SIZE: make the (unmounted) image file bigger and its ext4 with it; never smaller
grow_image() {
    local want have resize e2fsck
    [ -f "$IMAGE" ] || die "no image at $IMAGE; build one: ./tesla build-image --fresh"
    image_mounted >/dev/null && die "the image is mounted at $CHROOT; unmount it first: ./tesla stop (or sudo umount $CHROOT)"
    [ -z "$(image_mounted_elsewhere)" ] || die "$IMAGE is mounted at $(image_mounted_elsewhere | head -1); unmount it first"
    want=$(numfmt --from=iec "${1%B}" 2>/dev/null) || die "--size: not a size: $1 (e.g. 10G)"
    have=$(stat -c %s "$IMAGE")
    if [ "$want" -le "$have" ]; then
        info "the image is $(numfmt --to=iec "$have") already (--size $1 doesn't shrink it)"
        return 0
    fi
    resize=$(PATH=$PATH:/usr/sbin:/sbin command -v resize2fs) && e2fsck=$(PATH=$PATH:/usr/sbin:/sbin command -v e2fsck) ||
        die "resize2fs/e2fsck not found: install e2fsprogs"
    step "Growing the image to $1"
    if [ -w "$IMAGE" ]; then truncate -s "$want" "$IMAGE"; else sudo truncate -s "$want" "$IMAGE"; fi || die "couldn't grow $IMAGE"
    # resize2fs wants a freshly checked filesystem; -p fixes only what is safe to fix
    sudo "$e2fsck" -f -p "$IMAGE" >/dev/null
    [ $? -le 1 ] || die "e2fsck found errors in $IMAGE: run sudo e2fsck -f $IMAGE, then again"
    local out
    out=$(sudo "$resize" "$IMAGE" 2>&1) || { printf '%s\n' "$out" | sed 's/^/    /'; die "resize2fs failed"; }
    info "$(image_free_mb) MB free now"
}

build_fresh() {
    local orig=$DUMP new=$IMAGE.new mnt
    [ -f "$orig/usr/tesla/UI/bin/QtCar" ] || die "no firmware dump in $orig (usr/tesla/UI/bin/QtCar missing)"
    local lost
    lost=$(owners_lost "$orig") &&
        die "the dump in $orig lost the firmware's file owners (extracted without root?): $lost;" \
            "extract it again as root (sudo)"
    image_mounted >/dev/null && die "$CHROOT has an image mounted; unmount it first: sudo umount $CHROOT"
    if [ -e "$IMAGE" ]; then
        say "This builds a new image and renames the current one to $(basename "$IMAGE").old"
        say "(replacing an older .old). QtCar's stored settings start over."
        read -r -p "Continue? [y/N] " a
        case "$a" in y|Y|yes) ;; *) exit 1 ;; esac
    fi
    if [ -z "$SIZE_NEW" ]; then
        # room for the dump, the kit's payload (~1 GB), maps and what QtCar stores (6G: a 3.5 GB dump
        # leaves ~650 MB free); a bigger dump got a full image, and QtCar restarted itself in a loop
        local dump_gb
        dump_gb=$(sudo du -s --block-size=1M "$orig" 2>/dev/null | awk '{print int(($1 + 2560 + 1023) / 1024)}')
        SIZE_NEW=$(( ${dump_gb:-0} > 6 ? dump_gb : 6 ))G
    fi
    step "New image ($SIZE_NEW)"
    command rm -f "$new"
    # Debian keeps mkfs.ext4 in /sbin, which isn't on a normal user's PATH
    local mkfs
    mkfs=$(PATH=$PATH:/usr/sbin:/sbin command -v mkfs.ext4) ||
        die "mkfs.ext4 not found: install e2fsprogs (see docs/setup.md)"
    truncate -s "$SIZE_NEW" "$new" && "$mkfs" -q -F -L mcu2 "$new" || die "mkfs failed"
    mnt=$(mktemp -d)
    sudo mount -o loop "$new" "$mnt" || die "couldn't mount $new"
    trap 'sudo umount "$mnt" 2>/dev/null; rmdir "$mnt"' EXIT
    step "Copying the firmware from ${orig##*/}/"
    sudo cp -a "$orig/." "$mnt/" || die "copy failed"
    ( update_root "$mnt" sudo ) || die "build failed; the old image is untouched ($new is incomplete)"
    sudo umount "$mnt" && rmdir "$mnt"
    trap - EXIT
    [ -e "$IMAGE" ] && mv -f "$IMAGE" "$IMAGE.old"
    mv "$new" "$IMAGE"
    step "Done: $IMAGE"
    [ -e "$IMAGE.old" ] && info "the previous image: $IMAGE.old (delete it when the new one works)"
}

cmd_build_image() {
    local mode=update
    MAPS="" SIZE_NEW="" KIT_ARGS=()
    while [ $# -gt 0 ]; do
        case "$1" in
            --check) mode=check ;;
            --fresh) mode=fresh ;;
            --sandbox) mode=sandbox ;;
            --size) SIZE_NEW=${2:?--size needs a value}; shift ;;
            --maps) MAPS=${2:?--maps needs a region}; shift ;;
            --no-maps) MAPS=none ;;
            --voices) NAV_VOICES=$(realpath "${2:?--voices needs a map package}"); shift ;;
            --profile-picture)
                PROFILE_PICTURE=${2:?--profile-picture needs a picture or "default"}
                [ "$PROFILE_PICTURE" = default ] || PROFILE_PICTURE=$(abspath "$PROFILE_PICTURE" "$CALLER_PWD")
                shift ;;
            --) shift; KIT_ARGS=("$@"); break ;;
            -h|--help) build_usage; return 0 ;;
            *) die "unknown option: $1 (./tesla build-image --help)" ;;
        esac
        shift
    done
    if [ "$mode" != sandbox ] && [ "$mode" != check ]; then
        local pid
        pid=$(running_pid) && die "QtCar runs (pid $pid); stop it first: ./tesla stop"
    fi
    case "$mode" in
        sandbox)
            [ -d "$SANDBOX_ROOT/usr/tesla" ] || die "no sandbox rootfs at $SANDBOX_ROOT (see docs/development.md)"
            podman ps -q 2>/dev/null | grep -q . && warn "podman containers run; the sandbox may see a mix of old and new files"
            update_root "$SANDBOX_ROOT" "" ;;
        check)
            sudo_auth || exit 1
            with_image check_root ;;
        update)
            sudo_auth || exit 1
            [ -z "$(mounts_below)" ] || die "things are mounted inside $CHROOT (an earlier run?): ./tesla stop"
            [ -z "$SIZE_NEW" ] || grow_image "$SIZE_NEW" || exit 1
            with_image update_root || exit 1
            echo
            say "Image up to date. ./tesla check shows the version." ;;
        fresh)
            sudo_auth || exit 1
            build_fresh ;;
    esac
}
