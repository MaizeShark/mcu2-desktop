// LD_PRELOAD (Model 3 2023) for the service menu's web server (service-ui): it listens for CAN frames on the car's
// broadcast address, 192.168.90.255:1234, and aborts where that network doesn't exist. Here the frames
// go to the loopback broadcast address (vehicle/tesla-can.py), so bind there. Every other bind to
// 0.0.0.0 goes to 127.0.0.1, as bind_loopback.c does for AudioWeaver.
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <netinet/in.h>
#include <string.h>
#include <sys/socket.h>

// glibc >= 2.34 exports dlsym with a new version older firmware's glibc doesn't have
__asm__(".symver dlsym,dlsym@GLIBC_2.2.5");

typedef int (*bind_fn)(int, const struct sockaddr *, socklen_t);

int bind(int fd, const struct sockaddr *addr, socklen_t len)
{
    static bind_fn real;
    if (!real)
        real = (bind_fn)dlsym(RTLD_NEXT, "bind");
    if (addr && addr->sa_family == AF_INET && len >= sizeof(struct sockaddr_in)) {
        struct sockaddr_in in;
        memcpy(&in, addr, sizeof(in));
        if (in.sin_addr.s_addr == inet_addr("192.168.90.255")) {
            // QtCarVehicle and tesla-can.py listen on this port too
            int on = 1;
            setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &on, sizeof(on));
            in.sin_addr.s_addr = inet_addr("127.255.255.255");
        } else if (in.sin_addr.s_addr == htonl(INADDR_ANY)) {
            in.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        }
        return real(fd, (const struct sockaddr *)&in, sizeof(in));
    }
    return real(fd, addr, len);
}
