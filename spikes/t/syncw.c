/* Throwaway (Phase 1): does sync() return before its snapshot is on disk?
 * Usage: syncw <file> <raw-marker-device> <k>
 * Writes the file, calls sync(), then at once writes marker k. The host log shows
 * whether the snapshot's flush and superblock write come before or after the marker. */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc != 4) {
        fprintf(stderr, "usage: syncw <file> <raw-marker-device> <k>\n");
        return 2;
    }
    unsigned char blk[512];
    uint64_t k = strtoull(argv[3], NULL, 0);
    memset(blk, 0, sizeof blk);
    memcpy(blk, "BLKOUTMK", 8);
    memcpy(blk + 8, &k, sizeof k);

    int mfd = open(argv[2], O_WRONLY | O_SYNC);
    int fd = open(argv[1], O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (mfd == -1 || fd == -1) {
        perror("open");
        return 1;
    }
    if (write(fd, "synced\n", 7) != 7)
        perror("write");
    sync();
    if (pwrite(mfd, blk, sizeof blk, 0) != (ssize_t)sizeof blk)
        perror("marker");
    close(fd);
    close(mfd);
    printf("syncw %llu done\n", (unsigned long long)k);
    return 0;
}
