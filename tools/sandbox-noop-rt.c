/* Sandbox only, never part of the kit or the image: lets audiod and AudioWeaver run in the rootless
 * podman sandbox, where mlockall(MCL_FUTURE) and real-time scheduling are refused ("Cannot start IO
 * pump thread"). Build and install (sandbox/rootfs-m3-2023 is a user-owned copy):
 *   gcc -shared -fPIC -O2 -o sandbox/rootfs-m3-2023/usr/lib/noop_rt.so tools/sandbox-noop-rt.c
 *   echo /usr/lib/noop_rt.so > sandbox/rootfs-m3-2023/etc/ld.so.preload
 * and remove both again before `./tesla check` / build-image on that tree. See notes/session21-2026-12-11.md. */
/* sandbox only: audiod's mlockall(MCL_FUTURE) and real-time scheduling need privileges a rootless container lacks */
int mlockall(int flags) { (void)flags; return 0; }
int pthread_setschedparam(unsigned long t, int p, const void *s) { (void)t; (void)p; (void)s; return 0; }
