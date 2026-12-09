/*
 * meterctl: checks the demo meter's stored state. QNX 8.0, built with qcc.
 * Blackout runs these as the scenario's rules on every recovered disk; exit 0 means the
 * rule holds.
 *
 *   meterctl verify            the balance equals the total of all used tokens
 *   meterctl has-credit <n>    the balance is at least n
 */
#include "meter.h"

static int verify(void)
{
    struct meter_tokens t;
    long long balance, total = 0;

    meter_read_tokens(&t);
    for (int i = 0; i < t.count; i++)
        total += t.amount[i];
    if (meter_read_balance(&balance) == -1) {
        printf("FAIL: the balance file is missing or unreadable\n");
        return 1;
    }
    if (balance != total) {
        printf("FAIL: %d used token(s) worth %lld, but the balance is %lld\n", t.count, total, balance);
        return 1;
    }
    printf("OK: balance %lld matches %d used token(s)\n", balance, t.count);
    return 0;
}

static int has_credit(long long want)
{
    long long balance;
    if (meter_read_balance(&balance) == -1) {
        printf("FAIL: the balance file is missing or unreadable\n");
        return 1;
    }
    if (balance < want) {
        printf("FAIL: balance is %lld, expected at least %lld\n", balance, want);
        return 1;
    }
    printf("OK: balance %lld is at least %lld\n", balance, want);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "verify") == 0)
        return verify();
    if (argc == 3 && strcmp(argv[1], "has-credit") == 0)
        return has_credit(atoll(argv[2]));
    fprintf(stderr, "usage: meterctl verify | has-credit <n>\n");
    return 2;
}
