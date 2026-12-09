/*
 * tqueue.h: on-disk layout of the demo offline telemetry queue, shared by tqueue and tqcheck.
 *
 * Under TQ_DIR (default /queue) on the gateway's fs-qnx6 data filesystem:
 *
 *   queue.dat    one line per accepted reading: "R <id> <reading> <crc32>"
 *   queue.meta   one line, "count=<n>": how many readings are queued for upload
 *
 * The uploader sends the first <count> records. Every reading the gateway accepted while
 * offline must still be there after a restart, with no id missing and none twice.
 */
#ifndef TQUEUE_H
#define TQUEUE_H

#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define TQ_MAX 256

static inline const char *tq_path(const char *name)
{
    static char buf[4][256];
    static int slot;
    const char *dir = getenv("TQ_DIR");
    char *p = buf[slot++ & 3];
    snprintf(p, sizeof buf[0], "%s/%.64s", dir ? dir : "/queue", name);
    return p;
}

static inline uint32_t tq_crc32(const char *s)
{
    uint32_t crc = 0xFFFFFFFFu;
    for (; *s; s++) {
        crc ^= (unsigned char)*s;
        for (int i = 0; i < 8; i++)
            crc = (crc >> 1) ^ (0xEDB88320u & (uint32_t) - (int32_t)(crc & 1));
    }
    return ~crc;
}

static inline int tq_slurp(const char *path, char *out, size_t cap)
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

/* The count in queue.meta, or -1 if the file is missing, empty or malformed. */
static inline int tq_meta_count(void)
{
    char buf[64];
    int count;
    if (tq_slurp(tq_path("queue.meta"), buf, sizeof buf) <= 0 || sscanf(buf, "count=%d", &count) != 1)
        return -1;
    return count;
}

/* Reads queue.dat. ids gets the id of each well-formed record, in file order, stopping at the
 * first damaged one. Returns how many. */
static inline int tq_records(int *ids)
{
    static char buf[TQ_MAX * 64];
    int count = 0;
    if (tq_slurp(tq_path("queue.dat"), buf, sizeof buf) <= 0)
        return 0;
    for (char *line = strtok(buf, "\n"); line && count < TQ_MAX; line = strtok(NULL, "\n")) {
        char reading[40], body[64];
        int id;
        unsigned crc;
        if (sscanf(line, "R %d %39s %x", &id, reading, &crc) != 3)
            break;
        snprintf(body, sizeof body, "R %d %s", id, reading);
        if (tq_crc32(body) != crc)
            break;
        ids[count++] = id;
    }
    return count;
}

#endif
