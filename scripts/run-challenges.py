#!/usr/bin/env python3
"""Run Blackout's QNX 8.0 challenge & edge-case tests against predeclared expectations.

Exercises four critical correctness and boundary cases on live QNX 8.0 QEMU guests:
  1. qnx-mmap-incomplete    (I3 L5 / ROADMAP #5)  writable MAP_SHARED mmap -> exit 3 (never 0)
  2. qnx-hung-recovery      (T3 L4 / Hold H3)     recovery exceeds timeout -> exit 1 with findings (never 0)
  3. qnx-meter-dup-retry    (Worked Example B3)   first recovery passes, retry double-credits 110000 -> exit 1 (retry failed only)
  4. qnx-meter-varied-*     (Worked Example B6)   varied params (2500 + 17500 = 20000, T99-8841) buggy=1, fixed=0, gate=0
"""
import json
import os
import subprocess
import sys
import time
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLACKOUT = os.path.join(ROOT, "bin", "blackout")
OUT_BASE = os.path.join(ROOT, "runs", "challenges")


def run_case(yml, name, confirm=False):
    out_dir = os.path.join(OUT_BASE, name)
    cmd = [BLACKOUT, "run", os.path.join(ROOT, yml), "--out", out_dir, "-j", "4"]
    if confirm:
        cmd.append("--confirm")
    t0 = time.monotonic()
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    dt = time.monotonic() - t0
    doc_path = os.path.join(out_dir, "results.json")
    doc = json.load(open(doc_path)) if os.path.isfile(doc_path) else None
    return proc.returncode, dt, proc.stdout.decode("utf-8", "replace"), doc, out_dir


def main():
    global OUT_BASE
    os.makedirs(OUT_BASE, exist_ok=True)
    OUT_BASE = tempfile.mkdtemp(prefix="campaign-", dir=OUT_BASE)
    print("Campaign", OUT_BASE, flush=True)
    failures = []
    summary = []

    def check(label, cond, detail):
        tag = "PASS" if cond else "FAIL"
        print("%-4s  %-26s %s" % (tag, label, detail))
        summary.append({"case": label, "pass": bool(cond), "detail": detail})
        if not cond:
            failures.append((label, detail))

    # 1. Writable MAP_SHARED mmap -> exit 3 (incomplete evidence)
    rc, dt, out, doc, _ = run_case("tests/qnx/mmap-incomplete.yml", "qnx-mmap-incomplete")
    inc = (doc or {}).get("incomplete", [])
    ok = rc == 3 and any("shared memory map" in s for s in inc) and not (doc or {}).get("findings")
    check("qnx-mmap-incomplete", ok,
          "exit=%d (want 3), %.1fs, incomplete=%r" % (rc, dt, inc))

    # 2. Hung recovery -> exit 1 with findings on all rules, never exit 0
    rc, dt, out, doc, _ = run_case("tests/qnx/hung-recovery.yml", "qnx-hung-recovery")
    fnds = (doc or {}).get("findings", [])
    has_timeout_msg = all("recovery command did not finish within 3 seconds" in f.get("detail", "") for f in fnds)
    ok = rc == 1 and len(fnds) >= 2 and has_timeout_msg
    check("qnx-hung-recovery", ok,
          "exit=%d (want 1), %.1fs, findings=%d" % (rc, dt, len(fnds)))

    # 3. Duplicate credit on retry (Worked Example B3)
    rc, dt, out, doc, _ = run_case("tests/qnx/meter-dup-retry.yml", "qnx-meter-dup-retry")
    fnds = (doc or {}).get("findings", [])
    classes = {f["class"] for f in fnds}
    dup_seen = any("110000" in f.get("detail", "") and "2 entries" in f.get("detail", "") for f in fnds)
    ok = rc == 1 and classes == {"retry failed"} and dup_seen
    check("qnx-meter-dup-retry", ok,
          "exit=%d (want 1), %.1fs, classes=%s, dup_110000=%s" % (rc, dt, sorted(classes), dup_seen))

    # 4. Varied parameters buggy & fixed (Worked Example B6) + CI gate
    rc_b, dt_b, _, doc_b, dir_b = run_case("tests/qnx/meter-varied-buggy.yml", "qnx-meter-varied-buggy", confirm=True)
    fnds_b = (doc_b or {}).get("findings", [])
    varied_msg = any("20000" in f.get("detail", "") and "2500" in f.get("detail", "") for f in fnds_b)
    ok_b = rc_b == 1 and varied_msg
    check("qnx-meter-varied-buggy", ok_b,
          "exit=%d (want 1), %.1fs, findings=%d, matched_20000_vs_2500=%s" % (rc_b, dt_b, len(fnds_b), varied_msg))

    rc_f, dt_f, _, doc_f, dir_f = run_case("tests/qnx/meter-varied-fixed.yml", "qnx-meter-varied-fixed")
    ok_f = rc_f == 0 and not (doc_f or {}).get("findings") and not (doc_f or {}).get("incomplete")
    check("qnx-meter-varied-fixed", ok_f,
          "exit=%d (want 0), %.1fs, findings=%d" % (rc_f, dt_f, len((doc_f or {}).get("findings", []))))

    gate = subprocess.run([BLACKOUT, "gate", dir_b, dir_f], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    gate_out = gate.stdout.decode("utf-8", "replace").strip()
    check("qnx-meter-varied-gate", gate.returncode == 0,
          "exit=%d (want 0), output=%r" % (gate.returncode, gate_out))

    with open(os.path.join(OUT_BASE, "summary.json"), "w") as f:
        json.dump({"results": summary, "passed": not failures}, f, indent=2)
    print("\n%d of %d QNX challenge checks passed." % (len(summary) - len(failures), len(summary)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
