#!/usr/bin/env python3
"""Keep the arcade's game windows away from the desktop's window manager (./tesla start --native).

Also the videos (dog mode, the fireplace and romance mode, HAL 9000, camp mode): tvideo opens a plain
X window where its job says (dog mode at 158,200 on the 2023 Model 3), on top of QtCar; a window
manager places it on its own, often behind QtCar's full-screen window. --videos DIR: the kit's
qtcar-service writes each video window's name and place there (a file per window: "X Y").

Also the 2023 Model 3's own apps (TRAX = TeslaBeats): QtCar looks for their window and moves it into its
app area (TIDK_WINDOW_* in /tmp/games/tidk/<app>/tidk.vars: 0,50 1920x1150); with a window manager
running it doesn't find it ("ExternalWindowConnection: ... not found") and TRAX stayed at its own
1200x1200 in the top left corner. --app NAME=FILE: put the window NAME where FILE says, on top.

Also the service menu's Chromium (ChromiumOdin, 2023 Model 3): QtCar puts it into its app area itself, but
inside xfwm4's frame it never drew (a white area); taken from the window manager like cobalt (--top).

Also QtCar's browser window (made override-redirect with opacity 0 by src/egl_pixmap_shim.c) is
kept above the window manager's windows: the page's touches reach it through X at that place.

On the car there is no window manager. Beach Buggy Racing 2 opens a plain X window "cobalt" and
QtCar moves it over its game area (ExternalAppView, 0,60 1920x1140). MAME's window stays below
QtCar, which shows the game's picture itself and sends the key presses with XTest (they go to the
window with the input focus). On a desktop the window manager frames these windows instead (title
bar, its own placement, the desktop's panel above the game, the focus on QtCar: no keys for MAME).
This watches the X server and takes them back from the window manager: override-redirect,
unmapped, reparented to the root window, mapped again; cobalt at QtCar's place and on top, MAME
below QtCar with the keyboard focus.

  game-windows.py [--top cobalt] [--hidden MAME] [--tidk DIR] [--videos DIR] [--app NAME=FILE]... [--hide-cursor] [-v]   ($DISPLAY, $XAUTHORITY)

--tidk: the folder with QtCar's TIDK_WINDOW_{NAME,LEFT,TOP,WIDTH,HEIGHT} for the game (the
chroot's /tmp/games/cobalt/tidk). QtCar moves the window there once, when the game starts, and the
window manager swallows that; so the window named TIDK_WINDOW_NAME is put there.

--hide-cursor: no mouse cursor while this runs, as on the car. On a desktop it stays visible
(the touchscreen is grabbed by tesla-touch, so X never hides it) and in the arcade it moves:
QtCar turns the steering wheel into mouse motion with XTest for the trackball games.
"""
import argparse, ctypes, ctypes.util, os, sys, time

X = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
Window = ctypes.c_ulong


class XSetWindowAttributes(ctypes.Structure):
    _fields_ = [("background_pixmap", ctypes.c_ulong), ("background_pixel", ctypes.c_ulong),
                ("border_pixmap", ctypes.c_ulong), ("border_pixel", ctypes.c_ulong),
                ("bit_gravity", ctypes.c_int), ("win_gravity", ctypes.c_int), ("backing_store", ctypes.c_int),
                ("backing_planes", ctypes.c_ulong), ("backing_pixel", ctypes.c_ulong),
                ("save_under", ctypes.c_int), ("event_mask", ctypes.c_long),
                ("do_not_propagate_mask", ctypes.c_long), ("override_redirect", ctypes.c_int),
                ("colormap", ctypes.c_ulong), ("cursor", ctypes.c_ulong)]


class XWindowAttributes(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("width", ctypes.c_int), ("height", ctypes.c_int),
                ("border_width", ctypes.c_int), ("depth", ctypes.c_int), ("visual", ctypes.c_void_p),
                ("root", Window), ("class", ctypes.c_int), ("bit_gravity", ctypes.c_int),
                ("win_gravity", ctypes.c_int), ("backing_store", ctypes.c_int),
                ("backing_planes", ctypes.c_ulong), ("backing_pixel", ctypes.c_ulong),
                ("save_under", ctypes.c_int), ("colormap", ctypes.c_ulong), ("map_installed", ctypes.c_int),
                ("map_state", ctypes.c_int), ("all_event_masks", ctypes.c_long),
                ("your_event_mask", ctypes.c_long), ("do_not_propagate_mask", ctypes.c_long),
                ("override_redirect", ctypes.c_int), ("screen", ctypes.c_void_p)]


CWOverrideRedirect = 1 << 9
IsViewable = 2
RevertToParent, CurrentTime = 2, 0
X.XOpenDisplay.restype = ctypes.c_void_p
X.XOpenDisplay.argtypes = [ctypes.c_char_p]
X.XDefaultRootWindow.restype = Window
X.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
X.XQueryTree.argtypes = [ctypes.c_void_p, Window, ctypes.POINTER(Window), ctypes.POINTER(Window),
                         ctypes.POINTER(ctypes.POINTER(Window)), ctypes.POINTER(ctypes.c_uint)]
X.XFetchName.argtypes = [ctypes.c_void_p, Window, ctypes.POINTER(ctypes.c_char_p)]
X.XGetWindowAttributes.argtypes = [ctypes.c_void_p, Window, ctypes.POINTER(XWindowAttributes)]
X.XChangeWindowAttributes.argtypes = [ctypes.c_void_p, Window, ctypes.c_ulong, ctypes.POINTER(XSetWindowAttributes)]
X.XTranslateCoordinates.argtypes = [ctypes.c_void_p, Window, Window, ctypes.c_int, ctypes.c_int,
                                    ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int), ctypes.POINTER(Window)]
X.XReparentWindow.argtypes = [ctypes.c_void_p, Window, Window, ctypes.c_int, ctypes.c_int]
X.XMoveResizeWindow.argtypes = [ctypes.c_void_p, Window, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
X.XInternAtom.restype = ctypes.c_ulong
X.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
X.XGetWindowProperty.argtypes = [ctypes.c_void_p, Window, ctypes.c_ulong, ctypes.c_long, ctypes.c_long, ctypes.c_int,
                                 ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int),
                                 ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
                                 ctypes.POINTER(ctypes.POINTER(ctypes.c_ubyte))]
X.XSendEvent.argtypes = [ctypes.c_void_p, Window, ctypes.c_int, ctypes.c_long, ctypes.c_void_p]
X.XGetInputFocus.argtypes = [ctypes.c_void_p, ctypes.POINTER(Window), ctypes.POINTER(ctypes.c_int)]
X.XSetInputFocus.argtypes = [ctypes.c_void_p, Window, ctypes.c_int, ctypes.c_ulong]
for f in ("XUnmapWindow", "XMapRaised", "XMapWindow", "XRaiseWindow", "XLowerWindow"):
    getattr(X, f).argtypes = [ctypes.c_void_p, Window]
X.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
X.XFree.argtypes = [ctypes.c_void_p]
X.XSetErrorHandler.argtypes = [ctypes.c_void_p]
class XClientMessageEvent(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p), ("window", Window), ("message_type", ctypes.c_ulong),
                ("format", ctypes.c_int), ("data", ctypes.c_long * 5)]


class XEvent(ctypes.Union):
    _fields_ = [("xclient", XClientMessageEvent), ("pad", ctypes.c_long * 24)]


ClientMessage = 33


def tell_qtcar(dpy, root, atom, w):
    """The 2023 Model 3's QtCar connects an app window (the service menu's) when it maps it as the car's window
    manager; under a desktop's that never happens. Its qtcar_wm_shim turns this message into that MapRequest."""
    for q in children(dpy, root)[1]:
        if name(dpy, q) == "QtCar":
            ev = XEvent()
            ev.xclient.type, ev.xclient.window, ev.xclient.message_type, ev.xclient.format = ClientMessage, q, atom, 32
            ev.xclient.data[0] = w
            X.XSendEvent(dpy, q, 0, 0, ctypes.byref(ev))
            return True
    return False


# windows vanish while we look at them: ignore X errors (BadWindow) instead of exiting
ERROR_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda d, e: 0)


def children(dpy, w):
    root, parent, kids, n = Window(), Window(), ctypes.POINTER(Window)(), ctypes.c_uint()
    if not X.XQueryTree(dpy, w, ctypes.byref(root), ctypes.byref(parent), ctypes.byref(kids), ctypes.byref(n)):
        return None, []
    out = [kids[i] for i in range(n.value)]
    if kids:
        X.XFree(kids)
    return parent.value, out


WM_NAME = 39                                   # the predefined atom


def name(dpy, w):
    p = ctypes.c_char_p()
    if X.XFetchName(dpy, w, ctypes.byref(p)) and p.value is not None:
        s = p.value.decode(errors="replace")
        X.XFree(p)
        return s
    # XFetchName only reads a WM_NAME of type STRING; Chromium's is UTF8_STRING (ChromiumOdin)
    typ, fmt, n, left, data = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong(), \
        ctypes.POINTER(ctypes.c_ubyte)()
    if X.XGetWindowProperty(dpy, w, WM_NAME, 0, 256, 0, 0, ctypes.byref(typ), ctypes.byref(fmt), ctypes.byref(n),
                            ctypes.byref(left), ctypes.byref(data)) != 0 or not data:
        return None
    s = bytes(data[:n.value]).decode(errors="replace") if fmt.value == 8 and n.value else None
    X.XFree(data)
    return s


def attrs(dpy, w):
    a = XWindowAttributes()
    return a if X.XGetWindowAttributes(dpy, w, ctypes.byref(a)) else None


def transparent(dpy, w, atom):
    """True if w has _NET_WM_WINDOW_OPACITY 0: QtCar's browser window (src/egl_pixmap_shim.c)."""
    typ, fmt, n, left, data = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong(), \
        ctypes.POINTER(ctypes.c_ubyte)()
    if X.XGetWindowProperty(dpy, w, atom, 0, 1, 0, 0, ctypes.byref(typ), ctypes.byref(fmt), ctypes.byref(n),
                            ctypes.byref(left), ctypes.byref(data)) != 0 or not data:
        return False
    value = ctypes.cast(data, ctypes.POINTER(ctypes.c_ulong))[0] if n.value else None
    X.XFree(data)
    return value == 0


def window_manager(dpy, root, atom):
    """True if a window manager runs (it sets _NET_SUPPORTING_WM_CHECK on the root window)."""
    typ, fmt, n, left, data = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong(), \
        ctypes.POINTER(ctypes.c_ubyte)()
    if X.XGetWindowProperty(dpy, root, atom, 0, 1, 0, 0, ctypes.byref(typ), ctypes.byref(fmt), ctypes.byref(n),
                            ctypes.byref(left), ctypes.byref(data)) != 0:
        return False
    if data:
        X.XFree(data)
    return n.value > 0


def tidk_geometry(d):
    """(name, x, y, width, height) from QtCar's TIDK_WINDOW_* files, or None."""
    try:
        v = {k: open(os.path.join(d, "TIDK_WINDOW_" + k)).read().strip()
             for k in ("NAME", "LEFT", "TOP", "WIDTH", "HEIGHT")}
        return v["NAME"], int(v["LEFT"]), int(v["TOP"]), int(v["WIDTH"]), int(v["HEIGHT"])
    except (OSError, ValueError):
        return None


def app_geometry(path):
    """(x, y, width, height) from a tidk.vars file (TIDK_WINDOW_LEFT=... lines), or None."""
    v = {}
    try:
        for line in open(path):
            k, _, val = line.strip().partition("=")
            v[k] = val
        return tuple(int(v["TIDK_WINDOW_" + k]) for k in ("LEFT", "TOP", "WIDTH", "HEIGHT"))
    except (OSError, KeyError, ValueError):
        return None


def video_places(d):
    """{window name: (x, y)} from qtcar-service's video-windows folder."""
    out = {}
    try:
        for n in os.listdir(d):
            try:
                x, y = open(os.path.join(d, n)).read().split()[:2]
                out[n] = (int(x), int(y))
            except (OSError, ValueError):
                pass
    except OSError:
        pass
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--top", default="cobalt", help="windows that show the game: on top (name prefixes)")
    ap.add_argument("--hidden", default="MAME", help="windows QtCar shows itself: below QtCar, with the "
                    "keyboard focus for QtCar's XTest keys (name prefixes)")
    ap.add_argument("--tidk", metavar="DIR", help="QtCar's TIDK_WINDOW_* files (where the game window goes)")
    ap.add_argument("--videos", metavar="DIR", help="where the video windows go (qtcar-service's files)")
    ap.add_argument("--app", action="append", default=[], metavar="NAME=FILE",
                    help="a window QtCar places itself (its tidk.vars), when a window manager runs")
    ap.add_argument("--adopt", default="", help="windows QtCar has to hear of when they are taken (the 2023 "
                    "Model 3's service menu, ChromiumOdin; needs its qtcar_wm_shim) (names)")
    ap.add_argument("--hide-cursor", action="store_true", help="no mouse cursor while this runs")
    ap.add_argument("-v", action="store_true")
    args = ap.parse_args()
    top_names = tuple(n for n in args.top.split(",") if n)
    hidden_names = tuple(n for n in args.hidden.split(",") if n)
    dpy = X.XOpenDisplay(None)
    if not dpy:
        sys.exit("game-windows: can't open the display")
    root = X.XDefaultRootWindow(dpy)
    opacity = X.XInternAtom(dpy, b"_NET_WM_WINDOW_OPACITY", 0)
    wm_check = X.XInternAtom(dpy, b"_NET_SUPPORTING_WM_CHECK", 0)
    mapped_atom = X.XInternAtom(dpy, b"_MCU2_MAPPED", 0)
    adopt_names = set(n for n in args.adopt.split(",") if n)
    if args.hide_cursor:
        # XFixes: hidden for as long as this client is connected (back when it exits). Needs
        # version 4, negotiated first (else the server refuses the request).
        xf = ctypes.CDLL(ctypes.util.find_library("Xfixes") or "libXfixes.so.3")
        xf.XFixesQueryVersion.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
        xf.XFixesHideCursor.argtypes = [ctypes.c_void_p, Window]
        major, minor = ctypes.c_int(6), ctypes.c_int(0)
        errors = []
        handler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda d, e: errors.append(1) or 0)
        X.XSetErrorHandler(handler)
        if xf.XFixesQueryVersion(dpy, ctypes.byref(major), ctypes.byref(minor)) and major.value >= 4:
            xf.XFixesHideCursor(dpy, root)
            X.XSync(dpy, 0)
        print("game-windows: mouse cursor %s (XFixes %d.%d)" % ("hidden" if major.value >= 4 and not errors
              else "not hidden", major.value, minor.value), file=sys.stderr, flush=True)
    X.XSetErrorHandler(ERROR_HANDLER)
    taken = {}                                 # window -> "top" | "hidden"
    apps = dict(a.split("=", 1) for a in args.app if "=" in a)
    placed = {}                                # app window -> where it was put
    while True:
        videos = video_places(args.videos) if args.videos else {}
        top_level = children(dpy, root)[1]
        # a window manager frame holds the client one or two levels down; a window manager that doesn't
        # frame (a compositor's Xwayland, some tiling ones) leaves it on the root window: a video
        # there is the window manager's too when one runs
        # (xfwm4 has a wrapper in between: frame -> wrapper -> client)
        candidates = [w for frame in top_level for w in children(dpy, frame)[1]]
        candidates += [g for w in candidates for g in children(dpy, w)[1]]
        if videos and window_manager(dpy, root, wm_check):
            candidates += [w for w in top_level if w not in taken and name(dpy, w) in videos]
        for w in candidates:
            n = name(dpy, w)
            kind = "top" if n and (n.startswith(top_names) or n in videos) else \
                "hidden" if n and n.startswith(hidden_names) else None
            if not kind:
                continue
            a = attrs(dpy, w)
            if not a or a.override_redirect or a.map_state != IsViewable:
                continue
            x, y, dummy = ctypes.c_int(), ctypes.c_int(), Window()
            X.XTranslateCoordinates(dpy, w, root, 0, 0, ctypes.byref(x), ctypes.byref(y), ctypes.byref(dummy))
            sa = XSetWindowAttributes(override_redirect=1)
            X.XChangeWindowAttributes(dpy, w, CWOverrideRedirect, ctypes.byref(sa))
            X.XUnmapWindow(dpy, w)
            X.XSync(dpy, 0)
            time.sleep(0.2)                # the window manager drops its frame
            X.XReparentWindow(dpy, w, root, x.value, y.value)
            geo = tidk_geometry(args.tidk) if args.tidk else None
            if geo and geo[0] == n:
                X.XMoveResizeWindow(dpy, w, *geo[1:])
                x.value, y.value = geo[1], geo[2]
            elif n in videos:
                x.value, y.value = videos[n]
                width, height = a.width, a.height
                if (x.value, y.value) == (0, 0):
                    # a full-screen video (fireplace, camp mode): the window manager may have cut it
                    # to its work area (XFCE: minus its panel)
                    r = attrs(dpy, root)
                    width, height = (r.width, r.height) if r else (width, height)
                X.XMoveResizeWindow(dpy, w, x.value, y.value, width, height)
            if kind == "top":
                X.XMapRaised(dpy, w)
            else:                          # as QtCar's MameWindow::lowerX11Window does
                X.XMapWindow(dpy, w)
                X.XLowerWindow(dpy, w)
            X.XSync(dpy, 0)
            taken[w] = kind
            if n in adopt_names:
                X.XSync(dpy, 0)
                told = tell_qtcar(dpy, root, mapped_atom, w)
                print("game-windows: %s (0x%x): %s" % (n, w, "QtCar told" if told else "no QtCar window to tell"),
                      file=sys.stderr, flush=True)
            now = attrs(dpy, w) or a
            print("game-windows: took %s (0x%x) from the window manager, at %d,%d %dx%d, %s"
                  % (n, w, x.value, y.value, now.width, now.height, kind), file=sys.stderr, flush=True)
        stack = children(dpy, root)[1]         # bottom to top
        for w in [w for w in taken if w not in stack]:
            del taken[w]
        for w in stack:
            # on the root window already: taken by an earlier run of this helper, or there is no
            # window manager (Xvfb): only stacking and focus to look after
            n = name(dpy, w)
            # (a video on the root window is where its job put it: left alone, QtCar stacks it)
            if w not in taken and n and n.startswith(top_names + hidden_names):
                taken[w] = "top" if n.startswith(top_names) else "hidden"
            elif w not in taken and not n and transparent(dpy, w, opacity):
                # QtCar's browser window: invisible, but on top, where QtCar's touches land
                taken[w] = "top"
                print("game-windows: 0x%x is the browser's window, kept on top" % w, file=sys.stderr, flush=True)
        if apps and window_manager(dpy, root, wm_check):
            for w in stack:
                n = name(dpy, w)
                a = attrs(dpy, w) if n in apps else None
                if not a or a.map_state != IsViewable:
                    continue
                g = app_geometry(apps[n])
                if g and (a.x, a.y, a.width, a.height) != g:
                    # it sets its own size again (full screen): put it back each time
                    X.XMoveResizeWindow(dpy, w, *g)
                    X.XSync(dpy, 0)
                    if placed.get(w) != g:
                        print("game-windows: %s (0x%x) to %d,%d %dx%d (was %d,%d %dx%d)" % ((n, w) + g + (
                            a.x, a.y, a.width, a.height)), file=sys.stderr, flush=True)
                    placed[w] = g
                taken.setdefault(w, "top")
        for w, kind in taken.items():
            if kind == "top":
                # above the desktop's windows (the window manager raises its own frames, e.g.
                # QtCar's when it gets the focus)
                above = stack[stack.index(w) + 1:]
                if any((attrs(dpy, o) or XWindowAttributes()).map_state == IsViewable
                       and not (attrs(dpy, o) or XWindowAttributes()).override_redirect for o in above):
                    X.XRaiseWindow(dpy, w)
                    X.XSync(dpy, 0)
                    if args.v:
                        print("game-windows: raised 0x%x" % w, file=sys.stderr, flush=True)
            elif (attrs(dpy, w) or XWindowAttributes()).map_state == IsViewable:
                # QtCar sends the game's keys with XTest: they go to the focus window. Without a
                # window manager (the car) that's MAME's; here the window manager gives it to QtCar.
                focus, revert = Window(), ctypes.c_int()
                X.XGetInputFocus(dpy, ctypes.byref(focus), ctypes.byref(revert))
                if focus.value != w:
                    X.XSetInputFocus(dpy, w, RevertToParent, CurrentTime)
                    X.XSync(dpy, 0)
                    if args.v:
                        print("game-windows: focus to 0x%x (was 0x%x)" % (w, focus.value), file=sys.stderr, flush=True)
        time.sleep(0.5)


if __name__ == "__main__":
    main()
