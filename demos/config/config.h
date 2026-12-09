/*
 * config.h: on-disk configuration of the demo field gateway, shared by cfgupd and cfgcheck.
 *
 * The gateway keeps two files in a directory on its fs-qnx6 data filesystem (CFG_DIR,
 * default /cfg):
 *
 *   network.conf       version=<n>, the access point and the server to dial
 *   credentials.conf   version=<n>, the key that server expects
 *
 * The two belong together. A gateway that comes back from a power cut with the new server
 * address and the old key cannot reconnect, and somebody has to drive out to it. So an
 * update must be all or nothing: both files at the old version, or both at the new one.
 */
#ifndef CONFIG_H
#define CONFIG_H

#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static inline const char *cfg_dir(void)
{
    const char *dir = getenv("CFG_DIR");
    return dir ? dir : "/cfg";
}

static inline const char *cfg_path(const char *name)
{
    static char buf[4][256];
    static int slot;
    char *p = buf[slot++ & 3];
    snprintf(p, sizeof buf[0], "%s/%s", cfg_dir(), name);
    return p;
}

/* Returns the file's version, or -1 if it is missing, empty or does not start "version=". */
static inline int cfg_version(const char *name)
{
    char buf[256];
    int fd = open(cfg_path(name), O_RDONLY);
    if (fd == -1)
        return -1;
    ssize_t n = read(fd, buf, sizeof buf - 1);
    close(fd);
    if (n <= 0)
        return -1;
    buf[n] = '\0';
    return strncmp(buf, "version=", 8) == 0 ? atoi(buf + 8) : -1;
}

#endif
