/*
 * alarm.h: on-disk layout of the demo patient-monitor alarm store, shared by alarmd and
 * alarmcheck. All alarms and operators are synthetic.
 *
 * Under ALARM_DIR (default /alarm) on the monitor's fs-qnx6 data filesystem:
 *
 *   alarms.state   one fixed-width record per alarm: "A <id> <status> <operator>"
 *                  status is ACTIVE or ACKED; operator is who acknowledged it, or 0
 *   audit.log      one line per operator action: "AUDIT ACK alarm=<id> operator=<id>"
 *
 * The display shows alarms.state. An acknowledgment that shows there must have its audit
 * record, with the same alarm and the same operator.
 */
#ifndef ALARM_H
#define ALARM_H

#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define ALARM_MAX 16
#define ALARM_RECORD 21 /* "A 0007 ACKED  000042\n" */

struct alarm {
    int id;
    int acked;
    int operator_id;
};

static inline const char *alarm_path(const char *name)
{
    static char buf[4][256];
    static int slot;
    const char *dir = getenv("ALARM_DIR");
    char *p = buf[slot++ & 3];
    snprintf(p, sizeof buf[0], "%s/%.64s", dir ? dir : "/alarm", name);
    return p;
}

static inline void alarm_record(const struct alarm *a, char *out)
{
    snprintf(out, ALARM_RECORD + 1, "A %04d %-6s %06d\n", a->id, a->acked ? "ACKED" : "ACTIVE",
             a->operator_id);
}

/* Reads alarms.state. Returns the number of alarms, or -1 if it is missing or damaged. */
static inline int alarm_load(struct alarm *out)
{
    char buf[ALARM_MAX * ALARM_RECORD + 1];
    int fd = open(alarm_path("alarms.state"), O_RDONLY);
    if (fd == -1)
        return -1;
    ssize_t n = read(fd, buf, sizeof buf - 1);
    close(fd);
    if (n <= 0 || n % ALARM_RECORD)
        return -1;
    int count = (int)(n / ALARM_RECORD);
    for (int i = 0; i < count; i++) {
        char status[8];
        if (sscanf(buf + i * ALARM_RECORD, "A %d %7s %d", &out[i].id, status, &out[i].operator_id) != 3)
            return -1;
        out[i].acked = strcmp(status, "ACKED") == 0;
    }
    return count;
}

/* Does the audit trail hold an acknowledgment of this alarm by this operator? */
static inline int alarm_audited(int alarm_id, int operator_id)
{
    static char buf[8192];
    int fd = open(alarm_path("audit.log"), O_RDONLY);
    if (fd == -1)
        return 0;
    ssize_t n = read(fd, buf, sizeof buf - 1);
    close(fd);
    if (n <= 0)
        return 0;
    buf[n] = '\0';
    for (char *line = strtok(buf, "\n"); line; line = strtok(NULL, "\n")) {
        int a, o;
        if (sscanf(line, "AUDIT ACK alarm=%d operator=%d", &a, &o) == 2 && a == alarm_id && o == operator_id)
            return 1;
    }
    return 0;
}

#endif
