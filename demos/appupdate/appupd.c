/*
 * appupd: demo application updater for a vehicle infotainment unit. QNX 8.0, built with qcc.
 *
 *   appupd init             install version 1 and make it active
 *   appupd install <n>      install version n and switch the launcher to it
 *   appupd recover          run at boot: clear leftovers of an interrupted update
 *
 * Two builds:
 *
 *   default      switches the active-version pointer early, "so the new version is picked up
 *                on the next start", while the bundle is still being written. It also reports
 *                success without making the bundle durable.
 *
 *   -DAPP_FIXED  writes and fsyncs the whole bundle first, then replaces the pointer with
 *                temporary file, fsync, rename, and fsyncs the directory before it reports.
 */
#include <errno.h>
#include <stdarg.h>

#include "appupdate.h"

static void die(const char *what)
{
    fprintf(stderr, "appupd: %s: %s\n", what, strerror(errno));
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

/* Creates a file and writes it in `pieces` equal parts, as a download would arrive. */
static void put(const char *path, const unsigned char *data, size_t n, int pieces, int durable)
{
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd == -1)
        die(path);
    size_t step = n / (size_t)pieces, off = 0;
    for (int i = 0; i < pieces; i++) {
        size_t len = i == pieces - 1 ? n - off : step;
        if (write(fd, data + off, len) != (ssize_t)len)
            die(path);
        off += len;
    }
    if (durable && fsync(fd) == -1)
        die("fsync");
    close(fd);
}

static size_t manifest_text(int version, char *out, size_t cap)
{
    static unsigned char data[4096];
    size_t n = (size_t)snprintf(out, cap, "version=%d\n", version);
    for (int i = 0; i < APP_FILES; i++) {
        app_fill(version, i, data, app_file_size[i]);
        n += (size_t)snprintf(out + n, cap - n, "%s %lu %08x\n", app_file_name[i],
                              (unsigned long)app_file_size[i],
                              (unsigned)app_crc32(data, app_file_size[i]));
    }
    return n;
}

static void put_payload(int version, int durable)
{
    static unsigned char data[4096];
    for (int i = 0; i < APP_FILES; i++) {
        app_fill(version, i, data, app_file_size[i]);
        put(BUNDLE_FILE(version, app_file_name[i]), data, app_file_size[i], i == 0 ? 2 : 1, durable);
    }
}

static void put_manifest(int version, int durable)
{
    char text[512];
    size_t n = manifest_text(version, text, sizeof text);
    put(BUNDLE_FILE(version, "manifest"), (const unsigned char *)text, n, 1, durable);
}

static void make_bundle_dir(int version)
{
    if (mkdir(BUNDLE_DIR(version), 0755) == -1 && errno != EEXIST)
        die("mkdir bundle");
}

static int cmd_init(void)
{
    char pointer[] = "v1\n";
    if (mkdir(app_path("bundles%.0d%s", 0, ""), 0755) == -1 && errno != EEXIST)
        die("mkdir bundles");
    make_bundle_dir(1);
    put_manifest(1, 0);
    put_payload(1, 0);
    put(ACTIVE_PATH, (const unsigned char *)pointer, 3, 1, 0);
    say("version 1 installed and active\n");
    return 0;
}

#ifdef APP_FIXED

static int cmd_install(int version)
{
    char pointer[16];
    int n = snprintf(pointer, sizeof pointer, "v%d\n", version);

    /* The whole bundle first, durable, while the launcher still points at the old one. */
    make_bundle_dir(version);
    put_manifest(version, 1);
    put_payload(version, 1);

    /* Then switch the pointer in one step: a rename either happened or it did not. */
    put(ACTIVE_TMP, (const unsigned char *)pointer, (size_t)n, 1, 1);
    if (rename(ACTIVE_TMP, ACTIVE_PATH) == -1)
        die("rename");
    int dir = open(app_dir(), O_RDONLY);
    if (dir == -1 || fsync(dir) == -1)
        die("fsync directory");
    close(dir);

    say("UPDATE COMPLETE version=%d\n", version);
    return 0;
}

#else /* the buggy build */

static int cmd_install(int version)
{
    char pointer[16];
    int n = snprintf(pointer, sizeof pointer, "v%d\n", version);

    make_bundle_dir(version);
    put_manifest(version, 0);

    /* Point the launcher at the new version now, so it is picked up on the next start. */
    int fd = open(ACTIVE_PATH, O_WRONLY | O_TRUNC);
    if (fd == -1)
        die("active");
    if (write(fd, pointer, (size_t)n) != n)
        die("active");
    if (fsync(fd) == -1)
        die("fsync active");
    close(fd);

    /* The bundle itself is still arriving. */
    put_payload(version, 0);

    say("UPDATE COMPLETE version=%d\n", version);
    return 0;
}

#endif

static int cmd_recover(void)
{
    int removed = unlink(ACTIVE_TMP) == 0;
    int active = app_active();
    if (active == -1)
        say("the active-version pointer is unreadable; %d leftover file(s) removed\n", removed);
    else
        say("active version is v%d; %d leftover file(s) removed\n", active, removed);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "init") == 0)
        return cmd_init();
    if (argc == 2 && strcmp(argv[1], "recover") == 0)
        return cmd_recover();
    if (argc == 3 && strcmp(argv[1], "install") == 0 && atoi(argv[2]) > 1)
        return cmd_install(atoi(argv[2]));
    fprintf(stderr, "usage: appupd init | install <version> | recover\n");
    return 2;
}
