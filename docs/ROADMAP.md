# Blackout: plan for the gaps and the missing features

Written 10 December 2026, and updated the same day when items 1 to 4 were done. Feature
freeze is noon on 14 December; submission closes on the 15th.

This plan has two sources:

- **Gaps the open-source runs exposed.** Blackout was run on FlashDB, Vim, Mosquitto, dnsmasq
  and dlt-daemon, and could not be run on LMDB. What went wrong in the tool itself is listed
  in [../oss/RESULTS.md](../oss/RESULTS.md).
- **Two feature reviews.** One asked how programs that keep keys, signatures and credentials
  can be tested. The other asked what Blackout needs to test real QNX applications across the
  hackathon's five categories. Their claims about the code were checked and hold: scenarios
  have no `env` or secrets keys, files are copied flat into one directory and made executable,
  a disk has one filesystem, and the interposer's lock covers one process.

Every item below has a case that fails today. That case, run on real QNX, is how the item is
accepted. Nothing is counted as done on a Linux-only test.

## Before anything else: one engine, one writer

The engine in the working tree carries uncommitted edits from other tools: `retry`,
`recovery-cut`, `gate`, `doctor`, acknowledgment ids and more. Every run since 9 December
used that tree, and every fix below changes the same files.

**Decided, 10 December.** The owner chose the working tree. Its edits were committed as the
baseline after `scripts/validate.sh` passed on them, 15 of 15, and every fix below was built
on that. The rule stays: one session at a time changes `blackout/` and `target/`.

## Part 1. Fix before the freeze

These are the gaps the runs exposed. They are small, and each already has its failing case.

**Status, 10 December.** Items 1 to 4 are done and accepted on QNX. Afterwards the whole
validation was repeated: `scripts/validate.sh` gave 15 of 15 with the same numbers as
before, `scripts/sweep.py --timer` gave 330 of 330 real power cuts back in a state the model
allows, and `oss/run.sh` gave 67 of 68 predictions on 28 scenarios. Items 5 and 6 are open.

### 1. A check that never returns ends the whole run

- **Seen:** on one rebuilt disk of FlashDB's rollover scenario a read never ended. Blackout
  waited ten minutes on that guest, raised an error, and wrote no report.
- **Fix:** give the recovery command and every check a time limit on the guest (a scenario key
  `timeout:`, default 60 seconds), enforced by `blackout-helper` since the guest has no
  `timeout` command. A check that runs out of time fails with "did not finish within N
  seconds", which makes it a finding. A recovery that runs out of time is reported the same
  way, under a built-in rule "recovery finishes".
- **Where:** `target/blackout-helper.c`, `_recover_script` and `_parse_recovery_outcome` in
  `blackout/pipeline.py`, `blackout/scenario.py`.
- **Done when:** the rollover scenario completes with the driver's own 20-second limit removed.
- **Done.** The scenario sets `timeout: 20`, the driver's limit is gone, and the run completes
  with its findings confirmed. One difference from the plan: a recovery that runs out of time
  fails every rule with "the recovery command did not finish", in place of a built-in rule.
  A guest that does not come up is also tried once more.

### 2. One call counted twice, and calls not wrapped at all

- **Seen:** `creat()` is recorded as two calls, because the wrapper calls libc and libc's
  `open` comes back through the wrapper. A real cut aimed between the two was never reached
  (dnsmasq's dump file). `remove()`, `renameat()`, `unlinkat()`, `mkdirat()` and `symlink()`
  are not wrapped; dlt-daemon deletes rotated logs with `remove()`.
- **Fix:** a per-thread "inside a wrapper" flag, so a wrapped call made from within another
  is passed straight through. Add the five wrappers. QNX libc exports all of them.
- **Where:** `target/libblackout.c`.
- **Done when:** dnsmasq's dump-file scenario records one call for the creation and its real
  cut is made; a new dlt-daemon rotation scenario shows the deletions as calls.
- **Done.** The dump-file scenario has 5 calls where it had 6, and its cut is confirmed. The
  rotation scenario records each `remove` as a call and its 3 findings are confirmed.

### 3. A "done" that is the exit status cannot be confirmed by a real cut

- **Seen:** 8 findings in the open-source runs. To cut after the last call, Blackout holds the
  program at its exit, so the shell never prints the line that says it exited 0, and the cut
  proves nothing either way.
- **Fix:** when the cut point is after the last call, do not hold the program. Let the
  workload finish, and kill the guest the moment it returns. Hold a program only in front of
  a later call, never at exit.
- **Where:** `maybe_cut` in `target/libblackout.c` (`bo_exit` is removed), `_stop_for_cut` in
  `blackout/pipeline.py`.
- **Done when:** those 8 findings come back as confirmed or as contradicted, with none left
  in the "acknowledgment not reached" column.
- **Done.** All 8 are confirmed and the column is 0.

### 4. One mistake is reported as many findings

- **Seen:** FlashDB's interrupted first start is one mistake and 37 findings.
- **Fix:** group findings that break the same rule with the same message. The summary and the
  report show one problem with its cut points underneath; `results.json` keeps every finding
  and gains a `problems` list, so nothing that reads it today breaks.
- **Where:** `blackout/explain.py`, `blackout/report.py`, `print_summary` in `blackout/cli.py`.
- **Done when:** that scenario's summary names the mistake once instead of 37 times.
- **Done.** The summary says "3 distinct problems behind the 37 findings", one per default
  key that is missing. The count of findings itself is unchanged.

### 5. Writes through a memory map pass silently

- **Seen:** LMDB's `MDB_WRITEMAP` mode writes through `mmap`. Blackout would record almost
  nothing and report "no findings".
- **Fix:** wrap `mmap`. A writable shared mapping of a file on the filesystem under test
  marks the run incomplete, with the reason, and the exit status is 3.
- **Where:** `target/libblackout.c`, `judge_doc` in `blackout/pipeline.py`.
- **Done when:** a twenty-line test program that writes through a map ends with status 3 and
  the sentence "writes through a shared memory map are not seen".
- **Done.** Implemented in `target/libblackout.c` (`mmap`) and `blackout/pipeline.py` (`judge_doc`),
  and verified on QNX 8.0 via `tests/qnx/mmap_writer.c` and `tests/qnx/mmap-incomplete.yml`
  (exit status `3`, `"Writes through a shared memory map are not seen (/mmaptest/data.bin); Blackout cannot declare this run clean."`).

### 6. Scenarios cannot set the environment or place a data file

- **Seen:** Mosquitto and dlt-daemon needed `LD_LIBRARY_PATH=...` typed in front of their
  commands, and every project's data and configuration files had to sit in the program
  directory, marked executable.
- **Fix:** two scenario keys. `env:` is a map exported to setup, workload, recovery and
  checks. `fixtures:` copies a host file to a named path on the guest with a given mode, for
  example a key file at `/data/keys/device.key` with mode `0600`.
- **Where:** `blackout/scenario.py`, the script builders in `blackout/pipeline.py`.
- **Done when:** the Mosquitto scenarios run with no `LD_LIBRARY_PATH` in any command.
- **Size:** half a day.

**Order and budget.** Items 1 to 4 came first and are done. Items 5 and 6 if time remains.
Every engine change makes the published numbers stale, so doing either means running
`scripts/validate.sh`, a sweep and `oss/run.sh` once more. The video and the Devpost text
need about a day and a half of the days that are left.
If something has to give, it is items 5 and 6, not the re-validation.

## Part 2. Next, after the submission

| # | Feature | Why | How | Accepted when |
| --- | --- | --- | --- | --- |
| 7 | Calls from several processes kept in order | The lock covers one process. A daemon and a helper writing at once could interleave a call, its snapshot and its marker. | A lock file taken with `fcntl` around call, snapshot and marker. | Two writers started together give the same trace on ten runs. |
| 8 | Daemons as scenario keys | Ten of the 28 open-source scenarios start a daemon from a hand-written shell script. | Keys `daemon:`, `ready:` and `stop:`; the engine starts it, waits, runs the clients, stops it. | The Mosquitto and dnsmasq scenarios lose their start-up scripts. |
| 9 | A write on an `O_SYNC` or `O_DSYNC` descriptor counted as a sync | LMDB's default commit relies on one. Without this Blackout would flag every such commit. | First a gate experiment on the guest, kept in `NOTES/gates.md`. If it holds, the interposer flags those writes as the program's own sync. | A small program that commits through `O_DSYNC` gets no acknowledgment finding, and its real cut agrees. |
| 10 | Source lines in findings | "Call 14: rename" makes the reader find the code. | Record the caller's address in each traced call and resolve it on the host with the SDK's `addr2line`. | The Mosquitto report names `persist_write.c` and the line. |
| 11 | Hints with no rules written | The open-source runs showed three habits behind almost every finding. All three are visible in one recorded run. | A pass over the trace: a file that existed is emptied and rewritten; "done" is printed with unsynced calls behind it; a sync of one file lands while another is half rewritten. | On dnsmasq, Vim and dlt-daemon the hints name the same places the findings did. |
| 12 | Mount options | Devices tune the snapshot period. | A key `mount_options:`; the wait before a timer cut follows the period. | A scenario with `snapshot=2` confirms its timer findings. |
| 13 | Fewer boots for chatty programs | FlashDB's first start has 125 disk states, mostly from one erase loop. | An option that takes one state for a run of writes to the same file. Every state at the program's own syncs and at acknowledgments is still checked, and the report says what was skipped. | The same findings on FlashDB's first start with under half the boots. |
| 14 | Secrets | Files are copied into the run folder and shown in the report. | A key `secrets:` like `fixtures:`, never copied into the run folder, with values masked in output. | A run folder searched for the secret finds nothing. |
| 15 | A second cut during recovery, automated | `recovery-cut` probes one point by hand. Devices lose power again while recovering. | Sweep the recovery's own calls, starting from the states at the program's own syncs only, to bound the cost. | FlashDB's start-up after an interrupted garbage collection is swept and reported. |

## Part 3. Later

| # | Feature | Note |
| --- | --- | --- |
| 16 | Acknowledgments sent by QNX message passing | A server says "committed" with `MsgReply`, not with a printed line. The call can be wrapped, and it is the most QNX-specific item here. Open question: how a scenario says which reply counts. |
| 17 | State that a power cut does not roll back | A rollback counter in a security chip, or a remote server, keeps its value while the disk goes back. Model it as a second small store that is never rebuilt, and let rules compare the two. This covers signed updates and counters with no virtual security chip. |
| 18 | More than one filesystem | An update writes a slot on one partition and a pointer on another. Each filesystem has its own snapshots, so the model has to allow a different prefix on each. This is a change to the model, not only to the disk layout. |
| 19 | Run as an ordinary user | Recovery that fails on permissions is not seen when everything runs as root. |
| 20 | A custom guest image | A scenario names its own image, for programs that need a driver or a service started at boot. |
| 21 | SARIF output | Findings shown on source lines in an editor or a pull request. Needs item 10. |
| 22 | States taken at flush points, with no interposer | For code that writes a raw partition. The write log already marks every flush. It is for the developer's own code only: it must not be used to publish an evaluation of QNX's drivers or filesystems. |
| 23 | An ARM guest | The SDK has the target. The host has no ARM virtual machine installed, and without hardware help each boot is slow. |

## Part 4. Not planned

- **A virtual security chip.** The emulator is not installed, and the guest would need a
  driver for it. Item 17 gives the same test without it.
- **Raw flash emulation.** A different storage model from the one Blackout is built on.
- **LMDB's default mode.** LMDB maps its file for longer than it is, and the guest refuses
  that. Only LMDB can change it. Item 5 makes Blackout say plainly that the other mode cannot
  be analysed.
- **Live servers that need a login.** A run boots many guests and repeats the workload, so a
  real server would see replayed requests. Use a local stand-in, as the Mosquitto scenarios do.
- **Anything on the brief's "not now" list:** disk-full and write-error models, a server or
  database, AI features.

## Testing keys, signatures and credentials today

This works now, with test material only:

- Put test keys, certificates and signed files in `files:`, or create them in `setup:`.
- If the program insists on mode `0600`, copy the file into place and `chmod` it in `setup:`.
  Item 6 removes that step.
- Make the rule run the program's real verifier after recovery: "the manifest verifies", "the
  counter is not behind the signed version".
- For anything that logs in, start a local stand-in on `127.0.0.1` inside the guest with
  throwaway credentials.
- Never use production keys. Everything in `files:` is copied into the run folder.

## What applies to every item

- The acceptance run is on real QNX. For a new scenario, what Blackout should report goes
  into the expectations file before the first run.
- A choice that differs from the brief goes into `NOTES/decisions.md` with its reason.
- Findings stay about the program under test. Nothing here may be used to publish an
  evaluation of QNX's own software.
- After any change to `blackout/` or `target/`, the validation and the open-source runs are
  repeated before a number is quoted.
