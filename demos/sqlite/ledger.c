/*
 * ledger: a small account ledger on SQLite, for Blackout. QNX 8.0, built with qcc against
 * the upstream SQLite amalgamation (see fetch.sh), not any SQLite shipped with QNX.
 *
 *   ledger [--sync=off|normal|full|extra] init
 *   ledger [--sync=...] transfer <id> <amount>     move <amount> from account A to account B
 *   ledger recover                                 open the database; SQLite repairs itself
 *   ledger verify                                  integrity check, and the books must balance
 *   ledger has-transfer <id>
 *
 * The database lives at LEDGER_DB (default /ledger/ledger.db) in SQLite's default rollback
 * journal mode. --sync sets PRAGMA synchronous, which is the only thing the scenarios vary.
 *
 * The invariants: the two balances always add up to 1000, account B holds exactly the sum
 * of the recorded transfers, and a transfer the program reported as done is in the table.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "vendor/sqlite3.h"

#define TOTAL 1000

static sqlite3 *db;

static const char *db_path(void)
{
    const char *p = getenv("LEDGER_DB");
    return p ? p : "/ledger/ledger.db";
}

static void die(const char *what)
{
    fprintf(stderr, "ledger: %s: %s\n", what, db ? sqlite3_errmsg(db) : "no database");
    exit(2);
}

static void run(const char *sql)
{
    char *err = NULL;
    if (sqlite3_exec(db, sql, NULL, NULL, &err) != SQLITE_OK) {
        fprintf(stderr, "ledger: %s: %s\n", sql, err ? err : "error");
        exit(2);
    }
}

static long long number(const char *sql)
{
    sqlite3_stmt *st;
    long long v = -1;
    if (sqlite3_prepare_v2(db, sql, -1, &st, NULL) != SQLITE_OK)
        die(sql);
    if (sqlite3_step(st) == SQLITE_ROW)
        v = sqlite3_column_int64(st, 0);
    sqlite3_finalize(st);
    return v;
}

static void open_db(const char *sync)
{
    char pragma[64];
    if (sqlite3_open(db_path(), &db) != SQLITE_OK)
        die("open");
    if (sync) {
        snprintf(pragma, sizeof pragma, "PRAGMA synchronous=%s", sync);
        run(pragma);
    }
}

static void say(const char *text)
{
    /* One unbuffered write: the answer leaves the process now. */
    if (write(STDOUT_FILENO, text, strlen(text)) < 0)
        exit(2);
}

static int cmd_init(const char *sync)
{
    open_db(sync);
    run("BEGIN;"
        "CREATE TABLE accounts(name TEXT PRIMARY KEY, balance INTEGER NOT NULL);"
        "CREATE TABLE transfers(id INTEGER PRIMARY KEY, amount INTEGER NOT NULL);"
        "INSERT INTO accounts VALUES('A', 1000), ('B', 0);"
        "COMMIT;");
    say("ledger initialised: A=1000 B=0\n");
    return 0;
}

static int cmd_transfer(const char *sync, int id, int amount)
{
    char sql[256], line[64];
    open_db(sync);
    snprintf(sql, sizeof sql,
             "BEGIN;"
             "UPDATE accounts SET balance = balance - %d WHERE name = 'A';"
             "UPDATE accounts SET balance = balance + %d WHERE name = 'B';"
             "INSERT INTO transfers VALUES(%d, %d);"
             "COMMIT;", amount, amount, id, amount);
    run(sql);
    /* COMMIT has returned: tell the customer. */
    snprintf(line, sizeof line, "TRANSFER OK id=%d\n", id);
    say(line);
    sqlite3_close(db);
    return 0;
}

static int cmd_recover(void)
{
    char journal[300], line[160];
    snprintf(journal, sizeof journal, "%s-journal", db_path());
    int hot = access(journal, F_OK) == 0;
    open_db(NULL);
    /* The first read makes SQLite roll back a leftover journal, if there is one. */
    long long a = number("SELECT balance FROM accounts WHERE name = 'A'");
    long long b = number("SELECT balance FROM accounts WHERE name = 'B'");
    snprintf(line, sizeof line, "%s; A=%lld B=%lld, %lld transfer(s) recorded\n",
             hot ? "a rollback journal was left behind and SQLite rolled it back"
                 : "no rollback journal was left behind",
             a, b, number("SELECT count(*) FROM transfers"));
    say(line);
    sqlite3_close(db);
    return 0;
}

static int cmd_verify(void)
{
    sqlite3_stmt *st;
    open_db(NULL);
    if (sqlite3_prepare_v2(db, "PRAGMA integrity_check", -1, &st, NULL) != SQLITE_OK ||
        sqlite3_step(st) != SQLITE_ROW || strcmp((const char *)sqlite3_column_text(st, 0), "ok") != 0) {
        printf("FAIL: SQLite integrity check did not pass: %s\n", sqlite3_errmsg(db));
        return 1;
    }
    sqlite3_finalize(st);
    long long sum = number("SELECT sum(balance) FROM accounts");
    long long b = number("SELECT balance FROM accounts WHERE name = 'B'");
    long long moved = number("SELECT coalesce(sum(amount), 0) FROM transfers");
    if (sum != TOTAL) {
        printf("FAIL: the balances add up to %lld, not %d\n", sum, TOTAL);
        return 1;
    }
    if (b != moved) {
        printf("FAIL: account B holds %lld but the recorded transfers add up to %lld\n", b, moved);
        return 1;
    }
    printf("OK: integrity check passed, balances add up to %d, B=%lld matches the transfers\n", TOTAL, b);
    return 0;
}

static int cmd_has_transfer(int id)
{
    char sql[96];
    open_db(NULL);
    snprintf(sql, sizeof sql, "SELECT count(*) FROM transfers WHERE id = %d", id);
    if (number(sql) != 1) {
        printf("FAIL: transfer %d is not in the ledger\n", id);
        return 1;
    }
    printf("OK: transfer %d is in the ledger\n", id);
    return 0;
}

int main(int argc, char **argv)
{
    const char *sync = NULL;
    if (argc > 1 && strncmp(argv[1], "--sync=", 7) == 0) {
        sync = argv[1] + 7;
        argv++;
        argc--;
    }
    if (argc == 2 && strcmp(argv[1], "init") == 0)
        return cmd_init(sync);
    if (argc == 4 && strcmp(argv[1], "transfer") == 0)
        return cmd_transfer(sync, atoi(argv[2]), atoi(argv[3]));
    if (argc == 2 && strcmp(argv[1], "recover") == 0)
        return cmd_recover();
    if (argc == 2 && strcmp(argv[1], "verify") == 0)
        return cmd_verify();
    if (argc == 3 && strcmp(argv[1], "has-transfer") == 0)
        return cmd_has_transfer(atoi(argv[2]));
    fprintf(stderr, "usage: ledger [--sync=off|normal|full|extra] init | transfer <id> <amount> | "
                    "recover | verify | has-transfer <id>\n");
    return 2;
}
