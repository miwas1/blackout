# Release notes

## 0.1.0

First release, prepared for the QNX Global Hackathon (Developer Tooling & Host Tools).
Target: QNX SDP 8.0 on x86_64 in QEMU, built with `qcc -Vgcc_ntox86_64`. Host: Linux with
Python 3.9 or later.

### Evidence integrity

- Held writes with no observed release, empty traces and writable shared mappings block a clean result.
- Live cuts check operation order, paths, write lengths and hold transitions. Reports distinguish matching output from matching verdicts.
- Saved runs record the observed guest identity, source revision, input and tool hashes. The CI gate checks timeout, recovery trials and live evidence for persisting findings.
- Validation uses isolated output paths. Sweeps check input fingerprints and require the requested cut grid.
- [Gateway codelab](docs/CODELAB.md) includes replay, a timed cut, the rollback check and an incomplete control.

### Commands

- `run` records a scenario on a QNX guest, rebuilds the disk states a power cut can leave,
  boots a fresh guest on each one, runs the application's recovery and judges its rules.
  `--confirm` follows up with live power cuts.
- `cut`, `confirm` and `recovery-cut` kill the virtual machine at a chosen workload or
  recovery call and report what the next boot finds.
- `cut --snapshot-after S --after K` waits for Power-Safe to commit at call `S`, then
  resumes the workload and cuts after call `K`. `confirm` uses this when an acknowledgment
  finding depends on an earlier periodic snapshot.
- `replay` boots QNX on a saved state and opens a shell, or runs one command.
- `compare` writes one page showing two runs. `gate` checks a candidate run against a
  baseline for new findings or lost evidence.
- `report` judges a saved run again and rewrites its reports without a guest.
- `doctor` checks the QNX SDK, cross-compiler, QEMU, KVM, guest image and target build,
  with a fix for each failed check and `--json` output.

### Scenarios

- Rules are guest commands. A rule with `after_ack` applies once the application has
  reported success, and one rule can cover each captured acknowledgment ID.
- A `retry` step reissues a request after recovery and checks the result after another boot.
- `timeout` limits recovery and each check.

### Output

- `report.html` opens offline and carries the timeline, findings, check output and replay
  commands. Findings are grouped by what went wrong.
- `results.json` and `junit.xml` for scripts and CI test viewers.
- Exit statuses separate findings, setup errors and incomplete evidence.

### Included workloads

- Six demo applications, each with a buggy and a fixed scenario: gateway configuration,
  application update, diagnostic log rotation, telemetry queue, alarm audit trail and
  prepaid meter. An optional SQLite ledger runs at three durability settings.
- A harness for open-source projects at pinned commits. [What was reported](oss/RESULTS.md)
- A codelab on a two-file configuration update. [Codelab](docs/CODELAB.md)

### Documentation

- The [online guide](https://blackout-docs.amplify.app/) is available in English, French, German and Japanese. A first visit opens the guide in the browser's language, and a language picked from the switcher is remembered.

### Known limits

Coverage applies to the recorded workload, one Power-Safe data filesystem and one writer at
a time. Detection of a writable shared memory map on the test filesystem marks the run
incomplete. Memory-mapped writes, statically linked writers, concurrent writers, full disks
and write errors are outside coverage. [Roadmap](docs/ROADMAP.md)
