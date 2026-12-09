/*
 * blackout-helper: small guest-side tool used by the Blackout host. QNX 8.0, built with qcc.
 *
 *   blackout-helper settle <mount-point> <raw-marker-device>
 *
 * Makes the current contents of the fs-qnx6 filesystem at <mount-point> its stable snapshot
 * (fsync on a descriptor in that filesystem) and writes marker 0, the "before the first
 * call" position, to the marker partition. Run once after the scenario's setup command.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static int settle(const char *mount, const char *markdev)
{
    unsigned char blk[512];
    int fd = open(mount, O_RDONLY);
    if (fd == -1) {
        fprintf(stderr, "blackout-helper: open %s: %s\n", mount, strerror(errno));
        return 1;
    }
    if (fsync(fd) == -1) {
        fprintf(stderr, "blackout-helper: fsync %s: %s\n", mount, strerror(errno));
        return 1;
    }
    close(fd);

    int mfd = open(markdev, O_WRONLY | O_SYNC);
    if (mfd == -1) {
        fprintf(stderr, "blackout-helper: open %s: %s\n", markdev, strerror(errno));
        return 1;
    }
    memset(blk, 0, sizeof blk);
    memcpy(blk, "BLKOUTMK", 8); /* pid 0, sequence 0 */
    if (pwrite(mfd, blk, sizeof blk, 0) != (ssize_t)sizeof blk) {
        fprintf(stderr, "blackout-helper: marker write: %s\n", strerror(errno));
        return 1;
    }
    close(mfd);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 4 && strcmp(argv[1], "settle") == 0)
        return settle(argv[2], argv[3]);
    fprintf(stderr, "usage: blackout-helper settle <mount-point> <raw-marker-device>\n");
    return 2;
}
