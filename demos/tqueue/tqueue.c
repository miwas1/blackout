/*
 * tqueue: demo store-and-forward telemetry queue for an industrial gateway. QNX 8.0, qcc.
 *
 *   tqueue init                   three readings already queued
 *   tqueue accept <reading>...    accept readings from sensors while the uplink is down
 *   tqueue recover                run at boot
 *
 * Two builds:
 *
 *   default     appends the reading, fsyncs it, tells the sensor "ACCEPTED", and only then
 *               rewrites and fsyncs the count in queue.meta. The uploader trusts that count,
 *               so an accepted reading is invisible until the metadata catches up. If the
 *               metadata is unreadable at boot, recovery resets the queue to empty.
 *
 *   -DTQ_FIXED  treats queue.dat as the truth: every record carries its own checksum, the
 *               next id comes from the records themselves, and recovery rebuilds queue.meta
 *               from them with temporary file, fsync, rename.
 */
#include <errno.h>
#include <stdarg.h>

#include "tqueue.h"

static void die(const char *what)
{
    fprintf(stderr, "tqueue: %s: %s\n", what, strerror(errno));
    exit(2);
}

static void say(const char *fmt, ...)
{
    char line[160];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    if (write(STDOUT_FILENO, line, (size_t)n) != n)
        die("stdout");
}

static void put(const char *path, int flags, const char *text, int durable)
{
    int fd = open(path, flags, 0644);
    if (fd == -1)
        die(path);
    if (write(fd, text, strlen(text)) != (ssize_t)strlen(text))
        die(path);
    if (durable && fsync(fd) == -1)
        die("fsync");
    close(fd);
}

static void record_text(int id, const char *reading, char *out, size_t cap)
{
    char body[64];
    snprintf(body, sizeof body, "R %d %.39s", id, reading);
    snprintf(out, cap, "%s %08x\n", body, (unsigned)tq_crc32(body));
}

static void meta_text(int count, char *out, size_t cap)
{
    snprintf(out, cap, "count=%d\n", count);
}

static int cmd_init(void)
{
    const char *seed[] = {"temp=20.1", "temp=20.4", "pressure=100.9"};
    char line[96], all[320] = "";
    for (int i = 0; i < 3; i++) {
        record_text(i + 1, seed[i], line, sizeof line);
        strcat(all, line);
    }
    put(tq_path("queue.dat"), O_WRONLY | O_CREAT | O_TRUNC, all, 0);
    put(tq_path("queue.meta"), O_WRONLY | O_CREAT | O_TRUNC, "count=3\n", 0);
    say("queue initialised with 3 readings\n");
    return 0;
}

#ifdef TQ_FIXED

static void accept_one(const char *reading)
{
    static int ids[TQ_MAX];
    char line[96], meta[32];
    int id = tq_records(ids) + 1; /* the records themselves say what comes next */

    record_text(id, reading, line, sizeof line);
    put(tq_path("queue.dat"), O_WRONLY | O_APPEND, line, 1);
    say("ACCEPTED id=%d %s\n", id, reading);

    /* queue.meta is only a cache of what queue.dat holds; recovery rebuilds it. */
    meta_text(id, meta, sizeof meta);
    put(tq_path("queue.meta"), O_WRONLY | O_CREAT | O_TRUNC, meta, 0);
}

static int cmd_recover(void)
{
    static int ids[TQ_MAX];
    char meta[32];
    int count = tq_records(ids);
    meta_text(count, meta, sizeof meta);
    put(tq_path("queue.meta.tmp"), O_WRONLY | O_CREAT | O_TRUNC, meta, 1);
    if (rename(tq_path("queue.meta.tmp"), tq_path("queue.meta")) == -1)
        die("rename");
    say("metadata rebuilt from the queue: %d reading(s)\n", count);
    return 0;
}

#else /* the buggy build */

static void accept_one(const char *reading)
{
    char line[96], meta[32];
    int count = tq_meta_count();
    if (count < 0) {
        errno = EINVAL;
        die("queue.meta");
    }
    int id = count + 1;

    record_text(id, reading, line, sizeof line);
    put(tq_path("queue.dat"), O_WRONLY | O_APPEND, line, 1);

    /* The reading is on disk: tell the sensor it can forget it. */
    say("ACCEPTED id=%d %s\n", id, reading);

    meta_text(id, meta, sizeof meta);
    put(tq_path("queue.meta"), O_WRONLY | O_TRUNC, meta, 1);
}

static int cmd_recover(void)
{
    int count = tq_meta_count();
    if (count < 0) {
        put(tq_path("queue.meta"), O_WRONLY | O_CREAT | O_TRUNC, "count=0\n", 1);
        say("queue metadata unreadable, queue reset to empty\n");
        return 0;
    }
    say("queue metadata says %d reading(s); nothing to do\n", count);
    return 0;
}

#endif

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "init") == 0)
        return cmd_init();
    if (argc == 2 && strcmp(argv[1], "recover") == 0)
        return cmd_recover();
    if (argc >= 3 && strcmp(argv[1], "accept") == 0) {
        for (int i = 2; i < argc; i++)
            accept_one(argv[i]);
        return 0;
    }
    fprintf(stderr, "usage: tqueue init | accept <reading>... | recover\n");
    return 2;
}
