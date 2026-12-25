/* QtCar under a desktop's window manager (./tesla start --native, Model 3 2023). On the car QtCar is the window
 * manager (SystemWindowManager): it selects SubstructureRedirect | SubstructureNotify | PropertyChange on the root
 * window, maps the app windows when they ask for it (MapRequest), and ExternalWindowConnection connects an app
 * window it waits for (the service menu's Chromium, started after QtCar asked for it) from those events; only a
 * connected window gets its touch area. Under another window manager (XFCE) the X server refuses that request
 * (BadAccess): QtCar hears of no window, the service menu never connects, and touches on it go to the map below.
 * Letting QtCar hear of all windows does more harm (it unmaps every override-redirect window as "rogue", treats
 * TRAX as a full-screen app and unmaps itself), so:
 * 1. XSelectInput: with another window manager on the root window, QtCar selects nothing there (as before: the
 *    request failed), without the X error.
 * 2. XNextEvent: tools/game-windows.py takes the service menu's window from the window manager (override-redirect,
 *    root, mapped) and then sends QtCar's window a ClientMessage _MCU2_MAPPED with its id. QtCar gets the
 *    MapRequest it would have had on the car for it instead, then the MapNotify (not override-redirect: QtCar
 *    unmaps those). */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <X11/Xlib.h>

static int other_wm;

int XSelectInput(Display *dpy, Window w, long mask)
{
    static int (*real)(Display *, Window, long);
    if (!real)
        real = (int (*)(Display *, Window, long))dlsym(RTLD_NEXT, "XSelectInput");
    if ((mask & SubstructureRedirectMask) && w == XDefaultRootWindow(dpy)) {
        XWindowAttributes a;
        if (XGetWindowAttributes(dpy, w, &a) && (a.all_event_masks & SubstructureRedirectMask)
            && !(a.your_event_mask & SubstructureRedirectMask)) {
            other_wm = 1;
            fprintf(stderr, "qtcar_wm_shim: another window manager holds the root window: QtCar selects nothing "
                            "there (wanted 0x%lx)\n", mask);
            return 1;
        }
    }
    return real ? real(dpy, w, mask) : 0;
}

int XNextEvent(Display *dpy, XEvent *ev)
{
    static int (*real)(Display *, XEvent *);
    static Atom mapped;
    if (!real)
        real = (int (*)(Display *, XEvent *))dlsym(RTLD_NEXT, "XNextEvent");
    int r = real ? real(dpy, ev) : 0;
    if (!other_wm || ev->type != ClientMessage || ev->xclient.format != 32)
        return r;
    if (!mapped)
        mapped = XInternAtom(dpy, "_MCU2_MAPPED", False);
    if (ev->xclient.message_type != mapped)
        return r;
    Window root = XDefaultRootWindow(dpy), w = (Window)ev->xclient.data.l[0];
    unsigned long serial = ev->xclient.serial;
    XEvent notify = { 0 };
    notify.xmap = (XMapEvent){ .type = MapNotify, .serial = serial, .display = dpy, .event = root, .window = w,
                               .override_redirect = False };
    XPutBackEvent(dpy, &notify);
    ev->xmaprequest = (XMapRequestEvent){ .type = MapRequest, .serial = serial, .display = dpy, .parent = root,
                                          .window = w };
    fprintf(stderr, "qtcar_wm_shim: 0x%lx mapped by game-windows: MapRequest for QtCar\n", w);
    return r;
}
