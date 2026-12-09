/*
 * diagread: reads the demo diagnostic log the way a service tool would. QNX 8.0, built with qcc.
 * Blackout runs it as the scenario's rules on every recovered disk; exit 0 means the rule holds.
 *
 *   diagread verify      every event is readable, in order, exactly once, and none of the
 *                        three events saved before this run has gone
 *   diagread has <id>    event <id> is readable
 */
#include "diaglog.h"

#define SAVED_BEFORE 3

static int read_all(int *ids, int *count)
{
    static char names[DLOG_MAX_SEGMENTS][DLOG_NAME_LEN];
    int segments = dlog_index(names);
    *count = 0;
    for (int i = 0; i < segments; i++) {
        if (dlog_events(names[i], ids, count) == -1) {
            printf("FAIL: the index lists %s, which does not exist\n", names[i]);
            return -1;
        }
    }
    dlog_events("active.log", ids, count); /* no active log yet is not an error */
    return 0;
}

static int verify(void)
{
    static int ids[DLOG_MAX_EVENTS];
    int count;
    if (read_all(ids, &count) == -1)
        return 1;
    for (int i = 0; i < count; i++) {
        if (ids[i] > i + 1) {
            printf("FAIL: event %d cannot be read (the reader finds %d after %d)\n", i + 1, ids[i], i);
            return 1;
        }
        if (ids[i] < i + 1) {
            printf("FAIL: event %d is read more than once or out of order\n", ids[i]);
            return 1;
        }
    }
    if (count < SAVED_BEFORE) {
        printf("FAIL: only %d event(s) can be read; event %d was saved before this run\n", count, count + 1);
        return 1;
    }
    printf("OK: %d events readable, in order, each exactly once\n", count);
    return 0;
}

static int has(int id)
{
    static int ids[DLOG_MAX_EVENTS];
    int count;
    if (read_all(ids, &count) == -1)
        return 1;
    for (int i = 0; i < count; i++) {
        if (ids[i] == id) {
            printf("OK: event %d is readable\n", id);
            return 0;
        }
    }
    printf("FAIL: event %d was reported saved but cannot be read\n", id);
    return 1;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "verify") == 0)
        return verify();
    if (argc == 3 && strcmp(argv[1], "has") == 0)
        return has(atoi(argv[2]));
    fprintf(stderr, "usage: diagread verify | has <id>\n");
    return 2;
}
