/*
 * applaunch: what the infotainment launcher would do at start-up. QNX 8.0, built with qcc.
 * Blackout runs it as the scenario's rules on every recovered disk; exit 0 means the rule holds.
 *
 *   applaunch start                the active version is complete and can be started
 *   applaunch start --require <n>  ... and it is version n
 */
#include "appupdate.h"

int main(int argc, char **argv)
{
    char why[160];
    int require = 0;
    if (argc == 4 && strcmp(argv[1], "start") == 0 && strcmp(argv[2], "--require") == 0)
        require = atoi(argv[3]);
    else if (!(argc == 2 && strcmp(argv[1], "start") == 0)) {
        fprintf(stderr, "usage: applaunch start [--require <version>]\n");
        return 2;
    }

    int active = app_active();
    if (active == -1) {
        printf("FAIL: the active-version pointer is missing or empty; nothing can be started\n");
        return 1;
    }
    if (!app_bundle_complete(active, why, sizeof why)) {
        printf("FAIL: the launcher points at v%d, but %s\n", active, why);
        return 1;
    }
    if (require && active != require) {
        printf("FAIL: would start v%d, expected v%d\n", active, require);
        return 1;
    }
    printf("OK: would start v%d, a complete bundle\n", active);
    return 0;
}
