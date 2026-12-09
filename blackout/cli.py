"""Command line: blackout run, replay, report, cut, confirm, compare.

Exit status: 0 no findings, 1 findings, 2 the run itself failed (bad scenario, missing
prerequisite, guest trouble), 3 no findings but some disk states could not be analysed.
"""
import argparse
import os
import re
import sys

from . import __version__, pipeline, scenario
from .explain import (call_label, cell_statuses, cut_range, finding_sentences, headline,
                      live_sentence)
from .guest import GuestError, GuestImage

MARK = {"ok": "ok", "certain": "FAIL", "timer": "FAIL", "na": "-", "unknown": "?"}


def _slug(name):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-") or "scenario"


def exit_status(doc):
    """0 clean, 1 confirmed findings, 3 no findings but some states could not be analysed."""
    if doc["findings"]:
        return 1
    return 3 if doc["not_analysed"] else 0


def print_summary(doc, out=sys.stdout):
    def w(text=""):
        print(text, file=out)

    scn, calls, n = doc["scenario"], doc["calls"], len(doc["calls"])
    rules = scn["rules"]
    cells = cell_statuses(doc)
    out_dir = doc["results_dir"]

    w()
    w("Blackout  %s" % scn["name"])
    w("  target      QNX 8.0 x86_64 in QEMU, Power-Safe filesystem (fs-qnx6)")
    w("  workload    %s" % scn["workload"])
    w("  recorded    %d file-changing calls, %d of them the program's own sync, %d ack(s)"
      % (n, sum(1 for c in calls if c["own_sync"]), len(doc["acks"])))
    w("  checked     %d disk states (%d distinct), %d reachable (state, cut) pairs"
      % (sum(1 for c in calls if c["state"]) + 1, len(doc["states"]), doc["pairs_checked"]))
    w()
    for i, r in enumerate(rules, 1):
        w("  rule [%d]    %s%s" % (i, r["name"], "   (after ack '%s')" % r["after_ack"] if r["after_ack"] else ""))
    w()

    def marks(k):
        if cells[rules[0]["name"]][k] == "hold":
            return "no snapshot can land here (under a hold)"
        return "  ".join("%-4s" % MARK[cells[r["name"]][k]] for r in rules)

    acks_at = {}
    for a in doc["acks"]:
        acks_at.setdefault(a["after_call"], []).append(a["name"])
    w("  %3s  %-46s %-12s  %s" % ("k", "call", "state", "  ".join("[%d] " % i for i in range(1, len(rules) + 1))))
    w("  %3d  %-46s %-12s  %s" % (0, "(before the workload)", doc["initial_state"], marks(0)))
    for name in acks_at.get(0, []):
        w("       >> ack '%s' went out here" % name)
    for c in calls:
        label = call_label(c, scn["mount"])
        if c["own_sync"]:
            label = label[:33] + "  <- own sync"
        w("  %3d  %-46s %-12s  %s" % (c["k"], label[:46], c["state"] or "-", marks(c["k"])))
        for name in acks_at.get(c["k"], []):
            w("       >> ack '%s' went out here" % name)
    w()

    for note in doc["notes"]:
        w("  note: " + note)
    if doc["not_analysed"]:
        w("  NOT ANALYSED: %d state(s) could not be checked or mounted and are left out: %s"
          % (len(doc["not_analysed"]), ", ".join(doc["not_analysed"])))
        w()

    w("  RESULT: " + headline(doc))
    for i, f in enumerate(doc["findings"], 1):
        w()
        w("  %d. %s  -  rule \"%s\"" % (i, f["class"].upper(), f["rule"]))
        for sentence in finding_sentences(f, n):
            w("     " + sentence)
        for line in (f.get("recovery") or "").splitlines()[:2]:
            w("     recovery says: " + line)
        for line in (f.get("detail") or "").splitlines()[:3]:
            w("     check says:    " + line)
        if live_sentence(f):
            w("     live cut:      " + live_sentence(f))
        w("     replay:        blackout replay %s %d" % (out_dir, f["calls"][0]))
    w()
    w("  report      %s" % os.path.join(out_dir, "report.html"))
    w("  also        results.json and junit.xml in the same directory")


def print_cut(doc, result, out=sys.stdout):
    """What one real power cut showed."""
    def w(text=""):
        print(text, file=out)

    n = len(doc["calls"])
    t = result["after_call"]
    w()
    w("Blackout  live power cut on %s" % doc["scenario"]["name"])
    w("  power cut   %s%s" % (cut_range(t, t, n), ", after waiting past the snapshot period"
                               if result["waited_for_timer"] else ""))
    for line in (result["program_output"].strip() or "(nothing)").splitlines():
        w("  program had printed:  " + line)
    w("  then        QEMU was killed, and a fresh QNX 8.0 guest booted on the disk it left")
    if not result["analysed"]:
        w("  NOT ANALYSED: the disk could not be checked or mounted")
        return
    for line in (result["recover"]["output"] or "").splitlines()[:2]:
        w("  recovery says:        " + line)
    for rule in doc["scenario"]["rules"]:
        outcome = result["rules"][rule["name"]]
        w("  %-4s  %s" % ("ok" if outcome["ok"] else "FAIL", rule["name"]))
        for line in outcome["output"].splitlines()[:1]:
            w("        " + line)
    w()
    if result.get("matching_calls"):
        ks = result["matching_calls"]
        names = " and ".join("before the workload" if k == 0 else "after call %d" % k for k in ks)
        same = "the same output from recovery and every check" if result.get("match") == "exact" \
            else "the same verdicts"
        w("  The reconstruction predicted this: %s as the rebuilt state %s." % (same, names))
    else:
        w("  This outcome matches none of the rebuilt states the model allows at this point.")
    w()


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="blackout",
        description="If power is cut at any moment, does a program that stores data on QNX "
                    "come back correct?")
    parser.add_argument("--version", action="version", version="blackout " + __version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="record a scenario on QNX and check every power-cut state")
    p_run.add_argument("scenario", help="scenario file")
    p_run.add_argument("-o", "--out", help="results directory (default: runs/<scenario name>)")
    p_run.add_argument("-j", "--jobs", type=int, default=4, help="guests to run at once (default 4)")

    p_replay = sub.add_parser("replay", help="boot QNX on one recorded state and open a shell")
    p_replay.add_argument("results", help="results directory of an earlier run")
    p_replay.add_argument("state", help="call number k (the disk after call k) or a state id")
    p_replay.add_argument("-c", "--command", help="run this command on the guest instead of "
                                                  "opening an interactive shell")

    p_report = sub.add_parser("report", help="judge a saved run again and rewrite its reports")
    p_report.add_argument("results", help="results directory of an earlier run")

    p_cut = sub.add_parser("cut", help="really cut the power at one call and see what comes back")
    p_cut.add_argument("results", help="results directory of an earlier run")
    p_cut.add_argument("--after", type=int, required=True, metavar="K",
                       help="cut right after call K (0: before the first call)")
    p_cut.add_argument("--wait", action="store_true",
                       help="first leave the guest alone past the snapshot period, so the "
                            "periodic snapshot lands on that point")

    p_compare = sub.add_parser("compare", help="one page showing two saved runs together")
    p_compare.add_argument("first", help="results directory, for example the buggy build's run")
    p_compare.add_argument("second", help="results directory, for example the fixed build's run")
    p_compare.add_argument("-o", "--out", help="HTML file to write (default: beside the first run)")

    p_confirm = sub.add_parser("confirm", help="run a real power cut for every finding that has one")
    p_confirm.add_argument("results", help="results directory of an earlier run")
    p_confirm.add_argument("-j", "--jobs", type=int, default=2, help="cuts to run at once (default 2)")

    args = parser.parse_args(argv)
    try:
        say = lambda s: print("  " + s, file=sys.stderr)  # noqa: E731
        if args.command == "compare":
            print(pipeline.compare(args.first, args.second, args.out))
            return 0
        if args.command == "report":
            doc = pipeline.rereport(args.results)
        elif args.command == "cut":
            doc, result = pipeline.cut(args.results, GuestImage.locate(), args.after, args.wait, say)
            print_cut(doc, result)
            return 0
        elif args.command == "confirm":
            doc = pipeline.confirm(args.results, GuestImage.locate(), args.jobs, say)
        elif args.command == "run":
            scn = scenario.load(args.scenario)
            out_dir = args.out or os.path.join("runs", _slug(scn.name))
            doc = pipeline.run(scn, out_dir, GuestImage.locate(), max(1, args.jobs), say)
        else:
            return pipeline.replay(args.results, args.state, GuestImage.locate(),
                                   command=args.command, say=lambda s: print(s, file=sys.stderr))
        print_summary(doc)
        return exit_status(doc)
    except (scenario.ScenarioError, pipeline.PipelineError, GuestError, FileNotFoundError) as exc:
        print("blackout: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
