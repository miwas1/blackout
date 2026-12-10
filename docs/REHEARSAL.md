# Independent Operator & Newcomer Rehearsal Kit

This short protocol is for a second developer or reviewer (someone other than the author) with a Linux host and a local QNX SDP 8.0 installation (QNX Everywhere). Running through these four short tasks unaided verifies the remaining human-operator checks in [QNX-Developer-Tooling-Rubric.md](../QNX-Developer-Tooling-Rubric.md) (`T5 L5`, `D1 L5`, `D3 L5`, `D4 L5`, `P3 L5`).

Record start and finish timestamps for **Setup** and **First Run** separately. Preserve the terminal transcript (`script -q rehearsal.log`).

## 1. Fresh-environment setup and first use (`T5 L5`, `D1 L5`)

**Time budget:** 15 minutes for setup (excluding QNX SDP download), 5 minutes for first task.

```sh
git clone https://github.com/miwas1/blackout.git blackout-trial
cd blackout-trial
source "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh"
./scripts/build-guest.sh
make
make test
./bin/blackout doctor
```

First task (record elapsed time separately from setup):

```sh
./bin/blackout run demos/config/update-buggy.yml --confirm --out runs/trial-config-buggy
./bin/blackout run demos/config/update-fixed.yml --out runs/trial-config-fixed
./bin/blackout gate runs/trial-config-buggy runs/trial-config-fixed
```

**Expected:** `update-buggy` exits `1` (3 findings, 3 confirmed by live cuts); `update-fixed` exits `0` (0 findings, 2 distinct states); `gate` exits `0`. Allowed variation across machines: 12-character `state_id` hashes differ because `mkqnx6fs` writes fresh timestamps/UUIDs on each run, while call counts, distinct state counts, finding classes, and exit codes must match exactly.

## 2. Two-output discrimination (`D3 L5`)

Open two reports without author explanation and record which action each requires and which exact line proves it:

1. `runs/trial-config-buggy/report.html` (exit `1`, real durability bug — fix application update ordering or add `QNX6FS_SNAPSHOT_HOLD`).
2. Run a broken-ack scenario or `tests/qnx/mmap-incomplete.yml` (`./bin/blackout run tests/qnx/mmap-incomplete.yml --out runs/trial-mmap`, exit `3`, incomplete evidence — cannot trust a clean verdict; investigate unsupported `mmap` / missing ack).

## 3. Unaided recovery from a mistake (`D4 L5`)

Intentionally trigger a plausible mistake, then recover using only the CLI output and [README.md](../README.md):

```sh
# Mistake A: reuse a non-empty output directory (must refuse and preserve earlier results)
./bin/blackout run demos/config/update-fixed.yml --out runs/trial-config-fixed

# Mistake B: point a scenario at a missing binary or bad ack regex, fix it, and rerun
```

Verify that `runs/trial-config-fixed/results.json` was untouched after Mistake A and that the corrected command completes cleanly.

## 4. Challenge the baseline (`P3 L5`) or test an unseen scenario (`D2 L5`, `I5 L5`)

- Re-run or challenge the baseline comparison with your own scripted QEMU restart loop or parameters:
  `python3 scripts/baseline.py --trials 5 --group demos --out runs/trial-baseline`
- Or point Blackout at a small persistent QNX program of your own (supplying a YAML scenario and check command only, without editing `blackout/` or `target/`).

## Record table

| Check | Operator & host | Setup time | Task time | Result | Transcript / log path |
|---|---|---:|---:|---|---|
| Fresh build + `doctor` + `make test` | | | | | |
| First scenario + `gate` | | | | | |
| Two-output decision (`exit 1` vs `exit 3`) | | | | | |
| Mistake recovery + state preserved | | | | | |
| Baseline challenge or unseen app | | | | | |
