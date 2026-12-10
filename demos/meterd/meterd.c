/*
 * meterd: demo prepaid electricity meter for Blackout. QNX 8.0, built with qcc.
 *
 *   meterd init [--balance <units>]     start with an opening credit (default 0)
 *   meterd recharge --token <token> --amount <units>
 *   meterd recover          run at every boot, before the meter serves requests
 *   meterd status
 *
 * Two builds of the same program:
 *
 *   default        the buggy recharge. It records the token as used and fsyncs it, then
 *                  rewrites the balance, tells the customer "RECHARGE OK", and only then
 *                  fsyncs the balance. A power cut in between leaves a spent token with
 *                  no credit, or no balance at all.
 *
 *   -DMETER_FIXED  the fixed recharge. It appends one commit record that carries the
 *                  token, the amount and the new balance, makes it durable, and only then
 *                  answers. Recovery replays the commit log.
 */
#include <errno.h>
#include <stdarg.h>

#include "meter.h"

static void die(const char *what)
{
    fprintf(stderr, "meterd: %s: %s\n", what, strerror(errno));
    exit(2);
}

static void put_file(const char *path, int flags, const char *text)
{
    int fd = open(path, flags, 0644);
    if (fd == -1)
        die(path);
    if (*text && write(fd, text, strlen(text)) != (ssize_t)strlen(text))
        die(path);
    close(fd);
}

static void say(const char *fmt, ...)
{
    char line[256];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    /* One unbuffered write: the answer leaves the process now, like a reply to a vendor. */
    if (write(STDOUT_FILENO, line, (size_t)n) != n)
        die("stdout");
}

static int parse_nonneg(const char *s, long long *out)
{
    char *end = NULL;
    if (!s || !*s)
        return -1;
    errno = 0;
    long long v = strtoll(s, &end, 10);
    if (errno == ERANGE || end == s || *end != '\0' || v < 0)
        return -1;
    *out = v;
    return 0;
}

static int cmd_init(long long opening)
{
    char line[128], body[96];

    /* The opening credit is a ledger entry like any other, so the books always add up. */
    snprintf(line, sizeof line, "%lld\n", opening);
    put_file(meter_path("balance"), O_WRONLY | O_CREAT | O_TRUNC, line);
    snprintf(line, sizeof line, "%s %lld\n", METER_OPENING, opening);
    put_file(meter_path("tokens.used"), O_WRONLY | O_CREAT | O_TRUNC, opening ? line : "");
#ifdef METER_FIXED
    snprintf(body, sizeof body, "%s %lld %lld", METER_OPENING, opening, opening);
    snprintf(line, sizeof line, "%s %08x\n", body, (unsigned)meter_crc32(body));
    put_file(meter_path("commit.log"), O_WRONLY | O_CREAT | O_TRUNC, opening ? line : "");
#else
    (void)body;
#endif
    say("meter initialised, balance %lld\n", opening);
    return 0;
}

#ifdef METER_FIXED

/* Writes the token list and the balance the plain way: no ordering, no sync. */
static void store_state(const struct meter_tokens *t, long long balance)
{
    char line[96];
    int fd = open(meter_path("tokens.used"), O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd == -1)
        die("tokens.used");
    for (int i = 0; i < t->count; i++) {
        int n = snprintf(line, sizeof line, "%s %lld\n", t->token[i], t->amount[i]);
        if (write(fd, line, (size_t)n) != n)
            die("tokens.used");
    }
    close(fd);
    snprintf(line, sizeof line, "%lld\n", balance);
    put_file(meter_path("balance"), O_WRONLY | O_CREAT | O_TRUNC, line);
}

/* Replays commit.log. Returns the number of valid records; fills tokens and balance. */
static int replay_commits(struct meter_tokens *t, long long *balance)
{
    static char buf[METER_MAX_TOKENS * 96];
    int valid = 0;
    t->count = 0;
    if (meter_slurp(meter_path("commit.log"), buf, sizeof buf) < 0)
        return 0;
    for (char *line = strtok(buf, "\n"); line; line = strtok(NULL, "\n")) {
        char token[METER_TOKEN_LEN], body[96];
        long long amount, after;
        unsigned crc;
        if (sscanf(line, "%31s %lld %lld %x", token, &amount, &after, &crc) != 4)
            break; /* a damaged tail ends the log */
        snprintf(body, sizeof body, "%s %lld %lld", token, amount, after);
        if (meter_crc32(body) != crc)
            break;
        if (t->count < METER_MAX_TOKENS) {
            strcpy(t->token[t->count], token);
            t->amount[t->count++] = amount;
        }
        *balance = after;
        valid++;
    }
    return valid;
}

static int cmd_recharge(const char *token, long long amount)
{
    struct meter_tokens t;
    long long balance = 0, next_balance = 0;
    char body[96], line[128];

    replay_commits(&t, &balance);
#ifndef METER_DUP_RETRY
    for (int i = 0; i < t.count; i++) {
        if (strcmp(t.token[i], token) == 0) {
            if (t.amount[i] == amount) {
                say("RECHARGE OK token=%s credited=%lld balance=%lld (already applied)\n",
                    token, amount, balance);
                return 0;
            }
            say("TOKEN ALREADY USED %s (conflicting amount)\n", token);
            return 1;
        }
    }
#endif
    if (t.count >= METER_MAX_TOKENS) {
        fprintf(stderr, "meterd: token ledger full (%d)\n", METER_MAX_TOKENS);
        return 2;
    }
    if (__builtin_add_overflow(balance, amount, &next_balance)) {
        fprintf(stderr, "meterd: balance overflow\n");
        return 2;
    }
    balance = next_balance;

    /* One record carries the token and the new balance: they become durable together. */
    snprintf(body, sizeof body, "%s %lld %lld", token, amount, balance);
    int n = snprintf(line, sizeof line, "%s %08x\n", body, (unsigned)meter_crc32(body));
    int fd = open(meter_path("commit.log"), O_WRONLY | O_APPEND);
    if (fd == -1)
        die("commit.log");
    if (write(fd, line, (size_t)n) != n)
        die("commit.log");
    if (fsync(fd) == -1)
        die("fsync commit.log");
    close(fd);

    say("RECHARGE OK token=%s credited=%lld balance=%lld\n", token, amount, balance);

    /* The commit is durable; the readable files can now be brought up to date at leisure. */
    strcpy(t.token[t.count], token);
    t.amount[t.count++] = amount;
    store_state(&t, balance);
    return 0;
}

static int cmd_recover(void)
{
    struct meter_tokens t;
    long long balance = 0;
    int n = replay_commits(&t, &balance);
    store_state(&t, balance);
    say("recovered from %d commit record(s): balance %lld, %d token(s) used\n", n, balance, t.count);
    return 0;
}

#else /* the buggy build */

static int cmd_recharge(const char *token, long long amount)
{
    struct meter_tokens t;
    long long balance;
    char line[96];

    if (meter_read_balance(&balance) == -1) {
        say("METER FAULT balance unreadable\n");
        return 2;
    }
    meter_read_tokens(&t);
    if (meter_token_used(&t, token)) {
        say("TOKEN ALREADY USED %s\n", token);
        return 1;
    }

    /* Step 1: burn the token so it can never be replayed, and make that durable. */
    int n = snprintf(line, sizeof line, "%s %lld\n", token, amount);
    int tfd = open(meter_path("tokens.used"), O_WRONLY | O_APPEND);
    if (tfd == -1)
        die("tokens.used");
    if (write(tfd, line, (size_t)n) != n)
        die("tokens.used");
    if (fsync(tfd) == -1)
        die("fsync tokens.used");
    close(tfd);

    /* Step 2: store the new balance. */
    long long next_balance = 0;
    if (__builtin_add_overflow(balance, amount, &next_balance)) {
        fprintf(stderr, "meterd: balance overflow\n");
        return 2;
    }
    balance = next_balance;
    n = snprintf(line, sizeof line, "%lld\n", balance);
    int bfd = open(meter_path("balance"), O_WRONLY | O_TRUNC);
    if (bfd == -1)
        die("balance");
    if (write(bfd, line, (size_t)n) != n)
        die("balance");

    /* Step 3: tell the customer. The balance is not durable yet. */
    say("RECHARGE OK token=%s credited=%lld balance=%lld\n", token, amount, balance);

    /* Step 4: now make the balance durable. */
    if (fsync(bfd) == -1)
        die("fsync balance");
    close(bfd);
    return 0;
}

static int cmd_recover(void)
{
    long long balance;
    if (meter_read_balance(&balance) == -1) {
        put_file(meter_path("balance"), O_WRONLY | O_CREAT | O_TRUNC, "0\n");
        say("balance unreadable, reset to factory default 0\n");
        return 0;
    }
    say("balance %lld is readable, nothing to do\n", balance);
    return 0;
}

#endif

static int cmd_status(void)
{
    struct meter_tokens t;
    long long balance;
    meter_read_tokens(&t);
    if (meter_read_balance(&balance) == -1)
        say("balance: UNREADABLE\n");
    else
        say("balance: %lld\n", balance);
    for (int i = 0; i < t.count; i++)
        say("%s: %s %lld\n", strcmp(t.token[i], METER_OPENING) ? "used token" : "ledger",
            t.token[i], t.amount[i]);
    return 0;
}

int main(int argc, char **argv)
{
    const char *token = NULL;
    long long amount = 0, opening = 0;

    if (argc < 2) {
        fprintf(stderr, "usage: meterd init [--balance N] | recharge --token T --amount N | "
                        "recover | status\n");
        return 2;
    }
    for (int i = 2; i + 1 < argc; i += 2) {
        if (strcmp(argv[i], "--token") == 0) {
            token = argv[i + 1];
        } else if (strcmp(argv[i], "--amount") == 0) {
            if (parse_nonneg(argv[i + 1], &amount) != 0) {
                fprintf(stderr, "meterd: invalid --amount\n");
                return 2;
            }
        } else if (strcmp(argv[i], "--balance") == 0) {
            if (parse_nonneg(argv[i + 1], &opening) != 0) {
                fprintf(stderr, "meterd: invalid --balance\n");
                return 2;
            }
        }
    }
    if (strcmp(argv[1], "init") == 0)
        return cmd_init(opening);
    if (strcmp(argv[1], "recover") == 0)
        return cmd_recover();
    if (strcmp(argv[1], "status") == 0)
        return cmd_status();
    if (strcmp(argv[1], "recharge") == 0 && token && amount > 0 && strlen(token) < METER_TOKEN_LEN)
        return cmd_recharge(token, amount);
    fprintf(stderr, "meterd: bad arguments\n");
    return 2;
}
