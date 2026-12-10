/*
 * fdbdrv: a small command-line driver for FlashDB, so that Blackout can run it on QNX.
 * Built with qcc for QNX 8.0 against the unmodified FlashDB sources in oss/vendor/flashdb.
 *
 * FlashDB is a library: it has no program of its own to run. This driver opens a database in
 * file mode the way FlashDB's Linux demo does, performs one operation, prints one line, and
 * closes. Every command opens the database first, and opening is FlashDB's recovery.
 *
 *   fdbdrv <dir> kv open                 open (first start formats and writes the defaults)
 *   fdbdrv <dir> kv open-nf              open with "not formatable" set (FDBDRV_NOT_FORMAT=1 in
 *                                        the environment does the same for every kv command)
 *   fdbdrv <dir> kv set <key> <value>    prints "OK set <key>=<value>"
 *   fdbdrv <dir> kv del <key>            prints "OK del <key>"
 *   fdbdrv <dir> kv reset                fdb_kv_set_default; prints "OK reset"
 *   fdbdrv <dir> kv count <key> <from> <to>   set <key> to from, from+1, ... to, one line each
 *   fdbdrv <dir> kv get <key>            prints the value; exit 1 if the key is missing
 *   fdbdrv <dir> kv is <key> <value>     exit 0 if the key has exactly that value
 *   fdbdrv <dir> kv oneof <key> <a> <b>  exit 0 if the value is a or b ("-" means missing)
 *   fdbdrv <dir> kv atleast <key> <n>    exit 0 if the value is a number >= n
 *   fdbdrv <dir> kv defaults             exit 0 if every default key exists
 *   fdbdrv <dir> kv reset-consistent <key>=<value>...
 *                                        exit 0 if all the listed keys have their values, or
 *                                        none of them exists and every default key does
 *
 *   fdbdrv <dir> ts open
 *   fdbdrv <dir> ts append <time> <text> prints "OK append <time>"
 *   fdbdrv <dir> ts fill <from> <to>     append records with those times, one line each
 *   fdbdrv <dir> ts clean                prints "OK clean"
 *   fdbdrv <dir> ts dump                 one line per record: time, status, text
 *   fdbdrv <dir> ts has <time>           exit 0 if a written record with that time reads back
 *   fdbdrv <dir> ts all-or-none <from> <to>   exit 0 if every one of those records is there,
 *                                        or none is
 *   fdbdrv <dir> ts gone <from> <to>     exit 0 if none of those records is there
 *   fdbdrv <dir> ts probe                append one more record and read it back
 *
 * Geometry: 256-byte sectors (FlashDB erases a sector with one write per 32 bytes, so small
 * sectors keep a run short); 4 sectors for the key-value database, 3 for the time series.
 * Every command gives FlashDB 20 seconds. If a call into the library has not returned by
 * then, the driver prints a FAIL line and exits 1, so that a start-up that never finishes on
 * a recovered disk is reported instead of hanging the run.
 * Exit status: 0 the command succeeded or the check holds, 1 it does not, 2 usage.
 */
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include <flashdb.h>

#define TIME_LIMIT 20

#define SEC_SIZE 256
#define KV_SECTORS 4
#define TS_SECTORS 3
#define TS_MAX_LEN 32

static uint32_t boot_count = 0;
static struct fdb_default_kv_node default_kvs[] = {
    {"username", "armink", 0},                         /* same defaults as FlashDB's demo */
    {"password", "123456", 0},
    {"boot_count", &boot_count, sizeof(boot_count)},
};
#define NDEFAULTS (sizeof default_kvs / sizeof default_kvs[0])

static struct fdb_kvdb kvdb;
static struct fdb_tsdb tsdb;
static fdb_time_t now_time;

static fdb_time_t get_time(void)
{
    return now_time;
}

static void say(const char *fmt, const char *a, const char *b)
{
    char line[256];
    int n = snprintf(line, sizeof line, fmt, a, b);
    if (write(STDOUT_FILENO, line, (size_t)n) != n)
        exit(2);
}

/* ------------------------------------------------------------------ key-value database */

static fdb_err_t kv_open(const char *dir, int not_formatable)
{
    static char path[256];
    struct fdb_default_kv defaults = {default_kvs, NDEFAULTS};
    uint32_t sec_size = SEC_SIZE, max_size = SEC_SIZE * KV_SECTORS;
    bool yes = true;

    snprintf(path, sizeof path, "%s/kv", dir);
    fdb_kvdb_control(&kvdb, FDB_KVDB_CTRL_SET_SEC_SIZE, &sec_size);
    fdb_kvdb_control(&kvdb, FDB_KVDB_CTRL_SET_MAX_SIZE, &max_size);
    fdb_kvdb_control(&kvdb, FDB_KVDB_CTRL_SET_FILE_MODE, &yes);
    if (not_formatable || getenv("FDBDRV_NOT_FORMAT"))
        fdb_kvdb_control(&kvdb, FDB_KVDB_CTRL_SET_NOT_FORMAT, &yes);
    return fdb_kvdb_init(&kvdb, "env", path, &defaults, NULL);
}

/* Reads a key as text. Returns 0 and fills out, or -1 if the key does not exist. */
static int kv_read(const char *key, char *out, size_t cap)
{
    struct fdb_blob blob;
    size_t len = fdb_kv_get_blob(&kvdb, key, fdb_blob_make(&blob, out, cap - 1));
    if (len == 0 || blob.saved.len == 0)
        return -1;
    out[len < cap - 1 ? len : cap - 1] = '\0';
    return 0;
}

static int kv_is(const char *key, const char *want)
{
    char got[160];
    if (strcmp(want, "-") == 0)
        return kv_read(key, got, sizeof got) == -1;
    return kv_read(key, got, sizeof got) == 0 && strcmp(got, want) == 0;
}

static int kv_defaults(void)
{
    char got[160];
    for (size_t i = 0; i < NDEFAULTS; i++) {
        if (kv_read(default_kvs[i].key, got, sizeof got) == -1) {
            printf("FAIL: default key '%s' does not exist\n", default_kvs[i].key);
            return 0;
        }
    }
    return 1;
}

static int kv_main(const char *dir, int argc, char **argv)
{
    const char *cmd = argv[0];
    char got[160];
    fdb_err_t rc = kv_open(dir, strcmp(cmd, "open-nf") == 0);

    if (strcmp(cmd, "open") == 0 || strcmp(cmd, "open-nf") == 0) {
        printf(rc == FDB_NO_ERR ? "OK open\n" : "FAIL: the key-value database does not open (error %d)\n", (int)rc);
        return rc == FDB_NO_ERR ? 0 : 1;
    }
    if (rc != FDB_NO_ERR) {
        printf("FAIL: the key-value database does not open (error %d)\n", (int)rc);
        return 1;
    }
    if (strcmp(cmd, "set") == 0 && argc == 3) {
        rc = fdb_kv_set(&kvdb, argv[1], argv[2]);
        if (rc == FDB_NO_ERR)
            say("OK set %s=%s\n", argv[1], argv[2]);
        return rc == FDB_NO_ERR ? 0 : 1;
    }
    if (strcmp(cmd, "count") == 0 && argc == 4) {
        for (int i = atoi(argv[2]); i <= atoi(argv[3]); i++) {
            char value[24];
            snprintf(value, sizeof value, "%d", i);
            if (fdb_kv_set(&kvdb, argv[1], value) != FDB_NO_ERR)
                return 1;
            say("OK set %s=%s\n", argv[1], value);
        }
        return 0;
    }
    if (strcmp(cmd, "del") == 0 && argc == 2) {
        rc = fdb_kv_del(&kvdb, argv[1]);
        if (rc == FDB_NO_ERR)
            say("OK del %s%s\n", argv[1], "");
        return rc == FDB_NO_ERR ? 0 : 1;
    }
    if (strcmp(cmd, "reset") == 0) {
        rc = fdb_kv_set_default(&kvdb);
        if (rc == FDB_NO_ERR)
            say("OK reset%s%s\n", "", "");
        return rc == FDB_NO_ERR ? 0 : 1;
    }
    if (strcmp(cmd, "get") == 0 && argc == 2) {
        if (kv_read(argv[1], got, sizeof got) == -1) {
            printf("FAIL: key '%s' does not exist\n", argv[1]);
            return 1;
        }
        printf("%s\n", got);
        return 0;
    }
    if (strcmp(cmd, "is") == 0 && argc == 3) {
        if (kv_is(argv[1], argv[2])) {
            printf("OK: %s is %s\n", argv[1], argv[2]);
            return 0;
        }
        printf("FAIL: %s is %s, not %s\n", argv[1],
               kv_read(argv[1], got, sizeof got) == 0 ? got : "missing", argv[2]);
        return 1;
    }
    if (strcmp(cmd, "oneof") == 0 && argc == 4) {
        if (kv_is(argv[1], argv[2]) || kv_is(argv[1], argv[3])) {
            printf("OK: %s is %s\n", argv[1], kv_read(argv[1], got, sizeof got) == 0 ? got : "missing");
            return 0;
        }
        printf("FAIL: %s is %s; it should be %s or %s\n", argv[1],
               kv_read(argv[1], got, sizeof got) == 0 ? got : "missing", argv[2], argv[3]);
        return 1;
    }
    if (strcmp(cmd, "atleast") == 0 && argc == 3) {
        if (kv_read(argv[1], got, sizeof got) == 0 && atoi(got) >= atoi(argv[2])) {
            printf("OK: %s is %s\n", argv[1], got);
            return 0;
        }
        printf("FAIL: %s is %s; %s was acknowledged\n", argv[1],
               kv_read(argv[1], got, sizeof got) == 0 ? got : "missing", argv[2]);
        return 1;
    }
    if (strcmp(cmd, "defaults") == 0) {
        if (!kv_defaults())
            return 1;
        printf("OK: every default key exists\n");
        return 0;
    }
    if (strcmp(cmd, "reset-consistent") == 0 && argc >= 2) {
        int present = 0, same = 0, listed = argc - 1;
        for (int i = 1; i < argc; i++) {
            char key[80];
            const char *eq = strchr(argv[i], '=');
            if (!eq)
                return 2;
            snprintf(key, sizeof key, "%.*s", (int)(eq - argv[i]), argv[i]);
            if (kv_read(key, got, sizeof got) == 0) {
                present++;
                same += strcmp(got, eq + 1) == 0;
            }
        }
        if (same == listed) {
            printf("OK: all %d keys from before the reset are there\n", listed);
            return 0;
        }
        if (present == 0 && kv_defaults()) {
            printf("OK: only the defaults are there\n");
            return 0;
        }
        printf("FAIL: %d of the %d keys from before the reset remain, %s the defaults\n", present, listed,
               present == 0 ? "without" : "mixed with or without");
        return 1;
    }
    return 2;
}

/* ------------------------------------------------------------------ time-series database */

struct find {
    fdb_time_t time;
    int found, written, total;
    int dump;
};

static bool ts_cb(fdb_tsl_t tsl, void *arg)
{
    struct find *f = arg;
    char text[TS_MAX_LEN + 1] = "";
    struct fdb_blob blob;

    f->total++;
    if (tsl->status == FDB_TSL_WRITE) {
        size_t len = fdb_blob_read((fdb_db_t)&tsdb, fdb_tsl_to_blob(tsl, fdb_blob_make(&blob, text, TS_MAX_LEN)));
        text[len <= TS_MAX_LEN ? len : TS_MAX_LEN] = '\0';
        f->written++;
        if (tsl->time == f->time)
            f->found = 1;
    }
    if (f->dump)
        printf("time=%ld status=%d text=%s\n", (long)tsl->time, (int)tsl->status, text);
    return false;
}

static fdb_err_t ts_open(const char *dir)
{
    static char path[256];
    uint32_t sec_size = SEC_SIZE, max_size = SEC_SIZE * TS_SECTORS;
    bool yes = true;

    snprintf(path, sizeof path, "%s/ts", dir);
    fdb_tsdb_control(&tsdb, FDB_TSDB_CTRL_SET_SEC_SIZE, &sec_size);
    fdb_tsdb_control(&tsdb, FDB_TSDB_CTRL_SET_MAX_SIZE, &max_size);
    fdb_tsdb_control(&tsdb, FDB_TSDB_CTRL_SET_FILE_MODE, &yes);
    return fdb_tsdb_init(&tsdb, "log", path, get_time, TS_MAX_LEN, NULL);
}

static int ts_has(fdb_time_t t)
{
    struct find f = {t, 0, 0, 0, 0};
    fdb_tsl_iter(&tsdb, ts_cb, &f);
    return f.found;
}

static fdb_err_t ts_append(fdb_time_t t, const char *text)
{
    struct fdb_blob blob;
    return fdb_tsl_append_with_ts(&tsdb, fdb_blob_make(&blob, text, strlen(text)), t);
}

static int ts_main(const char *dir, int argc, char **argv)
{
    const char *cmd = argv[0];
    fdb_err_t rc = ts_open(dir);

    if (strcmp(cmd, "open") == 0 || rc != FDB_NO_ERR) {
        printf(rc == FDB_NO_ERR ? "OK open\n" : "FAIL: the time-series database does not open (error %d)\n", (int)rc);
        return rc == FDB_NO_ERR ? 0 : 1;
    }
    if (strcmp(cmd, "append") == 0 && argc == 3) {
        rc = ts_append((fdb_time_t)atol(argv[1]), argv[2]);
        if (rc == FDB_NO_ERR)
            say("OK append %s%s\n", argv[1], "");
        return rc == FDB_NO_ERR ? 0 : 1;
    }
    if (strcmp(cmd, "fill") == 0 && argc == 3) {
        for (long t = atol(argv[1]); t <= atol(argv[2]); t++) {
            char text[16], when[24];
            snprintf(text, sizeof text, "r%05ld", t);
            snprintf(when, sizeof when, "%ld", t);
            if (ts_append((fdb_time_t)t, text) != FDB_NO_ERR)
                return 1;
            say("OK append %s%s\n", when, "");
        }
        return 0;
    }
    if (strcmp(cmd, "clean") == 0) {
        fdb_tsl_clean(&tsdb);
        say("OK clean%s%s\n", "", "");
        return 0;
    }
    if (strcmp(cmd, "dump") == 0) {
        struct find f = {0, 0, 0, 0, 1};
        fdb_tsl_iter(&tsdb, ts_cb, &f);
        printf("%d record(s), %d written\n", f.total, f.written);
        return 0;
    }
    if (strcmp(cmd, "has") == 0 && argc == 2) {
        if (ts_has((fdb_time_t)atol(argv[1]))) {
            printf("OK: the record with time %s is there\n", argv[1]);
            return 0;
        }
        printf("FAIL: the record with time %s is gone\n", argv[1]);
        return 1;
    }
    if (strcmp(cmd, "all-or-none") == 0 && argc == 3) {
        long from = atol(argv[1]), to = atol(argv[2]), present = 0;
        for (long t = from; t <= to; t++)
            present += ts_has((fdb_time_t)t);
        if (present == 0 || present == to - from + 1) {
            printf("OK: %ld of the %ld records are there\n", present, to - from + 1);
            return 0;
        }
        printf("FAIL: %ld of the %ld records remain: neither all nor none\n", present, to - from + 1);
        return 1;
    }
    if (strcmp(cmd, "gone") == 0 && argc == 3) {
        for (long t = atol(argv[1]); t <= atol(argv[2]); t++) {
            if (ts_has((fdb_time_t)t)) {
                printf("FAIL: the record with time %ld is still there\n", t);
                return 1;
            }
        }
        printf("OK: none of those records is there\n");
        return 0;
    }
    if (strcmp(cmd, "probe") == 0) {
        fdb_time_t last = 0;
        fdb_tsdb_control(&tsdb, FDB_TSDB_CTRL_GET_LAST_TIME, &last);
        fdb_time_t t = (last > 0 && last < 1000000 ? last : 1000000) + 1000;
        rc = ts_append(t, "probe");
        if (rc != FDB_NO_ERR) {
            printf("FAIL: an append after recovery is refused (error %d)\n", (int)rc);
            return 1;
        }
        if (!ts_has(t)) {
            printf("FAIL: an append after recovery reports success but does not read back\n");
            return 1;
        }
        printf("OK: an append after recovery succeeds and reads back\n");
        return 0;
    }
    return 2;
}

static void out_of_time(int sig)
{
    static const char msg[] = "FAIL: FlashDB did not return within 20 seconds\n";
    (void)sig;
    if (write(STDOUT_FILENO, msg, sizeof msg - 1) < 0) {
    }
    _exit(1);
}

int main(int argc, char **argv)
{
    int status = 2;
    signal(SIGALRM, out_of_time);
    alarm(TIME_LIMIT);
    if (argc >= 4 && strcmp(argv[2], "kv") == 0) {
        status = kv_main(argv[1], argc - 3, argv + 3);
        fdb_kvdb_deinit(&kvdb);
    } else if (argc >= 4 && strcmp(argv[2], "ts") == 0) {
        status = ts_main(argv[1], argc - 3, argv + 3);
        fdb_tsdb_deinit(&tsdb);
    }
    if (status == 2)
        fprintf(stderr, "usage: fdbdrv <dir> kv|ts <command> [arguments]; see the top of fdbdrv.c\n");
    return status;
}
