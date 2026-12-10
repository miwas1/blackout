/*
 * meterctl: checks the demo meter's stored state. QNX 8.0, built with qcc.
 * Blackout runs these as the scenario's rules on every recovered disk; exit 0 means the
 * rule holds.
 *
 *   meterctl verify            the balance equals the ledger's total: opening credit plus used tokens
 *   meterctl has-credit <n>    the balance is at least n
 *   meterctl credited-once <n> <token>    exact balance and one ledger entry for the token
 */
#include "meter.h"

static int verify(void)
{
    struct meter_tokens t;
    long long balance, total = 0;
    int tokens = 0;

    meter_read_tokens(&t);
    for (int i = 0; i < t.count; i++) {
        total += t.amount[i];
        tokens += strcmp(t.token[i], METER_OPENING) != 0;
    }
    if (meter_read_balance(&balance) == -1) {
        printf("FAIL: the balance file is missing or unreadable\n");
        return 1;
    }
    if (balance != total) {
        printf("FAIL: the ledger adds up to %lld with %d used token(s), but the balance is %lld\n",
               total, tokens, balance);
        return 1;
    }
    printf("OK: balance %lld matches the ledger, %d used token(s)\n", balance, tokens);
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

static int credited_once(long long want, const char *token)
{
    struct meter_tokens t;
    long long balance;
    int matches = 0;

    meter_read_tokens(&t);
    for (int i = 0; i < t.count; i++)
        matches += strcmp(t.token[i], token) == 0;
    if (meter_read_balance(&balance) == -1) {
        printf("FAIL: the balance file is missing or unreadable\n");
        return 1;
    }
    if (balance != want || matches != 1) {
        printf("FAIL: balance %lld (expected %lld), %d entries for token %s (expected 1)\n",
               balance, want, matches, token);
        return 1;
    }
    printf("OK: balance %lld and one entry for token %s\n", balance, token);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "verify") == 0)
        return verify();
    if (argc == 3 && strcmp(argv[1], "has-credit") == 0)
        return has_credit(atoll(argv[2]));
    if (argc == 4 && strcmp(argv[1], "credited-once") == 0)
        return credited_once(atoll(argv[2]), argv[3]);
    fprintf(stderr, "usage: meterctl verify | has-credit <n> | credited-once <n> <token>\n");
    return 2;
}
