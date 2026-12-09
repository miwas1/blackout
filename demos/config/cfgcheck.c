/*
 * cfgcheck: checks the demo gateway's stored configuration. QNX 8.0, built with qcc.
 * Blackout runs these as the scenario's rules on every recovered disk; exit 0 means the
 * rule holds.
 *
 *   cfgcheck consistent              both files are readable and carry the same version
 *   cfgcheck version-at-least <n>    ... and that version is at least n
 */
#include "config.h"

static int consistent(int at_least)
{
    int net = cfg_version("network.conf"), cred = cfg_version("credentials.conf");
    if (net == -1 || cred == -1) {
        printf("FAIL: %s is missing or unreadable\n", net == -1 ? "network.conf" : "credentials.conf");
        return 1;
    }
    if (net != cred) {
        printf("FAIL: network.conf is version %d but credentials.conf is version %d\n", net, cred);
        return 1;
    }
    if (net < at_least) {
        printf("FAIL: configuration is version %d, expected at least %d\n", net, at_least);
        return 1;
    }
    printf("OK: both files are version %d\n", net);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "consistent") == 0)
        return consistent(0);
    if (argc == 3 && strcmp(argv[1], "version-at-least") == 0)
        return consistent(atoi(argv[2]));
    fprintf(stderr, "usage: cfgcheck consistent | version-at-least <n>\n");
    return 2;
}
