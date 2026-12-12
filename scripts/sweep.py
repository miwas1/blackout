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

Usage: sweep.py [--timer] [--jobs N] [--out DIR] [--report] [--update FILE] runs/<name> ...
Exit status: 0 all sampled outcomes matched, 1 some cut did not or could not be
analysed, 2 a cut could not be run.
"""
import argparse
from collections import Counter
import concurrent.futures
from pathlib import Path
from copy import deepcopy
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLACKOUT = os.path.join(ROOT, "bin", "blackout")
sys.path.insert(0, ROOT)
from blackout import evidence, pipeline  # noqa: E402


def _immutable(doc):
    """Only live cuts and derived verdicts are expected to change."""
    return {k: v for k, v in doc.items() if k not in {
        "results_dir", "live_cuts", "findings", "problems", "incomplete", "notes"}}


def _files(folder):
    return evidence.inputs({p.name: p for p in (folder / "files").iterdir() if p.is_file()})


def _read(path):
    return json.loads((path / "results.json").read_text(encoding="utf-8"))


def _prepare(run_dir, work, timer, report_only):
    doc = _read(run_dir)
    if not doc["calls"] or doc.get("incomplete") or doc["not_analysed"]:
        raise ValueError("source trace is empty or incomplete")
    files = _files(run_dir)
    prov = doc.get("provenance", {})
    if prov.get("files") != files or not prov.get("guest") or not prov.get("engine"):
        raise ValueError("unverified files or missing provenance, record the run again")
    identity = {"source_sha256": evidence.digest(run_dir / "results.json"), "timer": timer,
                "files": files, "engine": prov["engine"], "guest": prov["guest"]}
    if not report_only:
        engine = evidence.inputs({p.name: p for p in Path(ROOT, "blackout").glob("*.py")})
        if engine != prov["engine"]:
            raise ValueError("engine changed since recording")
    if not work.exists() and not report_only:
        work.mkdir(parents=True)
        shutil.copytree(run_dir / "files", work / "files")
        clean = deepcopy(doc)
        clean["live_cuts"] = []
        (work / "results.json").write_text(json.dumps(pipeline.judge_doc(clean)))
        (work / "source.json").write_text(json.dumps(identity))
    if not (work / "source.json").is_file() or json.loads((work / "source.json").read_text()) != identity:
        raise ValueError("missing or stale sweep manifest, choose a fresh --out directory")
    saved = _read(work)
    if _immutable(doc) != _immutable(saved) or files != _files(work):
        raise ValueError("sweep inputs differ from the recording")
    return saved


def sweep_one(run_dir, timer, out=None, report_only=False):
    run_dir = Path(run_dir).resolve()
    name = run_dir.name
    work = (Path(out) if out else Path(ROOT, "runs", "sweep")) / name
    doc = _prepare(run_dir, work, timer, report_only)
    if report_only:
        return name, summarise(work, timer=timer)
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
    return name, summarise(work, failed, timer)


def summarise(work, failed=(), timer=False):
    with open(os.path.join(work, "results.json")) as f:
        doc = json.load(f)
    cuts = [c for c in doc.get("live_cuts", []) if c.get("snapshot_after") is None]
    rows = {"calls": len(doc["calls"]), "cuts": len(cuts), "plain": 0, "timer": 0,
            "exact": 0, "verdicts": 0, "outside": [], "not_analysed": [], "failed": list(failed)}
    expected = Counter((k, wait) for k in range(len(doc["calls"]) + 1)
                       for wait in ([False, True] if timer else [False]))
    actual = Counter((c["after_call"], c["waited_for_timer"]) for c in cuts)
    if expected != actual or len(cuts) != len(doc["live_cuts"]):
        rows["failed"].append((0, False, "missing, duplicate or unexpected cuts in sweep"))
    if doc.get("incomplete") or doc.get("not_analysed"):
        rows["failed"].append((0, False, "incomplete evidence"))
    # Recompute matches and acknowledgment differences from the actual outcomes.
    checked = pipeline.judge_doc(deepcopy(doc))
    if checked["incomplete"] or checked["live_cuts"] != doc["live_cuts"]:
        rows["failed"].append((0, False, "cut evidence failed re-evaluation"))
    for c in cuts:
        rows["timer" if c["waited_for_timer"] else "plain"] += 1
        label = "after call %d%s" % (c["after_call"], ", snapshot period waited" if c["waited_for_timer"] else "")
        if not c["analysed"] or c.get("ack_differences"):
            rows["not_analysed"].append(label)
        elif not c["matching_calls"]:
            rows["outside"].append(label)
        else:
            rows[c["match"]] += 1
    return rows


def markdown_table(results):
    lines = ["| Scenario | Calls | Real power cuts | Compatible with a modeled outcome | Outside the model | Not analysed |",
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timer", action="store_true")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--out", help="dedicated sweep campaign directory")
    parser.add_argument("--update", dest="doc_path")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args(argv)
    if args.jobs < 1 or len({d.resolve().name for d in args.runs}) != len(args.runs):
        parser.error("use a positive job count and distinct run names")
    doc_path = args.doc_path
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
            results = list(pool.map(lambda d: sweep_one(d, args.timer, args.out, args.report), args.runs))
    except (OSError, KeyError, IndexError, TypeError, ValueError, pipeline.PipelineError) as exc:
        print("FAIL  cannot verify sweep: %s" % exc)
        return 2

    status = 0
    for name, r in results:
        ok = r["exact"] + r["verdicts"]
        bad = r["outside"] or r["not_analysed"] or r["failed"]
        print("%s  %-32s %d calls, %d real cuts (%d at once, %d after the snapshot period): "
              "%d matched a modeled outcome (%d same text, %d same verdicts)" % (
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
    print("%d real power cuts; %d matched a modeled outcome." % (total, good))
    if doc_path and not status:
        expected = {k for k in json.loads(Path(ROOT, "demos/expected.json").read_text())
                    if not k.startswith("_")}
        if not args.timer or {name for name, _ in results} != expected:
            print("FAIL  updating the full table requires all scenarios and --timer")
            return 2
        update_doc(doc_path, markdown_table(results))
        print("sweep table in %s rewritten" % doc_path)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
