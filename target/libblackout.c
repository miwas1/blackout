/*
 * libblackout.so: LD_PRELOAD interposer for Blackout. QNX 8.0, built with qcc.
 *
 * Loaded into the program under test while Blackout records a run. For every
 * file-changing call on the filesystem under test it:
 *
 *   1. lets the real call run,
 *   2. forces an fs-qnx6 snapshot with fsync() on a descriptor in that filesystem,
 *      unless the call was itself the program's own fsync/fdatasync,
 *   3. writes a marker block to a raw partition of the same disk, so the host can find
 *      "after this call" in its write log,
 *   4. appends one trace line describing the call.
 *
 * One run therefore leaves, on the host, the exact disk a power cut would leave after
 * each call.
 *
 * Snapshot holds (devctl DCMD_FSYS_FILE_FLAGS with QNX6FS_SNAPSHOT_HOLD, or clearing
 * FS_FLAGS_COMMITTING) are tracked. While a hold is active no snapshot can be taken, so
 * no snapshot is forced and no marker is written; the last call made under the hold gets
 * its snapshot and marker when the hold is released.
 *
 * It has a second mode for a real power cut. With BLACKOUT_CUT_BEFORE=n it forces nothing
 * and writes no markers; it only traces, and stops whichever process is about to make the
 * run's n-th file-changing call, for good, just before it. The host can release an earlier
 * pause after a periodic snapshot. It then kills the virtual
 * machine, so the disk is exactly what a power cut at that moment leaves. A process that
 * merely exits is never stopped: for a cut after the run's last call the host lets the
 * workload finish and kills the machine then.
 *
 * Environment:
 *   BLACKOUT_ROOT        mount point of the filesystem under test
 *   BLACKOUT_MARKDEV     raw marker partition on the same disk
 *   BLACKOUT_TRACE       file the trace is appended to; Blackout points the program's
 *                        stdout and stderr at the same file so output and calls are ordered
 *   BLACKOUT_CUT_BEFORE  cut mode: the number of the call to stop in front of
 *   BLACKOUT_SNAPSHOT_BEFORE  optional earlier call to pause in front of
 *   BLACKOUT_SNAPSHOT_RESUME  file on the guest system disk that releases the pause
 *
 * Trace line (tab separated, starts with byte 0x01):
 *   \001BO <pid> <seq> <kind> <name> <ret> <errno> <flags> <detail>
 *   kind:  C = file-changing call (gets the next call number), E = event
 *   flags: S own sync   F snapshot forced   M marker written   H made under a hold
 *          f forced fsync failed            m marker write failed
 *
 * A library function that is wrapped here may itself call another wrapped function (creat
 * calls open, remove calls unlink or rmdir). The inner call is passed straight through, so
 * each call the program makes is traced once.
 *
 * Limits: calls are serialised per process, not across processes; writes through mmap
 * are not seen.
 */
#include <devctl.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/dcmd_blk.h>
#include <sys/fs_qnx6.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/uio.h>
#include <unistd.h>

#define MAXFD 1024
#define PRIVATE_FD_BASE 200

static int (*real_open)(const char *, int, ...);
static int (*real_openat)(int, const char *, int, ...);
static int (*real_creat)(const char *, mode_t);
static FILE *(*real_fopen)(const char *, const char *);
static FILE *(*real_freopen)(const char *, const char *, FILE *);
static int (*real_close)(int);
static int (*real_dup)(int);
static int (*real_dup2)(int, int);
static ssize_t (*real_write)(int, const void *, size_t);
static ssize_t (*real_pwrite)(int, const void *, size_t, off_t);
static ssize_t (*real_writev)(int, const struct iovec *, int);
static int (*real_ftruncate)(int, off_t);
static int (*real_truncate)(const char *, off_t);
static int (*real_rename)(const char *, const char *);
static int (*real_unlink)(const char *);
static int (*real_mkdir)(const char *, mode_t);
static int (*real_rmdir)(const char *);
static int (*real_link)(const char *, const char *);
static int (*real_remove)(const char *);
static int (*real_renameat)(int, const char *, int, const char *);
static int (*real_unlinkat)(int, const char *, int);
static int (*real_mkdirat)(int, const char *, mode_t);
static int (*real_symlink)(const char *, const char *);
static int (*real_fsync)(int);
static int (*real_fdatasync)(int);
static void (*real_sync)(void);
static int (*real_devctl)(int, int, void *, size_t, int *);
static void *(*real_mmap)(void *, size_t, int, int, int, off_t);

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_once_t setup_once = PTHREAD_ONCE_INIT;
static int enabled;             /* set up and pointed at a filesystem under test */
static __thread int inside;     /* this thread is inside a real call made by a wrapper */
#define active (enabled && !inside)

/* Make the real call for a wrapper. While it runs, wrapped functions that libc calls on
 * its way are passed through untraced. */
#define REAL(call) ({ inside++; __typeof__(call) real_result_ = (call); inside--; real_result_; })
static dev_t rootdev;
static int rootfd = -1, markfd = -1, tracefd = -1;
static uint32_t seq;            /* per-process call and event counter */
static int holds;               /* snapshot holds this process has taken */
static int committing_off;      /* snapshots disabled filesystem-wide by this process */
static uint32_t pending;        /* last call made under a hold, still without a marker */
static long cut_before;         /* cut mode: stop in front of this call number; 0 = record mode */
static long snapshot_before;
static const char *snapshot_resume;
static const char *tracepath;
static unsigned char fd_holds[MAXFD];
static char fd_path[MAXFD][96];  /* path each descriptor on the filesystem was opened with */

enum { NORMAL, SYNC };

static int private_fd(int fd)
{
    if (fd < 0)
        return fd;
    int hi = fcntl(fd, F_DUPFD_CLOEXEC, PRIVATE_FD_BASE);
    if (hi < 0)
        return fd;
    real_close(fd);
    return hi;
}

static void bo_setup_impl(void)
{
    struct stat st;
    const char *root;

    real_mmap = dlsym(RTLD_NEXT, "mmap");
    real_open = dlsym(RTLD_NEXT, "open");
    real_openat = dlsym(RTLD_NEXT, "openat");
    real_creat = dlsym(RTLD_NEXT, "creat");
    real_fopen = dlsym(RTLD_NEXT, "fopen");
    real_freopen = dlsym(RTLD_NEXT, "freopen");
    real_close = dlsym(RTLD_NEXT, "close");
    real_dup = dlsym(RTLD_NEXT, "dup");
    real_dup2 = dlsym(RTLD_NEXT, "dup2");
    real_write = dlsym(RTLD_NEXT, "write");
    real_pwrite = dlsym(RTLD_NEXT, "pwrite");
    real_writev = dlsym(RTLD_NEXT, "writev");
    real_ftruncate = dlsym(RTLD_NEXT, "ftruncate");
    real_truncate = dlsym(RTLD_NEXT, "truncate");
    real_rename = dlsym(RTLD_NEXT, "rename");
    real_unlink = dlsym(RTLD_NEXT, "unlink");
    real_mkdir = dlsym(RTLD_NEXT, "mkdir");
    real_rmdir = dlsym(RTLD_NEXT, "rmdir");
    real_link = dlsym(RTLD_NEXT, "link");
    real_remove = dlsym(RTLD_NEXT, "remove");
    real_renameat = dlsym(RTLD_NEXT, "renameat");
    real_unlinkat = dlsym(RTLD_NEXT, "unlinkat");
    real_mkdirat = dlsym(RTLD_NEXT, "mkdirat");
    real_symlink = dlsym(RTLD_NEXT, "symlink");
    real_fsync = dlsym(RTLD_NEXT, "fsync");
    real_fdatasync = dlsym(RTLD_NEXT, "fdatasync");
    real_sync = dlsym(RTLD_NEXT, "sync");
    real_devctl = dlsym(RTLD_NEXT, "devctl");

    root = getenv("BLACKOUT_ROOT");
    if (!root || stat(root, &st) == -1)
        return;
    rootdev = st.st_dev;
    rootfd = private_fd(real_open(root, O_RDONLY));
    tracepath = getenv("BLACKOUT_TRACE");
    if (tracepath)
        tracefd = private_fd(real_open(tracepath, O_WRONLY | O_CREAT | O_APPEND, 0644));
    if (getenv("BLACKOUT_CUT_BEFORE"))
        cut_before = atol(getenv("BLACKOUT_CUT_BEFORE"));
    if (getenv("BLACKOUT_SNAPSHOT_BEFORE"))
        snapshot_before = atol(getenv("BLACKOUT_SNAPSHOT_BEFORE"));
    snapshot_resume = getenv("BLACKOUT_SNAPSHOT_RESUME");
    if (getenv("BLACKOUT_MARKDEV"))
        markfd = private_fd(real_open(getenv("BLACKOUT_MARKDEV"), O_WRONLY | O_SYNC));
    enabled = rootfd >= 0 && tracefd >= 0;
}

static void bo_setup(void)
{
    pthread_once(&setup_once, bo_setup_impl);
}

__attribute__((constructor)) static void bo_constructor(void)
{
    bo_setup();
}

static void maybe_cut(void);

static int ours(int fd)
{
    return fd == rootfd || fd == markfd || fd == tracefd;
}

static int fd_on_target(int fd)
{
    struct stat st;
    return active && !ours(fd) && fstat(fd, &st) == 0 && st.st_dev == rootdev;
}

static int path_on_target(const char *path)
{
    struct stat st;
    return active && path && lstat(path, &st) == 0 && st.st_dev == rootdev;
}

/* Will a call that creates or opens this path land on the filesystem under test? */
static int near_target(const char *path)
{
    char dir[256];
    struct stat st;
    if (!active || !path)
        return 0;
    if (path_on_target(path))
        return 1;
    snprintf(dir, sizeof dir, "%s", path);
    char *slash = strrchr(dir, '/');
    if (!slash)
        strcpy(dir, ".");
    else if (slash == dir)
        dir[1] = '\0';
    else
        *slash = '\0';
    return stat(dir, &st) == 0 && st.st_dev == rootdev;
}

static void remember(int fd, const char *path)
{
    if (fd >= 0 && fd < MAXFD)
        snprintf(fd_path[fd], sizeof fd_path[fd], "%s", path);
}

/* How the trace names a descriptor: the path it was opened with, when known. */
static const char *fdname(int fd)
{
    static char anon[16];
    if (fd >= 0 && fd < MAXFD && fd_path[fd][0])
        return fd_path[fd];
    snprintf(anon, sizeof anon, "fd=%d", fd);
    return anon;
}

static void emit(char kind, uint32_t id, const char *name, long ret, int err, const char *flags,
                 const char *detail)
{
    char buf[512];
    int n = snprintf(buf, sizeof buf, "\001BO\t%d\t%u\t%c\t%s\t%ld\t%d\t%s\t", (int)getpid(), id,
                     kind, name, ret, err, *flags ? flags : "-");
    for (const char *p = detail; *p && n < (int)sizeof buf - 2; p++)
        buf[n++] = ((unsigned char)*p < 0x20) ? '?' : *p;
    buf[n++] = '\n';
    real_write(tracefd, buf, (size_t)n);
}

/* How many file-changing calls the whole run has traced so far, across processes. */
static long calls_so_far(void)
{
    static char buf[8192];
    long count = 0;
    int field = -1; /* -1: not inside a trace line */
    ssize_t n;
    int fd = real_open(tracepath, O_RDONLY);
    if (fd < 0)
        return 0;
    while ((n = read(fd, buf, sizeof buf)) > 0) {
        for (ssize_t i = 0; i < n; i++) {
            char c = buf[i];
            if (c == '\001') {
                field = 0;
            } else if (field >= 0) {
                if (c == '\n') {
                    field = -1;
                } else if (c == '\t') {
                    field++;
                } else if (field == 3) { /* the kind field: C is a call */
                    count += c == 'C';
                    field = -1;
                }
            }
        }
    }
    real_close(fd);
    return count;
}

static void emit(char kind, uint32_t id, const char *name, long ret, int err, const char *flags,
                 const char *detail);

/* Cut mode, called with the lock held just before a call that will be traced. */
static void maybe_cut(void)
{
    char detail[48];
    if (!cut_before)
        return;
    int saved_errno = errno;
    long next = calls_so_far() + 1;
    if (next == snapshot_before && snapshot_resume && access(snapshot_resume, F_OK) != 0) {
        snprintf(detail, sizeof detail, "before call %ld", next);
        emit('E', ++seq, "snapshot_pause", 0, 0, "", detail);
        while (access(snapshot_resume, F_OK) != 0)
            usleep(20000);
        emit('E', ++seq, "snapshot_resume", 0, 0, "", detail);
    }
    errno = saved_errno;
    if (next != cut_before)
        return;
    snprintf(detail, sizeof detail, "before call %ld", cut_before);
    emit('E', ++seq, "cut", 0, 0, "", detail);
    for (;;)
        pause();
}

static int write_marker(uint32_t id)
{
    unsigned char blk[512];
    uint32_t pid = (uint32_t)getpid();
    if (markfd < 0)
        return -1;
    memset(blk, 0, sizeof blk);
    memcpy(blk, "BLKOUTMK", 8);
    memcpy(blk + 8, &pid, 4);
    memcpy(blk + 12, &id, 4);
    return real_pwrite(markfd, blk, sizeof blk, 0) == (ssize_t)sizeof blk ? 0 : -1;
}

/* Make the current filesystem state the stable snapshot and mark it as "after call id". */
static void settle(uint32_t id, char *flags)
{
    if (real_fsync(rootfd) == 0)
        strcat(flags, "F");
    else
        strcat(flags, "f");
    strcat(flags, write_marker(id) == 0 ? "M" : "m");
}

static int held(void)
{
    return holds > 0 || committing_off;
}

/* Called with the lock held, after the real call returned. */
static void record(const char *name, long ret, int err, int type, const char *fmt, ...)
{
    char detail[320], flags[8] = "";
    va_list ap;
    uint32_t id = ++seq;

    va_start(ap, fmt);
    vsnprintf(detail, sizeof detail, fmt, ap);
    va_end(ap);

    if (held()) {
        strcat(flags, "H");
        pending = id;
    } else if (type == SYNC && ret == 0) {
        strcat(flags, "S");
        if (!cut_before)
            strcat(flags, write_marker(id) == 0 ? "M" : "m");
    } else if (!cut_before) {
        settle(id, flags);
    }
    emit('C', id, name, ret, err, flags, detail);
}

/* Called with the lock held when the last hold has just been released. */
static void released(const char *how)
{
    char flags[8] = "", detail[64];
    uint32_t id = ++seq;
    if (pending) {
        if (!cut_before)
            settle(pending, flags);
        snprintf(detail, sizeof detail, "%s settles=%u", how, pending);
        pending = 0;
    } else {
        snprintf(detail, sizeof detail, "%s", how);
    }
    emit('E', id, "release", 0, 0, flags, detail);
}

/* ---- creating and truncating opens ---- */

int open(const char *path, int oflag, ...)
{
    mode_t mode = 0;
    bo_setup();
    if (oflag & O_CREAT) {
        va_list ap;
        va_start(ap, oflag);
        mode = (mode_t)va_arg(ap, int);
        va_end(ap);
    }
    if (!active)
        return real_open(path, oflag, mode);
    pthread_mutex_lock(&lock);
    if ((oflag & (O_CREAT | O_TRUNC)) && near_target(path))
        maybe_cut();
    int fd = REAL(real_open(path, oflag, mode)), e = errno;
    if (fd >= 0 && fd_on_target(fd)) {
        remember(fd, path);
        if (oflag & (O_CREAT | O_TRUNC))
            record("open", fd, 0, NORMAL, "%s%s%s", path, oflag & O_CREAT ? " O_CREAT" : "",
                   oflag & O_TRUNC ? " O_TRUNC" : "");
    }
    pthread_mutex_unlock(&lock);
    errno = e;
    return fd;
}

int openat(int dirfd, const char *path, int oflag, ...)
{
    mode_t mode = 0;
    bo_setup();
    if (oflag & O_CREAT) {
        va_list ap;
        va_start(ap, oflag);
        mode = (mode_t)va_arg(ap, int);
        va_end(ap);
    }
    if (!active)
        return real_openat(dirfd, path, oflag, mode);
    pthread_mutex_lock(&lock);
    if ((oflag & (O_CREAT | O_TRUNC)) && (near_target(path) || fd_on_target(dirfd)))
        maybe_cut();
    int fd = REAL(real_openat(dirfd, path, oflag, mode)), e = errno;
    if (fd >= 0 && fd_on_target(fd)) {
        remember(fd, path);
        if (oflag & (O_CREAT | O_TRUNC))
            record("openat", fd, 0, NORMAL, "%s%s%s", path, oflag & O_CREAT ? " O_CREAT" : "",
                   oflag & O_TRUNC ? " O_TRUNC" : "");
    }
    pthread_mutex_unlock(&lock);
    errno = e;
    return fd;
}

int creat(const char *path, mode_t mode)
{
    bo_setup();
    if (!active)
        return real_creat(path, mode);
    pthread_mutex_lock(&lock);
    if (near_target(path))
        maybe_cut();
    int fd = REAL(real_creat(path, mode)), e = errno;
    if (fd >= 0 && fd_on_target(fd)) {
        remember(fd, path);
        record("creat", fd, 0, NORMAL, "%s", path);
    }
    pthread_mutex_unlock(&lock);
    errno = e;
    return fd;
}

/* libc's fopen does not go through the exported open(), so it is wrapped as well. */
FILE *fopen(const char *path, const char *mode)
{
    bo_setup();
    if (!active || !mode)
        return real_fopen(path, mode);
    pthread_mutex_lock(&lock);
    if (strpbrk(mode, "wa") && near_target(path))
        maybe_cut();
    FILE *fp = REAL(real_fopen(path, mode));
    int e = errno;
    if (fp && fd_on_target(fileno(fp))) {
        remember(fileno(fp), path);
        if (strpbrk(mode, "wa"))
            record("fopen", fileno(fp), 0, NORMAL, "%s mode=%s", path, mode);
    }
    pthread_mutex_unlock(&lock);
    errno = e;
    return fp;
}

FILE *freopen(const char *path, const char *mode, FILE *stream)
{
    bo_setup();
    if (!active || !path || !mode)
        return real_freopen(path, mode, stream);
    pthread_mutex_lock(&lock);
    if (strpbrk(mode, "wa") && near_target(path))
        maybe_cut();
    FILE *fp = REAL(real_freopen(path, mode, stream));
    int e = errno;
    if (fp && fd_on_target(fileno(fp))) {
        remember(fileno(fp), path);
        if (strpbrk(mode, "wa"))
            record("freopen", fileno(fp), 0, NORMAL, "%s mode=%s", path, mode);
    }
    pthread_mutex_unlock(&lock);
    errno = e;
    return fp;
}

/* ---- data ---- */

ssize_t write(int fd, const void *buf, size_t n)
{
    bo_setup();
    if (!fd_on_target(fd))
        return real_write(fd, buf, n);
    pthread_mutex_lock(&lock);
    maybe_cut();
    ssize_t r = REAL(real_write(fd, buf, n));
    int e = errno;
    if (r >= 0)
        record("write", (long)r, 0, NORMAL, "%s bytes=%zu", fdname(fd), n);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

ssize_t pwrite(int fd, const void *buf, size_t n, off_t off)
{
    bo_setup();
    if (!fd_on_target(fd))
        return real_pwrite(fd, buf, n, off);
    pthread_mutex_lock(&lock);
    maybe_cut();
    ssize_t r = REAL(real_pwrite(fd, buf, n, off));
    int e = errno;
    if (r >= 0)
        record("pwrite", (long)r, 0, NORMAL, "%s bytes=%zu offset=%lld", fdname(fd), n,
               (long long)off);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

ssize_t writev(int fd, const struct iovec *iov, int cnt)
{
    bo_setup();
    if (!fd_on_target(fd))
        return real_writev(fd, iov, cnt);
    pthread_mutex_lock(&lock);
    maybe_cut();
    ssize_t r = REAL(real_writev(fd, iov, cnt));
    int e = errno;
    if (r >= 0)
        record("writev", (long)r, 0, NORMAL, "%s parts=%d", fdname(fd), cnt);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

int ftruncate(int fd, off_t len)
{
    bo_setup();
    if (!fd_on_target(fd))
        return real_ftruncate(fd, len);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_ftruncate(fd, len)), e = errno;
    if (r == 0)
        record("ftruncate", r, 0, NORMAL, "%s length=%lld", fdname(fd), (long long)len);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

int truncate(const char *path, off_t len)
{
    bo_setup();
    if (!path_on_target(path))
        return real_truncate(path, len);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_truncate(path, len)), e = errno;
    if (r == 0)
        record("truncate", r, 0, NORMAL, "%s length=%lld", path, (long long)len);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

/* ---- names ---- */

int rename(const char *from, const char *to)
{
    bo_setup();
    if (!path_on_target(from))
        return real_rename(from, to);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_rename(from, to)), e = errno;
    if (r == 0)
        record("rename", r, 0, NORMAL, "%s -> %s", from, to);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

int unlink(const char *path)
{
    bo_setup();
    if (!path_on_target(path))
        return real_unlink(path);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_unlink(path)), e = errno;
    if (r == 0)
        record("unlink", r, 0, NORMAL, "%s", path);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

int rmdir(const char *path)
{
    bo_setup();
    if (!path_on_target(path))
        return real_rmdir(path);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_rmdir(path)), e = errno;
    if (r == 0)
        record("rmdir", r, 0, NORMAL, "%s", path);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

int mkdir(const char *path, mode_t mode)
{
    bo_setup();
    if (!active)
        return real_mkdir(path, mode);
    pthread_mutex_lock(&lock);
    if (near_target(path))
        maybe_cut();
    int r = REAL(real_mkdir(path, mode)), e = errno;
    if (r == 0 && path_on_target(path))
        record("mkdir", r, 0, NORMAL, "%s", path);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

int link(const char *from, const char *to)
{
    bo_setup();
    if (!path_on_target(from))
        return real_link(from, to);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_link(from, to)), e = errno;
    if (r == 0)
        record("link", r, 0, NORMAL, "%s -> %s", from, to);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

/* remove() deletes a file or an empty directory. */
int remove(const char *path)
{
    bo_setup();
    if (!path_on_target(path))
        return real_remove(path);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_remove(path)), e = errno;
    if (r == 0)
        record("remove", r, 0, NORMAL, "%s", path);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

/* Does a path given relative to a directory descriptor name something on the filesystem
 * under test? */
static int at_on_target(int dirfd, const char *path)
{
    if (!path)
        return 0;
    if (path[0] == '/' || dirfd == AT_FDCWD)
        return path_on_target(path);
    return fd_on_target(dirfd);
}

int renameat(int fromfd, const char *from, int tofd, const char *to)
{
    bo_setup();
    if (!at_on_target(fromfd, from))
        return real_renameat(fromfd, from, tofd, to);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_renameat(fromfd, from, tofd, to)), e = errno;
    if (r == 0)
        record("renameat", r, 0, NORMAL, "%s -> %s", from, to);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

int unlinkat(int dirfd, const char *path, int flags)
{
    bo_setup();
    if (!at_on_target(dirfd, path))
        return real_unlinkat(dirfd, path, flags);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_unlinkat(dirfd, path, flags)), e = errno;
    if (r == 0)
        record("unlinkat", r, 0, NORMAL, "%s", path);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

int mkdirat(int dirfd, const char *path, mode_t mode)
{
    bo_setup();
    if (!active || !path)
        return real_mkdirat(dirfd, path, mode);
    int near = (path[0] == '/' || dirfd == AT_FDCWD) ? near_target(path) : fd_on_target(dirfd);
    if (!near)
        return real_mkdirat(dirfd, path, mode);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_mkdirat(dirfd, path, mode)), e = errno;
    if (r == 0)
        record("mkdirat", r, 0, NORMAL, "%s", path);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

int symlink(const char *target, const char *linkpath)
{
    bo_setup();
    if (!near_target(linkpath))
        return real_symlink(target, linkpath);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_symlink(target, linkpath)), e = errno;
    if (r == 0)
        record("symlink", r, 0, NORMAL, "%s -> %s", linkpath, target);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

/* ---- the program's own syncs ---- */

int fsync(int fd)
{
    bo_setup();
    if (!fd_on_target(fd))
        return real_fsync(fd);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_fsync(fd)), e = errno;
    record("fsync", r, r ? e : 0, SYNC, "%s", fdname(fd));
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

int fdatasync(int fd)
{
    bo_setup();
    if (!fd_on_target(fd))
        return real_fdatasync(fd);
    pthread_mutex_lock(&lock);
    maybe_cut();
    int r = REAL(real_fdatasync(fd)), e = errno;
    record("fdatasync", r, r ? e : 0, SYNC, "%s", fdname(fd));
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

/* POSIX lets sync() return before the data is written, so it is traced as an ordinary
 * call and not as one of the program's durability points. */
void sync(void)
{
    bo_setup();
    if (!active) {
        real_sync();
        return;
    }
    pthread_mutex_lock(&lock);
    maybe_cut();
    inside++;
    real_sync();
    inside--;
    record("sync", 0, 0, NORMAL, "whole system");
    pthread_mutex_unlock(&lock);
}

/* ---- snapshot holds ---- */

int devctl(int fd, int dcmd, void *data, size_t n, int *info)
{
    bo_setup();
    struct fs_fileflags *ff = data;
    if (!active || dcmd != (int)DCMD_FSYS_FILE_FLAGS || !ff || n < sizeof *ff ||
        !((ff->mask[FS_FLAGS_FSYS] & QNX6FS_SNAPSHOT_HOLD) ||
          (ff->mask[FS_FLAGS_GENERIC] & FS_FLAGS_COMMITTING)) ||
        !fd_on_target(fd))
        return real_devctl(fd, dcmd, data, n, info);

    pthread_mutex_lock(&lock);
    int want_hold = (ff->mask[FS_FLAGS_FSYS] & QNX6FS_SNAPSHOT_HOLD) != 0;
    int hold_on = (ff->bits[FS_FLAGS_FSYS] & QNX6FS_SNAPSHOT_HOLD) != 0;
    int want_commit = (ff->mask[FS_FLAGS_GENERIC] & FS_FLAGS_COMMITTING) != 0;
    int commit_on = (ff->bits[FS_FLAGS_GENERIC] & FS_FLAGS_COMMITTING) != 0;
    int was_held = held();
    int r = REAL(real_devctl(fd, dcmd, data, n, info));
    if (r == EOK) {
        if (want_hold && hold_on) {
            holds++;
            if (fd >= 0 && fd < MAXFD)
                fd_holds[fd]++;
        } else if (want_hold && holds > 0) {
            holds--;
            if (fd >= 0 && fd < MAXFD && fd_holds[fd] > 0)
                fd_holds[fd]--;
        }
        if (want_commit)
            committing_off = !commit_on;
        if (!was_held && held()) {
            emit('E', ++seq, "hold", 0, 0, "", fdname(fd));
        } else if (was_held && !held()) {
            released("devctl");
        }
    }
    pthread_mutex_unlock(&lock);
    return r;
}

/* Closing a descriptor drops the holds taken through it, and never closes our own FDs. */
int close(int fd)
{
    bo_setup();
    if (active && ours(fd)) {
        errno = EBADF;
        return -1;
    }
    if (!active || fd < 0 || fd >= MAXFD)
        return real_close(fd);
    pthread_mutex_lock(&lock);
    fd_path[fd][0] = '\0';
    int had_holds = fd_holds[fd];
    int r = REAL(real_close(fd)), e = errno;
    if (had_holds) {
        holds -= had_holds;
        fd_holds[fd] = 0;
        if (holds < 0)
            holds = 0;
        if (!held())
            released("close");
    }
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

int dup(int oldfd)
{
    bo_setup();
    if (!active)
        return real_dup(oldfd);
    pthread_mutex_lock(&lock);
    int r = REAL(real_dup(oldfd)), e = errno;
    if (r >= 0 && r < MAXFD && oldfd >= 0 && oldfd < MAXFD && r != oldfd && fd_path[oldfd][0])
        memcpy(fd_path[r], fd_path[oldfd], sizeof fd_path[r]);
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

int dup2(int oldfd, int newfd)
{
    bo_setup();
    if (active && ours(newfd)) {
        errno = EBADF;
        return -1;
    }
    if (!active)
        return real_dup2(oldfd, newfd);
    pthread_mutex_lock(&lock);
    int had_holds = (newfd >= 0 && newfd < MAXFD && newfd != oldfd) ? fd_holds[newfd] : 0;
    int r = REAL(real_dup2(oldfd, newfd)), e = errno;
    if (r >= 0 && newfd != oldfd) {
        if (newfd >= 0 && newfd < MAXFD) {
            if (oldfd >= 0 && oldfd < MAXFD && fd_path[oldfd][0])
                memcpy(fd_path[newfd], fd_path[oldfd], sizeof fd_path[newfd]);
            else
                fd_path[newfd][0] = '\0';
        }
        if (had_holds) {
            holds -= had_holds;
            fd_holds[newfd] = 0;
            if (holds < 0)
                holds = 0;
            if (!held())
                released("dup2");
        }
    }
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}

/* Shared writable memory maps on the filesystem under test bypass write() syscalls.
 * Record an event so the host refuses to declare the run clean (exit status 3). */
void *mmap(void *addr, size_t len, int prot, int flags, int fd, off_t off)
{
    if (!real_mmap)
        real_mmap = dlsym(RTLD_NEXT, "mmap");
    bo_setup();
    if (!active || fd < 0 || !(flags & MAP_SHARED) || !(prot & PROT_WRITE))
        return real_mmap(addr, len, prot, flags, fd, off);
    pthread_mutex_lock(&lock);
    void *r = REAL(real_mmap(addr, len, prot, flags, fd, off));
    int e = errno;
    if (r != MAP_FAILED && fd_on_target(fd)) {
        char detail[160];
        snprintf(detail, sizeof detail, "%s len=%zu", fdname(fd), len);
        emit('E', ++seq, "mmap", 0, 0, "", detail);
    }
    pthread_mutex_unlock(&lock);
    errno = e;
    return r;
}
