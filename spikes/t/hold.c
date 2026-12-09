/* Throwaway (Phase 1): hold fs-qnx6 snapshots off across two writes, then release.
 * Usage: hold <dir> <raw-marker-device> [seconds-to-wait-while-holding]
 * Uses DCMD_FSYS_FILE_FLAGS with QNX6FS_SNAPSHOT_HOLD, as the QNX 8.0 User's Guide
 * ("Snapshots") describes. Markers: 301 after the first write, 302 after an fsync
 * attempted during the hold, 303 after the second write, 304 after release + fsync. */
#include <devctl.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/dcmd_blk.h>
#include <sys/fs_qnx6.h>
#include <unistd.h>

static int mfd;

static void mark(uint64_t k)
{
    unsigned char blk[512];
    memset(blk, 0, sizeof blk);
    memcpy(blk, "BLKOUTMK", 8);
    memcpy(blk + 8, &k, sizeof k);
    if (pwrite(mfd, blk, sizeof blk, 0) != (ssize_t)sizeof blk)
        perror("marker");
}

static int hold(int fd, int on)
{
    struct fs_fileflags flags;
    memset(&flags, 0, sizeof flags);
    flags.mask[FS_FLAGS_FSYS] = QNX6FS_SNAPSHOT_HOLD;
    flags.bits[FS_FLAGS_FSYS] = on ? QNX6FS_SNAPSHOT_HOLD : 0;
    return devctl(fd, DCMD_FSYS_FILE_FLAGS, &flags, sizeof flags, NULL);
}

int main(int argc, char **argv)
{
    if (argc < 3) {
        fprintf(stderr, "usage: hold <dir> <raw-marker-device> [wait-seconds]\n");
        return 2;
    }
    char p1[256], p2[256];
    snprintf(p1, sizeof p1, "%s/h1", argv[1]);
    snprintf(p2, sizeof p2, "%s/h2", argv[1]);
    mfd = open(argv[2], O_WRONLY | O_SYNC);
    int f1 = open(p1, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (mfd == -1 || f1 == -1) {
        perror("open");
        return 1;
    }

    int rc = hold(f1, 1);
    printf("hold on: devctl=%d (%s)\n", rc, rc ? strerror(rc) : "ok");
    if (write(f1, "first\n", 6) != 6)
        perror("write h1");
    mark(301);

    rc = fsync(f1);
    printf("fsync while held: %d (%s)\n", rc, rc ? strerror(errno) : "ok");
    mark(302);

    if (argc > 3)
        sleep((unsigned)atoi(argv[3]));

    int f2 = open(p2, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (f2 == -1 || write(f2, "second\n", 7) != 7)
        perror("write h2");
    mark(303);

    rc = hold(f1, 0);
    printf("hold off: devctl=%d (%s)\n", rc, rc ? strerror(rc) : "ok");
    rc = fsync(f1);
    printf("fsync after release: %d (%s)\n", rc, rc ? strerror(errno) : "ok");
    mark(304);

    close(f1);
    close(f2);
    close(mfd);
    return 0;
}
