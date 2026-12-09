/* Throwaway (Phase 1), gate 3: a small workload with nine file-changing calls.
 * Usage: wl <dir>
 *   1 open a (create)   2 write a "one"   3 open b (create)   4 write b "two"
 *   5 write a "three"   6 rename b -> c   7 unlink a          8 write c "four"
 *   9 fsync c (the program's own sync)
 */
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static void put(int fd, const char *s)
{
    if (write(fd, s, strlen(s)) != (ssize_t)strlen(s))
        perror("write");
}

int main(int argc, char **argv)
{
    char a[256], b[256], c[256];
    const char *dir = argc > 1 ? argv[1] : ".";
    snprintf(a, sizeof a, "%s/a", dir);
    snprintf(b, sizeof b, "%s/b", dir);
    snprintf(c, sizeof c, "%s/c", dir);

    int fa = open(a, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    put(fa, "one\n");
    int fb = open(b, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    put(fb, "two\n");
    put(fa, "three\n");
    if (rename(b, c) == -1)
        perror("rename");
    if (unlink(a) == -1)
        perror("unlink");
    put(fb, "four\n");
    if (fsync(fb) == -1)
        perror("fsync");
    close(fa);
    close(fb);
    printf("workload done\n");
    return 0;
}
