#!/usr/bin/env python3
"""Device nodes for QtCar's virtual input devices inside the chroot (run as root by ./tesla start).

QtCar makes an input device through /dev/uinput for each app that reads touches itself
(touch-OwnersManual, touch-ReleaseNotes, touch-Tutorial on the 2023 Model 3), and the app opens it
by name: /dev/input/by-name/<name>, which the car's udev rules create. The kernel puts the node
into the PC's /dev/input; the chroot's /dev/input is a tmpfs of its own (tools/start.sh), so the
app finds nothing ("open /dev/input/by-name/touch-OwnersManual failed with errno 2").

This watches /sys/class/input and, for virtual devices (/sys/devices/virtual/input) whose name QtCar
or the firmware's tools give their devices, makes /dev/input/eventN (root:input 0660, the chroot's
input group) and the by-name link in the chroot; both go again with the device. Nothing else is
touched: the PC's own keyboards, mice and touchscreens never show up in the chroot, and tesla-touch's
device stays bound at /dev/input/touch.

  input-nodes.py CHROOT [--interval S] [--once] [--dry-run]
"""

import argparse
import grp
import os
import re
import signal
import stat
import sys
import time

SYS = "/sys/class/input"
# what QtCar calls the devices it makes for its apps (touch-<App>, <App>-teslakeyboard); a PC device
# never matches and is never virtual anyway. Not game-*: the arcade's own tools make those nodes.
NAMES = re.compile(r"^touch-[A-Za-z0-9_.-]+$|^[A-Za-z0-9_.-]+-teslakeyboard$")


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def chroot_gid(root, group):
    """the group's id in the chroot's /etc/group (not the PC's)"""
    try:
        with open(os.path.join(root, "etc/group")) as f:
            for line in f:
                parts = line.split(":")
                if parts[0] == group and len(parts) > 2:
                    return int(parts[2])
    except (OSError, ValueError):
        pass
    try:
        return grp.getgrnam(group).gr_gid
    except KeyError:
        return 0


def virtual_devices():
    """{eventN: (name, major, minor)} of the virtual input devices with a matching name"""
    found = {}
    try:
        entries = os.listdir(SYS)
    except OSError:
        return found
    for ev in entries:
        if not re.fullmatch(r"event\d+", ev):
            continue
        path = os.path.join(SYS, ev)
        try:
            if "/devices/virtual/" not in os.path.realpath(path):
                continue
            with open(os.path.join(path, "device/name")) as f:
                name = f.read().strip()
            with open(os.path.join(path, "dev")) as f:
                major, minor = (int(x) for x in f.read().strip().split(":"))
        except (OSError, ValueError):
            continue
        if NAMES.match(name):
            found[ev] = (name, major, minor)
    return found


class Nodes:
    def __init__(self, root, dry_run):
        self.dir = os.path.join(root, "dev/input")
        self.by_name = os.path.join(self.dir, "by-name")
        self.gid = chroot_gid(root, "input")
        self.dry_run = dry_run
        self.made = {}          # eventN -> (name, major, minor), what this made
        self.own = set()        # eventN whose node this made (not just the link)

    def add(self, ev, name, major, minor):
        node = os.path.join(self.dir, ev)
        link = os.path.join(self.by_name, name)
        log(f"{name}: {ev} ({major}:{minor}) -> /dev/input/{ev}, /dev/input/by-name/{name}")
        if self.dry_run:
            self.made[ev] = (name, major, minor)
            return
        try:
            os.makedirs(self.by_name, exist_ok=True)
            if not os.path.lexists(node):       # someone else's node for it: leave it, only link
                os.mknod(node, stat.S_IFCHR | 0o660, os.makedev(major, minor))
                self.own.add(ev)
                os.chown(node, 0, self.gid)
                os.chmod(node, 0o660)
            if os.path.lexists(link):
                os.unlink(link)
            os.symlink(f"../{ev}", link)
            self.made[ev] = (name, major, minor)
        except OSError as e:
            log(f"{name}: could not make its node: {e}")

    def remove(self, ev):
        name, _, _ = self.made.pop(ev)
        log(f"{name}: gone, removing /dev/input/{ev}")
        if self.dry_run:
            return
        link = os.path.join(self.by_name, name)
        try:
            if os.path.islink(link) and os.readlink(link) == f"../{ev}":
                os.unlink(link)
            if ev in self.own:
                self.own.discard(ev)
                os.unlink(os.path.join(self.dir, ev))
        except OSError:
            pass

    def sync(self):
        now = virtual_devices()
        for ev in [e for e in self.made if e not in now or now[e] != self.made[e]]:
            self.remove(ev)
        for ev, (name, major, minor) in sorted(now.items()):
            if ev not in self.made:
                self.add(ev, name, major, minor)

    def clear(self):
        for ev in list(self.made):
            self.remove(ev)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", help="the chroot")
    ap.add_argument("--interval", type=float, default=1.0, help="seconds between looks at /sys (default 1)")
    ap.add_argument("--once", action="store_true", help="look once and exit (nodes stay)")
    ap.add_argument("--dry-run", action="store_true", help="only print what would be done")
    args = ap.parse_args()
    if not os.path.isdir(os.path.join(args.root, "dev/input")):
        sys.exit(f"input-nodes: no {args.root}/dev/input")
    nodes = Nodes(args.root, args.dry_run)
    if args.once:
        nodes.sync()
        return
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    log(f"watching {SYS} for QtCar's input devices (chroot input group {nodes.gid})")
    try:
        while True:
            nodes.sync()
            time.sleep(args.interval)
    finally:
        nodes.clear()


if __name__ == "__main__":
    main()
