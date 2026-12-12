# How Blackout itself is tested

A tool that reports bugs has to be shown to report the right ones. Blackout is checked in
four layers, each stricter than the last.

1. **Unit tests of the host logic** (`make test`). They cover the scenario parser, the
   write-log reader and rebuilder, the trace parser, the model, the wording and the report.
   They are Linux-only and use synthetic input.
2. **Predictions against real QNX.** For each scenario below, the number of findings of each
   class was worked out by hand from the program's call sequence and written to
   [demos/expected.json](../demos/expected.json). Blackout then ran the scenario on QNX 8.0
   guests, and `scripts/validate.py` compared the two.
3. **Reconstruction against a real power cut.** For every finding that a single cut can
   show, `blackout confirm` ran the workload again with nothing forced, killed the virtual
   machine at that call, and compared the fresh guest's recovery and rule outcomes with the
   permitted candidates.
4. **A real power cut after every call.** `scripts/sweep.py` does not wait for a finding. For
   each scenario it cuts the power after call 0, 1, ..., N, each time on a fresh guest with
   nothing forced, and then does it all again with the stopped program left for longer than
   the snapshot period before the cut. Every outcome must be one of the states the model
   allows for a cut at that point.

For the four newest use cases (app update, log rotation, telemetry queue, alarm audit) the
predictions were committed before the programs were first run. `git log demos/expected.json`
shows that commit ahead of the commits that add each program.

Two campaigns answer different questions. The validation suite ran on 11–12 December
2026. The full boundary sweep is an earlier archive from 10 December 2026. Both used
QNX OS 8.0.0 x86_64 in QEMU 10.2.1 with KVM. The guest and target binaries were built
locally with QNX SDP 8.0. The associated [manifest](evidence/validation.json) includes
the source base, dirty flag, per-module fingerprints, guest and tool hashes, per-scenario
inputs and aggregate outcomes. The working tree included uncommitted changes. The
base commit alone cannot reproduce the tested code. The report wording and the CLI
cancellation handler were refined after recording. The current host logic independently
rechecked the 15 saved verdicts. The final process-exit control ran on a fresh guest.

The recent campaign ran in one isolated directory. Host process interruptions required
resuming gateway confirmation and the last planned live cut for the app update and log
rotation. For these and the completed fixed queue recording, we used the final
`confirm` or `report` verdict after resuming. Counts come from stored results and
distinct cut plans. The full validator checked recorded statuses and recomputed findings.
Standalone public examples were rendered separately, including a gateway demonstration
with one additional waited cut. Their results are outside the totals below.

## The use cases

Each is a small single-writer QNX program in C, built with `qcc`, in a buggy and a fixed build.
All data is synthetic.

| # | Use case | Power-cut window the buggy build leaves open | What must hold after reboot | The fix |
| --- | --- | --- | --- | --- |
| 1 | **Industrial gateway configuration update** ([demos/config](../demos/config)) | The first of two matching files is replaced; power is lost before the second is. | Both files are the same version. Once the gateway reports `CONFIG APPLIED`, both are the new one. | Run the update inside a Power-Safe snapshot hold, then one `fsync`. |
| 2 | **Vehicle infotainment app update** ([demos/appupdate](../demos/appupdate)) | The active-version pointer is switched while the new bundle is still being written. | The launcher can start a complete version, old or new. After `UPDATE COMPLETE` it starts the new one. | Make the whole bundle durable first; replace the pointer with a rename; fsync the directory. |
| 3 | **Vehicle diagnostic log rotation** ([demos/diaglog](../demos/diaglog)) | At ignition-off the active log is renamed to a segment, and logging continues before the index names that segment. | Every event reported as saved is readable, in order, exactly once. | Replace the index by rename before logging continues; rebuild it from the segment files at recovery. |
| 4 | **Industrial gateway offline telemetry queue** ([demos/tqueue](../demos/tqueue)) | A reading is appended and acknowledged before the queue metadata that makes it visible is committed. | Every accepted reading is queued for upload, with no id missing and none twice. | Records carry their own checksum; the metadata is a cache rebuilt from them at recovery. |
| 5 | **Patient monitor alarm audit trail** ([demos/alarm](../demos/alarm)) | The displayed status is saved and reported before the audit record is committed. | A displayed acknowledgment has its audit record with the same alarm and operator. After `ACK SAVED`, both survive. | Audit record first and durable; recovery replays it onto the display state. |

Two more programs are checked the same way: the prepaid meter
([demos/meterd](../demos/meterd)), which is the hero demo, and a ledger on upstream SQLite
([demos/sqlite](../demos/sqlite)), which is code we did not write.

## Results

This table is written by `scripts/validate.py` from the saved
runs. "As predicted" compares the exit status, the findings of each class, the number of real
power cuts and the number of findings they confirmed with `demos/expected.json`.

<!-- results:start -->
| Scenario | Calls | Disk states (distinct) | Reachable pairs | Findings | Real power cuts | As predicted |
| --- | --- | --- | --- | --- | --- | --- |
| `prepaid-meter-recharge` | 5 | 6 (4) | 10 | 1 own-sync gap, 2 acknowledged but not durable, 2 timer gap, 6 retry failed | 5 run, 5 findings confirmed | yes |
| `prepaid-meter-recharge-fixed` | 7 | 8 (7) | 24 | none |  | yes |
| `gateway-config-update` | 8 | 9 (7) | 19 | 1 own-sync gap, 1 acknowledged but not durable, 1 timer gap | 3 run, 3 findings confirmed | yes |
| `gateway-config-update-fixed` | 5 | 3 (2) | 7 | none |  | yes |
| `sqlite-ledger-sync-off` | 16 | 17 (16) | 153 | 2 acknowledged but not durable | 2 run, 2 findings confirmed | yes |
| `sqlite-ledger-sync-full` | 17 | 18 (16) | 139 | 1 acknowledged but not durable | 1 run, 1 finding confirmed | yes |
| `sqlite-ledger-sync-extra` | 18 | 19 (16) | 140 | none |  | yes |
| `infotainment-app-update` | 11 | 12 (11) | 42 | 1 own-sync gap, 2 acknowledged but not durable, 2 timer gap | 5 run, 5 findings confirmed | yes |
| `infotainment-app-update-fixed` | 16 | 17 (12) | 36 | none |  | yes |
| `diagnostic-log-rotation` | 10 | 11 (7) | 23 | 1 own-sync gap, 3 acknowledged but not durable, 2 timer gap | 3 run, 6 findings confirmed | yes |
| `diagnostic-log-rotation-fixed` | 11 | 12 (8) | 27 | none |  | yes |
| `telemetry-queue` | 10 | 11 (7) | 19 | 5 acknowledged but not durable, 2 timer gap | 4 run, 7 findings confirmed | yes |
| `telemetry-queue-fixed` | 8 | 9 (7) | 19 | none |  | yes |
| `alarm-audit-trail` | 4 | 5 (3) | 7 | 1 own-sync gap, 1 acknowledged but not durable, 1 timer gap | 2 run, 3 findings confirmed | yes |
| `alarm-audit-trail-fixed` | 4 | 5 (3) | 7 | none |  | yes |
| **Total** | | | | **38 findings** | **25 run, 32 findings confirmed** | |
<!-- results:end -->

The suite produced **38 findings**. Twenty-five abrupt VM interruptions confirmed **32**
of them. Some cuts confirm multiple rules. The other six findings require a second
reboot after retrying a meter transaction. A single workload cut cannot test that.
[Sample meter evidence](demo-report/meter-buggy.json) · [JUnit](demo-report/meter-buggy.xml)

An additional sweep of the fixed gateway checked all six immediate boundaries,
including the initial state. Every recovery and rule output matched at least one
permitted candidate. Those six checks are separate from both campaigns.

## Paired results

**What does a developer learn by adding application rules to a restart check?** To keep
the workload, timing and guest identical, we counted two outcomes from each boot in the
10 December sweep. The [per-boot CSV](evidence/sweep-2026-12-10.csv) has one row per
interruption. [The audit](../scripts/paired.py) checks coverage, acknowledgments, the
recovery and rule outputs and the set of compatible states before exporting a row.

| Check applied to the same 330 interrupted guests | Count |
|---|---:|
| Filesystem check, mount and application recovery all succeeded | 330 |
| A plain application rule failed | 39 |
| Only an applicable acknowledgment rule failed | 10 |
| Boots passing restart checks and failing an application rule | **49** |
| Scenarios with at least one such boot | **8 of 15** |
| Outputs consistent with multiple reconstructed images | 97 |

These are controlled boots, including repeated failures on seeded examples. They do
not estimate the field failure rate, unique defects, or the performance of a competing
tool. A conventional interruption rig with the same application rules could catch the
same failures. Blackout adds the trace, candidate reconstruction, directed interruptions
and replay. The separate `scripts/baseline.py` experiment uses host-observed markers.
Transport buffering can hide the precise workload phase, so we exclude its timing and
random-sampling results from the comparison.

## A real power cut after every call

`blackout confirm` cuts the power only where a finding says something breaks. That leaves a
question open: is the model right about the calls where it says nothing breaks? The sweep
answers it. For a cut after call t the model allows the disk states from the program's last
own sync up to t. A real cut made at once exercises the early end of that range; a real cut
made after the snapshot period has passed exercises the late end. An outcome counts as allowed
when the recovery command and every rule check print what they printed on one of the allowed
rebuilt states.

This table describes the archived sweep. The latest audit recounted the saved outcomes.
The archive predates input fingerprints. Its historical build identity cannot be authenticated.

<!-- sweep:start -->
| Scenario | Calls | Real power cuts | Compatible with an allowed outcome | Outside the model | Not analysed |
| --- | --- | --- | --- | --- | --- |
| `prepaid-meter-recharge` | 5 | 12 | 12 | 0 | 0 |
| `prepaid-meter-recharge-fixed` | 7 | 16 | 16 | 0 | 0 |
| `gateway-config-update` | 8 | 18 | 18 | 0 | 0 |
| `gateway-config-update-fixed` | 5 | 12 | 12 | 0 | 0 |
| `infotainment-app-update` | 11 | 24 | 24 | 0 | 0 |
| `infotainment-app-update-fixed` | 16 | 34 | 34 | 0 | 0 |
| `diagnostic-log-rotation` | 10 | 22 | 22 | 0 | 0 |
| `diagnostic-log-rotation-fixed` | 11 | 24 | 24 | 0 | 0 |
| `telemetry-queue` | 10 | 22 | 22 | 0 | 0 |
| `telemetry-queue-fixed` | 8 | 18 | 18 | 0 | 0 |
| `alarm-audit-trail` | 4 | 10 | 10 | 0 | 0 |
| `alarm-audit-trail-fixed` | 4 | 10 | 10 | 0 | 0 |
| `sqlite-ledger-sync-off` | 16 | 34 | 34 | 0 | 0 |
| `sqlite-ledger-sync-full` | 17 | 36 | 36 | 0 | 0 |
| `sqlite-ledger-sync-extra` | 18 | 38 | 38 | 0 | 0 |
| **Total** | | **330** | **330** | **0** | **0** |
<!-- sweep:end -->

## A writer exits under a snapshot hold

With a built guest and a sourced SDK environment, run
`python3 tests/qnx/check_hold_exit.py`. This creates a disposable version of the
gateway updater. It writes just the network file and exits successfully without
closing the held descriptor. The interposer can miss the automatic release on exit.
The recording must return 3 with a JUnit error. The control then waits for a
periodic snapshot before terminating QEMU. Recovery must find v2/v1 and return 1.
The test script returns 0 only when both parts behave as expected.

## Reproducing it

Start with the [quick start](../README.md#quick-start). The full suite needs the optional
SQLite source. Start each campaign with fresh output paths.

```sh
source "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh"
make test
./demos/sqlite/fetch.sh
./scripts/validate.sh
# Set ROOT to the directory printed by the script.
ROOT=runs/validation-REPLACE_WITH_PRINTED_SUFFIX
python3 scripts/validate.py --runs "$ROOT" --codes "$ROOT/validate.codes" --manifest "$ROOT/summary.json"
SWEEP=$(mktemp -d runs/boundaries-XXXXXXXX)
python3 scripts/sweep.py --out "$SWEEP" --timer "$ROOT"/*/
python3 scripts/sweep.py --out "$SWEEP" --timer --report "$ROOT"/*/
python3 scripts/paired.py "$SWEEP" --csv "$SWEEP/boots.csv"
```

For a shorter test use `./scripts/validate.sh demos/alarm`. For a full suite, adding
`--update docs/VALIDATION.md` to the validation command regenerates the scenario
table after all checks pass. The sweep works on its own copies and can resume with
the same arguments. It checks the source digest, engine, archived inputs, timer mode,
cut grid, observed acknowledgments and verdicts. A different run requires a new sweep
directory. `--report` reads the saved sweep without booting a guest.

To reproduce the staged snapshot confirmation on the buggy app updater, run
`./bin/blackout run demos/appupdate/install-buggy.yml --confirm`.
The workload pauses after call 7 while Power-Safe commits an empty `app.bin`, then resumes.
After call 11 the workload acknowledges the update and Blackout kills QEMU. On reboot the
launcher still finds an empty file where the manifest expects 3000 bytes.

## What this shows and what it does not

- It shows that Blackout's model, its reconstruction and real power cuts agree with each
  other and with a hand analysis, on seven programs and fifteen scenarios.
- The buggy and fixed builds of the five use cases were written by the same people as the
  tool, to have known answers. SQLite is the one program here that was not.
- Every program is a single writer. Concurrent writers are outside the model.
- The recent suite includes staged confirmation. The `confirm` command can wait
  for a periodic snapshot at one call, resume the workload, and cut at a later acknowledgment.
- The sweep compares outcomes, which is what the recovery command and the rule checks print.
  It does not compare disk images.
