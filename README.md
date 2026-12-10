# Blackout

**If power is cut at any moment, does your program come back correct?**

Blackout is a host tool for developers who store data on QNX. It records one real run of
your program on QNX 8.0, rebuilds the disk exactly as a power cut would leave it after every
file-changing call, boots real QNX on each of those disks, runs your program's own recovery,
and checks rules you wrote. Then it can cut the power for real at any of those points and show
that QNX comes back the way it said. You get a report of which power cuts break which rule,
and one command that drops you into QNX on the exact broken disk.

![The Blackout report for the buggy prepaid meter demo](docs/img/report.png)

To inspect the interactive reports offline without installing QNX, open
[docs/demo-report/meter-buggy.html](docs/demo-report/meter-buggy.html),
[docs/demo-report/meter-fixed.html](docs/demo-report/meter-fixed.html), or
[docs/demo-report/meter-compare.html](docs/demo-report/meter-compare.html) in any browser.

QNX Global Hackathon entry, category **Developer Tooling & Host Tools**.

- QNX version: **QNX SDP 8.0** (QNX OS 8.0.0)
- Target: **x86_64 in QEMU**, image built with `mkqnximage`
- Toolchain: **qcc 12.2.0**, `-Vgcc_ntox86_64`, for everything that runs on the target
- Host: Linux with Python 3 (standard library only) and QEMU with KVM

## The problem

A prepaid electricity meter holds 10,000 of credit. The customer buys a 50,000 token and
enters it. The meter answers "RECHARGE OK, balance 60,000". A moment later the power fails.
When it returns, the meter shows 10,000, and the token is marked as used. The customer has
paid, has nothing to show for it, and cannot enter the token again.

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

`run` prints a verdict, the first findings, and the path to the report. Add `--confirm`
to run real cuts for findings in the same command or `--verbose` to print the full timeline.
The following shows an earlier verbose run of the buggy meter.

```
$ ./bin/blackout run demos/meterd/recharge-buggy.yml
$ ./bin/blackout confirm runs/prepaid-meter-recharge

Blackout  prepaid-meter-recharge
  target      QNX 8.0 x86_64 in QEMU, Power-Safe filesystem (fs-qnx6)
  workload    meterd recharge --token 4417-0092-5530 --amount 50000
  recorded    5 file-changing calls, 2 of them the program's own sync, 1 ack(s)
  checked     6 disk states (4 distinct), 10 reachable (state, cut) pairs

  rule [1]    token used implies balance credited
  rule [2]    an acknowledged recharge survives   (after ack 'recharge-ok')

    k  call                                           state         [1]   [2]
    0  (before the workload)                          6cb39835f08e  ok    -
    1  write tokens.used bytes=21                     70334b264c32  FAIL  -
    2  fsync tokens.used  <- own sync                 70334b264c32  FAIL  FAIL
    3  open balance O_TRUNC                           7d1b6607e7b3  FAIL  FAIL
    4  write balance bytes=6                          4be51f77bd72  ok    ok
       >> ack 'recharge-ok' went out here
    5  fsync balance  <- own sync                     4be51f77bd72  ok    ok

  RESULT: 5 findings: a power cut can leave this program in a state that breaks its rules.

  1. OWN-SYNC GAP  -  rule "token used implies balance credited"
     The program's own sync at call 2 makes this state durable.
     A power cut after call 2 through after call 4 comes back to it.
     recovery says: balance 10000 is readable, nothing to do
     check says:    FAIL: the ledger adds up to 60000 with 1 used token(s), but the balance is 10000
     live cut:      Confirmed by a real power cut. The virtual machine was killed right after call 2. A fresh QNX guest came back to this state.
     replay:        blackout replay runs/prepaid-meter-recharge 2
  ...
```

Each run writes `report.html` (the page above, self-contained), `results.json` and
`junit.xml`. State ids differ from run to run because the filesystem stores timestamps.

Exit status: 0 no findings (complete run), 1 findings, 2 the run itself failed
(bad scenario, missing prerequisite, guest trouble), 3 no findings but the run was incomplete
(missing ack, non-zero workload exit, or states that could not be analysed), 130 interrupted.

## Cut the power for real

The table above is a reconstruction. `blackout cut` checks any point of it against the real
thing: it runs the workload again with nothing forced, stops the program right after the call
you name, kills QEMU, and boots a fresh QNX guest on the disk that was left.

```
$ ./bin/blackout cut runs/prepaid-meter-recharge --after 4

Blackout  live power cut on prepaid-meter-recharge
  power cut   after call 4
  program had printed:  RECHARGE OK token=4417-0092-5530 credited=50000 balance=60000
  then        QEMU was killed, and a fresh QNX 8.0 guest booted on the disk it left
  recovery says:        balance 10000 is readable, nothing to do
  FAIL  token used implies balance credited
        FAIL: the ledger adds up to 60000 with 1 used token(s), but the balance is 10000
  FAIL  an acknowledged recharge survives
        FAIL: balance is 10000, expected at least 60000

  The reconstruction predicted this: the same output from recovery and every check as the rebuilt state after call 2.
```

With `--wait` the stopped guest is first left alone for longer than the filesystem's snapshot
period, so the periodic snapshot lands on that point. That is how a timer-gap finding, the kind
that is intermittent in the field, is shown on demand.

To look at a broken disk yourself, `blackout replay <run> <k>` boots QNX on the disk after
call k and opens a shell. With `-c` it runs one command instead:

```
$ ./bin/blackout replay runs/prepaid-meter-recharge 3 -c 'ls -l; meterd status'
replay: booting QNX 8.0 on state 7d1b6607e7b3
replay: the disk is mounted at /meter, exactly as the power cut left it.
replay: recovery has NOT been run. The scenario's recovery command is:  meterd recover
total 0
-rw-r--r--  1 root root  0 2026-12-09 21:32 balance
-rw-r--r--  1 root root 35 2026-12-09 21:32 tokens.used
balance: UNREADABLE
ledger: opening 10000
used token: 4417-0092-5530 50000
```

## Results on the demos

Every number below comes from `scripts/run-demos.sh` on 9 December 2026, on QNX SDP 8.0
guests under QEMU 10.2.1 with KVM. Run the script to reproduce them.

| Scenario | Calls | Disk states (distinct) | Reachable pairs checked | Findings | Real power cuts |
| --- | --- | --- | --- | --- | --- |
| Prepaid meter, buggy | 5 | 6 (4) | 10 | 5: 1 own-sync gap, 2 acknowledged but not durable, 2 timer gap | 4 run, 4 findings confirmed |
| Prepaid meter, fixed (commit record) | 7 | 8 (7) | 24 | 0 | |
| Gateway config, buggy (temp-and-rename per file) | 8 | 9 (7) | 19 | 3: one of each class | 3 run, 3 findings confirmed |
| Gateway config, fixed (snapshot hold) | 5 | 3 (2) | 7 | 0 | |
| SQLite ledger, `synchronous=OFF` | 16 | 17 (16) | 153 | 2: both acknowledged but not durable | 1 run, 1 finding confirmed |
| SQLite ledger, `synchronous=FULL` (SQLite's default) | 17 | 18 (16) | 139 | 1: acknowledged but not durable | 1 run, 1 finding confirmed |
| SQLite ledger, `synchronous=EXTRA` | 18 | 19 (16) | 140 | 0 | |

Nine real power cuts, and each came back the way the reconstruction said. Two findings have
no real cut: the ack findings that also depend on the timer would need the timer to fire at
one call and the cut to come at a later one, which Blackout does not attempt.

The scenario files are `demos/meterd/recharge-{buggy,fixed}.yml`,
`demos/config/update-{buggy,fixed}.yml` and `demos/sqlite/ledger-sync-{off,full,extra}.yml`.

### What the demos show

- **Prepaid meter** ([demos/meterd/](demos/meterd/)). The buggy build fsyncs the used-token
  record, rewrites the balance, answers "RECHARGE OK", then fsyncs the balance. Its own first
  fsync commits "token spent, no credit". In the worst state the balance file is empty, its
  recovery resets it to zero, and the customer loses the opening credit as well. The fixed
  build makes one commit record durable before it answers, its recovery replays the log, and
  the scenario also retries the same token after recovery and reboots once more on every
  distinct disk state to confirm idempotency and durability.
- **Gateway configuration** ([demos/config/](demos/config/)). Two files must change together.
  The buggy build is the careful-looking one: each file is replaced with temporary file,
  `fsync`, `rename`. Each file alone is never torn, but a snapshot covers the whole
  filesystem, so the second file's `fsync` makes the first file's rename durable on its own.
  The fixed build wraps the update in a Power-Safe snapshot hold. Of the four calls it makes
  under the hold, three have no disk state a power cut could come back to, and the fourth
  becomes durable together with the rest once the hold is released.

`blackout compare` puts a buggy and a fixed run on one page:

![Buggy and fixed meter on one page](docs/img/compare.png)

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
  durable, and a real power cut right after the ack confirmed it. SQLite's documentation
  describes exactly this: without `EXTRA`, "a single transaction that commits right before a
  power loss might get rolled back".
- With `EXTRA`, SQLite also fsyncs the directory after deleting the journal, and Blackout
  finds nothing.

So a team that ships SQLite with its default settings and tells a user "saved" when `COMMIT`
returns can see this in a report before it happens in the field.

## Blackout tested against known answers

A tool that reports bugs has to be shown to report the right ones. Five use cases were built
for that, each a small single-writer QNX program in a buggy and a fixed build. All data is
synthetic.

| Use case | The window the buggy build leaves open | What must hold after reboot |
| --- | --- | --- |
| Industrial gateway configuration update ([demos/config/](demos/config/)) | The first of two matching files is replaced; power is lost before the second is. | Both files are the same version. |
| Vehicle infotainment app update ([demos/appupdate/](demos/appupdate/)) | The active-version pointer is switched while the new bundle is still being written. | The launcher can start a complete version, old or new. |
| Vehicle diagnostic log rotation ([demos/diaglog/](demos/diaglog/)) | The active log is renamed to a segment, and logging continues before the index names it. | Every event reported as saved is readable, in order, exactly once. |
| Gateway offline telemetry queue ([demos/tqueue/](demos/tqueue/)) | A reading is acknowledged before the queue metadata that makes it visible is committed. | Every accepted reading is queued for upload, none missing, none twice. |
| Patient monitor alarm audit trail ([demos/alarm/](demos/alarm/)) | The displayed status is saved and reported before the audit record is committed. | A displayed acknowledgment has its audit record. |

For the last four, the findings Blackout should report were worked out by hand from each
program's call sequence and committed to [demos/expected.json](demos/expected.json) before
the program was first run. Blackout then ran every scenario on QNX, and `blackout confirm`
cut the power for real at every finding that a single cut can show.

<!-- results:start -->
| Scenario | Calls | Disk states (distinct) | Reachable pairs | Findings | Real power cuts | As predicted |
| --- | --- | --- | --- | --- | --- | --- |
| `gateway-config-update` | 8 | 9 (7) | 19 | 1 own-sync gap, 1 acknowledged but not durable, 1 timer gap | 3 run, 3 findings confirmed | yes |
| `gateway-config-update-fixed` | 5 | 3 (2) | 7 | none |  | yes |
| `infotainment-app-update` | 11 | 12 (11) | 42 | 1 own-sync gap, 2 acknowledged but not durable, 2 timer gap | 4 run, 4 findings confirmed | yes |
| `infotainment-app-update-fixed` | 16 | 17 (12) | 36 | none |  | yes |
| `diagnostic-log-rotation` | 10 | 11 (7) | 23 | 1 own-sync gap, 3 acknowledged but not durable, 2 timer gap | 3 run, 4 findings confirmed | yes |
| `diagnostic-log-rotation-fixed` | 11 | 12 (8) | 27 | none |  | yes |
| `telemetry-queue` | 10 | 11 (7) | 19 | 5 acknowledged but not durable, 2 timer gap | 4 run, 4 findings confirmed | yes |
| `telemetry-queue-fixed` | 8 | 9 (7) | 19 | none |  | yes |
| `alarm-audit-trail` | 4 | 5 (3) | 7 | 1 own-sync gap, 1 acknowledged but not durable, 1 timer gap | 2 run, 3 findings confirmed | yes |
| `alarm-audit-trail-fixed` | 4 | 5 (3) | 7 | none |  | yes |
| **Total** | | | | **24 findings** | **16 run, 18 findings confirmed** | |
<!-- results:end -->

`./scripts/validate.sh` reproduces this table: it runs every scenario, cuts the power, and
compares the outcome with `demos/expected.json`. `scripts/validate.py --update` writes the
table from the saved runs. [docs/VALIDATION.md](docs/VALIDATION.md) has the same check for
all fifteen scenarios, the meter and SQLite included.

`blackout confirm` cuts the power only where a finding says something breaks.
`scripts/sweep.py` cuts it after every call of every scenario, once at once and once after
the snapshot period has passed, and checks that what the next boot finds is one of the disk
states the model allows for a cut at that point. Across the fifteen scenarios that was 330
real power cuts, and all 330 came back to an allowed state. The table for each scenario is in
[docs/VALIDATION.md](docs/VALIDATION.md).

## Quick start

1. **Get QNX SDP 8.0.** It is free for non-commercial use through
   [QNX Everywhere](https://qnx.software/en/developers/get-started/qnx-everywhere). Install it
   with QNX Software Center into `~/qnx800` (or set `QNX_BASE`). Blackout ships no QNX
   software.
2. **Install QEMU** and give yourself KVM access:
   `sudo apt-get install -y qemu-system-x86 qemu-utils && sudo usermod -aG kvm $USER`
3. **Check the environment:** `./bin/blackout doctor` (or `./scripts/check-env.sh`) should print PASS on every prerequisite.
4. **Build the QNX guest image:** `./scripts/build-guest.sh` (uses `mkqnximage`).
5. **Build the target side:** `source ~/qnx800/qnxsdp-env.sh && make`
6. **Run a demo:** `./bin/blackout run demos/meterd/recharge-buggy.yml`, then open
   `runs/prepaid-meter-recharge/report.html`.
7. **Cut the power for real:** `./bin/blackout confirm runs/prepaid-meter-recharge`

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
setup:    meterd init --balance 10000   # run once, before recording
workload: meterd recharge --token 4417-0092-5530 --amount 50000
recover:  meterd recover            # what your device runs at boot
acks:
  recharge-ok: 'RECHARGE OK'        # regex on the program's output
rules:
  - name: token used implies balance credited
    check: meterctl verify
  - name: an acknowledged recharge survives
    after_ack: recharge-ok
    check: meterctl has-credit 60000
```

A rule is a command run on the recovered guest; exit status 0 means it holds. A plain rule
must hold on every disk a power cut can leave. A rule with `after_ack` must hold on every
disk a cut can leave once that ack has gone out. Scenarios may also include optional `retry`
and `retry_rules` keys: after recovery, Blackout runs the retry command, kills the guest,
cold-boots a fresh QNX guest on the resulting disk, and checks `retry_rules`. The
retry command must return 0 by default. Set `retry_statuses` to a YAML list of accepted
exit codes if your application has an explicit “already applied” response. Write assertions
for the exact state you expect, such as one ledger entry and a balance of exactly 60,000.

The recovery command and each check get 60 seconds on the guest; `timeout:` changes that. A
check that does not finish in time is reported as a broken rule, and so is every rule on a
disk whose recovery does not finish. A program that hangs after a power cut is a finding, not
a reason for the run to stop.

### Check a stream of acknowledged operations

Give an acknowledgment pattern a named `id` capture to check each distinct operation
with a single rule. Blackout passes that ID to the guest check as `BLACKOUT_ACK_ID`.
The check should assert what the client was promised. In the queue demo it verifies that
the uploader sees that reading exactly once.

```yaml
acks:
  accepted: '(?m)^ACCEPTED id=(?P<id>[0-9]+) '
rules:
  - name: accepted reading survives exactly once
    after_ack: accepted
    check: tqcheck has "$BLACKOUT_ACK_ID"
```

The first acknowledgment for each ID establishes its durability obligation. A live cut
confirms a finding for that ID when the rerun emitted the acknowledgment before the cut
and the recovery outcome matches. Use a repeatable workload and stable request IDs
when running this scenario in CI.

### Cut during recovery

First list the recovery calls on one rebuilt workload state. Then select where to stop
recovery and cut power. Blackout cold-boots the resulting disk and checks the promises
that applied at the original workload cut.

```sh
blackout recovery-cut runs/telemetry-queue-fixed 2
blackout recovery-cut runs/telemetry-queue-fixed 2 --after 1 --wait
```

Use `--workload-cut T` when the original cut happened after a later call and the selected
state was still reachable at T. `--wait` allows a timer snapshot before the recovery cut.
Each trial has a replay command and adds its results to the same HTML, JSON, and JUnit reports.

### Gate a change in CI

Run the same scenario against the baseline and candidate builds. Give each run a new
output directory and publish both reports as job artifacts. `gate` groups findings by
rule and operation ID, so changed call numbers do not create regressions by themselves.

```sh
./bin/blackout run demos/tqueue/accept-buggy.yml --out runs/queue-baseline --confirm
./bin/blackout run demos/tqueue/accept-fixed.yml --out runs/queue-candidate
./bin/blackout gate runs/queue-baseline runs/queue-candidate
```

The buggy baseline returns 1 because it has findings. Run the candidate and gate as
separate commands so the comparison can still use that baseline.
The gate exits 0 when there are no new findings, 1 for a regression, 2 for incompatible
scenario contracts, and 3 for incomplete or reduced evidence. Use the `run` exit status
when every finding should fail the job. For a local run, Blackout chooses a fresh directory
if the scenario’s default output directory already exists.

## Commands

| Command | What it does |
| --- | --- |
| `blackout doctor [--json]` | Check QNX SDP, `qcc`, QEMU, `blklogwrites`, KVM, guest image, and target build. |
| `blackout run <scenario> [--confirm] [-v]` | Record, recover, and write reports. Add real confirmation cuts or print the full timeline. |
| `blackout confirm <run>` | Cut the power for real for every finding that has a single cut that shows it. |
| `blackout cut <run> --after K [--wait]` | Cut the power for real right after call K and show what comes back. |
| `blackout replay <run> <k> [-c CMD]` | Boot QNX on the disk after call k; open a shell or run one command. |
| `blackout compare <run-a> <run-b>` | One page showing two runs, such as a buggy and a fixed build. |
| `blackout gate <baseline> <candidate>` | Exit nonzero for a new finding, an incompatible scenario, or reduced evidence. |
| `blackout recovery-cut <run> <state-call> [--after K] [--wait]` | List recovery calls, or cut power during recovery and check another boot. |
| `blackout report <run>` | Judge a saved run again and rewrite its reports. No guest needed. |

## How it works

1. **Record.** Boot QNX with a small data disk attached through QEMU's `blklogwrites` driver,
   which logs every write and flush on the host. Format it as fs-qnx6 in the guest and run
   the workload under [libblackout.so](target/libblackout.c), an `LD_PRELOAD` interposer built
   with `qcc`. After each file-changing call it forces a snapshot with `fsync` and writes a
   marker block to a raw partition of the same disk, so the host can find "after call k" in
   its log.
2. **Rebuild.** Replay the log up to each marker to get D(k), and de-duplicate identical
   filesystems by hash.
3. **Recover.** Boot a fresh QNX guest on each distinct disk, run `chkqnx6fs`, mount, run the
   scenario's recovery command, then every rule. Several guests run at once.
4. **Judge.** Apply the model above.
5. **Report.** HTML timeline, `results.json`, JUnit XML, and a non-zero exit on any finding.
6. **Confirm.** Run the workload again with nothing forced, stop it at a chosen call, kill
   QEMU, and compare what a fresh guest finds with the rebuilt state.

[docs/DESIGN.md](docs/DESIGN.md) describes all of it: the model, the formats and the limits.
[docs/QNX_USAGE.md](docs/QNX_USAGE.md) maps every QNX-specific mechanism to its file and
function, including the Power-Safe snapshot hold (`DCMD_FSYS_FILE_FLAGS`,
`QNX6FS_SNAPSHOT_HOLD`) that the interposer tracks and the second demo uses as its fix.

## Limits

- A report covers one recorded run. A clean report says nothing about other inputs.
- One writer at a time. Calls are serialised inside a process, not across processes.
- A single call is treated as atomic with respect to snapshots.
- The interposer sees libc calls. Writes through `mmap` and statically linked programs are
  not seen.
- `sync()` is traced but does not count as the program's own sync, because POSIX lets it
  return before the data is written.
- Recovery trials exercise selected second cuts. The model covers power loss with a
  functioning disk and filesystem.
- Only the x86_64 QEMU target has been run.
- If `chkqnx6fs` or the mount fails on a rebuilt disk, that state is reported as "not
  analysed" and left out of every verdict.

## Documentation

| Document | What it is |
| --- | --- |
| [docs/DESIGN.md](docs/DESIGN.md) | The design as built: model, pipeline, real power cuts, formats, limits. |
| [docs/QNX_USAGE.md](docs/QNX_USAGE.md) | Each QNX-specific mechanism mapped to its file and function. |
| [docs/VALIDATION.md](docs/VALIDATION.md) | How Blackout itself is tested: use cases with known answers, predictions written first, real power cuts. |
| [docs/HACKATHON.md](docs/HACKATHON.md) | What the hackathon's rules and licence say, and the submission checklist. |
| [docs/BRIEF.md](docs/BRIEF.md) | The kickoff brief the engine follows, verbatim. |
| [docs/plan/](docs/plan/) | An implementation plan and task backlog for a different, larger design. Five of its ideas were taken. |
| [NOTES/decisions.md](NOTES/decisions.md) | Every choice that differs from the brief, with the reason. |
| [NOTES/phase0.md](NOTES/phase0.md) | Evidence that the environment works. |

## Repository layout

```
bin/blackout          the command
blackout/             host side, Python 3 standard library only
target/               libblackout.so and blackout-helper, C for QNX 8.0
demos/meterd/         prepaid meter: meterd (buggy and fixed builds), meterctl, scenarios
demos/config/         gateway configuration: cfgupd (buggy and hold builds), cfgcheck, scenarios
demos/appupdate/      infotainment app update: appupd (buggy and fixed builds), applaunch, scenarios
demos/diaglog/        diagnostic log rotation: diaglog (buggy and fixed builds), diagread, scenarios
demos/tqueue/         offline telemetry queue: tqueue (buggy and fixed builds), tqcheck, scenarios
demos/alarm/          alarm audit trail: alarmd (buggy and fixed builds), alarmcheck, scenarios
demos/expected.json   what Blackout should report for every scenario
demos/sqlite/         ledger on upstream SQLite: fetch script, program, three scenarios
scripts/              check-env.sh, build-guest.sh, run-demos.sh, validate.sh, validate.py
tests/                Linux-only unit tests of the host logic
docs/                 design, QNX usage map, hackathon notes, brief, plan, offline demo reports
NOTES/                environment evidence and the decisions log
spikes/               throwaway code from the first experiments
```

## Licence

Apache-2.0, see [LICENSE](LICENSE). QNX is a trademark of BlackBerry Limited. This repository
contains no QNX binaries, headers, images or licence files.
