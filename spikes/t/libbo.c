/* Throwaway (Phase 1), gate 3: LD_PRELOAD interposer prototype for QNX 8.0 (qcc).
 *
 * Counts file-changing calls on the filesystem under BO_ROOT (1, 2, 3, ...).
 * After call k, if k is selected by BO_FORCE, it forces an fs-qnx6 snapshot with fsync()
 * and then writes marker block k to the raw partition BO_MARKDEV on the same disk, so the
 * position "after call k" can be found in the host's write log.
 *
 *   BO_ROOT      mount point of the filesystem under test, e.g. /bo
 *   BO_MARKDEV   raw marker partition, e.g. /dev/hd1t218
 *   BO_FORCE     "all" or a comma-separated list of call numbers
 *   BO_FORCE_VIA "fd" (default: fsync the call's own descriptor when it has one)
 *                or "root" (always fsync a descriptor opened on BO_ROOT)
 *   BO_TRACE     file to append the trace to (must not be under BO_ROOT)
 */
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int (*real_open)(const char *, int, ...);
static ssize_t (*real_write)(int, const void *, size_t);
static ssize_t (*real_pwrite)(int, const void *, size_t, off_t);
static int (*real_rename)(const char *, const char *);
static int (*real_unlink)(const char *);
static int (*real_fsync)(int);

static const char *root, *force;
static size_t rootlen;
static dev_t rootdev;
static int markfd = -1, tracefd = -1, via_root;
static unsigned long ncall;

static void trace(const char *fmt, ...)
{
    char buf[256];
    va_list ap;
    if (tracefd < 0)
        return;
    va_start(ap, fmt);
    int n = vsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    if (n > 0)
        real_write(tracefd, buf, (size_t)n < sizeof buf ? (size_t)n : sizeof buf - 1);
}

__attribute__((constructor)) static void bo_init(void)
{
    struct stat st;
    real_open = dlsym(RTLD_NEXT, "open");
    real_write = dlsym(RTLD_NEXT, "write");
    real_pwrite = dlsym(RTLD_NEXT, "pwrite");
    real_rename = dlsym(RTLD_NEXT, "rename");
    real_unlink = dlsym(RTLD_NEXT, "unlink");
    real_fsync = dlsym(RTLD_NEXT, "fsync");

    root = getenv("BO_ROOT");
    force = getenv("BO_FORCE");
    via_root = getenv("BO_FORCE_VIA") && strcmp(getenv("BO_FORCE_VIA"), "root") == 0;
    if (!root || stat(root, &st) == -1)
        return;
    rootlen = strlen(root);
    rootdev = st.st_dev;
    if (getenv("BO_TRACE"))
        tracefd = real_open(getenv("BO_TRACE"), O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (getenv("BO_MARKDEV"))
        markfd = real_open(getenv("BO_MARKDEV"), O_WRONLY | O_SYNC);
    trace("# interposer loaded: root=%s rootdev=%ld markfd=%d force=%s via=%s\n", root,
          (long)rootdev, markfd, force ? force : "-", via_root ? "root" : "fd");
}

static int under_root(const char *path)
{
    return root && strncmp(path, root, rootlen) == 0 && (path[rootlen] == '/' || !path[rootlen]);
}

static int on_target(int fd)
{
    struct stat st;
    return root && fstat(fd, &st) == 0 && st.st_dev == rootdev;
}

static int selected(unsigned long k)
{
    if (!force)
        return 0;
    if (strcmp(force, "all") == 0)
        return 1;
    for (const char *p = force; *p;) {
        char *end;
        if (strtoul(p, &end, 10) == k)
            return 1;
        p = *end ? end + 1 : end;
    }
    return 0;
}

static void mark(unsigned long k)
{
    unsigned char blk[512];
    uint64_t v = k;
    if (markfd < 0)
        return;
    memset(blk, 0, sizeof blk);
    memcpy(blk, "BLKOUTMK", 8);
    memcpy(blk + 8, &v, sizeof v);
    ssize_t n = real_pwrite(markfd, blk, sizeof blk, 0);
    trace("    mark %lu: pwrite=%ld\n", k, (long)n);
}

/* Called after the real call returned. fd is -1 for path-only calls. */
static void after_call(const char *name, const char *detail, int fd, long ret, int own_sync)
{
    unsigned long k = ++ncall;
    trace("%lu %s %s ret=%ld%s\n", k, name, detail, ret, own_sync ? " OWN-SYNC" : "");
    if (!selected(k))
        return;
    if (!own_sync) {
        int rc, e, usefd = fd, opened = 0;
        if (via_root || fd < 0) {
            usefd = real_open(root, O_RDONLY);
            opened = 1;
        }
        rc = real_fsync(usefd);
        e = errno;
        trace("    forced snapshot via %s: fsync=%d%s%s\n", opened ? "root" : "fd", rc,
              rc ? " errno=" : "", rc ? strerror(e) : "");
        if (opened)
            close(usefd);
    }
    mark(k);
}

int open(const char *path, int oflag, ...)
{
    mode_t mode = 0;
    if (oflag & O_CREAT) {
        va_list ap;
        va_start(ap, oflag);
        mode = (mode_t)va_arg(ap, int);
        va_end(ap);
    }
    int fd = real_open(path, oflag, mode);
    if (fd >= 0 && (oflag & (O_CREAT | O_TRUNC)) && under_root(path))
        after_call("open", path, fd, fd, 0);
    return fd;
}

ssize_t write(int fd, const void *buf, size_t n)
{
    ssize_t r = real_write(fd, buf, n);
    if (fd != tracefd && fd != markfd && on_target(fd)) {
        char d[32];
        snprintf(d, sizeof d, "fd=%d n=%zu", fd, n);
        after_call("write", d, fd, (long)r, 0);
    }
    return r;
}

int rename(const char *from, const char *to)
{
    int r = real_rename(from, to);
    if (under_root(from) || under_root(to))
        after_call("rename", to, -1, r, 0);
    return r;
}

int unlink(const char *path)
{
    int r = real_unlink(path);
    if (under_root(path))
        after_call("unlink", path, -1, r, 0);
    return r;
}

int fsync(int fd)
{
    int r = real_fsync(fd);
    if (fd != markfd && on_target(fd)) {
        char d[16];
        snprintf(d, sizeof d, "fd=%d", fd);
        after_call("fsync", d, fd, r, 1);
    }
    return r;
}
