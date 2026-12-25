// LD_PRELOAD shim: start a CEF app without Chromium's sandbox (the 2023 Model 3's owner's manual).
//
// Chromium's sandbox (setuid chrome-sandbox helper, namespaces, seccomp) can't work in the chroot,
// and as root Chromium refuses to start without it ("Running as root without --no-sandbox", exit 1).
// The app builds CEF's command line itself; this wraps cef_initialize() and sets
// cef_settings_t.no_sandbox, which in every CEF version follows the size field (offset 8). Nothing
// else in the settings is touched (their layout changes between versions; the 2019 kit's
// cef_nosandbox.c knows one layout and leaves others alone).
//
// CEF_EXTRA_ARGS="--switch --other=x": Chromium switches appended to CEF's main arguments
// (cef_main_args_t {argc, argv}, the same in every version), e.g. "--enable-logging=stderr --v=0".
//
// tesla-cef-launcher (CEF's child processes) asks the escalator to "enter-cgroup /web-browser-gpu"
// and then looks for that path in /proc/self/cgroup, else exits (the GPU zygote, and with it every
// page, never starts). The chroot shows the PC's cgroups there: in that program this shows it the
// cgroup it asked for. The launcher doesn't load libdl, so the real fopen64 is reached as _IO_fopen.
//
// Build (runs against the firmware's glibc, so no newer symbol versions):
//   gcc -shared -fPIC -O2 -o cef_nosandbox_any.so cef_nosandbox_any.c
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

// glibc >= 2.34 exports dlsym with a new version the firmware's glibc doesn't have
__asm__(".symver dlsym,dlsym@GLIBC_2.2.5");

extern char *program_invocation_short_name;
FILE *_IO_fopen(const char *path, const char *mode);

FILE *fopen64(const char *path, const char *mode)
{
    if (path && strcmp(path, "/proc/self/cgroup") == 0 &&
        strcmp(program_invocation_short_name, "tesla-cef-launcher") == 0) {
        char tmp[64];
        snprintf(tmp, sizeof tmp, "/tmp/.cef-cgroup-%d", (int)getpid());
        FILE *f = _IO_fopen(tmp, "w");
        if (f) {
            fputs("2:freezer:/web-browser-gpu\n1:net_cls:/web-browser-gpu\n", f);
            fclose(f);
            f = _IO_fopen(tmp, mode);
            unlink(tmp);   // the open stream keeps it
            return f;
        }
    }
    return _IO_fopen(path, mode);
}

typedef struct {
    int argc;
    char **argv;
} cef_main_args_t;

typedef int (*cef_initialize_fn)(const void *args, const void *settings, void *app, void *sandbox_info);

int cef_initialize(const void *args, const void *settings, void *app, void *sandbox_info)
{
    static cef_initialize_fn real;
    if (!real)
        real = (cef_initialize_fn)dlsym(RTLD_NEXT, "cef_initialize");
    if (!real) {
        fprintf(stderr, "cef_nosandbox_any: real cef_initialize not found\n");
        return 0;
    }
    unsigned char *s = (unsigned char *)settings;
    if (s && *(size_t *)s >= 12)
        *(int *)(s + 8) = 1;
    static char extra[1024];
    static char *argv[128];
    static cef_main_args_t new_args;
    const cef_main_args_t *margs = args;
    const char *v = getenv("CEF_EXTRA_ARGS");
    if (margs && v && *v) {
        int n = 0;
        for (int i = 0; i < margs->argc && n < 100; i++)
            argv[n++] = margs->argv[i];
        strncpy(extra, v, sizeof extra - 1);
        for (char *p = extra; *p && n < 127;) {
            while (*p == ' ')
                *p++ = 0;
            if (!*p)
                break;
            argv[n++] = p;
            while (*p && *p != ' ')
                p++;
        }
        argv[n] = NULL;
        new_args.argc = n;
        new_args.argv = argv;
        args = &new_args;
    }
    int r = real(args, settings, app, sandbox_info);
    if (getenv("CEF_SHIM_DEBUG"))
        fprintf(stderr, "cef_nosandbox_any: no_sandbox=1, cef_initialize -> %d\n", r);
    return r;
}
