/*
 * diaglog.h: on-disk layout of the demo vehicle diagnostic log, shared by diaglog and diagread.
 *
 * Under DLOG_DIR (default /dlog) on the ECU's fs-qnx6 data filesystem:
 *
 *   active.log       the segment being written; one event per line, "E <id> <text>"
 *   seg-<nnnn>.log   closed segments, oldest first
 *   index            the closed segments in order, one file name per line
 *
 * A reader walks the index, then active.log. Every event the logger reported as saved must
 * be readable, in order, exactly once.
 */
#ifndef DIAGLOG_H
#define DIAGLOG_H

#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define DLOG_MAX_SEGMENTS 64
#define DLOG_MAX_EVENTS 512
#define DLOG_NAME_LEN 32

static inline const char *dlog_dir(void)
{
    const char *dir = getenv("DLOG_DIR");
    return dir ? dir : "/dlog";
}

static inline const char *dlog_path(const char *name)
{
    static char buf[4][256];
    static int slot;
    char *p = buf[slot++ & 3];
    snprintf(p, sizeof buf[0], "%s/%.64s", dlog_dir(), name);
    return p;
}

/* Reads a whole small file into out. Returns its length, or -1 if it cannot be opened. */
static inline int dlog_slurp(const char *path, char *out, size_t cap)
{
    int fd = open(path, O_RDONLY);
    if (fd == -1)
        return -1;
    ssize_t n = read(fd, out, cap - 1);
    close(fd);
    if (n < 0)
        return -1;
    out[n] = '\0';
    return (int)n;
}

/* The segment names the index lists, in order. Returns how many; 0 if there is no index. */
static inline int dlog_index(char names[][DLOG_NAME_LEN])
{
    char buf[DLOG_MAX_SEGMENTS * DLOG_NAME_LEN];
    int count = 0;
    if (dlog_slurp(dlog_path("index"), buf, sizeof buf) <= 0)
        return 0;
    for (char *line = strtok(buf, "\n"); line && count < DLOG_MAX_SEGMENTS; line = strtok(NULL, "\n"))
        snprintf(names[count++], DLOG_NAME_LEN, "%s", line);
    return count;
}

/* Appends the ids of the events in one segment file to ids. Returns -1 if it is missing. */
static inline int dlog_events(const char *name, int *ids, int *count)
{
    static char buf[16384];
    if (dlog_slurp(dlog_path(name), buf, sizeof buf) < 0)
        return -1;
    for (char *line = strtok(buf, "\n"); line && *count < DLOG_MAX_EVENTS; line = strtok(NULL, "\n")) {
        int id;
        if (sscanf(line, "E %d", &id) == 1)
            ids[(*count)++] = id;
    }
    return 0;
}

#endif
