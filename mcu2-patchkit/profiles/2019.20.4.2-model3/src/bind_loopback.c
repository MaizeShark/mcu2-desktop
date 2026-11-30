// LD_PRELOAD for AudioWeaver (qtcar-service audioweaver): its tuning/command servers bind
// 0.0.0.0:15001-15009. On the car a firewall keeps them off the network; here the chroot shares
// the PC's network, and anyone on the LAN could send it commands (retune or mute the sound, and
// it has file commands). This turns a bind() to INADDR_ANY into one to 127.0.0.1. Local clients
// (audiod, tools/awe-tune.py) connect to localhost and are unaffected.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <netinet/in.h>
#include <string.h>
#include <sys/socket.h>

// glibc >= 2.34 exports dlsym with a new version the firmware's glibc doesn't have
__asm__(".symver dlsym,dlsym@GLIBC_2.2.5");

typedef int (*bind_fn)(int, const struct sockaddr *, socklen_t);

int bind(int fd, const struct sockaddr *addr, socklen_t len)
{
    static bind_fn real;
    if (!real)
        real = (bind_fn)dlsym(RTLD_NEXT, "bind");
    if (addr && addr->sa_family == AF_INET && len >= sizeof(struct sockaddr_in)) {
        const struct sockaddr_in *in = (const struct sockaddr_in *)addr;
        if (in->sin_addr.s_addr == htonl(INADDR_ANY)) {
            struct sockaddr_in lo;
            memcpy(&lo, in, sizeof(lo));
            lo.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
            return real(fd, (const struct sockaddr *)&lo, sizeof(lo));
        }
    }
    return real(fd, addr, len);
}
