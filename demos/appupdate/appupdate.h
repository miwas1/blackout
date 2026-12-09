/*
 * appupdate.h: on-disk layout of the demo infotainment app store, shared by appupd and
 * applaunch.
 *
 * Under APP_DIR (default /apps) on the head unit's fs-qnx6 data filesystem:
 *
 *   bundles/v<N>/manifest     "version=<N>", then one line per file: "<name> <size> <crc32>"
 *   bundles/v<N>/app.bin      the application
 *   bundles/v<N>/assets.dat   its assets
 *   active                    one line, "v<N>": the version the launcher starts
 *
 * The launcher must always be able to start a complete version: the whole old one or the
 * whole new one, never a pointer to a bundle that is still being written.
 */
#ifndef APPUPDATE_H
#define APPUPDATE_H

#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define APP_FILES 2
static const char *const app_file_name[APP_FILES] = {"app.bin", "assets.dat"};
static const size_t app_file_size[APP_FILES] = {3000, 2000};

static inline const char *app_dir(void)
{
    const char *dir = getenv("APP_DIR");
    return dir ? dir : "/apps";
}

static inline const char *app_path(const char *fmt, int version, const char *name)
{
    static char buf[4][256], rel[128];
    static int slot;
    char *p = buf[slot++ & 3];
    snprintf(rel, sizeof rel, fmt, version, name);
    snprintf(p, sizeof buf[0], "%s/%s", app_dir(), rel);
    return p;
}

#define BUNDLE_DIR(v) app_path("bundles/v%d%s", (v), "")
#define BUNDLE_FILE(v, name) app_path("bundles/v%d/%s", (v), (name))
#define ACTIVE_PATH app_path("active%.0d%s", 0, "")
#define ACTIVE_TMP app_path("active%.0d%s", 0, ".tmp")

/* The bytes of one file of one version: synthetic, but different for every version. */
static inline void app_fill(int version, int file, unsigned char *out, size_t n)
{
    for (size_t i = 0; i < n; i++)
        out[i] = (unsigned char)(version * 31 + file * 17 + i * 7 + (i >> 8));
}

static inline uint32_t app_crc32(const unsigned char *p, size_t n)
{
    uint32_t crc = 0xFFFFFFFFu;
    while (n--) {
        crc ^= *p++;
        for (int i = 0; i < 8; i++)
            crc = (crc >> 1) ^ (0xEDB88320u & (uint32_t) - (int32_t)(crc & 1));
    }
    return ~crc;
}

/* Returns the active version, or -1 if the pointer is missing, empty or malformed. */
static inline int app_active(void)
{
    char buf[32];
    int fd = open(ACTIVE_PATH, O_RDONLY);
    if (fd == -1)
        return -1;
    ssize_t n = read(fd, buf, sizeof buf - 1);
    close(fd);
    if (n < 2 || buf[0] != 'v')
        return -1;
    buf[n] = '\0';
    int v = atoi(buf + 1);
    return v > 0 ? v : -1;
}

/* Is bundle v<version> complete? On failure, why says what is wrong. */
static inline int app_bundle_complete(int version, char *why, size_t cap)
{
    static unsigned char data[4096];
    char manifest[512], name[64];
    unsigned long size;
    unsigned crc;
    int fd = open(BUNDLE_FILE(version, "manifest"), O_RDONLY);
    ssize_t n = fd == -1 ? -1 : read(fd, manifest, sizeof manifest - 1);
    if (fd != -1)
        close(fd);
    if (n <= 0) {
        snprintf(why, cap, "its manifest is missing or empty");
        return 0;
    }
    manifest[n] = '\0';
    char *line = strtok(manifest, "\n"); /* the version line */
    for (int i = 0; i < APP_FILES; i++) {
        line = strtok(NULL, "\n");
        if (!line || sscanf(line, "%63s %lu %x", name, &size, &crc) != 3) {
            snprintf(why, cap, "its manifest is cut short");
            return 0;
        }
        fd = open(BUNDLE_FILE(version, name), O_RDONLY);
        n = fd == -1 ? -1 : read(fd, data, sizeof data);
        if (fd != -1)
            close(fd);
        if (n < 0) {
            snprintf(why, cap, "%s is missing", name);
            return 0;
        }
        if ((unsigned long)n != size) {
            snprintf(why, cap, "%s is %ld bytes, the manifest says %lu", name, (long)n, size);
            return 0;
        }
        if (app_crc32(data, (size_t)n) != crc) {
            snprintf(why, cap, "%s does not match its checksum", name);
            return 0;
        }
    }
    return 1;
}

#endif
