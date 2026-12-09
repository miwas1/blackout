/*
 * meter.h: on-disk state of the demo prepaid electricity meter, shared by meterd and meterctl.
 *
 * The meter keeps its state in a directory on the device's fs-qnx6 data filesystem
 * (METER_DIR, default /meter):
 *
 *   balance       remaining credit as one decimal number and a newline
 *   tokens.used   the ledger: one line per credit, "<token> <amount>". The opening credit
 *                 is the entry named "opening"; every other entry is a spent recharge token.
 *   commit.log    fixed builds only: one line per recharge, "<token> <amount> <balance> <crc>"
 *
 * The invariant a meter must keep: the balance equals the sum of the ledger's amounts
 * (this demo has no consumption). A used token with no credit means the customer
 * paid for nothing; credit with no used token means the token can be spent twice.
 */
#ifndef METER_H
#define METER_H

#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define METER_MAX_TOKENS 256
#define METER_TOKEN_LEN 32
#define METER_OPENING "opening"

struct meter_tokens {
    int count;
    char token[METER_MAX_TOKENS][METER_TOKEN_LEN];
    long long amount[METER_MAX_TOKENS];
};

static inline const char *meter_path(const char *name)
{
    static char buf[4][256];
    static int slot;
    const char *dir = getenv("METER_DIR");
    char *p = buf[slot++ & 3];
    snprintf(p, sizeof buf[0], "%s/%s", dir ? dir : "/meter", name);
    return p;
}

/* Reads a whole small file. Returns its length, or -1 if it cannot be opened. */
static inline int meter_slurp(const char *path, char *out, size_t cap)
{
    int fd = open(path, O_RDONLY);
    if (fd == -1)
        return -1;
    ssize_t n = read(fd, out, cap - 1);
    close(fd);
    if (n < 0)
        return -1;
    out[n] = '\0';
    return (int)n;
}

/* Returns 0 and the balance, or -1 if the file is missing, empty or not a number. */
static inline int meter_read_balance(long long *balance)
{
    char buf[64], *end;
    if (meter_slurp(meter_path("balance"), buf, sizeof buf) <= 0)
        return -1;
    *balance = strtoll(buf, &end, 10);
    return (end == buf || (*end != '\n' && *end != '\0')) ? -1 : 0;
}

/* Returns 0 and the used tokens; a missing file counts as no tokens. */
static inline int meter_read_tokens(struct meter_tokens *t)
{
    static char buf[METER_MAX_TOKENS * 64];
    t->count = 0;
    if (meter_slurp(meter_path("tokens.used"), buf, sizeof buf) < 0)
        return 0;
    for (char *line = strtok(buf, "\n"); line && t->count < METER_MAX_TOKENS; line = strtok(NULL, "\n")) {
        if (sscanf(line, "%31s %lld", t->token[t->count], &t->amount[t->count]) == 2)
            t->count++;
    }
    return 0;
}

static inline int meter_token_used(const struct meter_tokens *t, const char *token)
{
    for (int i = 0; i < t->count; i++)
        if (strcmp(t->token[i], token) == 0)
            return 1;
    return 0;
}

static inline uint32_t meter_crc32(const char *s)
{
    uint32_t crc = 0xFFFFFFFFu;
    for (; *s; s++) {
        crc ^= (unsigned char)*s;
        for (int i = 0; i < 8; i++)
            crc = (crc >> 1) ^ (0xEDB88320u & (uint32_t) - (int32_t)(crc & 1));
    }
    return ~crc;
}

#endif
