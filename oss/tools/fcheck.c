/*
 * fcheck: small file checks for Blackout rules on programs that have no checker of their
 * own (an editor, a password tool, a daemon's state file). QNX 8.0, built with qcc.
 * Exit status 0 means the rule holds.
 *
 *   fcheck same <file> <ref>...            the file exists and equals one of the references
 *   fcheck absent-or-same <file> <ref>...  the file does not exist, or equals one of them
 *   fcheck exists <file>                   the file exists
 *   fcheck absent <file>                   the file does not exist
 *   fcheck nonempty <file>                 the file exists and is not empty
 *   fcheck has <file> <text>               some line of the file contains the text
 *   fcheck lacks <file> <text>             no line of the file contains the text
 *   fcheck lines <file> <text> <n>         exactly n lines contain the text
 *   fcheck min-lines <file> <text> <n>     at least n lines contain the text
 *   fcheck occurs <text> <n> <file>...     the text occurs at least n times in those files
 *                                          together (binary files too; a missing file counts 0)
 */
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define CAP (1 << 20)

/* Reads a whole file. Returns its length, or -1 if it cannot be opened. */
static long slurp(const char *path, char *buf)
{
    int fd = open(path, O_RDONLY);
    long total = 0;
    ssize_t n;
    if (fd == -1)
        return -1;
    while (total < CAP - 1 && (n = read(fd, buf + total, (size_t)(CAP - 1 - total))) > 0)
        total += n;
    close(fd);
    buf[total] = '\0';
    return total;
}

static long count_lines_with(char *buf, const char *text)
{
    long count = 0;
    for (char *line = strtok(buf, "\n"); line; line = strtok(NULL, "\n"))
        count += strstr(line, text) != NULL;
    return count;
}

int main(int argc, char **argv)
{
    static char a[CAP], b[CAP];
    struct stat st;

    if (argc < 3) {
        fprintf(stderr, "usage: fcheck <check> <file> [arguments]; see the top of fcheck.c\n");
        return 2;
    }
    const char *cmd = argv[1], *file = argv[2];

    if (strcmp(cmd, "occurs") == 0 && argc >= 5) {
        long want = atol(argv[3]), total = 0;
        size_t tl = strlen(argv[2]);
        for (int i = 4; i < argc; i++) {
            long len = slurp(argv[i], a);
            for (long at = 0; len >= (long)tl && at + (long)tl <= len; at++)
                total += memcmp(a + at, argv[2], tl) == 0;
        }
        printf("%s: '%s' occurs %ld time(s); %ld expected\n", total >= want ? "OK" : "FAIL", argv[2], total, want);
        return total >= want ? 0 : 1;
    }
    int there = stat(file, &st) == 0;

    if (strcmp(cmd, "exists") == 0 || strcmp(cmd, "absent") == 0 || strcmp(cmd, "nonempty") == 0) {
        int ok = strcmp(cmd, "exists") == 0 ? there
               : strcmp(cmd, "absent") == 0 ? !there : there && st.st_size > 0;
        printf("%s: %s %s\n", ok ? "OK" : "FAIL", file,
               !there ? "does not exist" : st.st_size == 0 ? "exists and is empty" : "exists");
        return ok ? 0 : 1;
    }
    if (strcmp(cmd, "same") == 0 || strcmp(cmd, "absent-or-same") == 0) {
        if (!there) {
            int ok = strcmp(cmd, "absent-or-same") == 0;
            printf("%s: %s does not exist\n", ok ? "OK" : "FAIL", file);
            return ok ? 0 : 1;
        }
        long la = slurp(file, a);
        for (int i = 3; i < argc; i++) {
            long lb = slurp(argv[i], b);
            if (lb == -1) {
                fprintf(stderr, "fcheck: cannot read reference %s\n", argv[i]);
                return 2;
            }
            if (la == lb && memcmp(a, b, (size_t)la) == 0) {
                const char *name = strrchr(argv[i], '/');
                printf("OK: %s holds %s\n", file, name ? name + 1 : argv[i]);
                return 0;
            }
        }
        printf("FAIL: %s (%ld bytes) is none of the expected versions\n", file, la);
        return 1;
    }
    if (argc >= 4 && (strcmp(cmd, "has") == 0 || strcmp(cmd, "lacks") == 0 ||
                      strcmp(cmd, "lines") == 0 || strcmp(cmd, "min-lines") == 0)) {
        long n = there && slurp(file, a) >= 0 ? count_lines_with(a, argv[3]) : 0;
        int ok;
        if (strcmp(cmd, "has") == 0) ok = n > 0;
        else if (strcmp(cmd, "lacks") == 0) ok = n == 0;
        else if (argc < 5) return 2;
        else if (strcmp(cmd, "lines") == 0) ok = n == atol(argv[4]);
        else ok = n >= atol(argv[4]);
        printf("%s: %ld line(s) of %s contain '%s'%s\n", ok ? "OK" : "FAIL", n, file, argv[3],
               there ? "" : " (the file does not exist)");
        return ok ? 0 : 1;
    }
    return 2;
}
