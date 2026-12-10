/*
 * mmap_writer: tiny QNX 8.0 test program that updates a file through a writable
 * shared memory map (PROT_WRITE | MAP_SHARED). Blackout cannot observe stores
 * through a mapping, so running this workload must exit 3 (incomplete evidence)
 * rather than falsely reporting 0 findings.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    const char *path = argc > 1 ? argv[1] : "/mmaptest/data.bin";
    int fd = open(path, O_RDWR | O_CREAT, 0644);
    if (fd == -1) {
        fprintf(stderr, "mmap_writer: open %s: %s\n", path, strerror(errno));
        return 2;
    }
    if (ftruncate(fd, 4096) == -1) {
        fprintf(stderr, "mmap_writer: ftruncate: %s\n", strerror(errno));
        close(fd);
        return 2;
    }
    char *p = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) {
        fprintf(stderr, "mmap_writer: mmap: %s\n", strerror(errno));
        close(fd);
        return 2;
    }
    memcpy(p, "MAPPED-OK\n", 10);
    if (msync(p, 4096, MS_SYNC) == -1) {
        fprintf(stderr, "mmap_writer: msync: %s\n", strerror(errno));
        munmap(p, 4096);
        close(fd);
        return 2;
    }
    munmap(p, 4096);
    close(fd);
    puts("MMAP DONE");
    return 0;
}
