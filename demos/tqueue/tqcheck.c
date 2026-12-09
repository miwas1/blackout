/*
 * tqcheck: looks at the demo telemetry queue the way the uploader would. QNX 8.0, qcc.
 * Blackout runs it as the scenario's rules on every recovered disk; exit 0 means the rule holds.
 *
 *   tqcheck consistent <n>   the queued readings have ids 1, 2, 3, ... with none missing and
 *                            none twice, and at least the n accepted before this run are there
 *   tqcheck has <id>         reading <id> is queued for upload
 */
#include "tqueue.h"

/* How many readings the uploader would send, or -1 after printing why the queue is unusable. */
static int queued(void)
{
    static int ids[TQ_MAX];
    int count = tq_meta_count();
    int records = tq_records(ids);
    if (count < 0) {
        printf("FAIL: the queue metadata is missing or unreadable\n");
        return -1;
    }
    if (count > records) {
        printf("FAIL: the metadata counts %d readings but only %d can be read\n", count, records);
        return -1;
    }
    for (int i = 0; i < count; i++) {
        if (ids[i] != i + 1) {
            printf("FAIL: position %d holds reading %d: an id is %s\n", i + 1, ids[i],
                   ids[i] > i + 1 ? "missing" : "queued twice");
            return -1;
        }
    }
    return count;
}

int main(int argc, char **argv)
{
    if (argc != 3 || (strcmp(argv[1], "consistent") && strcmp(argv[1], "has"))) {
        fprintf(stderr, "usage: tqcheck consistent <n> | has <id>\n");
        return 2;
    }
    int want = atoi(argv[2]);
    int count = queued();
    if (count < 0)
        return 1;
    if (strcmp(argv[1], "consistent") == 0) {
        if (count < want) {
            printf("FAIL: the queue holds %d reading(s); %d were accepted before this run\n", count, want);
            return 1;
        }
        printf("OK: %d readings queued, ids 1 to %d, each once\n", count, count);
        return 0;
    }
    if (want > count) {
        printf("FAIL: reading %d was accepted but is not queued for upload (the queue ends at %d)\n",
               want, count);
        return 1;
    }
    printf("OK: reading %d is queued for upload\n", want);
    return 0;
}
