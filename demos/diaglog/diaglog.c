/*
 * diaglog: demo diagnostic event logger for a vehicle ECU. QNX 8.0, built with qcc.
 *
 *   diaglog init         events 1 and 2 in a closed segment, event 3 in the active log
 *   diaglog shutdown     the ignition-off sequence: log event 4, rotate the log, log event 5
 *   diaglog recover      run at boot
 *
 * Every event is written and fsynced before the logger reports "EVENT SAVED".
 *
 * Two builds:
 *
 *   default       rotates by renaming the active log to a segment, carries on logging into a
 *                 new active log, and only then rewrites the index. Until the index catches
 *                 up, the renamed segment is on disk but no reader can find it.
 *
 *   -DDLOG_FIXED  treats the index as a cache of the directory. Rotation replaces it with
 *                 temporary file, fsync, rename before logging continues, and recovery
 *                 rebuilds it from the segment files that exist.
 */
#include <dirent.h>
#include <errno.h>
#include <stdarg.h>

#include "diaglog.h"

static void die(const char *what)
{
    fprintf(stderr, "diaglog: %s: %s\n", what, strerror(errno));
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
    if (*text && write(fd, text, strlen(text)) != (ssize_t)strlen(text))
        die(path);
    if (durable && fsync(fd) == -1)
        die("fsync");
    close(fd);
}

/* Appends one event to the active log, makes it durable, then reports it. */
static void log_event(int id, const char *text)
{
    char line[96];
    snprintf(line, sizeof line, "E %d %s\n", id, text);
    put(dlog_path("active.log"), O_WRONLY | O_APPEND | O_CREAT, line, 1);
    say("EVENT SAVED id=%d\n", id);
}

static void index_text(char names[][DLOG_NAME_LEN], int count, char *out, size_t cap)
{
    size_t n = 0;
    out[0] = '\0';
    for (int i = 0; i < count; i++)
        n += (size_t)snprintf(out + n, cap - n, "%s\n", names[i]);
}

static int cmd_init(void)
{
    put(dlog_path("seg-0001.log"), O_WRONLY | O_CREAT | O_TRUNC, "E 1 engine start\nE 2 coolant temp high\n", 0);
    put(dlog_path("index"), O_WRONLY | O_CREAT | O_TRUNC, "seg-0001.log\n", 0);
    put(dlog_path("active.log"), O_WRONLY | O_CREAT | O_TRUNC, "E 3 coolant temp normal\n", 0);
    say("diagnostic log initialised with 3 events\n");
    return 0;
}

#ifdef DLOG_FIXED

static int by_name(const void *a, const void *b)
{
    return strcmp(a, b);
}

/* The closed segments that exist on disk, oldest first. */
static int scan_segments(char names[][DLOG_NAME_LEN])
{
    int count = 0;
    DIR *dir = opendir(dlog_dir());
    if (!dir)
        die("opendir");
    for (struct dirent *e; (e = readdir(dir)) && count < DLOG_MAX_SEGMENTS;) {
        size_t len = strlen(e->d_name);
        if (strncmp(e->d_name, "seg-", 4) == 0 && len == 12 && strcmp(e->d_name + 8, ".log") == 0)
            snprintf(names[count++], DLOG_NAME_LEN, "%s", e->d_name);
    }
    closedir(dir);
    qsort(names, (size_t)count, DLOG_NAME_LEN, by_name);
    return count;
}

/* Replaces the index in one step with the segments that exist. */
static int write_index(void)
{
    static char names[DLOG_MAX_SEGMENTS][DLOG_NAME_LEN];
    char text[DLOG_MAX_SEGMENTS * DLOG_NAME_LEN];
    int count = scan_segments(names);
    index_text(names, count, text, sizeof text);
    put(dlog_path("index.tmp"), O_WRONLY | O_CREAT | O_TRUNC, text, 1);
    if (rename(dlog_path("index.tmp"), dlog_path("index")) == -1)
        die("rename index");
    return count;
}

static int cmd_shutdown(void)
{
    static char names[DLOG_MAX_SEGMENTS][DLOG_NAME_LEN];
    char segment[DLOG_NAME_LEN];

    log_event(4, "ignition off");

    snprintf(segment, sizeof segment, "seg-%04d.log", scan_segments(names) + 1);
    if (rename(dlog_path("active.log"), dlog_path(segment)) == -1)
        die("rename segment");
    write_index(); /* the index names the new segment before anything else is logged */

    log_event(5, "shutdown complete");
    return 0;
}

static int cmd_recover(void)
{
    unlink(dlog_path("index.tmp"));
    int count = write_index();
    say("index rebuilt from the %d segment file(s) on disk\n", count);
    return 0;
}

#else /* the buggy build */

static int cmd_shutdown(void)
{
    static char names[DLOG_MAX_SEGMENTS][DLOG_NAME_LEN];
    char text[DLOG_MAX_SEGMENTS * DLOG_NAME_LEN];
    int count;

    log_event(4, "ignition off");

    /* Close the old segment by giving it its final name. */
    count = dlog_index(names);
    snprintf(names[count], DLOG_NAME_LEN, "seg-%04d.log", count + 1);
    if (rename(dlog_path("active.log"), dlog_path(names[count])) == -1)
        die("rename segment");

    /* Logging must not wait for housekeeping. */
    log_event(5, "shutdown complete");

    /* Now bring the index up to date. */
    index_text(names, count + 1, text, sizeof text);
    put(dlog_path("index"), O_WRONLY | O_TRUNC, text, 1);
    return 0;
}

static int cmd_recover(void)
{
    static char names[DLOG_MAX_SEGMENTS][DLOG_NAME_LEN];
    say("index lists %d segment(s); nothing to do\n", dlog_index(names));
    return 0;
}

#endif

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "init") == 0)
        return cmd_init();
    if (argc == 2 && strcmp(argv[1], "shutdown") == 0)
        return cmd_shutdown();
    if (argc == 2 && strcmp(argv[1], "recover") == 0)
        return cmd_recover();
    fprintf(stderr, "usage: diaglog init | shutdown | recover\n");
    return 2;
}
