# Blackout

**Test what your QNX application brings back after a sudden power loss.**

Blackout runs your application in a QNX virtual machine. It checks whether interrupted
updates leave usable data, whether acknowledged operations survive a reboot, and whether
recovery leaves the application ready to work again. You supply the workload, the recovery
command, and the checks. Blackout reconstructs the possible disk states for the recorded
workload, boots QNX on each one, and shows which checks fail and how to replay them.

Run Blackout from this repository on a Linux development machine or local CI runner. Its test
helper runs inside the guest. Ship your normal QNX application build to production.

QNX Global Hackathon entry in **Developer Tooling & Host Tools**.

[Quick start](#quick-start) · [Test your own application](#test-your-own-application) ·
[QNX codelab](docs/CODELAB.md) · [Share a report](#reports-and-replay) · [QNX evidence](docs/QNX_USAGE.md) ·
[Validation on QNX](docs/VALIDATION.md)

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

The Linux host needs Python 3, GNU Make, an OpenSSH client, and QEMU with the
`blklogwrites` driver. KVM speeds up guest boots. The target is QNX SDP 8.0 (QNX OS 8.0.0)
on x86_64 in QEMU, built with `qcc` 12.2.0 using `-Vgcc_ntox86_64`.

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
   ./bin/blackout run demos/diaglog/rotate-fixed.yml
   ```

   The buggy scenario should exit with findings. The fixed scenario should pass. Each run
   prints a **Report** line with the file to open. The default path is
   `runs/<scenario-name>/report.html`. A repeat run gets a new directory. Use `--out`
   to choose an empty output directory.

You can also open a bundled [example report](docs/demo-report/meter-buggy.html) or
[before-and-after comparison](docs/demo-report/meter-compare.html) directly in your browser.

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
For the QNX Everywhere setup described here, boot the QNX guests on a local machine and
send the generated reports to your CI system. [QNX development licence](https://www.qnx.com/download/feature.html?programid=51624)

| Exit status | `run` | `gate` |
| --- | --- | --- |
| `0` | Complete run with no findings | No new findings |
| `1` | Findings | Regression |
| `2` | Scenario, setup, or guest error | Incompatible scenario contracts or a command error |
| `3` | Incomplete evidence with no findings | Incomplete or reduced evidence |

## How Blackout checks power loss

QNX's Power-Safe filesystem (`fs-qnx6`) comes back to a stable snapshot. An application's
own sync can make a partly finished update durable, and the periodic snapshot can land
between writes the app intended to make together.

Blackout records file-changing calls and output on QNX while QEMU logs block writes.
During recording, it forces snapshots at eligible call boundaries and marks where they
appear in the block log. It reconstructs distinct candidate disks from that log and
boots a fresh QNX guest for each one. It runs your recovery command and judges the checks
against the cut points that could reach each state. A live confirmation reruns the
workload with snapshot forcing disabled and kills the virtual machine at the selected
boundary. An acknowledgment finding requires that acknowledgment to appear before the
live cut.

Findings can show that the app's own sync made a broken state durable, that an
acknowledged operation failed its check after reboot, or that a periodic snapshot could
preserve a broken state. The report distinguishes these cases so you can reproduce them.

Coverage applies to the recorded workload, one Power-Safe data filesystem, and one
writer at a time. The interposer traces supported libc file operations in dynamically
linked programs. Memory-mapped writes, statically linked writers, concurrent writers,
full disks, and write errors are outside this coverage. Recovery-cut trials exercise
selected second cuts. Missing capture or recovery evidence is surfaced in the report.
[Model and implementation](docs/DESIGN.md) · [QNX mechanisms](docs/QNX_USAGE.md)

## Command reference

Run these with `./bin/blackout` from the repository root.

| Command | Use |
| --- | --- |
| `doctor [--json]` | Check the QNX SDK, cross-compiler, QEMU, KVM, guest image, and target build. |
| `run SCENARIO [--out DIR] [--confirm] [-v]` | Record and check a workload. Optionally confirm findings with live cuts. |
| `confirm RUN` | Attempt live cuts for findings that can be reproduced with one cut. |
| `cut RUN --after K [--wait]` | Cut after workload call K. `--wait` gives the periodic snapshot time to land first. |
| `recovery-cut RUN STATE [--after K] [--wait] [--workload-cut T]` | List recovery calls on a rebuilt state, or cut after recovery call K. Supply T when the workload cut was later than the selected state. |
| `replay RUN STATE [-c CMD]` | Boot on a saved call number, state ID, or recovery trial ID. Open a shell or run a command. |
| `compare BASELINE CANDIDATE` | Generate a side-by-side HTML report. |
| `gate BASELINE CANDIDATE` | Check for regressions or reduced coverage. |
| `report RUN [-v]` | Refresh the HTML, JSON, and JUnit reports from a saved run. |

## Validation and source

- Build the standalone [web usage guide](site/README.md) for local preview or AWS Amplify.
- Run `make test` for the host unit tests. Run `./scripts/validate.sh` to reproduce the
  bundled scenarios on QNX and compare with the expected results. The validation record
  also includes live-cut sweeps across the recorded call boundaries. [Validation results and reproduction commands](docs/VALIDATION.md)
- Build the optional SQLite workloads with `./demos/sqlite/fetch.sh` followed by
  `make sqlite` in the QNX SDK environment. [SQLite scenarios](demos/sqlite/)
- The Python host engine lives in `blackout/`. The QNX interposer and helper live in
  `target/`. [Design](docs/DESIGN.md) · [QNX usage](docs/QNX_USAGE.md) · [Roadmap](docs/ROADMAP.md)

## Licence

[Apache-2.0](LICENSE). QNX is a trademark of BlackBerry Limited. Build the guest locally
using your own QNX SDP installation.
