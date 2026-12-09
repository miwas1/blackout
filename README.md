# Blackout

**If power is cut at any moment, does your program come back correct?**

Blackout is a host tool for developers who store data on QNX. It records one real run of
your program on QNX 8.0, rebuilds the disk exactly as a power cut would leave it after every
file-changing call, boots real QNX on each of those disks, runs your program's own recovery,
and checks rules you wrote. You get a report of which power cuts break which rule, and one
command that drops you into QNX on the exact broken disk.

![The Blackout report for the buggy prepaid meter demo](docs/img/report.png)

QNX Global Hackathon entry, category **Developer Tooling & Host Tools**.

- QNX version: **QNX SDP 8.0** (QNX OS 8.0.0)
- Target: **x86_64 in QEMU**, image built with `mkqnximage`
- Toolchain: **qcc 12.2.0**, `-Vgcc_ntox86_64`, for everything that runs on the target
- Host: Linux with Python 3 (standard library only) and QEMU with KVM

## The problem

A prepaid electricity meter accepts a recharge token once. Suppose the meter records the
token as used, loses power, and comes back without the credit. The customer has paid, has no
electricity, and cannot enter the token again.

Bugs like this hide in the order of a few writes and an `fsync`. They show up in the field
only when power fails in exactly the wrong gap, so they are rare, expensive and almost
impossible to reproduce on a bench.

## Why it can be checked exhaustively on QNX

QNX's Power-Safe filesystem (fs-qnx6) is copy-on-write. Its documentation says that after a
power failure the filesystem comes back as its last stable snapshot, and that a snapshot is
made when a program calls `fsync()` on a file in it and from a periodic timer.

That gives every program on fs-qnx6 the same simple failure model:

- The program never wakes up to half a write. It wakes up in a snapshot.
- A snapshot can sit between two writes the program meant to go together. The program's own
  `fsync` can put it there every time. The timer can put it in any gap, rarely.
- Whatever the program told the outside world before the cut has already been said.

So for a run of N file-changing calls there are at most N+1 disks a power cut can leave.
Blackout produces all of them from a single recorded run and checks every one. Number the
calls 1..N and call the disk with calls 1..k durable D(k):

- s(t) is the last call at or before t that was the program's own `fsync` or `fdatasync`.
- A cut after call t comes back to D(k) for some k with s(t) ≤ k ≤ t.
- D(s(t)) needs no luck. Any later k needs the timer to have fired after call k.

Findings are reported in three classes:

| Class | Meaning |
| --- | --- |
| **Own-sync gap** | The program's own sync makes a rule-breaking state durable. Always reproducible. |
| **Acknowledged but not durable** | The program said "done", and a later cut can still come back without it. |
| **Timer gap** | Only the periodic snapshot can land there. Intermittent in the field. |

A finding is a statement about the program under test and how it uses the filesystem.

## What a run looks like

```
$ ./bin/blackout run demos/meterd/recharge-buggy.yml

Blackout  prepaid-meter-recharge
  target      QNX 8.0 x86_64 in QEMU, Power-Safe filesystem (fs-qnx6)
  workload    meterd recharge --token 4417-0092-5530 --amount 50000
  recorded    5 file-changing calls, 2 of them the program's own sync, 1 ack(s)
  checked     6 disk states (4 distinct), 10 reachable (state, cut) pairs

  rule [1]    token used implies balance credited
  rule [2]    an acknowledged recharge survives   (after ack 'recharge-ok')

    k  call                                           state         [1]   [2]
    0  (before the workload)                          eae69c4f43be  ok    -
    1  write tokens.used bytes=21                     def76528c1eb  FAIL  -
    2  fsync tokens.used  <- own sync                 def76528c1eb  FAIL  FAIL
    3  open balance O_TRUNC                           0ca80f1f47f2  FAIL  FAIL
    4  write balance bytes=6                          9e72929e7a40  ok    ok
       >> ack 'recharge-ok' went out here
    5  fsync balance  <- own sync                     9e72929e7a40  ok    ok

  RESULT: 5 findings: a power cut can leave this program in a state that breaks its rules.

  1. OWN-SYNC GAP  -  rule "token used implies balance credited"
     The program's own sync at call 2 makes this state durable.
     A power cut after call 2 through after call 4 comes back to it.
     recovery says: balance 0 is readable, nothing to do
     check says:    FAIL: 1 used token(s) worth 50000, but the balance is 0
     replay:        blackout replay runs/prepaid-meter-recharge 2
  ...
```

The exit status is 1 when there are findings, 0 when there are none, 2 when the run itself
failed. Each run writes `report.html` (the page above, self-contained), `results.json` and
`junit.xml`. State ids differ from run to run because the filesystem stores timestamps.

To look at a broken disk yourself, `blackout replay <run> <k>` boots QNX on the disk after
call k and opens a shell. With `-c` it runs one command instead:

```
$ ./bin/blackout replay runs/prepaid-meter-recharge 3 -c 'ls -l; meterd status'
replay: booting QNX 8.0 on state 0ca80f1f47f2
replay: the disk is mounted at /meter, exactly as the power cut left it.
replay: recovery has NOT been run. The scenario's recovery command is:  meterd recover
total 0
-rw-r--r--  1 root root  0 2026-12-09 15:40 balance
-rw-r--r--  1 root root 21 2026-12-09 15:40 tokens.used
balance: UNREADABLE
used token: 4417-0092-5530 50000
```

## Results on the demos

All seven lines come from `scripts/run-demos.sh` on 9 December 2026, on QNX SDP 8.0 guests
under QEMU 10.2.1 with KVM. Run the script to reproduce them.

| Scenario | Program | Calls | Disk states (distinct) | Reachable pairs checked | Findings |
| --- | --- | --- | --- | --- | --- |
| `demos/meterd/recharge-buggy.yml` | prepaid meter, buggy | 5 | 6 (4) | 10 | 5: 1 own-sync gap, 2 acknowledged but not durable, 2 timer gap |
| `demos/meterd/recharge-fixed.yml` | prepaid meter, commit record | 6 | 7 (6) | 18 | 0 |
| `demos/config/update-buggy.yml` | gateway config, temp-and-rename per file | 8 | 9 (7) | 19 | 3: 1 own-sync gap, 1 acknowledged but not durable, 1 timer gap |
| `demos/config/update-fixed.yml` | gateway config, snapshot hold | 5 | 3 (2) | 7 | 0 |
| `demos/sqlite/ledger-sync-off.yml` | SQLite ledger, `synchronous=OFF` | 16 | 17 (16) | 153 | 2: both acknowledged but not durable |
| `demos/sqlite/ledger-sync-full.yml` | SQLite ledger, `synchronous=FULL` (SQLite's default) | 17 | 18 (16) | 139 | 1: acknowledged but not durable |
| `demos/sqlite/ledger-sync-extra.yml` | SQLite ledger, `synchronous=EXTRA` | 18 | 19 (16) | 140 | 0 |

What the demos show:

- **Prepaid meter** ([demos/meterd/](demos/meterd/)). The buggy build fsyncs the used-token
  record, rewrites the balance, answers "RECHARGE OK", then fsyncs the balance. Its own first
  fsync commits "token spent, no credit". The fixed build makes one commit record durable
  before it answers, and its recovery replays the log.
- **Gateway configuration** ([demos/config/](demos/config/)). Two files must change together.
  The buggy build is the careful-looking one: each file is replaced with temporary file,
  `fsync`, `rename`. Each file alone is never torn, but a snapshot covers the whole
  filesystem, so the second file's `fsync` makes the first file's rename durable on its own.
  The fixed build wraps the update in a Power-Safe snapshot hold. Of the four calls it makes
  under the hold, three have no disk state a power cut could come back to, and the fourth
  becomes durable together with the rest once the hold is released.

### A program we did not write: SQLite

[demos/sqlite/](demos/sqlite/) checks upstream SQLite 3.55.0, built by us with `qcc` from the
public-domain amalgamation (`demos/sqlite/fetch.sh` downloads it and verifies its published
hash; it is not any SQLite shipped with QNX). A small ledger program moves money between two
accounts inside one transaction, in SQLite's default rollback-journal mode, and reports
"TRANSFER OK" when `COMMIT` returns. Only `PRAGMA synchronous` changes between the scenarios.

- With every setting, the rule "the database is intact and the books balance" holds on all
  16 distinct disks a power cut can leave. SQLite's atomic commit does its job.
- With `OFF`, SQLite never syncs, so nothing the program acknowledged is durable.
- With `FULL`, the default, SQLite fsyncs the database and then commits by deleting the
  journal, but does not make that deletion durable. A power cut right after "TRANSFER OK"
  comes back with the journal still there; SQLite rolls the transaction back, and the
  transfer the customer was told about is gone. Blackout reports it as acknowledged but not
  durable. SQLite's documentation describes exactly this: without `EXTRA`, "a single
  transaction that commits right before a power loss might get rolled back".
- With `EXTRA`, SQLite also fsyncs the directory after deleting the journal, and Blackout
  finds nothing.

So a team that ships SQLite with its default settings and tells a user "saved" when `COMMIT`
returns can see this in a report before it happens in the field.

## Quick start

1. **Get QNX SDP 8.0.** It is free for non-commercial use through
   [QNX Everywhere](https://qnx.software/en/developers/get-started/qnx-everywhere). Install it
   with QNX Software Center into `~/qnx800` (or set `QNX_BASE`). Blackout ships no QNX
   software.
2. **Install QEMU** and give yourself KVM access:
   `sudo apt-get install -y qemu-system-x86 qemu-utils && sudo usermod -aG kvm $USER`
3. **Check the environment:** `./scripts/check-env.sh` should print PASS on every line.
4. **Build the QNX guest image:** `./scripts/build-guest.sh` (uses `mkqnximage`).
5. **Build the target side:** `source ~/qnx800/qnxsdp-env.sh && make`
6. **Run a demo:** `./bin/blackout run demos/meterd/recharge-buggy.yml`, then open
   `runs/prepaid-meter-recharge/report.html`.

The SQLite demo is optional because it downloads source: `./demos/sqlite/fetch.sh`, then
`make sqlite`, then `./bin/blackout run demos/sqlite/ledger-sync-full.yml`.

`make test` runs the unit tests of the host logic. They are Linux-only and use synthetic
input; they never stand in for a QNX run.

We developed and ran everything on Ubuntu 26.04 under WSL2 with nested virtualisation.

## Checking your own program

Build your program for QNX with `qcc`, then describe the run in a scenario file:

```yaml
name: prepaid-meter-recharge
disk_size: 64M
mount: /meter                       # where the fs-qnx6 disk under test is mounted
files:                              # copied to the guest and put on PATH
  meterd:   ../../build/qnx-x86_64/meterd-buggy
  meterctl: ../../build/qnx-x86_64/meterctl
setup:    meterd init               # run once, before recording
workload: meterd recharge --token 4417-0092-5530 --amount 50000
recover:  meterd recover            # what your device runs at boot
acks:
  recharge-ok: 'RECHARGE OK'        # regex on the program's output
rules:
  - name: token used implies balance credited
    check: meterctl verify
  - name: an acknowledged recharge survives
    after_ack: recharge-ok
    check: meterctl has-credit 50000
```

A rule is a command run on the recovered guest; exit status 0 means it holds. A plain rule
must hold on every disk a power cut can leave. A rule with `after_ack` must hold on every
disk a cut can leave once that ack has gone out.

## How it works

1. **Record** ([blackout/pipeline.py](blackout/pipeline.py) `record`). Boot QNX with a small
   data disk attached through QEMU's `blklogwrites` driver, which logs every write and flush
   on the host. Format it as fs-qnx6 in the guest and run the workload under
   [libblackout.so](target/libblackout.c), an `LD_PRELOAD` interposer built with `qcc`. After
   each file-changing call it forces a snapshot with `fsync` and writes a marker block to a
   raw partition of the same disk, so the host can find "after call k" in its log.
2. **Rebuild** ([blackout/wlog.py](blackout/wlog.py)). Replay the log up to each marker to
   get D(k), and de-duplicate identical filesystems by hash.
3. **Recover** (`recover_one`). Boot a fresh QNX guest on each distinct disk, run
   `chkqnx6fs`, mount, run the scenario's recovery command, then every rule. Several guests
   run at once.
4. **Judge** ([blackout/model.py](blackout/model.py)). Apply the model above.
5. **Report** ([blackout/report.py](blackout/report.py)). HTML timeline, `results.json`,
   JUnit XML, and a non-zero exit on any finding.

[docs/QNX_USAGE.md](docs/QNX_USAGE.md) maps every QNX-specific mechanism to its file and
function, including the Power-Safe snapshot hold (`DCMD_FSYS_FILE_FLAGS`,
`QNX6FS_SNAPSHOT_HOLD`) that the interposer tracks and the second demo uses as its fix.

## Limits

- One writer at a time. Calls are serialised inside a process, not across processes.
- A single call is treated as atomic with respect to snapshots.
- The interposer sees libc calls. Writes through `mmap` and statically linked programs are
  not seen.
- `sync()` is traced but does not count as the program's own sync, because POSIX lets it
  return before the data is written.
- A second power cut during recovery is not modelled. Neither are a full disk or write
  errors.
- Only the x86_64 QEMU target has been run.
- If `chkqnx6fs` or the mount fails on a rebuilt disk, that state is reported as "not
  analysed" and left out of every verdict.

## Repository layout

```
bin/blackout          the command
blackout/             host side, Python 3 standard library only
target/               libblackout.so and blackout-helper, C for QNX 8.0
demos/meterd/         prepaid meter: meterd (buggy and fixed builds), meterctl, scenarios
demos/config/         gateway configuration: cfgupd (buggy and hold builds), cfgcheck, scenarios
demos/sqlite/         ledger on upstream SQLite: fetch script, program, three scenarios
scripts/              check-env.sh, build-guest.sh, run-demos.sh
tests/                Linux-only unit tests of the host logic
docs/                 QNX_USAGE.md, HACKATHON.md, BRIEF.md
NOTES/                phase notes and the decisions log
spikes/               throwaway code from the first experiments
```

## Licence

Apache-2.0, see [LICENSE](LICENSE). QNX is a trademark of BlackBerry Limited. This repository
contains no QNX binaries, headers, images or licence files.
