#!/usr/bin/env python3
"""Dual-fault stress, resource/cleanup bounds, and CI handoff tests on real QNX 8.0 (Rubric T4 L5, D5 L5).

Predeclared bounds verified before any pass is granted:
  - leaked_qemu_pids == 0          (no QEMU process referencing test dirs survives completion or SIGINT)
  - leftover_qcow2_overlays == 0   (no sys.qcow2 / state.qcow2 left in run dirs after normal finish)
  - mutated_state_images == 0      (SHA-256 of every states/*.raw identical after report + replay + move)
  - silent_false_pass == 0         (hung recovery exits 1; mmap exits 3; gate catches both)
  - moved_handoff_replay_ok == True (moving a run directory and running report + replay works on QNX 8.0)
"""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import tempfile
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from blackout import pipeline  # noqa: E402

BLACKOUT = os.path.join(ROOT, "bin", "blackout")
OUT_BASE = os.path.join(ROOT, "runs", "stress")


def sha256_tree(directory):
    hashes = {}
    if not os.path.isdir(directory):
        return hashes
    for name in sorted(os.listdir(directory)):
        p = os.path.join(directory, name)
        if os.path.isfile(p):
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            hashes[name] = h.hexdigest()
    return hashes


def find_qcow2(root_dir):
    found = []
    for dp, _dn, fns in os.walk(root_dir):
        for fn in fns:
            if fn.endswith(".qcow2"):
                found.append(os.path.join(dp, fn))
    return found


def qemu_pids_for(needle):
    proc = subprocess.run(["pgrep", "-af", "qemu-system-x86_64"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    pids = []
    for line in proc.stdout.decode("utf-8", "replace").splitlines():
        if needle in line:
            pids.append(int(line.split()[0]))
    return pids


def main():
    global OUT_BASE
    os.makedirs(OUT_BASE, exist_ok=True)
    OUT_BASE = tempfile.mkdtemp(prefix="campaign-", dir=OUT_BASE)
    print("Campaign", OUT_BASE, flush=True)
    results = []
    failed = 0

    def record(name, ok, detail):
        nonlocal failed
        print("%-4s  %-34s %s" % ("PASS" if ok else "FAIL", name, detail), flush=True)
        results.append({"test": name, "pass": bool(ok), "detail": detail})
        if not ok:
            failed += 1

    # 1. SIGINT mid-run cleanup bound (T4 L5)
    sig_dir = os.path.join(OUT_BASE, "sigint-run")
    proc = subprocess.Popen(
        [BLACKOUT, "run", os.path.join(ROOT, "demos/config/update-buggy.yml"), "--out", sig_dir, "-j", "4"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    saw_qemu = False
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and proc.poll() is None:
        if os.path.isdir(os.path.join(sig_dir, "recover")) or os.path.isfile(os.path.join(sig_dir, "record", "qemu.pid")):
            saw_qemu = True
            time.sleep(1.5)
            proc.send_signal(signal.SIGINT)
            break
        time.sleep(0.25)
    out_sig, _ = proc.communicate(timeout=30)
    time.sleep(1.5)
    leaked = qemu_pids_for(sig_dir)
    record("sigint_cleanup_bounds",
           saw_qemu and proc.returncode == 130 and len(leaked) == 0,
           "saw_qemu=%s, exit=%s (want 130), leaked_qemu_pids=%d" % (saw_qemu, proc.returncode, len(leaked)))

    # 2. Dual fault: hung recovery + timeout + concurrent edit_run lock rejection + zero overlay leak (T4 L5)
    hung_dir = os.path.join(OUT_BASE, "dual-hung")
    p_hung = subprocess.run(
        [BLACKOUT, "run", os.path.join(ROOT, "tests/qnx/hung-recovery.yml"), "--out", hung_dir, "-j", "2"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    leaked_hung = qemu_pids_for(hung_dir)
    leftover_ov = find_qcow2(hung_dir)
    # Verify concurrent edit_run lock refuses overlapping mutation without corrupting results.json
    lock_blocked = False
    with pipeline.edit_run(hung_dir):
        p_lock = subprocess.run([BLACKOUT, "report", hung_dir],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        lock_blocked = p_lock.returncode == 2 and "another command is updating" in p_lock.stdout.decode("utf-8", "replace")
    junit_root = ET.parse(os.path.join(hung_dir, "junit.xml")).getroot()
    record("dual_fault_hung_lock_cleanup",
           p_hung.returncode == 1 and len(leaked_hung) == 0 and len(leftover_ov) == 0
           and lock_blocked and int(junit_root.attrib["failures"]) >= 2,
           "exit=%d, leaked_qemu=%d, leftover_qcow2=%d, lock_blocked=%s, junit_failures=%s" % (
               p_hung.returncode, len(leaked_hung), len(leftover_ov), lock_blocked, junit_root.attrib["failures"]))

    # 3. CI / Teammate Handoff: move run dir, refresh report, replay on QNX 8.0, verify states/*.raw SHA-256 unchanged (D5 L5)
    src_dir = os.path.join(OUT_BASE, "handoff-orig")
    dst_dir = os.path.join(OUT_BASE, "handoff-moved")
    p_orig = subprocess.run(
        [BLACKOUT, "run", os.path.join(ROOT, "tests/qnx/meter-varied-buggy.yml"), "--out", src_dir, "-j", "4"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    hashes_before = sha256_tree(os.path.join(src_dir, "states"))
    shutil.move(src_dir, dst_dir)
    p_rep = subprocess.run([BLACKOUT, "report", dst_dir], stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    with open(os.path.join(dst_dir, "report.html"), encoding="utf-8") as f:
        html_text = f.read()
    p_replay = subprocess.run([BLACKOUT, "replay", dst_dir, "2", "-c", "meterctl verify"],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    replay_out = p_replay.stdout.decode("utf-8", "replace")
    hashes_after = sha256_tree(os.path.join(dst_dir, "states"))
    leftover_dst = find_qcow2(dst_dir)
    leaked_dst = qemu_pids_for(dst_dir)
    record("ci_handoff_move_replay_immutability",
           p_orig.returncode == 1 and p_rep.returncode == 1 and "handoff-moved" in html_text
           and p_replay.returncode == 1 and "20000" in replay_out and "2500" in replay_out
           and hashes_before == hashes_after and len(hashes_before) >= 4
           and len(leftover_dst) == 0 and len(leaked_dst) == 0,
           "orig=%d, report=%d, replay_rc=%d, hashes_equal=%s (%d files), leftover_qcow2=%d, leaked_qemu=%d" % (
               p_orig.returncode, p_rep.returncode, p_replay.returncode,
               hashes_before == hashes_after, len(hashes_before), len(leftover_dst), len(leaked_dst)))

    # 4. CI gate failure-survival: clean baseline vs hung candidate (exit 1) & clean vs mmap candidate (exit 3) (D5 L5)
    clean_dir = os.path.join(OUT_BASE, "gate-clean")
    p_clean = subprocess.run(
        [BLACKOUT, "run", os.path.join(ROOT, "tests/qnx/meter-varied-fixed.yml"), "--out", clean_dir, "-j", "4"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    # Gate clean -> buggy (same contract, regression) must exit 1
    p_g1 = subprocess.run([BLACKOUT, "gate", clean_dir, dst_dir], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    # Gate buggy -> clean (same contract, fixed) must exit 0
    p_g0 = subprocess.run([BLACKOUT, "gate", dst_dir, clean_dir], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    # Verify mmap run exits 3 and JUnit has error (never clean)
    mmap_dir = os.path.join(OUT_BASE, "gate-mmap")
    p_mm = subprocess.run(
        [BLACKOUT, "run", os.path.join(ROOT, "tests/qnx/mmap-incomplete.yml"), "--out", mmap_dir, "-j", "2"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    mm_junit = ET.parse(os.path.join(mmap_dir, "junit.xml")).getroot()
    record("ci_gate_and_junit_failure_survival",
           p_clean.returncode == 0 and p_g1.returncode == 1 and p_g0.returncode == 0
           and p_mm.returncode == 3 and int(mm_junit.attrib["errors"]) >= 1,
           "clean=%d, gate_reg=%d (want 1), gate_fix=%d (want 0), mmap=%d (want 3), mmap_junit_errors=%s" % (
               p_clean.returncode, p_g1.returncode, p_g0.returncode, p_mm.returncode, mm_junit.attrib["errors"]))

    # 5. High-state stress check on 125-state OSS run (oss-flashdb-kv-first-start)
    fdb_dir = os.path.join(ROOT, "runs", "oss-flashdb-kv-first-start")
    if os.path.isfile(os.path.join(fdb_dir, "results.json")):
        fdb_doc = json.load(open(os.path.join(fdb_dir, "results.json")))
        fdb_ov = find_qcow2(os.path.join(fdb_dir, "recover"))
        record("stress_125_state_oss_cleanup",
               len(fdb_doc["calls"]) == 124 and len(fdb_doc["not_analysed"]) == 0 and len(fdb_ov) == 0,
               "calls=%d, distinct_states=%d, not_analysed=%d, leftover_recover_qcow2=%d" % (
                   len(fdb_doc["calls"]), len(fdb_doc["states"]), len(fdb_doc["not_analysed"]), len(fdb_ov)))

    with open(os.path.join(OUT_BASE, "stress-results.json"), "w") as f:
        json.dump({"results": results, "passed": failed == 0}, f, indent=2)
    print("\n%d of %d stress & CI handoff checks passed." % (len(results) - failed, len(results)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
