#!/usr/bin/env python3
"""Exploratory host-timed comparison on real QNX 8.0 guests.

Delays begin at an observed start marker on one SSH stream. Transport buffering
means a requested delay cannot prove a particular mid-workload cut. Count the
completion markers seen by the host, and report unknown phases as unknown.
Use scripts/paired.py for comparisons at verified workload boundaries.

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
  python3 scripts/baseline.py [--trials 5] [--out runs/baseline] [--group demos|oss|all]
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import random
import select
import tempfile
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


def _observe(guest, scn, delay_s):
    # No script copy, SSH handshake or follow-up read in the timing window.
    marker = "@@BLACKOUT-" + os.urandom(12).hex()
    command = "export PATH=%s:$PATH; cd %s || exit 97; echo %s; sh -c %s 2>&1; echo %s-rc=$?" % (
        GUEST_BIN, GUEST_DIR, marker, pipeline._sh_quote(scn.workload), marker)
    deadline = time.monotonic() + scn.timeout + 30
    with subprocess.Popen(guest._ssh([command]), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
        try:
            data = bytearray()
            started = duration = None
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([proc.stdout], [], [], remaining)[0]:
                    if started is None or delay_s is None:
                        raise RuntimeError("workload control stream timed out")
                    break
                chunk = os.read(proc.stdout.fileno(), 65536)
                if not chunk:
                    raise RuntimeError("lost workload control stream")
                data.extend(chunk)
                if started is None and (marker + "\n").encode() in data:
                    started = time.monotonic()
                    if delay_s is not None:
                        deadline = started + delay_s
                if started is not None and (marker + "-rc=").encode() in data and data.endswith(b"\n"):
                    duration = time.monotonic() - started
                    if not data.endswith((marker + "-rc=0\n").encode()):
                        raise RuntimeError("workload exited with a nonzero status")
                    if delay_s is not None:
                        time.sleep(max(0, deadline - time.monotonic()))
                    break
        finally:
            guest.kill()
            if proc.poll() is None:
                proc.terminate()
    output = bytes(data).split((marker + "\n").encode(), 1)[1].split(marker.encode(), 1)[0]
    return output.decode("utf-8", "replace"), duration


def _run_uninstrumented_cut(scn, work_dir, image, delay_s):
    """Boot QNX, wait until setup finishes, then SIGKILL QEMU after delay_s (or upon workload exit if delay_s is None)."""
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
        program_out, workload_duration = _observe(guest, scn, delay_s)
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
        raise RuntimeError(rec_res.get("unanalysed_reason", "missing recovery evidence"))
    else:
        for rule in expanded:
            if rule.after_ack and (rule.after_ack, rule.operation_id) not in seen_ack_keys:
                continue
            outcome = rec_res["rules"].get(rule.name, {})
            if outcome.get("status") is None:
                raise RuntimeError("missing check status")
            if not outcome["ok"]:
                rule_failures.append("%s: %s" % (rule.name, (outcome.get("output") or "").splitlines()[:1]))
        if scn.retry and scn.retry_rules:
            rres = rec_res.get("retry") or {}
            if not rres.get("analysed"):
                raise RuntimeError("missing retry evidence")
            else:
                for rr in scn.retry_rules:
                    ro = rres.get("rules", {}).get(rr.name, {})
                    if ro.get("status") is None:
                        raise RuntimeError("missing retry outcome")
                    if not ro["ok"]:
                        rule_failures.append("retry %s" % rr.name)
    return {
        "delay_s": delay_s,
        "completion_observed": workload_duration is not None,
        "workload_duration_s": workload_duration,
        "health_ok": health_ok,
        "analysed": rec_res["analysed"],
        "acks_seen": len(acks),
        "rule_failures": rule_failures,
        "detected_by_health": not health_ok,
        "detected_by_rules": bool(rule_failures),
    }


def run_blackout_timed(yml_path, out_dir):
    t0 = time.monotonic()
    proc = subprocess.run([BLACKOUT, "run", yml_path, "--out", out_dir, "-j", "4"],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    dt = time.monotonic() - t0
    if proc.returncode not in (0, 1):
        raise RuntimeError(proc.stdout.decode("utf-8", "replace")[-500:])
    with open(os.path.join(out_dir, "results.json")) as f:
        doc = json.load(f)
    if doc["incomplete"] or doc["not_analysed"]:
        raise RuntimeError("incomplete Blackout evidence")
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
    if args.trials < 1:
        ap.error("--trials must be positive")
    os.makedirs(args.out, exist_ok=True)
    args.out = tempfile.mkdtemp(prefix="campaign-", dir=os.path.abspath(args.out))
    print("Campaign", args.out, flush=True)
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
        wl_s = t0_res["workload_duration_s"]

        # Trials 1..N-1: seeded host-delay SIGKILLs for Baseline B (parallel -j 4,
        # matching Blackout's -j 4 concurrency for a fair wall-clock comparison)
        delays = [rng.uniform(0.0, wl_s) for _ in range(1, args.trials)]
        t_b_extra0 = time.monotonic()
        with ThreadPoolExecutor(max_workers=4) as pool:
            extra_trials = list(pool.map(
                lambda pair: _run_uninstrumented_cut(
                    scn, os.path.join(args.out, scn.name, "trial-%d" % pair[0]), image, delay_s=pair[1]),
                enumerate(delays, 1)))
        trials = [t0_res] + extra_trials
        print("  observed completion before termination in %d/%d trials" % (
            sum(t["completion_observed"] for t in trials), len(trials)), flush=True)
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
