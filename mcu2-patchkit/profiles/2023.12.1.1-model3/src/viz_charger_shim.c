/* The charger on the 3D car (Model 3, 2023.12.1.1). QtCar's state for the car picture has a charger field
 * (none, wall connector, Supercharger), libApVizGodot and its scene draw them, but this version of QtCar never
 * sets it: UIVizData::load() leaves the constructor's 0. This fills it in after load(), which QtCar calls through
 * the PLT. Offsets: UIVizData::load()/write() of this libQtCarGUI only. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdbool.h>
#include <stddef.h>

#define PLUGGED_IN 0x7a     /* bool: GTW_chargeState > 0 */
#define CHARGER 0x164       /* int: 0 none, 1 wall connector, 2 Supercharger */

extern bool _ZN12VehicleUtils23isSuperchargerConnectedEv(void) __attribute__((weak));

void _ZN9UIVizData4loadEv(unsigned char *self)
{
    static void (*real)(unsigned char *);
    if (!real)
        real = (void (*)(unsigned char *))dlsym(RTLD_NEXT, "_ZN9UIVizData4loadEv");
    if (!real)
        return;
    real(self);
    int charger = 0;
    if (self[PLUGGED_IN])
        charger = _ZN12VehicleUtils23isSuperchargerConnectedEv && _ZN12VehicleUtils23isSuperchargerConnectedEv() ? 2 : 1;
    *(int *)(self + CHARGER) = charger;
}
