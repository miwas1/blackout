/* Throwaway: does fdatasync() commit an fs-qnx6 snapshot before it returns, like fsync()?
 * Usage: fdsync <file> <raw-marker-device> <k>
 * Writes the file, calls fdatasync(), then at once writes marker k. */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc != 4)
        return 2;
    unsigned char blk[512];
    uint64_t k = strtoull(argv[3], NULL, 0);
    memset(blk, 0, sizeof blk);
    memcpy(blk, "BLKOUTMK", 8);
    memcpy(blk + 8, &k, sizeof k);
    int mfd = open(argv[2], O_WRONLY | O_SYNC);
    int fd = open(argv[1], O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (mfd == -1 || fd == -1 || write(fd, "datasynced\n", 11) != 11)
        return 1;
    int rc = fdatasync(fd);
    if (pwrite(mfd, blk, sizeof blk, 0) != (ssize_t)sizeof blk)
        return 1;
    printf("fdsync %llu: fdatasync returned %d\n", (unsigned long long)k, rc);
    return 0;
}
