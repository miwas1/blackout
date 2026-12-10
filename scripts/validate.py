#!/usr/bin/env python3
"""Compare what Blackout reported with what it should have reported.

demos/expected.json says, for every scenario, the exit status, how many findings of each
class, how many real power cuts, and how many findings those cuts confirmed. This script
reads the saved runs in runs/ and prints one PASS or FAIL line per scenario. It boots
nothing; scripts/validate.sh produces the runs.

Usage: validate.py [--runs DIR] [--update FILE] [--codes FILE] [scenario-name ...]
       (default: every scenario in expected.json)

With --codes FILE (lines of "<scenario-name> <status>", written by scripts/validate.sh) the
exit status that `blackout run` really returned is compared too.

With --update FILE the results table between the "results:start" and "results:end" markers
in that Markdown file is rewritten from the saved runs, so the document never carries a
number that was typed by hand.

Exit status: 0 everything matched, 1 something differed or a run is missing.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_RUNS = os.path.join(ROOT, "runs")


def actual(name, runs):
    path = os.path.join(runs, name, "results.json")
    if not os.path.isfile(path):
        return None
    with open(path) as f:
        doc = json.load(f)
    classes = {}
    for finding in doc["findings"]:
        classes[finding["class"]] = classes.get(finding["class"], 0) + 1
    unclean = doc["not_analysed"] or doc.get("incomplete")
    return {
        "exit": 1 if doc["findings"] else (3 if unclean else 0),
        "findings": classes,
        "real_cuts": len(doc.get("live_cuts", [])),
        "confirmed": sum(1 for f in doc["findings"] if (f.get("live") or {}).get("status") == "confirmed"),
        "calls": len(doc["calls"]),
        "states": sum(1 for c in doc["calls"] if c["state"]) + 1,
        "distinct": len(doc["states"]),
        "pairs": doc["pairs_checked"],
        "not_analysed": len(doc["not_analysed"]),
    }


def _count(n, noun):
    return "%d %s%s" % (n, noun, "" if n == 1 else "s")


CLASS_ORDER = ["own-sync gap", "acknowledged but not durable", "timer gap", "retry failed",
               "broken before the workload"]


def markdown_table(names, expected, runs):
    lines = ["| Scenario | Calls | Disk states (distinct) | Reachable pairs | Findings | Real power cuts | As predicted |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    total = {"findings": 0, "real_cuts": 0, "confirmed": 0}
    for name in names:
        got, want = actual(name, runs), expected[name]
        if got is None:
            lines.append("| `%s` | not run | | | | | no |" % name)
            continue
        found = ", ".join("%d %s" % (got["findings"][c], c) for c in CLASS_ORDER if c in got["findings"])
        cuts = "%d run, %s confirmed" % (got["real_cuts"], _count(got["confirmed"], "finding")) \
            if got["real_cuts"] else ""
        total["findings"] += sum(got["findings"].values())
        total["real_cuts"] += got["real_cuts"]
        total["confirmed"] += got["confirmed"]
        same = all(want[key] == got[key] for key in ("exit", "findings", "real_cuts", "confirmed")) \
            and not got["not_analysed"]
        lines.append("| `%s` | %d | %d (%d) | %d | %s | %s | %s |" % (
            name, got["calls"], got["states"], got["distinct"], got["pairs"],
            found or "none", cuts, "yes" if same else "**no**"))
    lines.append("| **Total** | | | | **%s** | **%d run, %s confirmed** | |" % (
        _count(total["findings"], "finding"), total["real_cuts"], _count(total["confirmed"], "finding")))
    return "\n".join(lines)


def update_doc(path, table):
    start, end = "<!-- results:start -->", "<!-- results:end -->"
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if start not in text or end not in text:
        raise SystemExit("%s has no results markers" % path)
    head, rest = text.split(start, 1)
    _old, tail = rest.split(end, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + start + "\n" + table + "\n" + end + tail)


def main(argv):
    with open(os.path.join(ROOT, "demos", "expected.json")) as f:
        expected = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    doc_path, codes, runs = None, {}, DEFAULT_RUNS
    while argv[:1] in (["--update"], ["--codes"], ["--runs"]):
        if len(argv) < 2:
            raise SystemExit("%s needs a file name" % argv[0])
        if argv[0] == "--update":
            doc_path = argv[1]
        elif argv[0] == "--runs":
            runs = argv[1]
        else:
            with open(argv[1]) as f:
                codes = {name: int(code) for name, code in (line.split() for line in f if line.strip())}
        argv = argv[2:]
    names = argv or list(expected)
    failed = 0
    for name in names:
        want = expected.get(name)
        got = actual(name, runs)
        if want is None:
            print("FAIL  %-32s no expectation is written for it" % name)
            failed += 1
            continue
        if got is None:
            print("FAIL  %-32s has not been run (no runs/%s/results.json)" % (name, name))
            failed += 1
            continue
        diffs = ["%s: expected %s, got %s" % (key, want[key], got[key])
                 for key in ("exit", "findings", "real_cuts", "confirmed") if want[key] != got[key]]
        if got["not_analysed"]:
            diffs.append("%d state(s) not analysed" % got["not_analysed"])
        if name in codes and codes[name] != want["exit"]:
            diffs.append("exit status of `blackout run`: expected %d, got %d" % (want["exit"], codes[name]))
        summary = "%d calls, %d states (%d distinct), %d pairs, %d finding(s), %d of them confirmed by %d real cut(s)" % (
            got["calls"], got["states"], got["distinct"], got["pairs"],
            sum(got["findings"].values()), got["confirmed"], got["real_cuts"])
        if diffs:
            failed += 1
            print("FAIL  %-32s %s" % (name, summary))
            for d in diffs:
                print("      " + d)
        else:
            print("PASS  %-32s %s" % (name, summary))
    print()
    print("%d of %d scenarios match their expectation." % (len(names) - failed, len(names)))
    if doc_path:
        update_doc(doc_path, markdown_table([n for n in names if n in expected], expected, runs))
        print("results table in %s rewritten" % doc_path)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
