/*
 * lmdbdrv: a small command-line driver for LMDB, so that Blackout can run it on QNX.
 * Built with qcc for QNX 8.0 against the unmodified LMDB sources in oss/vendor/lmdb.
 *
 * LMDB's own tools cover importing, copying and dumping, but none of them commits one
 * transaction with a chosen set of environment flags and says when the commit returned.
 * This does: it opens the environment with the flags named on the command line, performs
 * one operation, and prints a line at each point an application would treat as "done".
 *
 *   lmdbdrv <dir> <flags> put <key> <value>   one write transaction; prints "committed <key>"
 *                                             when mdb_txn_commit returns, and "closed <key>"
 *                                             after mdb_env_close
 *   lmdbdrv <dir> <flags> is <key> <value>    exit 0 if the key has that value
 *   lmdbdrv <dir> <flags> oneof <key> <a> <b> exit 0 if the value is a or b ("-" is missing)
 *   lmdbdrv <dir> <flags> check               walk every key and value; prints the count
 *   lmdbdrv <dir> <flags> count <a> <b>       exit 0 if the number of keys is a or b
 *   lmdbdrv <dir> <flags> backup-ok <n>       exit 0 if there is no data file yet, or the
 *                                             environment opens and holds exactly n keys
 *
 * <flags> is a comma-separated list of: default, nosync, nometasync, nolock, rdonly.
 * Exit status: 0 done or the check holds, 1 it does not, 2 usage.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include <lmdb.h>

static MDB_env *env;

static void say(const char *what, const char *key)
{
    char line[128];
    int n = snprintf(line, sizeof line, "%s %s\n", what, key);
    if (write(STDOUT_FILENO, line, (size_t)n) != n)
        exit(2);
}

static unsigned parse_flags(const char *text)
{
    unsigned flags = 0;
    char copy[128], *word;
    snprintf(copy, sizeof copy, "%s", text);
    for (word = strtok(copy, ","); word; word = strtok(NULL, ",")) {
        if (strcmp(word, "nosync") == 0) flags |= MDB_NOSYNC;
        else if (strcmp(word, "nometasync") == 0) flags |= MDB_NOMETASYNC;
        else if (strcmp(word, "nolock") == 0) flags |= MDB_NOLOCK;
        else if (strcmp(word, "rdonly") == 0) flags |= MDB_RDONLY;
        else if (strcmp(word, "default") != 0) {
            fprintf(stderr, "lmdbdrv: unknown flag '%s'\n", word);
            exit(2);
        }
    }
    return flags;
}

static int fail(const char *what, int rc)
{
    printf("FAIL: %s: %s\n", what, mdb_strerror(rc));
    return 1;
}

/* Reads one key as text. Returns 0, MDB_NOTFOUND, or another LMDB error. */
static int read_key(const char *key, char *out, size_t cap)
{
    MDB_txn *txn;
    MDB_dbi dbi;
    MDB_val k = {strlen(key), (void *)key}, v;
    int rc = mdb_txn_begin(env, NULL, MDB_RDONLY, &txn);
    if (rc)
        return rc;
    rc = mdb_dbi_open(txn, NULL, 0, &dbi);
    if (!rc)
        rc = mdb_get(txn, dbi, &k, &v);
    if (!rc)
        snprintf(out, cap, "%.*s", (int)v.mv_size, (char *)v.mv_data);
    mdb_txn_abort(txn);
    return rc;
}

static int matches(const char *key, const char *want, char *got, size_t cap)
{
    int rc = read_key(key, got, cap);
    if (rc == MDB_NOTFOUND)
        snprintf(got, cap, "missing");
    else if (rc)
        snprintf(got, cap, "unreadable (%s)", mdb_strerror(rc));
    return strcmp(want, "-") == 0 ? rc == MDB_NOTFOUND : rc == 0 && strcmp(got, want) == 0;
}

/* Walks the whole database, touching every key and value. Returns the count or -1. */
static long walk(void)
{
    MDB_txn *txn;
    MDB_dbi dbi;
    MDB_cursor *cur;
    MDB_val k, v;
    long count = 0;
    unsigned long sum = 0;
    int rc = mdb_txn_begin(env, NULL, MDB_RDONLY, &txn);
    if (rc)
        return -1;
    if (mdb_dbi_open(txn, NULL, 0, &dbi) || mdb_cursor_open(txn, dbi, &cur)) {
        mdb_txn_abort(txn);
        return -1;
    }
    while ((rc = mdb_cursor_get(cur, &k, &v, MDB_NEXT)) == 0) {
        for (size_t i = 0; i < k.mv_size; i++) sum += ((unsigned char *)k.mv_data)[i];
        for (size_t i = 0; i < v.mv_size; i++) sum += ((unsigned char *)v.mv_data)[i];
        count++;
    }
    mdb_cursor_close(cur);
    mdb_txn_abort(txn);
    (void)sum;
    return rc == MDB_NOTFOUND ? count : -1;
}

int main(int argc, char **argv)
{
    char got[256], path[300];
    struct stat st;
    int rc;

    if (argc < 4) {
        fprintf(stderr, "usage: lmdbdrv <dir> <flags> <command> [arguments]; see the top of lmdbdrv.c\n");
        return 2;
    }
    const char *dir = argv[1], *cmd = argv[3];
    unsigned flags = parse_flags(argv[2]);

    if (strcmp(cmd, "backup-ok") == 0 && argc == 5) {
        snprintf(path, sizeof path, "%s/data.mdb", dir);
        if (stat(path, &st) == -1) {
            printf("OK: there is no backup yet\n");
            return 0;
        }
    }
    if ((rc = mdb_env_create(&env)) || (rc = mdb_env_open(env, dir, flags, 0644)))
        return fail("the environment does not open", rc);

    if (strcmp(cmd, "put") == 0 && argc == 6) {
        MDB_txn *txn;
        MDB_dbi dbi;
        MDB_val k = {strlen(argv[4]), argv[4]}, v = {strlen(argv[5]), argv[5]};
        if ((rc = mdb_txn_begin(env, NULL, 0, &txn)) || (rc = mdb_dbi_open(txn, NULL, 0, &dbi)) ||
            (rc = mdb_put(txn, dbi, &k, &v, 0)) || (rc = mdb_txn_commit(txn)))
            return fail("the write did not commit", rc);
        say("committed", argv[4]);
        mdb_env_close(env);
        say("closed", argv[4]);
        return 0;
    }
    if (strcmp(cmd, "is") == 0 && argc == 6) {
        if (matches(argv[4], argv[5], got, sizeof got)) {
            printf("OK: %s is %s\n", argv[4], got);
            return 0;
        }
        printf("FAIL: %s is %s, not %s\n", argv[4], got, argv[5]);
        return 1;
    }
    if (strcmp(cmd, "oneof") == 0 && argc == 7) {
        if (matches(argv[4], argv[5], got, sizeof got) || matches(argv[4], argv[6], got, sizeof got)) {
            printf("OK: %s is %s\n", argv[4], got);
            return 0;
        }
        printf("FAIL: %s is %s; it should be %s or %s\n", argv[4], got, argv[5], argv[6]);
        return 1;
    }
    long n = walk();
    if (n < 0) {
        printf("FAIL: the environment opens but not every record can be read\n");
        return 1;
    }
    if (strcmp(cmd, "check") == 0) {
        printf("OK: %ld records read\n", n);
        return 0;
    }
    if ((strcmp(cmd, "count") == 0 && argc == 6) || (strcmp(cmd, "backup-ok") == 0 && argc == 5)) {
        long a = atol(argv[4]), b = argc == 6 ? atol(argv[5]) : a;
        if (n == a || n == b) {
            printf("OK: %ld records\n", n);
            return 0;
        }
        printf(argc == 6 ? "FAIL: %ld records; expected %ld or %ld\n" : "FAIL: %ld records; expected %ld\n", n, a, b);
        return 1;
    }
    return 2;
}
