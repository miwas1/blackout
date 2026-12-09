/* Throwaway (Phase 1): write marker block k to a raw partition on the logged disk.
 * Usage: mark <raw-device> <k>
 * The block is "BLKOUTMK" followed by k as a little-endian 64-bit integer. */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc != 3) {
        fprintf(stderr, "usage: mark <raw-device> <k>\n");
        return 2;
    }
    unsigned char blk[512];
    uint64_t k = strtoull(argv[2], NULL, 0);
    memset(blk, 0, sizeof blk);
    memcpy(blk, "BLKOUTMK", 8);
    memcpy(blk + 8, &k, sizeof k);

    int fd = open(argv[1], O_WRONLY | O_SYNC);
    if (fd == -1) {
        perror("open");
        return 1;
    }
    if (pwrite(fd, blk, sizeof blk, 0) != (ssize_t)sizeof blk) {
        perror("pwrite");
        return 1;
    }
    if (fsync(fd) == -1)
        printf("mark %llu: fsync: %s\n", (unsigned long long)k, strerror(errno));
    close(fd);
    printf("mark %llu written\n", (unsigned long long)k);
    return 0;
}
