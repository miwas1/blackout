#!/usr/bin/env python3
"""Compare what Blackout reported on the open-source projects with what was predicted.

oss/expected.json says, for every rule of every scenario, whether Blackout should report a
finding or come back clean, and sometimes of which class. It is written before a scenario's
first run. This script reads the saved runs in runs/ and prints one line per rule. It boots
nothing; oss/run.sh produces the runs.

Usage: check.py [--markdown FILE] [scenario-name ...]     (default: every scenario predicted)
Exit status: 0 every prediction matched, 1 some did not or a run is missing.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_run(name):
    path = os.path.join(ROOT, "runs", name, "results.json")
    if not os.path.isfile(path):
        return None
    with open(path) as f:
        return json.load(f)


def rule_findings(doc, rule):
    """The findings on one rule. A rule bound to an acknowledgment id is reported under the
    rule's name followed by the id, so match on the name as a prefix as well."""
    return [f for f in doc["findings"] if f["rule"] == rule or f["rule"].startswith(rule + " [")]


def judge(doc, rule, want):
    found = rule_findings(doc, rule)
    classes = sorted({f["class"] for f in found})
    confirmed = sum(1 for f in found if (f.get("live") or {}).get("status") == "confirmed")
    cuts = sum(1 for f in found if (f.get("live") or {}).get("status") not in (None, "not run"))
    statuses = {}
    for f in found:
        status = (f.get("live") or {}).get("status") if f.get("live") else "no single cut"
        statuses[status] = statuses.get(status, 0) + 1
    if want["expect"] == "clean":
        verdict = "as predicted" if not found else "NOT predicted: reported"
    elif not found:
        verdict = "NOT predicted: clean"
    elif "class" in want and want["class"] not in classes:
        verdict = "found, other class"
    else:
        verdict = "as predicted"
    return {"classes": classes, "count": len(found), "confirmed": confirmed, "cuts": cuts,
            "verdict": verdict, "statuses": statuses}


def main(argv):
    md_path = None
    if argv[:1] == ["--markdown"]:
        md_path, argv = argv[1], argv[2:]
    with open(os.path.join(ROOT, "oss", "expected.json")) as f:
        expected = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    names = argv or list(expected)
    rows, bad = [], 0
    for name in names:
        want = expected.get(name)
        doc = load_run(name)
        if want is None or doc is None:
            print("MISSING  %s: %s" % (name, "no prediction" if want is None else "not run"))
            bad += 1
            continue
        states = sum(1 for c in doc["calls"] if c["state"]) + 1
        print("%s  (%s): %d calls, %d disk states, %d not analysed" % (
            name, want["project"], len(doc["calls"]), states, len(doc["not_analysed"])))
        known = set(want["rules"])
        for rule in [r["name"] for r in doc["scenario"]["rules"]]:
            if rule not in known:
                print("    NO PREDICTION for rule %r" % rule)
                bad += 1
                continue
            got = judge(doc, rule, want["rules"][rule])
            if got["verdict"] != "as predicted":
                bad += 1
            reported = ", ".join(got["classes"]) if got["classes"] else "clean"
            cut = " [%d of %d real cuts confirmed]" % (got["confirmed"], got["cuts"]) if got["cuts"] else ""
            print("    %-22s %-62s predicted %-7s reported %s%s" % (
                got["verdict"], rule, want["rules"][rule]["expect"], reported, cut))
            rows.append((want["project"], name, rule, want["rules"][rule], got,
                         len(doc["calls"]), states, len(doc["not_analysed"])))
    total = len(rows)
    good = sum(1 for r in rows if r[4]["verdict"] == "as predicted")
    print()
    print("%d of %d rule predictions matched." % (good, total))
    if md_path:
        write_markdown(md_path, rows)
        print("results written to %s" % md_path)
    return 1 if bad else 0


def summary_table(rows):
    """One line per project: how the predictions and the real power cuts came out."""
    order, totals = [], {}
    for proj, name, _rule, _want, got, _calls, _states, _unanalysed in rows:
        if proj not in totals:
            order.append(proj)
            totals[proj] = {"scenarios": set(), "rules": 0, "matched": 0, "findings": 0, "confirmed": 0,
                            "ack missing": 0, "not run": 0, "no single cut": 0, "other": 0}
        t = totals[proj]
        t["scenarios"].add(name)
        t["rules"] += 1
        t["matched"] += got["verdict"] == "as predicted"
        t["findings"] += got["count"]
        for status, n in got["statuses"].items():
            t[status if status in t else "other"] += n
    lines = ["| Project | Scenarios | Rule predictions matched | Findings | Confirmed by a real cut | "
             "Cut made, acknowledgment not reached | Cut could not be made | No single cut can show it | "
             "Cut came back otherwise |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    grand = {}
    for proj in order:
        t = totals[proj]
        lines.append("| %s | %d | %d of %d | %d | %d | %d | %d | %d | %d |" % (
            proj, len(t["scenarios"]), t["matched"], t["rules"], t["findings"], t["confirmed"],
            t["ack missing"], t["not run"], t["no single cut"], t["other"]))
        for key, value in t.items():
            grand[key] = grand.get(key, 0) + (len(value) if key == "scenarios" else value)
    lines.append("| **Total** | **%d** | **%d of %d** | **%d** | **%d** | **%d** | **%d** | **%d** | **%d** |" % (
        grand["scenarios"], grand["matched"], grand["rules"], grand["findings"], grand["confirmed"],
        grand["ack missing"], grand["not run"], grand["no single cut"], grand["other"]))
    return lines


def write_markdown(path, rows):
    """Rewrite the part of a Markdown file between the oss-results markers."""
    start, end = "<!-- oss-results:start -->", "<!-- oss-results:end -->"
    lines, project, scenario = summary_table(rows), None, None
    for proj, name, rule, want, got, calls, states, unanalysed in rows:
        if proj != project:
            project, scenario = proj, None
            lines += ["", "### %s" % proj, ""]
        if name != scenario:
            scenario = name
            lines += ["", "**`%s`**: %d calls, %d disk states%s." % (
                name, calls, states, ", %d not analysed" % unanalysed if unanalysed else ""), "",
                "| Rule | Predicted | Blackout reported | Real power cuts | Verdict |",
                "| --- | --- | --- | --- | --- |"]
        predicted = want["expect"] + (" (%s)" % want["class"] if "class" in want else "")
        if "item" in want:
            predicted += ", item %s" % want["item"]
        reported = ", ".join(got["classes"]) if got["classes"] else "clean"
        cuts = "%d of %d confirmed" % (got["confirmed"], got["cuts"]) if got["cuts"] else ""
        verdict = got["verdict"] if got["verdict"] == "as predicted" else "**%s**" % got["verdict"]
        lines.append("| %s | %s | %s | %s | %s |" % (rule, predicted, reported, cuts, verdict))
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if start not in text or end not in text:
        raise SystemExit("%s has no oss-results markers" % path)
    head, rest = text.split(start, 1)
    _old, tail = rest.split(end, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + start + "\n" + "\n".join(lines).strip("\n") + "\n" + end + tail)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
