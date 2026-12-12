# Blackout

**Test what your QNX application brings back after a sudden power loss.**

Blackout runs your application in a QNX virtual machine. It checks whether interrupted
updates leave usable data, whether acknowledged operations survive a reboot, and whether
recovery leaves the application ready to work again. You supply the workload, the recovery
command, and the checks. Blackout reconstructs candidate disk states for the recorded
workload, boots QNX on each one, and shows which checks fail and how to replay them.

Blackout is for engineers who own stored data on a QNX device, such as a vehicle unit, an
industrial gateway, a medical monitor or a meter. The usual test is to cut the power and see
that the device boots and the application starts. That test cannot see data that is readable
but wrong, and a cut made by hand rarely lands between the two writes that matter.

Run Blackout from this repository on a Linux development machine or local CI runner. Its test
helper runs inside the guest. Ship your normal QNX application build to production.

QNX Global Hackathon entry in **Developer Tooling & Host Tools**.

**What a clean recovery missed.** In a [controlled sweep of 15 scenarios](docs/VALIDATION.md#paired-results),
each scenario's recovery command succeeded on all 330 interrupted VMs. On the same boots,
49 failed application rules. Ten failures were visible only because the workload had
reported success. Several demos deliberately contain faults. The counts describe
individual test outcomes.

[Follow the gateway codelab](docs/CODELAB.md) · [Compare two live cuts at call 8](docs/demo-report/gateway-buggy.html#cut-pair-8) · [Compare gateway builds](docs/demo-report/gateway-compare.html)

[Online documentation](https://blackout-docs.amplify.app/) · [Quick start](#quick-start) · [Test your own application](#test-your-own-application) ·
[QNX codelab](docs/CODELAB.md) · [Share a report](#reports-and-replay) · [QNX evidence](docs/QNX_USAGE.md) ·
[Validation on QNX](docs/VALIDATION.md) · [Troubleshooting](#troubleshooting) ·
[Release notes](https://blackout-docs.amplify.app/#release-notes) · [Report an issue](https://github.com/miwas1/blackout/issues/new/choose)

<a href="docs/img/report.png"><img src="docs/img/report.png" width="720" alt="Blackout report for the buggy prepaid meter scenario. A timeline shows each file-changing call and two rules. The power cut after call 2 is selected and both rules fail there. Below it are the calls around that point, the recovery output, the failing checks and a replay command."></a>

The report for the buggy [prepaid meter](demos/meterd/) scenario. Each column represents a
potential snapshot at a recorded call. The selected column shows the calls around the cut,
what recovery printed, which checks failed, and the command that boots QNX on that disk.
[Interactive before-and-after comparison](https://blackout-docs.amplify.app/reports/meter-compare.html) ·
[Comparison screenshot](docs/img/compare.png)

## What you can test

| Application workflow | What to check after reboot | Runnable scenarios |
| --- | --- | --- |
| Gateway configuration | The network and credential files agree on a version. Once the update is acknowledged, both use the new version. | [Gateway config](demos/config/) |
| Application update | The launcher starts a complete version. Once the installer reports completion, it starts the new version. | [Application update](demos/appupdate/) |
| Diagnostic log rotation | Each event reported as saved is readable once and in order, across rotated files. | [Diagnostic log](demos/diaglog/) |
| Offline telemetry | Every accepted reading is queued for upload exactly once. | [Telemetry queue](demos/tqueue/) |
| Alarm audit trail | Each saved alarm acknowledgment has a matching audit entry, with the same alarm and operator. | [Alarm audit](demos/alarm/) |
| Payments and credit | An accepted recharge credits the account once, even if the client retries the same request after reboot. | [Prepaid meter](demos/meterd/) |
| Embedded database transactions | Balances stay consistent and an acknowledged transfer survives under the selected durability settings. | [SQLite ledger](demos/sqlite/) |

The [open-source test harness](oss/README.md) also exercises file saves in Vim, key-value and
time-series storage in FlashDB, persistence in Mosquitto, lease files in dnsmasq, and logging
in dlt-daemon. It includes pinned builds and scenario files for developers adapting Blackout
to existing applications.

## Quick start

The Linux host needs Python 3.9 or later, GNU Make, an OpenSSH client, and QEMU with the
`blklogwrites` driver. KVM accelerates guest boots. Without it, `doctor` warns and QEMU can use slower emulation. The target is QNX SDP 8.0 (QNX OS 8.0.0)
on x86_64 in QEMU, built with `qcc` 12.2.0 using `-Vgcc_ntox86_64`. We tested with Python 3.14, OpenSSH, QEMU 10.2.1 and KVM.

1. Install QNX SDP 8.0 with QNX Software Center. [QNX Everywhere](https://qnx.software/en/developers/get-started/qnx-everywhere)
2. Install QEMU and its disk tools. The packages on Debian and Ubuntu are
   `qemu-system-x86` and `qemu-utils`.
3. From the repository root, build the guest and the target binaries, then check the setup.

   ```sh
   source "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh"
   ./scripts/build-guest.sh
   make
   ./bin/blackout doctor
   ```

   Set `QNX_BASE` to your SDP installation directory if it differs from `~/qnx800`.

4. Pick a workload to try.

   ```sh
   ./bin/blackout run demos/config/update-buggy.yml --confirm
   ./bin/blackout run demos/config/update-fixed.yml
   ```

   The buggy scenario should exit with findings. The fixed scenario should pass. Each run
   prints a **Report** line with the file to open. The default path is
   `runs/<scenario-name>/report.html`. A repeat run gets a new directory. Use `--out`
   to choose an empty output directory.

The first command prints its progress and includes a replay command for each problem.
Here is the gateway summary with the default run path.

```text
Blackout  gateway-config-update
  3 findings: a power cut can leave this program in a state that breaks its rules.
  8 calls, 7 distinct disk states, 1 acknowledgment
  Report runs/gateway-config-update/report.html

  2 distinct problems behind the 3 findings:

  Problem 1 · network and credentials are the same version
    FAIL: network.conf is version 2 but credentials.conf is version 1
    2 findings: 1 own-sync gap, 1 timer gap; 2 confirmed by a real power cut
    First: own-sync gap.
    The program's own sync at call 7 makes this state durable.
    A power cut after call 7 through the end of the run can recover this state before a later snapshot.
    Confirmed by a real power cut. The virtual machine was killed right after call 7. Recovery and check output matched 1 reconstructed image. Disk bytes were not compared.
    ./bin/blackout replay runs/gateway-config-update 7

  Acknowledged but not durable · an acknowledged configuration survives
    FAIL: network.conf is version 2 but credentials.conf is version 1
    The acknowledgment 'applied' went out after call 8.
    A power cut after call 8 can recover the state after call 7 before a later snapshot. There the rule fails.
    Confirmed by a real power cut. The virtual machine was killed right after call 8. Recovery and check output matched 1 reconstructed image. Disk bytes were not compared.
    ./bin/blackout replay runs/gateway-config-update 7

  See the report for all 3 findings.
```

The clone also bundles an [example report](docs/demo-report/meter-buggy.html) and a
[before-and-after comparison](docs/demo-report/meter-compare.html). Open them from your
file manager. GitHub shows these two links as HTML source.

## Test your own application

1. **Choose one operation that matters.** Start with a repeatable workload, such as
   applying a configuration, accepting a batch of messages, or rotating a log.
2. **Write a scenario.** List your QNX executables and fixtures under `files`. Their host
   paths are relative to the scenario file, and Blackout adds the staged files to the guest's
   `PATH`. Set `mount` to the path where your app stores data. Use `setup` to seed the
   disk, `workload` to drive the operation, and `recover` for what the device does at boot.
3. **Write the checks your app must pass.** A rule is a guest command. Exit code `0` means
   it passed. A plain rule checks every reconstructed state. A rule with `after_ack` checks
   states reachable once the app has reported success. Use checks that inspect the recovered
   data the way a client or another part of the app would.
4. **Run, inspect, and repeat.** Run `./bin/blackout run path/to/scenario.yml --confirm`.
   Open the report, replay a failing disk if needed, then run the same scenario against
   the next build. Use `-v` for the full terminal timeline or `-j` to control how many
   recovery guests run in parallel.

A single rule can cover a batch of operations. Here is the acknowledgment and rule from the
[telemetry scenario](demos/tqueue/accept-fixed.yml). The regex captures the ID when the app
prints `ACCEPTED`. Blackout passes each captured ID to the check as `BLACKOUT_ACK_ID`.

```yaml
acks:
  accepted: '(?m)^ACCEPTED id=(?P<id>[0-9]+) '
rules:
  - name: accepted reading survives exactly once
    after_ack: accepted
    check: tqcheck has "$BLACKOUT_ACK_ID"
```

Use `retry` and `retry_rules` to reissue a request after recovery and check the result after
another boot. Declare accepted return codes in `retry_statuses` if your app uses a separate
code for an already-applied request. Set `timeout` when recovery or individual checks need a
different time limit.

## Reports and replay

| Output | How to use it |
| --- | --- |
| `report.html` | Share the file with a teammate. It opens offline and includes findings, affected calls, check output, and copyable replay commands. |
| `results.json` | Read recorded calls, rule results, and cut evidence from a script. |
| `junit.xml` | Publish check results to your CI test viewer. |
| Saved run directory | Keep it with the report if somebody needs to replay a disk. Replay uses the saved disk and application files with a local Blackout and QNX guest setup. |

**Keep proprietary runs private.** Logs, file names, commands, checker output, archived
binaries and disk images can contain sensitive data. The included examples use synthetic
workloads. Share only reviewed artifacts. Generate the QNX system image locally.

Use the replay command from a finding to open a shell on the saved disk before application
recovery. Use `blackout cut` to stop the running virtual device at a chosen workload call,
kill QEMU, and see what the next boot finds. Use `blackout recovery-cut` to list an app's
recovery calls or cut power at a selected call during recovery itself.

## Compare builds in CI

Run the same scenario against a baseline and a candidate build. Save each run in its own
directory. Use `compare` to review both timelines and `gate` to check for new durability
findings or reduced evidence.

```sh
./bin/blackout compare runs/baseline runs/candidate
./bin/blackout gate runs/baseline runs/candidate
```

The gate compares rule and operation identities across builds. Use the same workload,
acknowledgment patterns, and checks, with stable operation IDs. Archive the HTML and JUnit
reports with the CI job. Use `run` directly when every finding should fail the job.

The comparison checks the timeout, guest/tool fingerprints and named checker and fixture
files. Keep checker binaries separate from the application. Recovery trials are matched
by source state, cut boundaries, operations, rules and timer mode, including repeats.
Changing those boundaries requires a new baseline. For a persisting finding, keep its
live confirmations. A fixed workload may remove findings and change call counts.
Failures group by class, rule, operation ID and sync evidence across intervals.
For the QNX Everywhere setup described here, boot the QNX guests on a local machine and
send the generated reports to your CI system. [QNX development licence](https://www.qnx.com/download/feature.html?programid=51624)

| Exit status | `run` | `gate` |
| --- | --- | --- |
| `0` | Complete run with no findings | No new findings |
| `1` | Findings | Regression |
| `2` | Scenario, setup, or guest error | Incompatible scenario contracts or a command error |
| `3` | Incomplete evidence with no findings | Incomplete or reduced evidence |

## How Blackout checks power loss

QNX's Power-Safe filesystem (`fs-qnx6`) comes back to a stable snapshot. A snapshot is made
when a program calls `sync()` or `fsync()`, and on a periodic timer.
[fs-qnx6.so in the QNX documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/f/fs-qnx6.so.html)
So an application's own sync can make a partly finished update durable, and the periodic
snapshot can land between writes the app intended to make together.

This defined behaviour is what makes the test possible. A cut can only come back to a
snapshot, so the disks it can leave form a short list, and Blackout boots QNX on each one.
The platform keeps the filesystem consistent. Blackout checks that the application built on
it comes back correct too.

Blackout records file-changing calls and output on QNX while QEMU logs block writes.
During recording, it forces snapshots at eligible call boundaries and marks where they
appear in the block log. It reconstructs distinct candidate disks from that log and
boots a fresh QNX guest for each one. It runs your recovery command and judges the checks
against the cut points that could reach each state. A live confirmation reruns the
workload with snapshot forcing disabled and kills the virtual machine at the selected
boundary. An acknowledgment finding requires that acknowledgment to appear before the
live cut. If it requires an earlier periodic snapshot, Blackout pauses at that earlier
call, waits for Power-Safe to report a clean filesystem, then resumes to the cut boundary.

Findings can show that the app's own sync made a broken state durable, that an
acknowledged operation failed its check after reboot, or that a periodic snapshot could
preserve a broken state. The report distinguishes these cases so you can reproduce them.

A live outcome may agree with several reconstructed disks. Blackout distinguishes a
match on recovery and rule output from agreement on verdicts alone. It compares the
rerun's call sequence, paths, write sizes and hold transitions with the original trace.
Unresolved held writes at exit, no captured changes and shared writable mappings prevent
a clean verdict. JUnit reports incomplete evidence as an error.

Coverage applies to the recorded workload, one Power-Safe data filesystem, and one
writer at a time. The interposer traces supported libc file operations in dynamically
linked programs. Memory-mapped writes, statically linked writers, concurrent writers,
full disks, and write errors are outside this coverage. Recovery-cut trials exercise
selected second cuts. Missing capture or recovery evidence is surfaced in the report.
[Model and implementation](docs/DESIGN.md) · [QNX mechanisms](docs/QNX_USAGE.md)

### Prior art

Recording block writes and replaying them to a crash point is an established technique.
[ALICE](https://www.usenix.org/conference/osdi14/technical-sessions/presentation/pillai)
checks applications against an abstract model of how a filesystem persists their calls.
[CrashMonkey](https://www.usenix.org/conference/osdi18/presentation/mohan) replays block I/O
to test filesystems. QEMU's `blklogwrites` driver, which Blackout reads, writes the
[dm-log-writes](https://docs.kernel.org/admin-guide/device-mapper/log-writes.html) format
used for power-fail tests of filesystems. None of them runs a QNX target.

Blackout brings the technique to applications on QNX, and what it adds comes from QNX. Its
model is the documented Power-Safe snapshot behaviour. The filesystem itself makes each
candidate disk on a real guest, so no crash state is simulated. Snapshot holds are tracked and
can be the fix. Real power cuts on QNX check the reconstruction. A web search on 11 December
2026 found no tool that checks an application's data across a power cut on QNX.
[Prior art and what is specific to QNX](docs/DESIGN.md#prior-art-and-what-is-specific-to-qnx)

## Command reference

Run these with `./bin/blackout` from the repository root.

| Command | Use |
| --- | --- |
| `doctor [--json]` | Check the QNX SDK, cross-compiler, QEMU, KVM, guest image, and target build. |
| `run SCENARIO [--out DIR] [--confirm] [-v]` | Record and check a workload. Optionally confirm findings with live cuts. |
| `confirm RUN` | Attempt live cuts, including acknowledgments that depend on an earlier periodic snapshot. |
| `cut RUN --after K [--wait \| --snapshot-after S]` | Cut after workload call K. `--wait` waits at K. `--snapshot-after S` waits for Power-Safe to commit at the earlier call S and then resumes. |
| `recovery-cut RUN STATE [--after K] [--wait] [--workload-cut T]` | List recovery calls on a rebuilt state, or cut after recovery call K. Supply T when the workload cut was later than the selected state. |
| `replay RUN STATE [-c CMD]` | Boot on a saved call number, state ID, or recovery trial ID. Open a shell or run a command. |
| `compare BASELINE CANDIDATE` | Generate a side-by-side HTML report. |
| `gate BASELINE CANDIDATE` | Check for regressions or reduced coverage. |
| `report RUN [-v]` | Refresh the HTML, JSON, and JUnit reports from a saved run. |

## Troubleshooting

Start with `./bin/blackout doctor`. It prints a `fix:` line under each failed check.

| Symptom | What to do |
| --- | --- |
| `doctor` reports that `qcc`, the guest image, or the target build is missing | Source the SDK environment in the current shell. Run `./scripts/build-guest.sh`, then `make`, from the repository root. If the SDK is not at `~/qnx800`, export `QNX_BASE` first. |
| The `blklogwrites` check fails | Run `qemu-system-x86_64 -drive format=help` and look for `blklogwrites`. Use a QEMU build that includes it. |
| A guest does not start | Read `record/console.out` in the run directory, then try again with `-j 1`. |
| `output directory already contains files` | Each run needs an empty directory. Pass a new `--out` path, which also keeps the earlier run. |
| Blackout cannot open a scenario file or its binaries | Run `make` first. Paths under `files` are relative to the scenario file. |
| The run is incomplete (exit status `3`) or an acknowledgment is missing | Open the report and read the recorded workload output. Check that the workload exits successfully, prints and flushes the expected line, and matches the pattern under `acks`. |
| Recovery or a check times out | Replay the state named in the report and run the same command by hand. If the application needs longer, set `timeout` in the scenario. |
| `gate` prints `Scenario contracts differ` | Keep the workload, setup, recovery command, target, mount, disk size, acknowledgment patterns, rule commands, and retry settings the same in both runs. The application binaries can differ. |
| A shared report opens, but replay cannot find the disk | Copy the whole run directory and build the QNX guest locally. Run `./bin/blackout report` on the moved directory to refresh its replay commands. |

## Validation and source

- Read the [release notes](CHANGELOG.md) for what this version includes.
- Build, preview, or publish the [documentation site](site/README.md).
- Run `make test` for the host unit tests. Fetch SQLite as below, then use `./scripts/validate.sh` to reproduce the
  bundled scenarios on QNX and compare with the expected results. The validation record
  also includes live-cut sweeps across the recorded call boundaries. [Validation results and reproduction commands](docs/VALIDATION.md)
- Build the optional SQLite workloads with `./demos/sqlite/fetch.sh` followed by
  `make sqlite` in the QNX SDK environment. [SQLite scenarios](demos/sqlite/)
- The Python host engine lives in `blackout/`. The QNX interposer and helper live in
  `target/`. [Design](docs/DESIGN.md) · [QNX usage](docs/QNX_USAGE.md) · [Roadmap](docs/ROADMAP.md)

## Licence

[Apache-2.0](LICENSE). QNX is a trademark of BlackBerry Limited. Build the guest locally
using your own QNX SDP installation.
