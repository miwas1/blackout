/*
 * cfgupd: demo configuration updater for a field gateway. QNX 8.0, built with qcc.
 *
 *   cfgupd init             install configuration version 1
 *   cfgupd apply <n>        replace both files with version n
 *   cfgupd recover          run at boot: clear leftovers of an interrupted update
 *
 * Two builds:
 *
 *   default      the careful-looking one. Each file is replaced the textbook way: write a
 *                temporary file, fsync it, rename it over the old one. Each file on its own
 *                is never torn. The pair is: there are moments, some made durable by the
 *                program's own fsync, where one file is new and the other old. It also
 *                reports success before the last rename is durable.
 *
 *   -DCFG_HOLD   the QNX way. The Power-Safe filesystem lets a program hold snapshots off
 *                (devctl DCMD_FSYS_FILE_FLAGS, QNX6FS_SNAPSHOT_HOLD). The update runs
 *                inside a hold, so no power cut can come back to a point in the middle of
 *                it; after the hold is released one fsync makes both files durable together.
 */
#include <errno.h>
#include <stdarg.h>

#include "config.h"

#ifdef CFG_HOLD
#include <devctl.h>
#include <sys/dcmd_blk.h>
#include <sys/fs_qnx6.h>
#endif

static void die(const char *what)
{
    fprintf(stderr, "cfgupd: %s: %s\n", what, strerror(errno));
    exit(2);
}

static void say(const char *fmt, ...)
{
    char line[256];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    if (write(STDOUT_FILENO, line, (size_t)n) != n)
        die("stdout");
}

static int render(char *out, size_t cap, const char *name, int version)
{
    if (strcmp(name, "network.conf") == 0)
        return snprintf(out, cap, "version=%d\napn=iot.gw%d.example\nserver=gw%d.example:8883\n",
                        version, version, version);
    return snprintf(out, cap, "version=%d\nkey=K%d-7f3a9c\n", version, version);
}

/* Plain overwrite: truncate, then write. */
static void overwrite(const char *name, int version)
{
    char text[256];
    int n = render(text, sizeof text, name, version);
    int fd = open(cfg_path(name), O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd == -1)
        die(name);
    if (write(fd, text, (size_t)n) != n)
        die(name);
    close(fd);
}

static int cmd_init(void)
{
    overwrite("network.conf", 1);
    overwrite("credentials.conf", 1);
    say("configuration version 1 installed\n");
    return 0;
}

#ifdef CFG_HOLD

static void snapshot_hold(int fd, int on)
{
    struct fs_fileflags flags;
    memset(&flags, 0, sizeof flags);
    flags.mask[FS_FLAGS_FSYS] = QNX6FS_SNAPSHOT_HOLD;
    flags.bits[FS_FLAGS_FSYS] = on ? QNX6FS_SNAPSHOT_HOLD : 0;
    errno = devctl(fd, DCMD_FSYS_FILE_FLAGS, &flags, sizeof flags, NULL);
    if (errno != EOK)
        die(on ? "hold snapshots" : "release snapshots");
}

static int cmd_apply(int version)
{
    int dir = open(cfg_dir(), O_RDONLY);
    if (dir == -1)
        die(cfg_dir());

    /* Everything between hold and release is invisible to a power cut. */
    snapshot_hold(dir, 1);
    overwrite("network.conf", version);
    overwrite("credentials.conf", version);
    snapshot_hold(dir, 0);

    if (fsync(dir) == -1)
        die("fsync");
    close(dir);
    say("CONFIG APPLIED version=%d\n", version);
    return 0;
}

#else /* the per-file "atomic" build */

/* The textbook single-file replace: temporary file, fsync, rename. */
static void replace_file(const char *name, int version)
{
    char text[256], tmp[300];
    int n = render(text, sizeof text, name, version);
    snprintf(tmp, sizeof tmp, "%s.tmp", cfg_path(name));
    int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd == -1)
        die(tmp);
    if (write(fd, text, (size_t)n) != n)
        die(tmp);
    if (fsync(fd) == -1)
        die("fsync");
    close(fd);
    if (rename(tmp, cfg_path(name)) == -1)
        die("rename");
}

static int cmd_apply(int version)
{
    replace_file("network.conf", version);
    replace_file("credentials.conf", version);
    say("CONFIG APPLIED version=%d\n", version);
    return 0;
}

#endif

static int cmd_recover(void)
{
    int removed = 0;
    removed += unlink(cfg_path("network.conf.tmp")) == 0;
    removed += unlink(cfg_path("credentials.conf.tmp")) == 0;
    say("network.conf version %d, credentials.conf version %d, %d leftover file(s) removed\n",
        cfg_version("network.conf"), cfg_version("credentials.conf"), removed);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "init") == 0)
        return cmd_init();
    if (argc == 2 && strcmp(argv[1], "recover") == 0)
        return cmd_recover();
    if (argc == 3 && strcmp(argv[1], "apply") == 0 && atoi(argv[2]) > 0)
        return cmd_apply(atoi(argv[2]));
    fprintf(stderr, "usage: cfgupd init | apply <version> | recover\n");
    return 2;
}
