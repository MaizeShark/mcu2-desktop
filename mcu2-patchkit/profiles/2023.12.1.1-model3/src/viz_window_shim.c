/* The 3D car's Godot windows on a desktop (./tesla start --native, Model 3 2023). The car has no window manager:
 * Godot puts its windows above the screen's edge and QtCar shows their picture. A desktop's window manager gives them
 * a title bar and moves them onto the screen. Override-redirect before the window is mapped: it leaves them alone.
 * The picture job's window (apviz-assetgen) would then cover the screen's corner: it goes above the edge as well. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <X11/Xlib.h>

int XMapWindow(Display *dpy, Window w)
{
    static int (*real)(Display *, Window);
    if (!real)
        real = (int (*)(Display *, Window))dlsym(RTLD_NEXT, "XMapWindow");
    XSetWindowAttributes a = { .override_redirect = True };
    XChangeWindowAttributes(dpy, w, CWOverrideRedirect, &a);
    XWindowAttributes g;
    if (XGetWindowAttributes(dpy, w, &g) && g.x + g.width > 0 && g.y + g.height > 0)
        XMoveWindow(dpy, w, 0, -g.height);
    return real ? real(dpy, w) : 0;
}
