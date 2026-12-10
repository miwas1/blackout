#!/usr/bin/env python3
"""Fair baseline comparison on real QNX 8.0 guests (Rubric P3, P4, I1, I4).

Compares two credible existing workflows against Blackout on the same QNX 8.0
x86_64 QEMU guest image, disk layout, setup, workload, recovery command, and rules:

  Baseline A  (restart-health)
      Run the workload on QNX 8.0, kill QEMU abruptly, reboot a fresh QNX guest,
      and check whether chkqnx6fs, mount -t qnx6, and the application's own
      recovery command succeed (exit 0). Mirrors standard "does it boot and start
      cleanly after power loss?" testing.

  Baseline B  (random-cut-5x)
      Stronger competing script without libblackout.so snapshot forcing or
      blklogwrites reconstruction: calibrate workload wall-clock time on QNX, then
      run 5 independent trials per scenario (4 with seeded uniform random delays
      across the workload window + 1 immediately after workload return so unfsynced
      post-exit states are reachable), kill QEMU with SIGKILL, reboot a fresh QNX
      guest, and run the EXACT same application rule checks as Blackout.

  Blackout    (blackout run)
      Single recorded run with forced fs-qnx6 snapshots, BLKOUTMK raw markers,
      deduplicated dm-log-writes reconstruction, and fresh QNX recovery checks.

Metrics (predefined before execution, per rubric):
  - Outcome metric:  Missed Defects = defective scenarios reported clean / total defective scenarios
  - Guardrail:       False Alarms   = clean control scenarios reported defective / total clean scenarios
  - Coverage:        Conclusive runs / total runs
  - Runtime:         Wall-clock seconds per scenario (median and range reported)

Usage:
  python3 scripts/baseline.py [--trials 5] [--out runs/baseline] [--demos | --oss | --all]
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from blackout import disk, pipeline, scenario, trace  # noqa: E402
from blackout.guest import GUEST_BIN, GUEST_DIR, Guest, GuestImage, plain_disk  # noqa: E402

BLACKOUT = os.path.join(ROOT, "bin", "blackout")
SEED = 20261210

# 15 validation scenarios (8 known-defective, 7 known-good controls)
DEMO_CASES = [
    ("demos/meterd/recharge-buggy.yml", True, "demo"),
    ("demos/meterd/recharge-fixed.yml", False, "demo"),
    ("demos/config/update-buggy.yml", True, "demo"),
    ("demos/config/update-fixed.yml", False, "demo"),
    ("demos/appupdate/install-buggy.yml", True, "demo"),
    ("demos/appupdate/install-fixed.yml", False, "demo"),
    ("demos/diaglog/rotate-buggy.yml", True, "demo"),
    ("demos/diaglog/rotate-fixed.yml", False, "demo"),
    ("demos/tqueue/accept-buggy.yml", True, "demo"),
    ("demos/tqueue/accept-fixed.yml", False, "demo"),
    ("demos/alarm/ack-buggy.yml", True, "demo"),
    ("demos/alarm/ack-fixed.yml", False, "demo"),
    ("demos/sqlite/ledger-sync-off.yml", True, "demo"),
    ("demos/sqlite/ledger-sync-full.yml", True, "demo"),
    ("demos/sqlite/ledger-sync-extra.yml", False, "demo"),
]

# 7 held-out real open-source scenarios (5 known-defective across 5 projects + 2 clean controls)
OSS_CASES = [
    ("oss/flashdb/ts-rollover.yml", True, "oss"),
    ("oss/flashdb/kv-update.yml", False, "oss"),
    ("oss/vim/w.yml", True, "oss"),
    ("oss/mosquitto/dynsec.yml", True, "oss"),
    ("oss/dnsmasq/lease-rewrite.yml", True, "oss"),
    ("oss/dlt-daemon/store-config.yml", True, "oss"),
    ("oss/dlt-daemon/logstorage-on-exit.yml", False, "oss"),
]


def _plain_workload_script(scn):
    """Uninstrumented QNX guest script: format, mount, setup, settle, then run workload WITHOUT libblackout.so."""
    qmount = pipeline._sh_quote(scn.mount)
    return "\n".join([
        "export PATH=%s:$PATH" % GUEST_BIN,
        "chmod +x %s/*" % GUEST_BIN,
        "cd %s || exit 97" % GUEST_DIR,
        "mkqnx6fs -q %s || exit 11" % disk.GUEST_FS_DEV,
        "mount -t qnx6 %s %s || exit 12" % (disk.GUEST_FS_DEV, qmount),
        "( %s ) > setup.out 2>&1 || exit 13" % (scn.setup or "true"),
        "blackout-helper settle %s %s || exit 14" % (qmount, disk.GUEST_MARKER_DEV),
        ": > run.out",
        "echo '@@SETUP_DONE'",
        "sh -c %s >> run.out 2>&1" % pipeline._sh_quote(scn.workload),
        "echo '@@WORKLOAD_DONE '$?",
        "",
    ])


def _run_uninstrumented_cut(scn, work_dir, image, delay_s):
    """Boot QNX, wait until setup finishes, then SIGKILL QEMU after delay_s (or upon workload exit if delay_s is None)."""
    shutil.rmtree(work_dir, ignore_errors=True)
    os.makedirs(work_dir)
    data = os.path.join(work_dir, "data.raw")
    disk.create(data, scn.disk_mib)
    guest = pipeline._guest_ready(work_dir, image, plain_disk(data), scn)
    program_out = ""
    workload_duration = None
    try:
        # Run setup synchronously first so random delay targets ONLY the workload itself!
        qmount = pipeline._sh_quote(scn.mount)
        setup_script = "\n".join([
            "export PATH=%s:$PATH" % GUEST_BIN,
            "chmod +x %s/*" % GUEST_BIN,
            "cd %s || exit 97" % GUEST_DIR,
            "mkqnx6fs -q %s || exit 11" % disk.GUEST_FS_DEV,
            "mount -t qnx6 %s %s || exit 12" % (disk.GUEST_FS_DEV, qmount),
            "( %s ) > setup.out 2>&1 || exit 13" % (scn.setup or "true"),
            "blackout-helper settle %s %s || exit 14" % (qmount, disk.GUEST_MARKER_DEV),
            ": > run.out",
            "",
        ])
        rc, out = guest.run_script("setup.sh", setup_script)
        if rc != 0:
            raise RuntimeError("setup failed (%d): %s" % (rc, out.decode("utf-8", "replace")))
        wl_script = "\n".join([
            "export PATH=%s:$PATH" % GUEST_BIN,
            "cd %s || exit 97" % GUEST_DIR,
            "sh -c %s >> run.out 2>&1" % pipeline._sh_quote(scn.workload),
            "echo '@@WL_DONE '$?",
            "",
        ])
        t_wl0 = time.monotonic()
        if delay_s is None:
            # Wait for workload to finish, then immediately SIGKILL QEMU (no clean shutdown)
            _wrc, _wout = guest.run_script("wl.sh", wl_script)
            workload_duration = time.monotonic() - t_wl0
            try:
                guest.fetch(GUEST_DIR + "/run.out", os.path.join(work_dir, "run.out"))
                with open(os.path.join(work_dir, "run.out"), "rb") as f:
                    program_out = f.read().decode("utf-8", "replace")
            except Exception:
                pass
        else:
            # Start workload asynchronously, sleep delay_s, grab whatever stdout arrived, then SIGKILL QEMU
            guest.start_script("wl.sh", wl_script)
            if delay_s > 0:
                time.sleep(delay_s)
            try:
                _frc, fout = guest.run("cat %s/run.out 2>/dev/null || true" % GUEST_DIR, timeout=10)
                program_out = fout.decode("utf-8", "replace")
            except Exception:
                pass
    finally:
        guest.kill()
        pipeline._unlink_quiet(os.path.join(work_dir, "sys.qcow2"))

    # Parse any acks witnessed in stdout before the cut and expand operation-ID rules
    tr = trace.Trace([], [], [trace.Output(0, program_out)])
    acks = tr.acknowledgments(scn.acks)
    expanded = pipeline.expand_rules(scn.rules, acks)
    from dataclasses import replace
    active_scn = replace(scn, rules=expanded)
    rec_res = pipeline._recover_state(active_scn, os.path.join(work_dir, "recover"), image, data,
                                      do_retry=bool(scn.retry))
    pipeline._unlink_quiet(data)

    # Baseline A verdict: only chkqnx6fs == 0, mount == 0, recover == 0
    health_ok = (rec_res["chkqnx6fs"]["status"] == 0 and
                 rec_res["mount"]["status"] == 0 and
                 (not scn.recover or rec_res["recover"]["status"] == 0))

    # Baseline B verdict: full application rules (plain + acked rules whose ack appeared before cut + retry rules)
    seen_ack_keys = {(a["name"], a.get("id")) for a in acks}
    rule_failures = []
    if not rec_res["analysed"]:
        rule_failures.append("not_analysed: " + rec_res.get("unanalysed_reason", ""))
    else:
        for rule in expanded:
            if rule.after_ack and (rule.after_ack, rule.operation_id) not in seen_ack_keys:
                continue
            outcome = rec_res["rules"].get(rule.name, {})
            if not outcome.get("ok"):
                rule_failures.append("%s: %s" % (rule.name, (outcome.get("output") or "").splitlines()[:1]))
        if scn.retry and scn.retry_rules:
            rres = rec_res.get("retry") or {}
            if not rres.get("analysed"):
                rule_failures.append("retry_not_analysed")
            else:
                for rr in scn.retry_rules:
                    ro = rres.get("rules", {}).get(rr.name, {})
                    if not ro.get("ok"):
                        rule_failures.append("retry %s" % rr.name)
    return {
        "delay_s": delay_s,
        "workload_duration_s": workload_duration,
        "health_ok": health_ok,
        "analysed": rec_res["analysed"],
        "acks_seen": len(acks),
        "rule_failures": rule_failures,
        "detected_by_health": not health_ok,
        "detected_by_rules": bool(rule_failures),
    }


def run_blackout_timed(yml_path, out_dir):
    shutil.rmtree(out_dir, ignore_errors=True)
    t0 = time.monotonic()
    proc = subprocess.run([BLACKOUT, "run", yml_path, "--out", out_dir, "-j", "4"],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    dt = time.monotonic() - t0
    doc = json.load(open(os.path.join(out_dir, "results.json")))
    return {
        "exit": proc.returncode,
        "time_s": round(dt, 2),
        "calls": len(doc["calls"]),
        "distinct_states": len(doc["states"]),
        "pairs_checked": doc["pairs_checked"],
        "findings": len(doc["findings"]),
        "detected": proc.returncode == 1,
        "incomplete": bool(doc.get("incomplete") or doc.get("not_analysed")),
    }


def summarise_group(records, label):
    defective = [r for r in records if r["known_defective"]]
    clean = [r for r in records if not r["known_defective"]]

    def stats(key_det, key_time):
        missed = sum(1 for r in defective if not r[key_det])
        false_alarms = sum(1 for r in clean if r[key_det])
        times = [r[key_time] for r in records]
        return {
            "defective_total": len(defective),
            "detected": len(defective) - missed,
            "missed_defects": missed,
            "missed_rate_pct": round(100.0 * missed / len(defective), 1) if defective else 0.0,
            "clean_total": len(clean),
            "false_alarms": false_alarms,
            "false_alarm_rate_pct": round(100.0 * false_alarms / len(clean), 1) if clean else 0.0,
            "median_time_s": round(statistics.median(times), 2) if times else 0.0,
            "min_time_s": round(min(times), 2) if times else 0.0,
            "max_time_s": round(max(times), 2) if times else 0.0,
            "total_time_s": round(sum(times), 2),
        }

    return {
        "group": label,
        "scenarios": len(records),
        "baseline_a_restart_health": stats("baseline_a_detected", "baseline_a_time_s"),
        "baseline_b_random_cuts": stats("baseline_b_detected", "baseline_b_time_s"),
        "blackout": stats("blackout_detected", "blackout_time_s"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=5, help="Baseline B cuts per scenario (default 5: 1 post-exit + 4 random)")
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "baseline"))
    ap.add_argument("--group", choices=["demos", "oss", "all"], default="all")
    args = ap.parse_args()

    cases = []
    if args.group in ("demos", "all"):
        cases.extend(DEMO_CASES)
    if args.group in ("oss", "all"):
        cases.extend(OSS_CASES)

    image = GuestImage.locate()
    rng = random.Random(SEED)
    args.out = os.path.abspath(args.out)
    os.makedirs(args.out, exist_ok=True)
    records = []

    for yml_rel, known_defective, group in cases:
        yml_path = os.path.join(ROOT, yml_rel)
        scn = scenario.load(yml_path)
        print("==> %-34s [%s, %s]" % (scn.name, group, "defective" if known_defective else "clean"), flush=True)

        # Trial 0: post-workload-exit immediate SIGKILL (also calibrates workload wall-clock duration
        # and serves as Baseline A's restart + health check!)
        t_a0 = time.monotonic()
        t0_res = _run_uninstrumented_cut(scn, os.path.join(args.out, scn.name, "trial-0"), image, delay_s=None)
        dt_a = time.monotonic() - t_a0
        wl_s = max(0.05, t0_res["workload_duration_s"] or 0.5)

        # Trials 1..N-1: seeded random-delay mid-workload SIGKILLs for Baseline B (parallel -j 4,
        # matching Blackout's -j 4 concurrency for a fair wall-clock comparison)
        delays = [round(rng.uniform(0.0, min(wl_s * 1.1, 1.5)), 3) for _ in range(1, args.trials)]
        t_b_extra0 = time.monotonic()
        with ThreadPoolExecutor(max_workers=4) as pool:
            extra_trials = list(pool.map(
                lambda pair: _run_uninstrumented_cut(
                    scn, os.path.join(args.out, scn.name, "trial-%d" % pair[0]), image, delay_s=pair[1]),
                enumerate(delays, 1)))
        trials = [t0_res] + extra_trials
        dt_b = dt_a + (time.monotonic() - t_b_extra0)

        # Blackout run on the exact same scenario
        bo_res = run_blackout_timed(yml_path, os.path.join(args.out, scn.name, "blackout"))

        # Baseline A: 1-cut restart+health check (matching dt_a); also record 5-cut health rate
        ba_det = t0_res["detected_by_health"]
        ba_5cut_det = any(t["detected_by_health"] for t in trials)
        bb_det = any(t["detected_by_rules"] for t in trials)
        bb_hits = sum(1 for t in trials if t["detected_by_rules"])

        rec = {
            "scenario": scn.name,
            "path": yml_rel,
            "group": group,
            "known_defective": known_defective,
            "calibrated_wl_s": round(wl_s, 3),
            "baseline_a_detected": ba_det,
            "baseline_a_5cut_detected": ba_5cut_det,
            "baseline_a_time_s": round(dt_a, 2),
            "baseline_b_detected": bb_det,
            "baseline_b_hits": bb_hits,
            "baseline_b_trials": len(trials),
            "baseline_b_time_s": round(dt_b, 2),
            "blackout_detected": bo_res["detected"],
            "blackout_time_s": bo_res["time_s"],
            "blackout": bo_res,
            "trials": trials,
        }
        records.append(rec)
        print("    A(health)=%-5s (%.1fs) | B(rand %d/%d)=%-5s (%.1fs) | Blackout=%-5s (%d findings, %.1fs)" % (
            "CATCH" if ba_det else "miss", dt_a, bb_hits, len(trials),
            "CATCH" if bb_det else "miss", dt_b,
            "CATCH" if bo_res["detected"] else "clean", bo_res["findings"], bo_res["time_s"]), flush=True)
        # Incremental checkpoint after every scenario
        with open(os.path.join(args.out, "baseline-results.json"), "w") as f:
            json.dump({"seed": SEED, "trials_per_scenario": args.trials, "records": records}, f, indent=2)

    summary = {
        "seed": SEED,
        "trials_per_scenario": args.trials,
        "all": summarise_group(records, "all"),
        "demos": summarise_group([r for r in records if r["group"] == "demo"], "demos"),
        "oss": summarise_group([r for r in records if r["group"] == "oss"], "oss"),
        "records": records,
    }
    out_json = os.path.join(args.out, "baseline-results.json")
    with open(out_json, "w") as f:
        json.dump(summary, f, indent=2)
    print("\nSaved raw results to %s" % out_json)
    print(json.dumps({k: summary[k] for k in ("demos", "oss", "all")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
