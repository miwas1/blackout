# Real open-source projects to test Blackout on

Blackout has been tested on programs we wrote and on SQLite. This directory lines up six more
real projects and says, for each, ten things Blackout should catch.

Every item below is a prediction written before any run, from reading the project's source
at the pinned commit. The file and line references are to that source. A prediction can be
wrong; that is the point of writing it down first. This file was written first and is kept
as it was. What happened when the projects ran is in [RESULTS.md](RESULTS.md).

```
oss/fetch.sh            # downloads all six at pinned commits into oss/vendor/ (not committed)
oss/build.sh            # builds them for QNX 8.0 x86_64 into build/oss/
oss/run.sh flashdb vim  # runs a project's scenarios on QNX and compares with expected.json
```

## The projects

| Project | Pinned version | What it stores | How it builds for QNX 8.0 | How hard to drive |
| --- | --- | --- | --- | --- |
| **Eclipse Mosquitto** (MQTT broker) | 2.0.15, QNX port | Retained messages, sessions, password file, access-control config | QNX ports catalogue recipe | Medium: broker plus client tools on loopback. The password and access-control tools are plain commands. |
| **COVESA dlt-daemon** (automotive log and trace) | 2.18.10, QNX port | Log files with rotation, runtime configuration | QNX ports catalogue recipe | Medium: daemon plus its own client tools over a local socket. |
| **dnsmasq** (DHCP and DNS) | 2.92, QNX port | DHCP lease database, pid file, packet dump | QNX ports catalogue recipe | Medium: most items need no DHCP client; three do. Needs root. |
| **Vim** | 9.1.1198 | The file being edited, backup, swap file, undo file, viminfo | QNX ports catalogue recipe | Easy: one process, `vim -es` needs no terminal. |
| **LMDB** (embedded key-value store) | 0.9.36 | One data file with two alternating meta pages | `qcc` on two C files | Easy: its own tools plus a 15-line driver. |
| **FlashDB** (embedded key-value and time-series store) | 2.2.0 | "Flash sectors" kept as ordinary files | `qcc` on `src/*.c` | Easy: a 60-line driver. |

The first four are in [QNX's ports catalogue](https://github.com/qnx-ports/build-files), so
they are known to build for QNX SDP 8.0. SQLite is already covered in `demos/sqlite/`.

## How to read the lists

Each row is one thing Blackout should report, with the rule that would catch it.

- **Class** is Blackout's: *own-sync* (the program's own `fsync` makes a bad state durable),
  *ack* (the program said "done" and a cut right then can still lose it), *timer* (a bad state
  between two calls, durable only if the periodic snapshot lands there).
- **Basis** says how sure the prediction is. *code*: the call sequence is certain from the
  source, so the state is reachable. *run*: the outcome depends on something only a run
  shows, such as how the program reacts at start-up or how large a buffer is.
- **Controls** after each table are things that should come back clean. Reporting them would
  be a false alarm, so they test Blackout as much as the catches do.

Several catches are documented trade-offs, not defects: LMDB's `MDB_NOSYNC` and Mosquitto's
autosave interval are choices the projects explain. Blackout's job is to show a user of the
project what that choice means on their device. The findings are about these programs, never
about QNX. If a run confirms something that looks like a real defect, it goes to the project's
maintainers before it goes in the README.

## What Blackout needs first

Reading the code turned up four gaps in Blackout itself. They decide the order of work.

| Gap | Who needs it | What to do |
| --- | --- | --- |
| `remove()` is not wrapped by the interposer. | dlt-daemon deletes rotated log files with it (`dlt_offline_logstorage_behavior.c:584`, `:625`); Mosquitto removes its pid file with it. | Add a wrapper, and check on the guest that libc's `remove` does not also reach the wrapped `unlink`. |
| A write on a descriptor opened with `O_DSYNC` is not treated as a sync. | LMDB's default commit writes its meta page that way (`mdb.c:4345`, `:4012`) and calls no `fsync` after it. | Run a gate experiment on the guest first, then decide how the model counts such a write. Until then, test LMDB only with `MDB_NOSYNC`, `MDB_NOMETASYNC` and its tools. |
| A workload that is a daemon plus clients has not been tried. | Mosquitto broker, dlt-daemon, dnsmasq. | A workload script that starts the daemon under the interposer, drives it with client tools, prints the ack line when the client returns, and stops the daemon. The real-cut mode must cope with a paused daemon while a client waits. |
| Writes through `mmap` are invisible. | LMDB with `MDB_WRITEMAP`. | Out of reach. Blackout should say "cannot analyse", not "no findings". |

Running the projects exposed three more, described in [RESULTS.md](RESULTS.md): a recovery
or check that never returns stops the whole run; an acknowledgment that is the program's exit
status cannot be confirmed by a real cut; and LMDB's default mode does not start on the guest
at all.

Where these stand now: `remove()` is wrapped, the daemon workloads run from shell scripts,
and the first two of the three later gaps are fixed. The `O_DSYNC` and `mmap` gaps are open,
and LMDB is still not run. RESULTS.md has the detail.

Not gaps: the host rebuilds disks from the block-level write log, so programs that position
with `lseek` and then `write` (FlashDB, Vim's swap file, LMDB's multi-page writes) need nothing
new. `fchmod`, `fchown` and `utimes` are not recorded, and no rule below depends on them.

---

## 1. Eclipse Mosquitto 2.0.15

**Drive it:** broker in the foreground with `persistence true`, `persistence_location` on the
data filesystem, a loopback listener and `user root`; `mosquitto_pub` and `mosquitto_sub` as
clients; `kill -USR1` forces a save. `mosquitto_passwd -b` and `mosquitto_ctrl dynsec` are
ordinary commands.

| # | Operation | A power cut can leave | Rule that catches it | Class | Basis |
| --- | --- | --- | --- | --- | --- |
| 1 | Retained QoS 1 publish; `mosquitto_pub` exits 0 | PUBACK is sent with no file call at all (`src/handle_publish.c:335`). The message reaches disk at the next save, every 1800 s by default (`src/conf.c:156`). After restart it is gone. | A new subscriber gets the retained message. | ack | code |
| 2 | QoS 2 publish | PUBREC goes out before any save (`handle_publish.c:352`). | A persistent-session subscriber gets the message after restart. | ack | code |
| 3 | Message queued for an offline subscriber with a persistent session | Queued in memory only. | `mosquitto_sub -c -i s1` receives it after restart. | ack | code |
| 4 | Persistent-session subscribe (SUBACK received) | The subscription exists only in memory until the next save. | Messages published later are delivered to that session after restart. | ack | code |
| 5 | Clean shutdown (`SIGTERM`, exit 0) | The final save fsyncs `mosquitto.db.new` and then renames it, with no sync after the rename (`src/persist_write.c:418`, `:429`). The durable state is the old `mosquitto.db` plus a complete `.new`, which start-up never reads. | State at a clean shutdown is there after restart. | ack | code |
| 6 | `mosquitto_passwd` updates a user | The live file is truncated and rewritten in place (`apps/mosquitto_passwd/mosquitto_passwd.c:357`, `:363`). Empty password file; the broker then loads no users. | Every user who could log in before still can. | timer | code |
| 7 | `mosquitto_passwd` exits 0 | No `fsync` anywhere in the tool. The new user or password is missing. | The user just added can log in. | ack | code |
| 8 | `mosquitto_passwd` backup copy | `<file>.tmp`, a full copy of the old password hashes, is left behind (`:626`, removed only at `:685`). | No stray file holding credentials. | timer | code |
| 9 | Dynamic-security plugin saves its config after any `mosquitto_ctrl` change | The buffer for the temporary name is one `".new"` too short (`plugins/dynamic-security/plugin.c:454`, `:461`), so the "temporary" file is the live file: it is truncated, written and renamed onto itself. A 0-byte config; the plugin then starts with no clients or roles and the admin is locked out. | The config parses as JSON and the admin can log in. | timer | code |
| 10 | Dynamic-security command acknowledged | The response is published after `fclose` with no `fsync` (`plugin.c:472`). The client or role just created is missing. | `listClients` shows it after restart. | ack | code |

**Controls:** `mosquitto.db` itself is never seen empty or half-written, because it is only
replaced by renaming a file that was fsynced. A leftover `mosquitto.db.new` is ignored and
removed at the next save. Item 9 has a ready-made fixed build: upstream changed that line in
2.0.16, so 2.0.15 should be flagged and 2.0.16 should not.

## 2. COVESA dlt-daemon 2.18.10

**Drive it:** `dlt-daemon -c dlt.conf` in the foreground with the logstorage, runtime-config
and offline-trace directories on the data filesystem; `dlt-example-user` to log,
`dlt-logstorage-ctrl -s` to request a sync, `dlt-control -u` for configuration.

| # | Operation | A power cut can leave | Rule that catches it | Class | Basis |
| --- | --- | --- | --- | --- | --- |
| 1 | Log storage with the default strategy `ON_MSG`, then a clean daemon exit | Each message is written and flushed but never fsynced (`src/offlinelogstorage/dlt_offline_logstorage_behavior.c:1094`). The daemon's one `fsync` (`:776`) is on the cached strategies only. Messages since the last snapshot are missing. | Every message logged before a clean exit is in the files. | ack | code |
| 2 | Store configuration (`dlt-control -o`), reply OK | OK is sent after `fclose` with no `fsync` (`src/daemon/dlt_daemon_client.c:520`). | The stored log level is in force after restart. | ack | code |
| 3 | Store configuration writes two files | The application file is rewritten, then the context file is truncated by `fopen "w"` (`src/daemon/dlt_daemon_common.c:1400`) before its lines are written. An empty context file loads as "nothing stored", silently. | Context levels stored earlier survive. | timer | code |
| 4 | Store configuration with many contexts | The last line is cut short; the loader skips it or keeps a shortened description. | As many contexts load as were stored. | timer | run |
| 5 | Logging mode change is saved | `dlt-runtime.cfg` is truncated by `fopen "w"` (`dlt_daemon_common.c:1441`). An empty file falls back to the default mode, and the offline trace stops without a message. | The mode that was stored is the mode after restart. | timer | code |
| 6 | Log file rotation | The new file is opened (`behavior.c:591`) before the oldest is deleted (`:625`). One file more than `NOFiles`, and later rotations delete one at a time, so it stays over. | Never more than `NOFiles` files. | timer | run |
| 7 | `ON_MSG` with a message larger than the stdio buffer | A torn record at the end of the file. At restart the newest file is reopened for append with no look at its contents (`behavior.c:544`), so the torn record ends up mid-file. | Every record in every file parses. | timer | run |
| 8 | Offline trace, one message | Three `write` calls per message (`src/shared/dlt_offline_trace.c:83`). A storage header with no body, left for good because each start opens a new file. | Every record parses. | timer | code |
| 9 | Offline trace at a clean exit | `close` with no `fsync`, then exit 0 (`src/shared/dlt_multiple_files.c:495`). | Messages traced before a clean exit are present. | ack | code |
| 10 | Factory reset, reply OK | OK is sent after two `unlink` calls with no `fsync` (`dlt_daemon_common.c:1638`, `:1646`). The old configuration comes back. | After "reset OK", no stored configuration loads. | ack | code |

**Controls:** with `ON_DEMAND`, a sync request is answered after the `fsync`
(`dlt_daemon_client.c:2620`), so everything logged before the reply must be there. With
`ON_DAEMON_EXIT`, the cache is fsynced before exit 0. With `ON_FILE_SIZE`, each flush leaves
only whole messages.

## 3. dnsmasq 2.92

**Drive it:** write a lease file by hand with one expired and several valid leases, then start
`dnsmasq -k --port=0 --no-ping --dhcp-range=... --dhcp-leasefile=/data/leases`. Start-up prunes
the expired lease and rewrites the file, with no DHCP client involved. `kill -HUP` after a
host-name change and `kill -ALRM` reach the same rewrite. Items 5 to 7 need a DHCP client.

| # | Operation | A power cut can leave | Rule that catches it | Class | Basis |
| --- | --- | --- | --- | --- | --- |
| 1 | Any lease change: start-up prune, expiry, new lease, release | The lease file is rewritten in place: `rewind`, `ftruncate(0)`, print every lease, `fflush`, `fsync` (`src/lease.c:287`-`:400`). An empty file, which start-up accepts silently. Every lease is forgotten, so addresses can be handed out twice. | Every unexpired lease that was in the file is still there. | timer | code |
| 2 | The same rewrite with more leases than one stdio buffer | A prefix of the file. Newest leases first, so the oldest are missing; a torn last line is dropped with a warning. | Same rule. | timer | run |
| 3 | The rewrite cut inside the last client-id | The line is accepted with a shortened client id, because any hex prefix parses. The client is no longer recognised and its address stays held. | Client ids are the same as before. | timer | run |
| 4 | The rewrite cut inside the `duid` line | A shorter server DUID is accepted, and the IPv6 leases after it are lost. | The server DUID is unchanged. | timer | run |
| 5 | DHCPv4 lease granted, log line written | The "DHCPACK" log line is written (`src/rfc2131.c:1739`) before the lease file is rewritten (`src/dhcp.c:376`). | An address in a DHCPACK log line is in the lease file. | ack | code |
| 6 | DHCPv6 lease granted | The reply is sent (`src/dhcp6.c:297`) before the rewrite (`:303`). The client holds an address the file lacks. | Every address a client was given is in the lease file. | ack | code |
| 7 | First start with an IPv6 range | The server DUID is created, and the launching process exits 0 before the rewrite that stores it. After a cut a new DUID is made. | The DUID is the same after restart. | ack | run |
| 8 | Daemon start, pid file | `unlink`, create, `writev`, `close`, no `fsync`, then the launcher exits 0 (`src/dnsmasq.c:684`-`:707`). Pid file missing or empty. | The pid file names a process. | ack | code |
| 9 | First start with `--dumpfile` | The file is created (`src/dump.c:66`) before its header is written (`:67`). With an empty dump file the next start dies with "cannot access" (`:78`). | dnsmasq starts after any cut. | timer | code |
| 10 | Packet dump, one packet | A torn last record. New records are appended after it, and the file no longer reads as pcap. | The dump file parses. | timer | run |

**Controls:** the DHCPv4 reply itself is sent after the `fsync` (`dhcp.c:376` comes before the
send), so a lease a v4 client holds must be in the file. A release cut before its `fsync`
brings the lease back, which is the safe direction. `SIGTERM` writes nothing.

## 4. Vim 9.1.1198

**Drive it:** `vim -u NONE -i NONE -N -es -c '<edit>' -c wq /data/F`. No terminal is needed.
Keep the file out of `/tmp`, where 'backupskip' turns backups off.

| # | Operation | A power cut can leave | Rule that catches it | Class | Basis |
| --- | --- | --- | --- | --- | --- |
| 1 | `:w` of an existing file, default options | The original is renamed to `F~` (`src/bufwrite.c:1614`), then the swap file is fsynced (`:1661`, `src/memfile.c:592`) before the new `F` exists. That `fsync` makes "no `F`, only `F~`" durable. | `F` exists with the old or the new text. | own-sync | code |
| 2 | `:wq`, default options | Between the rename and the end of the write: `F` missing, empty or partial, with the old text in `F~`. Vim never restores it by itself. | Same rule. | timer | code |
| 3 | `:wq`, right after its `fsync` of `F` | The new `F` is durable together with `F~` and a swap file still marked dirty. The next scripted edit is expected to open read-only and fail to save. | A second scripted edit of `F` succeeds. | own-sync | run |
| 4 | `:wq` with `backupcopy=yes` | `F` is truncated in place (`bufwrite.c:1924`) and rewritten. Empty or partial `F`, complete `F~`. | `F` has the old or the new text. | timer | code |
| 5 | `:wq` with `nofsync` | Exit 0 with no `fsync` anywhere. | After exit 0, `F` has the new text. | ack | code |
| 6 | `:w` with `nofsync` | The only `fsync` left is the swap file's, and it lands right after the rename, so "no `F`" becomes durable and the new text never does. | `F` exists. | own-sync | code |
| 7 | `:w` of a new file | Created, truncated, written, then fsynced. An empty or partial new file. | `F` is absent or complete. | timer | code |
| 8 | `:w` with `nowritebackup`, or a file under `/tmp` | No backup at all. `F` empty or partial, and only `vim -r` on the swap file can bring text back. | `F` has the old or new text, or `vim -r` recovers it. | timer | run |
| 9 | Save with `undofile` set | The old undo file is unlinked (`src/undo.c:1665`) before the new one is written and synced (`:1786`). A missing or partial undo file. | Opening `F` reports no error. | timer | run |
| 10 | Exit with viminfo enabled | `unlink(.viminfo)`, then `rename(tmp, .viminfo)`, no `fsync` (`src/fileio.c:3906`, `:3915`). viminfo missing and a `.viminfo.tmp` left that nothing cleans up. | viminfo exists and holds the earlier history. | timer | code |

**Controls:** with default options, exit 0 from `:wq` comes after `fsync(F)`, so the new text
must be there. With `backupcopy=yes`, the swap `fsync` of a `:w` lands while `F` is intact and
`F~` is complete, so item 1 must not appear.

## 5. LMDB 0.9.36

**Drive it:** a 15-line C program that takes the environment flags from its arguments, puts
one key in one transaction and prints "committed"; plus LMDB's own `mdb_load`, `mdb_copy`,
`mdb_dump` and `mdb_stat`.

| # | Operation | A power cut can leave | Rule that catches it | Class | Basis |
| --- | --- | --- | --- | --- | --- |
| 1 | Commit with `MDB_NOSYNC` | The commit returns with nothing synced (`libraries/liblmdb/mdb.c:2587`, `:4002`). | A key whose commit returned is there. | ack | code |
| 2 | `MDB_NOSYNC`, then `mdb_env_close` and exit 0 | Closing an environment never syncs. | Same rule, after a clean exit. | ack | code |
| 3 | Commit with `MDB_NOMETASYNC` | Data is synced, then the meta page is written with no sync after it. The last commit is lost until the next commit or the timer. | The last committed key is there. | ack | code |
| 4 | `mdb_load` import | It commits every 100 records without syncing and syncs once at the end (`mdb_load.c:466`, `:499`). A whole number of batches. | An import is all or nothing. | timer | code |
| 5 | `mdb_copy` backup, exit 0 | No `fsync` anywhere in the copy (`mdb_copy.c:79`). Backup missing or partial. | After exit 0 the backup opens and holds every key. | ack | code |
| 6 | `mdb_copy`, plain | Both meta pages are written first, the data after (`mdb.c:9694`). A copy whose valid meta pages point at pages that are not there yet. | A backup that opens can be dumped completely. | timer | run |
| 7 | `mdb_copy -c` of a database over 1 MiB | The meta page names a root page that is written last. | Same rule. | timer | run |
| 8 | A partial backup left by a cut | The next `mdb_copy` to the same path fails, because the target is opened with `O_EXCL`. | Running the backup again succeeds. | timer | code |
| 9 | `mdb_dump -f out`, exit 0 | The output is reopened with `freopen "w"` and never fsynced (`mdb_dump.c:202`). Export missing or partial. | After exit 0 the export is complete. | ack | code |
| 10 | Creating a new environment | Nothing is synced during creation. A 0-byte `data.mdb`, which a read-write open re-initialises but the read-only tools are expected to reject. | `mdb_stat` works on every recovered disk. | timer | run |

**Controls:** with default flags, a cut anywhere inside a commit must come back to the
previous transaction or the new one, never a mix (data, then `fdatasync`, then the meta page).
With `MDB_NOSYNC` the database must stay readable and only lose recent commits. A stale
`lock.mdb` is rebuilt at open. The default-flag control waits on the `O_DSYNC` gap above:
until Blackout models it, it would wrongly flag every default commit.

## 6. FlashDB 2.2.0, file mode

**Drive it:** a 60-line C program with `set`, `get`, `del`, `fill`, `append`, `dump`, `clean`
and `reset` commands that prints `OK` after each call. A sector size of 512 keeps runs short,
since erasing a sector is one `write` per 32 bytes.

| # | Operation | A power cut can leave | Rule that catches it | Class | Basis |
| --- | --- | --- | --- | --- | --- |
| 1 | First start of a key-value database | Each sector is formatted and fsynced in turn; the default keys are written afterwards, and only when every sector header was bad (`src/fdb_kvdb.c:1644`). After a cut part-way, some headers are valid, so the defaults are never written. | Every default key exists after start-up. | own-sync | code |
| 2 | Reset to defaults (`fdb_kv_set_default`) | Sectors are formatted one by one (`fdb_kvdb.c:1402`). Some old keys still there, others gone, no defaults, and start-up sees nothing wrong. | After a reset: all the old keys, or exactly the defaults. | own-sync | code |
| 3 | Time-series rollover onto the oldest sector | The sector is erased and fsynced, marked empty and fsynced, and only then given its magic (`src/fdb_tsdb.c:318`-`:323`). A sector with no magic; start-up then formats every sector (`:1025`). The whole history is erased. | Records acknowledged before the cut are still there. | own-sync | code |
| 4 | `fdb_tsl_clean` | Sectors are formatted one by one. Some old records survive and others do not. | After a clean: all the old records, or none. | own-sync | code |
| 5 | Rollover when every sector is full | After the current sector is marked full and before the next is prepared, there is no sector in use or empty. Start-up computes addresses from that, and the next append is expected to go wrong. | An append after recovery succeeds and reads back. | own-sync | run |
| 6 | Overwriting a key whose new copy lands in an earlier sector | Recovery stops its walk at the half-written new copy (`fdb_kvdb.c:1613`) before it reaches the old copy, which is marked "being deleted" and so is skipped. The key is missing until a second start. | The key reads back as old or new. | timer | run |
| 7 | Appending a time-series record | An index entry marked "being written" with its time and length unset. An iterator still hands it to callbacks, and one that sets a status on every record makes it look real. | No record has an unset time. | timer | run |
| 8 | First record in a freshly started sector | The sector is in use with no record yet; start-up takes its "last time" from fields that were never filled. Later appends may be refused as older than the last one. | An append with a later timestamp succeeds. | own-sync | run |
| 9 | Any write in the libc file variant | That variant replaces every `fsync` with `fflush` (`src/fdb_file.c:282`). Every `OK` is durable only by the timer. | A key that was acknowledged is there. | ack | code |
| 10 | Garbage collection with "not formatable" set | A collected sector is erased and fsynced before its header is rewritten. Opening with that option then fails with a read error (`fdb_kvdb.c:1640`). | The database opens after any cut. | own-sync | code |

**Controls:** setting a new key, overwriting a key in the same sector and deleting a key
should each come back as before or after, and as after once `OK` is printed: FlashDB fsyncs
the final status byte before returning. A cut during garbage collection should lose no key,
since each record is copied and fsynced before its source is marked deleted.

---

## Suggested order

1. **FlashDB and LMDB (non-default flags and tools).** Smallest builds, no gaps to close.
2. **Vim.** One process and a port recipe.
3. **Mosquitto's two command-line tools** (items 6 to 10). They need the build but no broker
   workload, and item 9 comes with its own fixed build.
4. **The three daemons**, once the daemon workload exists; dnsmasq's start-up path first.
5. **LMDB with default flags**, once the `O_DSYNC` question is settled.

When a project's scenarios are written, its expected counts go into `demos/expected.json`
before the first run, the same as for our own use cases.
