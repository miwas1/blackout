/*
 * alarmcheck: audits the demo patient-monitor alarm store. QNX 8.0, built with qcc.
 * Blackout runs it as the scenario's rules on every recovered disk; exit 0 means the rule holds.
 *
 *   alarmcheck audit                     every acknowledgment the display shows has its audit
 *                                        record, with the same alarm and operator
 *   alarmcheck saved <alarm> <operator>  that acknowledgment shows on the display and is in
 *                                        the audit trail
 */
#include "alarm.h"

int main(int argc, char **argv)
{
    struct alarm alarms[ALARM_MAX];
    int count = alarm_load(alarms);
    if (count < 0) {
        printf("FAIL: the alarm state is missing or damaged\n");
        return 1;
    }
    if (argc == 2 && strcmp(argv[1], "audit") == 0) {
        int acked = 0;
        for (int i = 0; i < count; i++) {
            if (!alarms[i].acked)
                continue;
            acked++;
            if (!alarm_audited(alarms[i].id, alarms[i].operator_id)) {
                printf("FAIL: alarm %d shows as acknowledged by operator %d, but the audit trail "
                       "has no record of it\n", alarms[i].id, alarms[i].operator_id);
                return 1;
            }
        }
        printf("OK: %d alarm(s), %d acknowledged, each with its audit record\n", count, acked);
        return 0;
    }
    if (argc == 4 && strcmp(argv[1], "saved") == 0) {
        int alarm_id = atoi(argv[2]), operator_id = atoi(argv[3]);
        for (int i = 0; i < count; i++) {
            if (alarms[i].id != alarm_id)
                continue;
            if (!(alarms[i].acked && alarms[i].operator_id == operator_id)) {
                printf("FAIL: alarm %d does not show as acknowledged by operator %d\n", alarm_id, operator_id);
                return 1;
            }
            if (!alarm_audited(alarm_id, operator_id)) {
                printf("FAIL: alarm %d shows as acknowledged by operator %d, but the audit trail "
                       "has no record of it\n", alarm_id, operator_id);
                return 1;
            }
            printf("OK: alarm %d acknowledged by operator %d, with its audit record\n", alarm_id, operator_id);
            return 0;
        }
        printf("FAIL: alarm %d is not in the alarm state\n", alarm_id);
        return 1;
    }
    fprintf(stderr, "usage: alarmcheck audit | saved <alarm> <operator>\n");
    return 2;
}
