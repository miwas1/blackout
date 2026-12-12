#!/usr/bin/env python3
"""Compare what Blackout reported with what it should have reported.

demos/expected.json says, for every scenario, the exit status, how many findings of each
class, how many real power cuts, and how many findings those cuts confirmed. This script
reads the saved runs in runs/ and prints one PASS or FAIL line per scenario. It boots
nothing; scripts/validate.sh produces the runs.

Usage: validate.py --runs DIR [--update FILE] [--manifest FILE] [--codes FILE] [scenario-name ...]
       (default: every scenario in expected.json)

With --codes FILE (lines of "<scenario-name> <status>", written by scripts/validate.sh) the
exit status that `blackout run` really returned is compared too.

With --update FILE the results table between the "results:start" and "results:end" markers
in that Markdown file is rewritten from the saved runs, so the document never carries a
number that was typed by hand.

Exit status: 0 everything matched, 1 something differed or a run is missing.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scripts.verification import issues  # noqa: E402
from blackout import evidence, scenario  # noqa: E402


def actual(name, runs):
    path = os.path.join(runs, name, "results.json")
    if not os.path.isfile(path):
        return None
    with open(path) as f:
        doc = json.load(f)
    classes = {}
    for finding in doc["findings"]:
        classes[finding["class"]] = classes.get(finding["class"], 0) + 1
    try:
        errors = issues(doc, name, path, "demos")
    except (OSError, KeyError, ValueError, TypeError, IndexError, scenario.ScenarioError, AttributeError) as error:
        errors = ["invalid evidence: %s" % error]
    return {
        "exit": 3 if errors else int(bool(doc["findings"])),
        "errors": errors,
        "ids": sorted(a["id"] for a in doc["acks"] if "id" in a),
        "locations": [[f["rule"], f["class"], f["calls"]] for f in doc["findings"]],
        "provenance": doc.get("provenance", {}),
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", required=True)
    parser.add_argument("--codes")
    parser.add_argument("--update")
    parser.add_argument("--manifest", help="export a public summary after full validation")
    parser.add_argument("names", nargs="*")
    args = parser.parse_args(argv)
    doc_path, runs, codes = args.update, args.runs, None
    if args.codes:
        codes = {}
        with open(args.codes) as f:
            for line in f:
                name, code = line.split()
                if name in codes:
                    parser.error("duplicate exit status for " + name)
                codes[name] = int(code)
    names = args.names or list(expected)
    if (doc_path or args.manifest) and (set(names) != set(expected) or codes is None):
        parser.error("publishing results requires the complete suite and --codes")
    manifest = {}
    if len(names) != len(set(names)):
        raise SystemExit("duplicate scenarios")
    environment = None
    failed = 0
    for name in names:
        want = expected.get(name)
        if want is None:
            print("FAIL  %-32s no expectation is written for it" % name)
            failed += 1
            continue
        try:
            got = actual(name, runs)
        except (KeyError, ValueError, OSError, TypeError, IndexError) as error:
            print("FAIL  %s invalid evidence: %s" % (name, error))
            failed += 1
            continue
        if got is None:
            print("FAIL  %-32s no results in %s" % (name, runs))
            failed += 1
            continue
        diffs = ["%s: expected %s, got %s" % (key, want[key], got[key])
                 for key in ("exit", "findings", "real_cuts", "confirmed") if want[key] != got[key]]
        if got["not_analysed"]:
            diffs.append("%d state(s) not analysed" % got["not_analysed"])
        diffs.extend(got["errors"])
        prov = got["provenance"]
        fingerprint = (prov.get("engine"), prov.get("guest"))
        if environment is None:
            environment = fingerprint
        if fingerprint != environment or not all(fingerprint):
            diffs.append("unverified or mixed engine and guest inputs")
        if got["ids"] != want.get("ids", []):
            diffs.append("operation IDs differ")
        for location in want.get("required", []):
            if location not in got["locations"]:
                diffs.append("missing expected rule and call range %s" % location)
        if codes is not None and name not in codes:
            diffs.append("missing recorded exit status")
        elif codes is not None and codes[name] != want["exit"]:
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
            if args.manifest:
                if not manifest:
                    manifest = {k: prov[k] for k in ("version", "commit", "dirty", "engine", "guest")}
                    manifest["scenarios"] = {}
                row = {k: got[k] for k in ("exit", "findings", "real_cuts", "confirmed",
                                            "calls", "states", "distinct", "pairs")}
                row["source_sha256"] = prov["scenario_sha256"]
                row["files"] = prov["files"]
                row["result_sha256"] = evidence.digest(os.path.join(runs, name, "results.json"))
                manifest["scenarios"][name] = row
    print()
    print("%d of %d scenarios match their expectation." % (len(names) - failed, len(names)))
    if args.manifest and not failed:
        with open(args.manifest, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
            f.write("\n")
    if doc_path and not failed:
        update_doc(doc_path, markdown_table([n for n in names if n in expected], expected, runs))
        print("results table in %s rewritten" % doc_path)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
