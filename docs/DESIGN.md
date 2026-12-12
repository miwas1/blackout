# Blackout: the design as built

This is the one description of how Blackout works today. The other documents feed into it:

| Document | What it is |
| --- | --- |
| [../README.md](../README.md) | The product page: what it does, results, quick start. |
| [QNX_USAGE.md](QNX_USAGE.md) | Each QNX-specific mechanism mapped to its file and function. |
| [VALIDATION.md](VALIDATION.md) | How Blackout itself is tested: use cases with known answers, predictions written first, real power cuts. |
| [../oss/README.md](../oss/README.md) | Six real open-source projects, with ten predicted catches each, written before any ran. |
| [../oss/RESULTS.md](../oss/RESULTS.md) | What Blackout reported on five of them, rule by rule, against those predictions. |
| [ROADMAP.md](ROADMAP.md) | The plan for the gaps those runs exposed and for the features still missing. |
| [HACKATHON.md](HACKATHON.md) | What the hackathon's rules and licence say, and the submission checklist. |
| [BRIEF.md](BRIEF.md) | The kickoff brief, verbatim. The engine follows it. |
| [plan/](plan/) | The owner's implementation plan and task backlog: a different, larger design. Five of its ideas were taken; see the last section. |
| [../NOTES/decisions.md](../NOTES/decisions.md) | Every choice that differs from the brief, with the reason. |
| [../NOTES/phase0.md](../NOTES/phase0.md) | Evidence that the environment works. |

## The question

If power is cut at any moment, does a program that stores data on QNX come back correct?

## The model

QNX's Power-Safe filesystem (fs-qnx6) is copy-on-write. After a power cut it comes back as
its last stable snapshot. A snapshot is made when a program calls `fsync` or `fdatasync` on a
file in the filesystem, and from a periodic timer that can fire between any two calls.

Number the run's file-changing calls 1..N. D(k) is the disk with calls 1..k durable and
nothing after. D(0) is the disk before the first call.

- **Own sync.** A call is the program's own sync when it is an `fsync` or `fdatasync` that
  succeeded on a file in the filesystem while no snapshot hold was active. `sync()` is traced
  but is not an own sync, because POSIX lets it return before the data is written.
- **s(t)** is the last own sync at or before call t, or 0.
- **What a cut recovers to.** A cut after call t comes back to D(k) for some k with
  s(t) ≤ k ≤ t. D(s(t)) needs no luck. A later k needs the periodic snapshot to have fired
  after call k and before call k+1.
- **Holds.** While the program holds snapshots off, none can be taken. A call made under a
  hold has no D(k), unless the hold is released before the next call.
- **Acks.** An ack is program output that matches a pattern in the scenario. It is placed
  after the last call that had completed when its bytes left the process.
- **One call is atomic** with respect to snapshots.

A plain rule must hold on every D(k). A rule with `after_ack` must hold on every D(k) with
k ≥ s(t), where t is the call the ack came after.

Findings:

| Class | When | Certain? |
| --- | --- | --- |
| Own-sync gap | A plain rule fails on D(k) and call k is an own sync. | The program made it durable. A later timer snapshot can still change the outcome. |
| Acknowledged but not durable | An `after_ack` rule fails on a D(k) it applies to. | Yes when k is s(t) or a later own sync; otherwise it needs the timer. |
| Timer gap | A plain rule fails on D(k) and call k is not an own sync. | No. The periodic snapshot has to land after call k. |

Consecutive calls that break the same rule in the same way are one finding. If a rule already
fails on D(0), the scenario's setup is wrong and that is reported as such.

The code is [blackout/model.py](../blackout/model.py). It is pure logic and has unit tests.

## The pipeline

`blackout run <scenario>` does five things. The code is
[blackout/pipeline.py](../blackout/pipeline.py).

1. **Record.** Boot QNX 8.0 with a small data disk attached through QEMU's `blklogwrites`
   driver, so every write and flush the guest issues is logged on the host. On the guest:
   format the disk as fs-qnx6, mount it, run the scenario's setup, make that state durable,
   then run the workload with `LD_PRELOAD=libblackout.so`. After each file-changing call the
   interposer forces a snapshot with `fsync` and writes a marker block to a raw partition of
   the same disk. The program's output and the interposer's trace go to one append-only file,
   so their order is the order of events.
2. **Rebuild.** Read the log, find the markers, and replay the log up to each one to get
   D(k). Identical filesystems are found by hashing the filesystem partition, so each is kept
   once. A missing marker or failed forced snapshot at a point that should have a state is
   incomplete evidence. Its reachable pairs count as unanalysed.
3. **Recover.** Boot a fresh QNX guest on each distinct state. Run `chkqnx6fs`, mount, run
   the scenario's recovery command, then every rule. Several guests run at once. If the check
   or the mount fails, the state is "not analysed" and is left out of every verdict.
4. **Judge.** Apply the model.
5. **Report.** Write `report.html` (self-contained), `results.json` and `junit.xml`. The
   summary and the report group findings that break the same rule with the same check
   message into one problem, since one mistake usually shows as several findings;
   `results.json` keeps every finding and lists the groups under `problems`.

### Real power cuts

Everything above is reconstruction. `blackout cut <run> --after K` and
`blackout confirm <run>` check it against the real thing. The workload runs again with the
interposer in cut mode: nothing is forced and no markers are written. The interposer stops the
program right after call K, the host kills QEMU, and a fresh guest reports what is on the disk
that was left. For a timer-gap finding the stopped guest is first left alone for 13 seconds,
longer than the filesystem's documented 10-second snapshot period.

The outcome is compared with the rebuilt states the model allows at that point. It matches
"exactly" when the recovery command and every check printed the same text, and "by verdict"
when only pass and fail agree. A confirmation requires a compatible outcome for the named candidate. Multiple disk
images can have identical output. There is no comparison of raw live disk bytes. An acknowledgment finding also requires evidence of the relevant
acknowledgment in the live trace. If it requires a snapshot after an earlier call S,
the interposer pauses before S+1. The guest helper queries the Power-Safe dirty flag using
`DCMD_FSYS_FILE_FLAGS` and releases the pause once the filesystem is clean. The workload
continues to the cut boundary. The comparison considers reconstructed states at or after S.
Use `blackout cut RUN --snapshot-after S --after K` to try the two boundaries directly.

`blackout recovery-cut` copies one rebuilt disk, runs the recovery command under the
interposer with snapshot forcing disabled, and kills QEMU at a selected recovery call. A new
guest runs recovery again on the interrupted disk. Blackout checks plain rules and obligations
from acknowledgments seen by the selected workload cut. Each trial keeps its interrupted
disk for replay. The command probes one second-cut point at a time.

Before attaching a cut, the host compares operation types, paths, successful write
lengths, sync flags and hold transitions through the selected boundary. Marker and
process IDs can differ. The capture cannot prove coverage of untraced calls. A trace
with no changes or with unresolved held writes at exit is incomplete. In particular,
QNX can release a descriptor hold at process exit without the interposer seeing a close.

### Other commands

| Command | What it does |
| --- | --- |
| `blackout replay <run> <k>` | Boots QNX on the disk after call k and opens a shell; `-c` runs one command. |
| `blackout report <run>` | Judges a saved run again and rewrites its reports. No guest needed. |
| `blackout compare <a> <b>` | One page showing two runs, such as a buggy and a fixed build. |
| `blackout gate <baseline> <candidate>` | Gate on new findings or reduced evidence using stable rule and operation identities. |

Exit status: 0 no findings, 1 findings, 2 the run itself failed, 3 no findings but some states
could not be analysed.

## Pieces and formats

**The guest.** Built once with QNX's `mkqnximage`. Every guest boots on a throwaway overlay of
its system disk. The disk under test is the second IDE disk; the image's `devb-eide` driver
passes flushes through to QEMU. The host reaches the guest over SSH on a forwarded port.

**The data disk.** A raw image with a partition table written on the host:

| Partition | Type | Guest device | Use |
| --- | --- | --- | --- |
| 1 | 179 | `/dev/hd1t179` | The fs-qnx6 filesystem under test. |
| 2 | 218 | `/dev/hd1t218` | 1 MiB raw area for marker blocks. |

**A marker block** is 512 bytes: `BLKOUTMK`, then the process id and the interposer's
per-process sequence number as two little-endian 32-bit integers. Marker (0, 0) is the initial
state.

**A trace line** starts with byte 0x01 and is tab separated:
`BO <pid> <seq> <kind> <name> <ret> <errno> <flags> <detail>`. Kind `C` is a file-changing
call and gets the next call number; `E` is an event (hold, release, cut). Flags: `S` own
sync, `F` snapshot forced, `M` marker written, `H` made under a hold.

**The write log** is in the dm-log-writes format. In QEMU's logs the `data_len` field is 0;
the data after an entry is `nr_sectors` times the sector size.

**A scenario file** is a small YAML subset:

| Key | Meaning |
| --- | --- |
| `name` | Names the run and its results directory. |
| `disk_size` | Size of the disk under test, such as `64M`. |
| `mount` | Where it is mounted on the guest. |
| `files` | Guest name and host path of each file to install; they go on the guest's PATH. |
| `setup` | Run once before recording. |
| `workload` | The run that is recorded. |
| `recover` | What the device would run at boot. |
| `acks` | Name and pattern of each acknowledgement in the program's output. |
| `rules` | Each has a `name`, a `check` command (exit 0 means it holds) and optionally `after_ack`. |
| `retry`, `retry_rules`, `retry_statuses` | Run a retry after recovery, then cold-boot and check it. Retry must exit with one of the declared codes, defaulting to 0. |
| `timeout` | Seconds the recovery command and each check may take on the guest, 60 by default. `blackout-helper limit` enforces it. A check that runs out of time is a failed check; a recovery that runs out of time breaks every rule on that disk. |

An acknowledgment regex with a named `id` group binds its rules once per distinct ID.
Blackout uses the first occurrence of that ID and sets `BLACKOUT_ACK_ID` for its check.
The recorded rule templates and acknowledgment patterns are the contract used by the CI gate.

**A results directory** (`runs/<name>/`) holds `results.json`, `report.html`, `junit.xml`, the
scenario's files, the recording (`record/`), one image per distinct state (`states/`), the
recovery and replay working directories, and one directory per live cut (`live/`).

## How it is tested

`make test` covers the host logic with synthetic input on Linux. The tool as a whole is tested
on real QNX guests against known answers: [../demos/expected.json](../demos/expected.json)
says, for every scenario in `demos/`, the exit status, the findings of each class, the number
of real power cuts and the number of findings those cuts confirm. `scripts/validate.sh` runs
every scenario, cuts the power for every finding that has a cut, and has
`scripts/validate.py` compare the saved runs with that file.

`scripts/sweep.py` checks the model where it reports nothing as well. For a saved run it makes
a real power cut after every call, once at once and once after the snapshot period has passed,
and checks that each outcome is one of the states the model allows for a cut at that point. It
loops over `blackout cut` on a copy of the run in its own sweep directory. Use a new `--out` path for different campaigns.

[VALIDATION.md](VALIDATION.md) describes the use cases and holds both results tables, which
`validate.py --update` and `sweep.py --update` write.

## Limits

- One writer at a time. Calls are serialised inside a process, not across processes.
- The interposer sees libc calls. Writes through a writable shared `mmap` (`PROT_WRITE | MAP_SHARED`)
  on the filesystem under test are detected and mark the run **incomplete** (`exit 3`) rather than
  producing a silent clean pass; statically linked programs remain outside interposition.
- Recovery trials cover selected second cuts. A full disk and write errors remain outside the model.
- A report covers one recorded run. It says nothing about other inputs.
- Only the x86_64 QEMU target has been run.

## Prior art and what is specific to QNX

Blackout did not invent testing for power loss by record and replay. The nearest existing
work, and what Blackout shares with each:

| Work | What it does | What Blackout shares with it |
| --- | --- | --- |
| ALICE ([Pillai et al., OSDI 2014](https://www.usenix.org/conference/osdi14/technical-sessions/presentation/pillai)) | Traces an application's file calls, builds the states a crash could leave from an abstract model of how a filesystem persists those calls, and runs the application's own checker on each state. | The subject: the application, judged against rules its developer states. |
| CrashMonkey and Ace ([Mohan et al., OSDI 2018](https://www.usenix.org/conference/osdi18/presentation/mohan)) | Records block I/O under a workload, replays it up to a crash point, and tests whether the filesystem recovers correctly. | The method: record at the block layer, replay to a point, check after recovery. |
| [dm-log-writes](https://docs.kernel.org/admin-guide/device-mapper/log-writes.html) | A device-mapper target that logs every write so a test can replay the log to a mark and run a check there. Filesystem test suites use it for power-fail tests. | The log format. QEMU's `blklogwrites` driver writes the same format, and that log is what Blackout reads. |
| A power-failure testbed ([Kelly, ACM Queue 2020](https://queue.acm.org/detail.cfm?id=3400902)) | Software cuts the real power of a machine at times it chooses, to test programs that must survive the cut. | The real cut in `blackout cut` and `blackout confirm`. |

None of these runs a QNX target or carries a model of the Power-Safe filesystem. On QNX the
documentation covers the filesystem's side: `chkqnx6fs` checks the filesystem's own
structures and knows nothing of an application's rules. A web search on 11 December 2026 for a
tool that checks an application's data across a power cut on QNX found none. A search is not
proof, and a team's in-house test rig would not show up in one.

What Blackout adds comes from QNX:

1. **The model is the documented Power-Safe one.** A cut comes back to the last stable
   snapshot, and the documentation says when snapshots are made. So a recorded run of N calls
   has at most N+1 disks a cut can leave, and for each the model says whether a cut reaches it
   for certain or only if the periodic snapshot fires in one gap. The three classes of finding
   are consequences of that model. An own-sync gap exists because a snapshot covers the whole
   filesystem, so the `fsync` of one file makes every other file's unfinished change durable
   with it.
2. **The filesystem makes each candidate disk itself.** Blackout does not build crash states
   by dropping or reordering blocks, or from an abstract model of a filesystem. The interposer
   asks fs-qnx6 for a snapshot after each call, on a real guest, and the write log up to the
   marker is that disk as the filesystem wrote it.
3. **Snapshot holds are part of the model.** The interposer watches the program take and
   release `QNX6FS_SNAPSHOT_HOLD`, a call made under a hold is not a recovery point, and the
   gateway demo's fix is that hold.
4. **Every state is judged on QNX.** A fresh guest runs `chkqnx6fs`, mounts the disk, and runs
   the program's own recovery before any rule is checked.
5. **The reconstruction is checked against real power cuts on QNX.** `blackout confirm` cuts
   where a finding says something breaks, and `scripts/sweep.py` cuts after every call. The
   results are in [VALIDATION.md](VALIDATION.md).

The interposition by `LD_PRELOAD` and the host's block log are general techniques. What ties
the tool to QNX is the model and the mechanisms above. Acknowledgments sent by QNX message
passing are the next step in that direction; see the second alternative below.

## Competing approaches

Two credible alternatives were weighed against the `LD_PRELOAD` snapshot-forcing design:

1. **Host-side block-flush replay without guest interposition** (for example, replaying QEMU `blklogwrites`
   or an NBD disk server only at guest `FLUSH` entries): works on statically linked and `mmap`-heavy
   programs, but sees only the application's own syncs—so it cannot reconstruct intermediate periodic-timer
   snapshots (`timer gap` findings), cannot observe `QNX6FS_SNAPSHOT_HOLD` windows, and cannot align
   disk states with individual calls or stdout acknowledgments without an external witness channel.
2. **QNX native `MsgReply` / IPC interposition** (future [ROADMAP.md](ROADMAP.md) item 16): would capture
   acknowledgments sent directly over QNX message passing rather than stdout, at the cost of requiring
   per-server message-type schemas to identify which reply represents a client commit.

## Where the ideas came from

The engine is the brief's: one recorded run, a snapshot forced after every call, the host's
write log, and the three classes of finding. The brief's own gates were run first; what they
showed is in `NOTES/decisions.md`.

From the owner's implementation plan, which describes a different engine, five ideas were
taken: a real power cut beside each reconstruction, exit status 3 for an inconclusive run, the
comparison page, a stated scope in every report, and the meter's numbers (10,000 recharged to
60,000). Its disk service, guest agent, extra fault profiles, database, web service and AI
diagnosis were not; the reasons are in `NOTES/decisions.md`.

Throwaway code from the first experiments is kept in `spikes/`.
