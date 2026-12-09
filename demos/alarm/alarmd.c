/*
 * alarmd: demo alarm manager for a patient monitor. QNX 8.0, built with qcc.
 * All alarms and operators are synthetic.
 *
 *   alarmd init                      three active alarms, an empty audit trail
 *   alarmd ack <alarm> <operator>    an operator acknowledges an alarm
 *   alarmd recover                   run at boot
 *
 * Two builds:
 *
 *   default         updates the status the display shows and fsyncs it, tells the operator
 *                   "ACK SAVED", and only then appends and fsyncs the audit record. A power
 *                   cut in between leaves an acknowledged alarm nobody can account for.
 *
 *   -DALARM_FIXED   writes the audit record first and makes it durable, then the status, and
 *                   reports only when both are durable. Recovery replays the audit trail, so
 *                   an audited acknowledgment is never missing from the display either.
 */
#include <errno.h>
#include <stdarg.h>

#include "alarm.h"

static void die(const char *what)
{
    fprintf(stderr, "alarmd: %s: %s\n", what, strerror(errno));
    exit(2);
}

static void say(const char *fmt, ...)
{
    char line[160];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    if (write(STDOUT_FILENO, line, (size_t)n) != n)
        die("stdout");
}

static int slot_of(const struct alarm *alarms, int count, int id)
{
    for (int i = 0; i < count; i++)
        if (alarms[i].id == id)
            return i;
    return -1;
}

/* Overwrites one alarm's record in place and makes it durable. */
static void store_status(int slot, const struct alarm *a)
{
    char rec[ALARM_RECORD + 1];
    alarm_record(a, rec);
    int fd = open(alarm_path("alarms.state"), O_WRONLY);
    if (fd == -1)
        die("alarms.state");
    if (pwrite(fd, rec, ALARM_RECORD, (off_t)slot * ALARM_RECORD) != ALARM_RECORD)
        die("alarms.state");
    if (fsync(fd) == -1)
        die("fsync alarms.state");
    close(fd);
}

/* Appends one acknowledgment to the audit trail and makes it durable. */
static void store_audit(int alarm_id, int operator_id)
{
    char line[64];
    int n = snprintf(line, sizeof line, "AUDIT ACK alarm=%d operator=%d\n", alarm_id, operator_id);
    int fd = open(alarm_path("audit.log"), O_WRONLY | O_APPEND);
    if (fd == -1)
        die("audit.log");
    if (write(fd, line, (size_t)n) != n)
        die("audit.log");
    if (fsync(fd) == -1)
        die("fsync audit.log");
    close(fd);
}

static int cmd_init(void)
{
    const int ids[] = {5, 6, 7};
    char rec[ALARM_RECORD + 1];
    int fd = open(alarm_path("alarms.state"), O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd == -1)
        die("alarms.state");
    for (int i = 0; i < 3; i++) {
        struct alarm a = {ids[i], 0, 0};
        alarm_record(&a, rec);
        if (write(fd, rec, ALARM_RECORD) != ALARM_RECORD)
            die("alarms.state");
    }
    close(fd);
    fd = open(alarm_path("audit.log"), O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd == -1)
        die("audit.log");
    close(fd);
    say("3 alarms active, audit trail empty\n");
    return 0;
}

static int cmd_ack(int alarm_id, int operator_id)
{
    struct alarm alarms[ALARM_MAX];
    int count = alarm_load(alarms);
    int slot = count < 0 ? -1 : slot_of(alarms, count, alarm_id);
    if (slot < 0) {
        say("NO SUCH ALARM %d\n", alarm_id);
        return 1;
    }
    alarms[slot].acked = 1;
    alarms[slot].operator_id = operator_id;

#ifdef ALARM_FIXED
    store_audit(alarm_id, operator_id);   /* the accountable record first */
    store_status(slot, &alarms[slot]);
    say("ACK SAVED alarm=%d operator=%d\n", alarm_id, operator_id);
#else
    store_status(slot, &alarms[slot]);    /* the display updates at once */
    say("ACK SAVED alarm=%d operator=%d\n", alarm_id, operator_id);
    store_audit(alarm_id, operator_id);
#endif
    return 0;
}

static int cmd_recover(void)
{
    struct alarm alarms[ALARM_MAX];
    int count = alarm_load(alarms);
    if (count < 0) {
        say("alarm state unreadable\n");
        return 0;
    }
#ifdef ALARM_FIXED
    /* Replay the audit trail: an audited acknowledgment must show on the display. */
    static char buf[8192];
    int restored = 0, fd = open(alarm_path("audit.log"), O_RDONLY);
    ssize_t n = fd == -1 ? 0 : read(fd, buf, sizeof buf - 1);
    if (fd != -1)
        close(fd);
    buf[n > 0 ? n : 0] = '\0';
    for (char *line = strtok(buf, "\n"); line; line = strtok(NULL, "\n")) {
        int a, o, slot;
        if (sscanf(line, "AUDIT ACK alarm=%d operator=%d", &a, &o) != 2)
            continue;
        slot = slot_of(alarms, count, a);
        if (slot >= 0 && !(alarms[slot].acked && alarms[slot].operator_id == o)) {
            alarms[slot].acked = 1;
            alarms[slot].operator_id = o;
            store_status(slot, &alarms[slot]);
            restored++;
        }
    }
    say("audit trail replayed, %d status(es) restored\n", restored);
#else
    int acked = 0;
    for (int i = 0; i < count; i++)
        acked += alarms[i].acked;
    say("%d alarm(s), %d acknowledged; nothing to do\n", count, acked);
#endif
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "init") == 0)
        return cmd_init();
    if (argc == 2 && strcmp(argv[1], "recover") == 0)
        return cmd_recover();
    if (argc == 4 && strcmp(argv[1], "ack") == 0 && atoi(argv[2]) > 0 && atoi(argv[3]) > 0)
        return cmd_ack(atoi(argv[2]), atoi(argv[3]));
    fprintf(stderr, "usage: alarmd init | ack <alarm> <operator> | recover\n");
    return 2;
}
