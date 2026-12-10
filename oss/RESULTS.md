# What Blackout reported on the open-source projects

[README.md](README.md) lists what Blackout should catch in six real projects, written before
anything ran. This file is what happened when they ran, on QNX SDP 8.0 guests under QEMU.

Everything between the markers below is written by `oss/check.py --markdown oss/RESULTS.md`
from the saved runs, rule by rule, next to the prediction that was committed to
[expected.json](expected.json) before the scenario's first run. Each scenario also has a full
report in `runs/<scenario-name>/report.html`.

```
oss/fetch.sh                                         # download the six projects at pinned commits
oss/build.sh                                         # build them for QNX 8.0 x86_64
oss/run.sh flashdb vim mosquitto dnsmasq dlt-daemon  # run, cut the power for real, compare
```

How to read a row:

- **Predicted** is `finding` or `clean`, with the class expected and the item number in
  README.md when there is one.
- **Blackout reported** is the classes of the findings on that rule, or `clean`.
- **Real power cuts** counts the findings on that rule that have a single cut able to show
  them, and how many of those a real cut confirmed.
- **Verdict** is `as predicted` unless the prediction was wrong. A wrong prediction is kept
  and marked, not edited away.

The findings are about these programs as built and driven here, never about QNX. Several are
trade-offs the projects document. Nothing here has been sent to the projects' maintainers, so
none of it belongs in the public README yet.

## LMDB was not run

LMDB 0.9.36 builds for QNX with `qcc` unchanged, but its default mode does not open a
database on the guest: `mdb_env_open` fails with ENXIO. LMDB maps its data file for the whole
map size, which is longer than the file, and that mapping is refused. POSIX allows that
result. `MDB_WRITEMAP` extends the file first and so would map, but it writes through the
memory map, which Blackout cannot see. So the seven LMDB scenarios in [lmdb/](lmdb/) stay
written and predicted, and none was run. This is the brief's rule: if a step does not work on
the guest, stop and say so.

## What stood out

- **FlashDB, time-series rollover.** When the newest sector fills, FlashDB marks the next
  sector "in use" and syncs that before any record is in it. On the disk a cut leaves right
  there, the database opens, but reading it back with `fdb_tsl_iter` does not end: it hands
  out empty records until the driver's 20 seconds run out. Appending one record makes reading
  work again. Blackout reports it as an own-sync gap, and a real power cut confirmed it. A cut
  a little earlier in the same rollover leaves a sector without its magic, start-up then
  formats every sector, and the record acknowledged just before is gone.
- **FlashDB, first start and reset.** A first start that is cut part-way never writes the
  default keys, and a reset to defaults that is cut part-way leaves some old keys, no
  defaults, and nothing start-up objects to.
- **FlashDB controls.** Setting, overwriting and deleting a key, and garbage collection,
  came back clean on every disk. So did the one prediction that was wrong: a cut during
  `fdb_tsl_clean` does not leave half the records, because start-up finishes the clean.
- **Vim.** With default options, a cut right after `:w` syncs the swap file comes back with
  the file missing and the old text only in the backup. After a successful `:wq`, a cut
  before the swap file is removed leaves it behind, and the next scripted edit fails.
- **Mosquitto 2.0.15.** One `mosquitto_ctrl` change can leave the dynamic-security file empty,
  and one `mosquitto_passwd` update can leave the password file empty. Retained and queued
  messages that were acknowledged are not there after a cut, which is the documented cost of
  the autosave interval.
- **dnsmasq.** A cut while the lease file is rewritten leaves it empty or cut short, and
  dnsmasq starts on it without complaint. With `--dumpfile`, a cut on first start leaves an
  empty dump file that stops dnsmasq from starting.
- **dlt-daemon.** With the default `ON_MSG` strategy, messages logged before a clean exit can
  be missing. With `ON_DAEMON_EXIT` they are all there, as predicted. Storing the runtime
  configuration passes through an empty context file.

## Results

<!-- oss-results:start -->
| Project | Scenarios | Rule predictions matched | Findings | Confirmed by a real cut | Cut made, acknowledgment not reached | Cut could not be made | No single cut can show it | Cut came back otherwise |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FlashDB | 8 | 29 of 30 | 86 | 80 | 0 | 0 | 6 | 0 |
| Vim | 9 | 18 of 18 | 28 | 25 | 1 | 0 | 2 | 0 |
| Mosquitto | 4 | 11 of 11 | 15 | 6 | 5 | 0 | 4 | 0 |
| dnsmasq | 3 | 4 of 4 | 4 | 2 | 0 | 1 | 1 | 0 |
| dlt-daemon | 3 | 4 of 4 | 5 | 1 | 2 | 0 | 2 | 0 |
| **Total** | **27** | **66 of 67** | **138** | **114** | **8** | **1** | **15** | **0** |

### FlashDB


**`oss-flashdb-kv-first-start`**: 124 calls, 125 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the database opens | clean | clean |  | as predicted |
| every default key exists | finding (own-sync gap), item 1 | own-sync gap, timer gap | 37 of 37 confirmed | as predicted |

**`oss-flashdb-kv-gc-noformat`**: 46 calls, 47 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the database opens when formatting is not allowed | finding (own-sync gap), item 10 | own-sync gap, timer gap | 2 of 2 confirmed | as predicted |

**`oss-flashdb-kv-gc`**: 46 calls, 47 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the database opens | clean | clean |  | as predicted |
| the key never goes back before its last value | clean | clean |  | as predicted |
| keys that were not touched survive garbage collection | clean | clean |  | as predicted |
| the default keys survive garbage collection | clean | clean |  | as predicted |
| acknowledged value 10 is not lost | clean | clean |  | as predicted |
| acknowledged value 11 is not lost | clean | clean |  | as predicted |
| acknowledged value 12 is not lost | clean | clean |  | as predicted |

**`oss-flashdb-kv-libc`**: 9 calls, 10 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| an overwritten key reads back as the old or the new value | clean | clean |  | as predicted |
| an acknowledged overwrite is there | finding (acknowledged but not durable), item 9 | acknowledged but not durable | 1 of 1 confirmed | as predicted |

**`oss-flashdb-kv-reset`**: 72 calls, 73 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| after a reset, all the old keys or only the defaults | finding (own-sync gap), item 2 | own-sync gap, timer gap | 23 of 23 confirmed | as predicted |
| an acknowledged reset leaves no old key | clean | clean |  | as predicted |
| an acknowledged reset leaves the defaults | clean | clean |  | as predicted |

**`oss-flashdb-kv-update`**: 21 calls, 22 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| an overwritten key reads back as the old or the new value | clean | clean |  | as predicted |
| a new key is absent or complete | clean | clean |  | as predicted |
| a key being deleted is intact or gone | clean | clean |  | as predicted |
| a key that was not touched keeps its value | clean | clean |  | as predicted |
| an acknowledged overwrite is there | clean | clean |  | as predicted |
| an acknowledged new key is there | clean | clean |  | as predicted |
| an acknowledged delete stays deleted | clean | clean |  | as predicted |

**`oss-flashdb-ts-clean`**: 45 calls, 46 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| after a clean, every old record or none | finding (own-sync gap), item 4 | clean |  | **NOT predicted: clean** |
| an acknowledged clean leaves no old record | clean | clean |  | as predicted |
| an append after recovery succeeds and reads back | clean | clean |  | as predicted |

**`oss-flashdb-ts-rollover`**: 41 calls, 42 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| a record in a sector that is not being reused is still there | finding (own-sync gap), item 3 | own-sync gap, timer gap | 10 of 10 confirmed | as predicted |
| acknowledged record 30 is still there | finding, item 3 | acknowledged but not durable | 5 of 5 confirmed | as predicted |
| acknowledged record 31 is still there | clean | clean |  | as predicted |
| acknowledged record 32 is still there | clean | clean |  | as predicted |
| an append after recovery succeeds and reads back | finding (own-sync gap), item 5 | own-sync gap, timer gap | 2 of 2 confirmed | as predicted |

### Vim


**`oss-vim-bkc-yes`**: 16 calls, 17 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the file exists with the old or the new text | finding (timer gap), item 4 | timer gap | 1 of 1 confirmed | as predicted |
| after Vim exits 0, the file has the new text | clean | clean |  | as predicted |

**`oss-vim-new-file`**: 4 calls, 5 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the new file is absent or complete | finding (timer gap), item 7 | timer gap | 1 of 1 confirmed | as predicted |
| after Vim exits 0, the file has the new text | clean | clean |  | as predicted |

**`oss-vim-nofsync-w`**: 19 calls, 20 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the file exists with the old or the new text | finding (own-sync gap), item 6 | own-sync gap, timer gap | 3 of 3 confirmed | as predicted |
| after ":w" returns, the file has the new text | finding (acknowledged but not durable), item 6 | acknowledged but not durable | 1 of 1 confirmed | as predicted |

**`oss-vim-nofsync-wq`**: 16 calls, 17 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the file exists with the old or the new text | finding (timer gap), item 5 | timer gap | 1 of 1 confirmed | as predicted |
| after Vim exits 0, the file has the new text | finding (acknowledged but not durable), item 5 | acknowledged but not durable | 0 of 1 confirmed | as predicted |

**`oss-vim-nowritebackup`**: 16 calls, 17 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the file exists with the old or the new text | finding (timer gap), item 8 | timer gap | 1 of 1 confirmed | as predicted |
| after Vim exits 0, the file has the new text | clean | clean |  | as predicted |

**`oss-vim-undofile`**: 21 calls, 22 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| opening the file with undo enabled reports no error | finding (timer gap), item 9 | own-sync gap, timer gap | 6 of 6 confirmed | as predicted |

**`oss-vim-viminfo`**: 11 calls, 12 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the viminfo file exists | finding (timer gap), item 10 | timer gap | 1 of 1 confirmed | as predicted |
| the viminfo file holds the earlier session | finding (timer gap), item 10 | timer gap | 1 of 1 confirmed | as predicted |

**`oss-vim-w`**: 20 calls, 21 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the file exists with the old or the new text | finding (own-sync gap), item 1 | own-sync gap, timer gap | 3 of 3 confirmed | as predicted |
| after ":w" returns, the file has the new text | clean | clean |  | as predicted |

**`oss-vim-wq`**: 17 calls, 18 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the file exists with the old or the new text | finding (timer gap), item 2 | timer gap | 1 of 1 confirmed | as predicted |
| after Vim exits 0, the file has the new text | clean | clean |  | as predicted |
| a second scripted edit of the file succeeds | finding (own-sync gap), item 3 | own-sync gap, timer gap | 5 of 5 confirmed | as predicted |

### Mosquitto


**`oss-mosquitto-dynsec`**: 3 calls, 4 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the access-control file is not empty | finding (timer gap), item 9 | timer gap | 1 of 1 confirmed | as predicted |
| the admin client is still defined | finding (timer gap), item 9 | timer gap | 1 of 1 confirmed | as predicted |
| the client just created is in the file | finding (acknowledged but not durable), item 10 | acknowledged but not durable | 0 of 1 confirmed | as predicted |

**`oss-mosquitto-passwd`**: 6 calls, 7 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| every user who was in the file is still in it | finding (timer gap), item 6 | timer gap | 1 of 1 confirmed | as predicted |
| the user just added is in the file | finding (acknowledged but not durable), item 7 | acknowledged but not durable | 0 of 1 confirmed | as predicted |
| no stray copy of the password file is left | finding (timer gap), item 8 | timer gap | 1 of 1 confirmed | as predicted |

**`oss-mosquitto-retained`**: 4 calls, 5 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the broker starts | clean | clean |  | as predicted |
| an acknowledged retained message is delivered after restart | finding (acknowledged but not durable), item 1 | acknowledged but not durable | 1 of 2 confirmed | as predicted |
| the state at a clean shutdown is there after restart | finding (acknowledged but not durable), item 5 | acknowledged but not durable | 0 of 1 confirmed | as predicted |

**`oss-mosquitto-session`**: 4 calls, 5 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| the broker starts | clean | clean |  | as predicted |
| an acknowledged message for an offline session is delivered after restart | finding (acknowledged but not durable), item 3 | acknowledged but not durable | 1 of 2 confirmed | as predicted |

### dnsmasq


**`oss-dnsmasq-dumpfile`**: 6 calls, 7 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| dnsmasq starts after any cut | finding (timer gap), item 9 | timer gap |  | as predicted |

**`oss-dnsmasq-lease-rewrite`**: 15 calls, 16 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| every unexpired lease that was in the file is still there | finding (timer gap), item 1 | timer gap | 1 of 1 confirmed | as predicted |
| dnsmasq starts on the recovered lease file | clean | clean |  | as predicted |

**`oss-dnsmasq-pidfile`**: 3 calls, 4 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| once dnsmasq is running, its pid file names a process | finding (acknowledged but not durable), item 8 | acknowledged but not durable | 1 of 1 confirmed | as predicted |

### dlt-daemon


**`oss-dlt-logstorage-on-exit`**: 3 calls, 4 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| every message logged before a clean exit is in the files | clean | clean |  | as predicted |

**`oss-dlt-logstorage-on-msg`**: 6 calls, 7 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| every message logged before a clean exit is in the files | finding (acknowledged but not durable), item 1 | acknowledged but not durable | 0 of 1 confirmed | as predicted |

**`oss-dlt-store-config`**: 4 calls, 5 disk states.

| Rule | Predicted | Blackout reported | Real power cuts | Verdict |
| --- | --- | --- | --- | --- |
| a context level stored earlier survives | finding (timer gap), item 3 | timer gap | 1 of 1 confirmed | as predicted |
| the stored log level is in the file | finding (acknowledged but not durable), item 2 | acknowledged but not durable | 0 of 1 confirmed | as predicted |
<!-- oss-results:end -->

## What the runs showed about Blackout

Each of these is a gap in the tool, found by pointing it at code we did not write.

- **A recovery or check that never returns stops the whole run.** On the first rollover run,
  a read of FlashDB's time series never ended on one rebuilt disk, Blackout waited ten minutes
  and gave up, and no report was written. The driver now limits itself to 20 seconds, which turned the hang into a
  finding. Blackout should set that limit itself and report the state.
- **An acknowledgment that is the program's exit status cannot be shown by a real cut.** To
  cut right after the last call, Blackout holds the program at its exit, so the shell never
  prints the line that says it exited 0. Those findings are in the "acknowledgment not
  reached" column: the reconstruction reports them and the real cut cannot confirm or deny
  them. An acknowledgment the program prints itself, or one a client prints while a daemon
  is still running, was confirmed normally.
- **`creat()` is recorded as two calls**, the wrapper's and the `open` inside it. The real cut
  for dnsmasq's dump-file finding aimed between the two and was never reached.
- **Findings are not grouped by cause.** FlashDB's interrupted first start is one mistake and
  is reported as 37 findings, because the program's own syncs and the gaps between them
  alternate.
- **The first program to open the data after a cut repairs it.** FlashDB's ordinary open
  formats a bad sector and so hides what an application that opens with "not formatable"
  would hit. The order of the recovery command and the checks decides what a scenario can see.
- **LMDB could not be run at all**, so the two gaps it needed closing, `O_DSYNC` writes and
  `mmap` writes, are still open. So is `remove()`, since the dlt-daemon rotation scenario
  that needs it was not written.

## What was not run

- **LMDB:** nothing, for the reason above.
- **FlashDB:** items 6 and 7 of the list, which need a particular record layout and the
  sample's status callback.
- **Mosquitto:** the 2.0.16 build as the fixed counterpart to item 9.
- **dnsmasq:** items 3, 4 and 10, and items 5 to 7, which need a DHCP client.
- **dlt-daemon:** items 4 to 10: many contexts, logging mode, rotation, large messages, the
  offline trace and factory reset.
- **Vim:** recovery with `vim -r` in item 8.

