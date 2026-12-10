/*
 * blackout-helper: small guest-side tool used by the Blackout host. QNX 8.0, built with qcc.
 *
 *   blackout-helper settle <mount-point> <raw-marker-device>
 *
 * Makes the current contents of the fs-qnx6 filesystem at <mount-point> its stable snapshot
 * (fsync on a descriptor in that filesystem) and writes marker 0, the "before the first
 * call" position, to the marker partition. Run once after the scenario's setup command.
 *
 *   blackout-helper limit <seconds> <command> [arguments]
 *
 * Runs the command and waits for it. If it has not finished after that many seconds, kills
 * it and everything it started, prints "did not finish within N seconds", and exits 124.
 * Otherwise exits with the command's own status. The host runs a scenario's recovery
 * command and each of its checks this way, so that one that never returns on a recovered
 * disk is reported instead of stopping the run.
 */
#include <devctl.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/dcmd_blk.h>
#include <sys/wait.h>
#include <unistd.h>

#define TIMED_OUT 124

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

/* Poll the Power-Safe dirty flag without asking the filesystem to commit. */
static int wait_snapshot(const char *mount, int seconds)
{
    int fd = open(mount, O_RDONLY);
    if (fd == -1) {
        fprintf(stderr, "blackout-helper: open %s: %s\n", mount, strerror(errno));
        return 1;
    }
    for (long waited_ms = 0;; waited_ms += 50) {
        struct fs_fileflags flags = {0};
        int status = devctl(fd, DCMD_FSYS_FILE_FLAGS, &flags, sizeof flags, NULL);
        if (status != EOK) {
            fprintf(stderr, "blackout-helper: read filesystem flags: %s\n", strerror(status));
            close(fd);
            return 1;
        }
        if (!(flags.bits[FS_FLAGS_GENERIC] & FS_FLAGS_DIRTY)) {
            close(fd);
            return 0;
        }
        if (waited_ms >= seconds * 1000L) {
            fprintf(stderr, "blackout-helper: filesystem is still dirty after %d seconds\n", seconds);
            close(fd);
            return TIMED_OUT;
        }
        usleep(50000);
    }
}

static int limit(int seconds, char **command)
{
    int status;
    pid_t child = fork();
    if (child == -1) {
        fprintf(stderr, "blackout-helper: fork: %s\n", strerror(errno));
        return 126;
    }
    if (child == 0) {
        setpgid(0, 0); /* its own group, so that whatever it starts can be killed with it */
        execvp(command[0], command);
        fprintf(stderr, "blackout-helper: %s: %s\n", command[0], strerror(errno));
        _exit(127);
    }
    setpgid(child, child);
    for (long waited_ms = 0;; waited_ms += 50) {
        pid_t done = waitpid(child, &status, WNOHANG);
        if (done == child)
            break;
        if (done == -1 && errno != EINTR) {
            fprintf(stderr, "blackout-helper: waitpid: %s\n", strerror(errno));
            return 126;
        }
        if (waited_ms >= seconds * 1000L) {
            kill(-child, SIGKILL);
            waitpid(child, &status, 0);
            printf("did not finish within %d seconds\n", seconds);
            return TIMED_OUT;
        }
        usleep(50000);
    }
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}

int main(int argc, char **argv)
{
    if (argc == 4 && strcmp(argv[1], "settle") == 0)
        return settle(argv[2], argv[3]);
    if (argc == 4 && strcmp(argv[1], "wait-snapshot") == 0 && atoi(argv[3]) > 0)
        return wait_snapshot(argv[2], atoi(argv[3]));
    if (argc >= 4 && strcmp(argv[1], "limit") == 0 && atoi(argv[2]) > 0)
        return limit(atoi(argv[2]), argv + 3);
    fprintf(stderr, "usage: blackout-helper settle <mount-point> <raw-marker-device>\n"
                    "       blackout-helper wait-snapshot <mount-point> <seconds>\n"
                    "       blackout-helper limit <seconds> <command> [arguments]\n");
    return 2;
}
