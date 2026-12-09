/* Throwaway (Phase 1): fsync each path given (file or directory). QNX 8.0, built with qcc. */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    int rc = 0;
    for (int i = 1; i < argc; i++) {
        int fd = open(argv[i], O_RDONLY);
        if (fd == -1) {
            printf("open %s: %s\n", argv[i], strerror(errno));
            rc = 1;
            continue;
        }
        if (fsync(fd) == -1) {
            printf("fsync %s: %s\n", argv[i], strerror(errno));
            rc = 1;
        } else {
            printf("fsync %s: ok\n", argv[i]);
        }
        close(fd);
    }
    return rc;
}
