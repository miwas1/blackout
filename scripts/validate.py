#!/usr/bin/env python3
"""Compare what Blackout reported with what it should have reported.

demos/expected.json says, for every scenario, the exit status, how many findings of each
class, how many real power cuts, and how many findings those cuts confirmed. This script
reads the saved runs in runs/ and prints one PASS or FAIL line per scenario. It boots
nothing; scripts/validate.sh produces the runs.

Usage: validate.py [scenario-name ...]      (default: every scenario in expected.json)
Exit status: 0 everything matched, 1 something differed or a run is missing.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def actual(name):
    path = os.path.join(ROOT, "runs", name, "results.json")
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


def main(argv):
    with open(os.path.join(ROOT, "demos", "expected.json")) as f:
        expected = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    names = argv or list(expected)
    failed = 0
    for name in names:
        want = expected.get(name)
        got = actual(name)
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
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
