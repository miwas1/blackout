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
   machine at that call, and checked that a fresh QNX guest came back to the state the
   reconstruction named.
4. **A real power cut after every call.** `scripts/sweep.py` does not wait for a finding. For
   each scenario it cuts the power after call 0, 1, ..., N, each time on a fresh guest with
   nothing forced, and then does it all again with the stopped program left for longer than
   the snapshot period before the cut. Every outcome must be one of the states the model
   allows for a cut at that point.

For the four newest use cases (app update, log rotation, telemetry queue, alarm audit) the
predictions were committed before the programs were first run. `git log demos/expected.json`
shows that commit ahead of the commits that add each program.

The runs behind the tables below were made on 10 December 2026, on QNX SDP 8.0 guests under
QEMU 10.2.1 with KVM. They were repeated that day after the last change to the engine and the
interposer, and the tables came out the same as from the runs before it.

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

This table is written by `scripts/validate.py --update docs/VALIDATION.md` from the saved
runs. "As predicted" compares the exit status, the findings of each class, the number of real
power cuts and the number of findings they confirmed with `demos/expected.json`.

<!-- results:start -->
| Scenario | Calls | Disk states (distinct) | Reachable pairs | Findings | Real power cuts | As predicted |
| --- | --- | --- | --- | --- | --- | --- |
| `prepaid-meter-recharge` | 5 | 6 (4) | 10 | 1 own-sync gap, 2 acknowledged but not durable, 2 timer gap | 4 run, 4 findings confirmed | yes |
| `prepaid-meter-recharge-fixed` | 7 | 8 (7) | 24 | none |  | yes |
| `gateway-config-update` | 8 | 9 (7) | 19 | 1 own-sync gap, 1 acknowledged but not durable, 1 timer gap | 3 run, 3 findings confirmed | yes |
| `gateway-config-update-fixed` | 5 | 3 (2) | 7 | none |  | yes |
| `sqlite-ledger-sync-off` | 16 | 17 (16) | 153 | 2 acknowledged but not durable | 1 run, 1 finding confirmed | yes |
| `sqlite-ledger-sync-full` | 17 | 18 (16) | 139 | 1 acknowledged but not durable | 1 run, 1 finding confirmed | yes |
| `sqlite-ledger-sync-extra` | 18 | 19 (16) | 140 | none |  | yes |
| `infotainment-app-update` | 11 | 12 (11) | 42 | 1 own-sync gap, 2 acknowledged but not durable, 2 timer gap | 4 run, 4 findings confirmed | yes |
| `infotainment-app-update-fixed` | 16 | 17 (12) | 36 | none |  | yes |
| `diagnostic-log-rotation` | 10 | 11 (7) | 23 | 1 own-sync gap, 3 acknowledged but not durable, 2 timer gap | 3 run, 4 findings confirmed | yes |
| `diagnostic-log-rotation-fixed` | 11 | 12 (8) | 27 | none |  | yes |
| `telemetry-queue` | 10 | 11 (7) | 19 | 5 acknowledged but not durable, 2 timer gap | 4 run, 4 findings confirmed | yes |
| `telemetry-queue-fixed` | 8 | 9 (7) | 19 | none |  | yes |
| `alarm-audit-trail` | 4 | 5 (3) | 7 | 1 own-sync gap, 1 acknowledged but not durable, 1 timer gap | 2 run, 3 findings confirmed | yes |
| `alarm-audit-trail-fixed` | 4 | 5 (3) | 7 | none |  | yes |
| **Total** | | | | **32 findings** | **22 run, 24 findings confirmed** | |
<!-- results:end -->

## A real power cut after every call

`blackout confirm` cuts the power only where a finding says something breaks. That leaves a
question open: is the model right about the calls where it says nothing breaks? The sweep
answers it. For a cut after call t the model allows the disk states from the program's last
own sync up to t. A real cut made at once exercises the early end of that range; a real cut
made after the snapshot period has passed exercises the late end. An outcome counts as allowed
when the recovery command and every rule check print what they printed on one of the allowed
rebuilt states.

This table is written by `scripts/sweep.py --update docs/VALIDATION.md` from the cuts it
made. The cuts are made on copies of the runs, in `runs/sweep/`.

<!-- sweep:start -->
| Scenario | Calls | Real power cuts | Came back to a state the model allows | Outside the model | Not analysed |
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

## Reproducing it

```
source ~/qnx800/qnxsdp-env.sh
./demos/sqlite/fetch.sh            # optional: includes the SQLite scenarios
./scripts/validate.sh              # runs everything on QNX, cuts the power, compares
python3 scripts/validate.py        # compares saved runs again without booting anything
python3 scripts/sweep.py --timer runs/alarm-audit-trail runs/alarm-audit-trail-fixed
```

`scripts/validate.sh demos/alarm` runs one use case. `scripts/sweep.py` takes any saved runs;
`--report` prints what earlier sweeps recorded without cutting anything.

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
- The tables record the campaign before staged confirmation. The current `confirm` can wait
  for a periodic snapshot at one call, resume the workload, and cut at a later acknowledgment.
- The sweep compares outcomes, which is what the recovery command and the rule checks print.
  It does not compare disk images.
