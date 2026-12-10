#!/usr/bin/env python3
"""Cut the power for real after every call of a saved run, and check the model against it.

`blackout confirm` cuts the power only where a finding says something breaks. This script
cuts it everywhere: for a run with N calls it makes N+1 real power cuts (after call 0, 1,
..., N), each on a fresh QNX guest with nothing forced, and checks that what the next boot
finds is one of the disk states Blackout's model allows for a cut at that point. With
--timer it makes a second pass in which the stopped program is left for longer than the
filesystem's snapshot period before the cut, so the other end of the allowed range is
exercised too.

The cuts are made on a copy of the run in runs/sweep/<name>, so the original run and its
report are left as they were. Each cut is `blackout cut`; this script only loops and reads
what that command recorded.

Usage: sweep.py [--timer] [--jobs N] [--update FILE] runs/<name> ...
Exit status: 0 every cut came back to an allowed state, 1 some cut did not or could not be
analysed, 2 a cut could not be run.
"""
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLACKOUT = os.path.join(ROOT, "bin", "blackout")


def sweep_one(run_dir, timer):
    """Run every cut for one saved run. Returns (name, summary dict)."""
    name = os.path.basename(os.path.normpath(run_dir))
    work = os.path.join(ROOT, "runs", "sweep", name)
    if not os.path.isfile(os.path.join(work, "results.json")):
        os.makedirs(work, exist_ok=True)
        shutil.copytree(os.path.join(run_dir, "files"), os.path.join(work, "files"), dirs_exist_ok=True)
        with open(os.path.join(run_dir, "results.json")) as f:
            doc = json.load(f)
        doc["live_cuts"] = []  # the sweep makes every cut itself, including those confirm made
        with open(os.path.join(work, "results.json"), "w") as f:
            json.dump(doc, f)
    with open(os.path.join(work, "results.json")) as f:
        doc = json.load(f)
    done = {(c["after_call"], c["waited_for_timer"]) for c in doc.get("live_cuts", [])
            if c.get("snapshot_after") is None}
    failed = []
    for wait in ([False, True] if timer else [False]):
        for k in range(len(doc["calls"]) + 1):
            if (k, wait) in done:
                continue  # a sweep that was interrupted carries on where it stopped
            args = [BLACKOUT, "cut", work, "--after", str(k)] + (["--wait"] if wait else [])
            proc = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT)
            if proc.returncode not in (0, 1, 3):
                failed.append((k, wait, proc.stdout.decode("utf-8", "replace").strip()[-300:]))
    return name, summarise(work, failed)


def summarise(work, failed=()):
    with open(os.path.join(work, "results.json")) as f:
        doc = json.load(f)
    cuts = [c for c in doc.get("live_cuts", []) if c.get("snapshot_after") is None]
    rows = {"calls": len(doc["calls"]), "cuts": len(cuts), "plain": 0, "timer": 0,
            "exact": 0, "verdicts": 0, "outside": [], "not_analysed": [], "failed": list(failed)}
    for c in cuts:
        rows["timer" if c["waited_for_timer"] else "plain"] += 1
        label = "after call %d%s" % (c["after_call"], ", snapshot period waited" if c["waited_for_timer"] else "")
        if not c["analysed"]:
            rows["not_analysed"].append(label)
        elif not c["matching_calls"]:
            rows["outside"].append(label)
        else:
            rows[c["match"]] += 1
    return rows


def markdown_table(results):
    lines = ["| Scenario | Calls | Real power cuts | Came back to a state the model allows | Outside the model | Not analysed |",
             "| --- | --- | --- | --- | --- | --- |"]
    total = {"cuts": 0, "ok": 0, "outside": 0, "na": 0}
    for name, r in results:
        ok = r["exact"] + r["verdicts"]
        total["cuts"] += r["cuts"]
        total["ok"] += ok
        total["outside"] += len(r["outside"])
        total["na"] += len(r["not_analysed"])
        lines.append("| `%s` | %d | %d | %d | %d | %d |" % (
            name, r["calls"], r["cuts"], ok, len(r["outside"]), len(r["not_analysed"])))
    lines.append("| **Total** | | **%d** | **%d** | **%d** | **%d** |" % (
        total["cuts"], total["ok"], total["outside"], total["na"]))
    return "\n".join(lines)


def update_doc(path, table):
    start, end = "<!-- sweep:start -->", "<!-- sweep:end -->"
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if start not in text or end not in text:
        raise SystemExit("%s has no sweep markers" % path)
    head, rest = text.split(start, 1)
    _old, tail = rest.split(end, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + start + "\n" + table + "\n" + end + tail)


def main(argv):
    timer, jobs, doc_path, report_only = False, 3, None, False
    while argv and argv[0].startswith("--"):
        if argv[0] == "--timer":
            timer, argv = True, argv[1:]
        elif argv[0] == "--report":
            report_only, argv = True, argv[1:]  # print what earlier sweeps recorded; cut nothing
        elif argv[0] in ("--jobs", "--update") and len(argv) > 1:
            if argv[0] == "--jobs":
                jobs = int(argv[1])
            else:
                doc_path = argv[1]
            argv = argv[2:]
        else:
            raise SystemExit(__doc__)
    if not argv:
        raise SystemExit(__doc__)
    for run_dir in argv:
        if not os.path.isfile(os.path.join(run_dir, "results.json")):
            raise SystemExit("%s is not a saved run" % run_dir)

    if report_only:
        results = [(os.path.basename(os.path.normpath(d)),
                    summarise(os.path.join(ROOT, "runs", "sweep", os.path.basename(os.path.normpath(d)))))
                   for d in argv]
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(lambda d: sweep_one(d, timer), argv))

    status = 0
    for name, r in results:
        ok = r["exact"] + r["verdicts"]
        bad = r["outside"] or r["not_analysed"] or r["failed"]
        print("%s  %-32s %d calls, %d real cuts (%d at once, %d after the snapshot period): "
              "%d came back to a state the model allows (%d same text, %d same verdicts)" % (
                  "FAIL" if bad else "PASS", name, r["calls"], r["cuts"], r["plain"], r["timer"],
                  ok, r["exact"], r["verdicts"]))
        for label in r["outside"]:
            print("      OUTSIDE THE MODEL: the cut %s matches no allowed state" % label)
            status = max(status, 1)
        for label in r["not_analysed"]:
            print("      not analysed: the cut %s" % label)
            status = max(status, 1)
        for k, wait, text in r["failed"]:
            print("      could not run the cut after call %d%s: %s" % (k, " (timer)" if wait else "", text))
            status = 2
    total = sum(r["cuts"] for _n, r in results)
    good = sum(r["exact"] + r["verdicts"] for _n, r in results)
    print()
    print("%d real power cuts; %d came back to a state the model allows." % (total, good))
    if doc_path:
        update_doc(doc_path, markdown_table(results))
        print("sweep table in %s rewritten" % doc_path)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
