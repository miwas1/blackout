"""Command line: blackout run, replay, report, cut, confirm, compare, doctor.

Exit status: 0 no findings, 1 findings, 2 the run itself failed (bad scenario, missing
prerequisite, guest trouble), 3 no findings but incomplete or some disk states could not
be analysed, 130 interrupted by user.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

from . import __version__, guest, pipeline, scenario, wlog
from .explain import (ack_label, call_label, cell_statuses, cut_range, cut_timing, finding_sentences,
                      headline, live_sentence, problem_counts, problems, replay_command)
from .guest import GuestError, GuestImage

MARK = {"ok": "ok", "certain": "FAIL", "timer": "FAIL", "na": "-", "unknown": "?"}


def _slug(name):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip(".-") or "scenario"


def _default_output(name):
    os.makedirs("runs", exist_ok=True)
    base = os.path.join("runs", _slug(name))
    try:
        os.mkdir(base)
    except FileExistsError:
        return tempfile.mkdtemp(prefix=_slug(name) + "-", dir="runs")
    return base


def exit_status(doc):
    """0 clean, 1 confirmed findings, 3 no findings but incomplete or unanalysed."""
    if doc["findings"] or any(cut["violations"] for cut in doc.get("recovery_cuts", [])):
        return 1
    return 3 if (doc["not_analysed"] or doc.get("incomplete")) else 0


def print_summary(doc, out=None, verbose=False):
    out = out or sys.stdout
    def w(text=""):
        print(text, file=out)

    scn, calls, n = doc["scenario"], doc["calls"], len(doc["calls"])
    rules = scn["rules"]
    out_dir = doc["results_dir"]

    w()
    w("Blackout  %s" % scn["name"])
    w("  " + headline(doc))
    count = len(doc["acks"])
    w("  %d calls, %d distinct disk states, %d acknowledgment%s"
      % (n, len(doc["states"]), count, "" if count == 1 else "s"))
    w("  Report %s" % os.path.join(out_dir, "report.html"))
    w()
    if verbose:
        _print_timeline(doc, rules, w)
    incomplete = doc.get("incomplete") or []
    for note in doc["notes"]:
        if note not in incomplete:
            w("  " + note)
    for reason in incomplete:
        w("  Incomplete — " + reason)
    if doc["not_analysed"]:
        w("  States requiring investigation — %s" % ", ".join(doc["not_analysed"]))
    groups = problems(doc)
    grouped = len(groups) < len(doc["findings"])
    if grouped:
        w("  %d distinct problem%s behind the %d findings:"
          % (len(groups), "" if len(groups) == 1 else "s", len(doc["findings"])))
    shown = groups if verbose else groups[:5]
    for number, group in enumerate(shown, 1):
        # One block for each thing that went wrong, told through the first finding that shows it.
        f = doc["findings"][group["findings"][0]]
        w()
        if len(group["findings"]) > 1:
            w("  Problem %d · %s" % (number, group["rule"]))
            if group["message"]:
                w("    " + group["message"])
            w("    %d findings: %s" % (len(group["findings"]), problem_counts(group)))
            w("    First: %s." % f["class"])
        else:
            w("  %s · %s" % (f["class"].capitalize(), f["rule"]))
            if f.get("detail"):
                w("    " + f["detail"].splitlines()[0])
        for sentence in finding_sentences(f, n):
            w("    " + sentence)
        if live_sentence(f):
            w("    " + live_sentence(f))
        w("    " + replay_command(out_dir, f["calls"][0]))
    if len(shown) < len(groups) or grouped:
        w()
        w("  See the report for all %d findings." % len(doc["findings"]))


def _print_timeline(doc, rules, w):
    scn, calls = doc["scenario"], doc["calls"]
    cells = cell_statuses(doc)
    for i, r in enumerate(rules, 1):
        w("  [%d] %s" % (i, r["name"]))

    def marks(k):
        if cells[rules[0]["name"]][k] == "hold":
            return "no snapshot can land here (under a hold)"
        return "  ".join("%-4s" % MARK[cells[r["name"]][k]] for r in rules)

    acks_at = {}
    for a in doc["acks"]:
        acks_at.setdefault(a["after_call"], []).append(ack_label(a))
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

def print_cut(doc, result, out=sys.stdout):
    """What one real power cut showed."""
    def w(text=""):
        print(text, file=out)

    n = len(doc["calls"])
    t = result["after_call"]
    w()
    w("Blackout  live power cut on %s" % doc["scenario"]["name"])
    w("  power cut   %s%s" % (cut_range(t, t, n), cut_timing(result)))
    for line in (result["program_output"].strip() or "(nothing)").splitlines():
        w("  program had printed:  " + line)
    w("  then        QEMU was killed, and a fresh QNX 8.0 guest booted on the disk it left")
    if not result["analysed"]:
        w("  NOT ANALYSED: the disk could not be checked or mounted")
        return 3
    for line in (result["recover"]["output"] or "").splitlines()[:2]:
        w("  recovery says:        " + line)
    scn = pipeline.scenario_of(doc, doc["results_dir"])
    rules = pipeline.applicable_rules(scn, result.get("acks", []), t)
    failed = False
    for rule in rules:
        outcome = result["rules"][rule.name]
        failed |= not outcome["ok"]
        w("  %-4s  %s" % ("ok" if outcome["ok"] else "FAIL", rule.name))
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
    if result["ack_differences"]:
        w("  Acknowledgments differed · " + ", ".join(result["ack_differences"]))
    w()
    return 1 if failed else (0 if result["matching_calls"] and not result["ack_differences"] else 3)


def print_doctor(res, as_json=False, out=None):
    out = out or sys.stdout
    if as_json:
        print(json.dumps(res, indent=2), file=out)
        return
    for item in res["checks"]:
        tag = "PASS" if item["ok"] else ("WARN" if item.get("optional") else "FAIL")
        print("%-4s  %-14s %s" % (tag, item["name"], item["detail"]), file=out)
        if not item["ok"] and item.get("fix"):
            print("      fix: %s" % item["fix"], file=out)
    print("Environment ready." if res["ok"] else "Environment not ready.", file=out)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="blackout",
        description="If power is cut at any moment, does a program that stores data on QNX "
                    "come back correct?")
    parser.add_argument("--version", action="version", version="blackout " + __version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_doctor = sub.add_parser("doctor", help="check QNX SDP, qcc, QEMU, KVM and local build prerequisites")
    p_doctor.add_argument("--json", action="store_true", help="output check results as JSON")

    p_run = sub.add_parser("run", help="record a scenario on QNX and check every power-cut state")
    p_run.add_argument("scenario", help="scenario file")
    p_run.add_argument("-o", "--out", help="results directory (default: runs/<scenario name>)")
    p_run.add_argument("-j", "--jobs", type=int, default=4, help="guests to run at once (default 4)")
    p_run.add_argument("--confirm", action="store_true", help="also run the live cuts for findings")

    p_replay = sub.add_parser("replay", help="boot QNX on one recorded state and open a shell")
    p_replay.add_argument("results", help="results directory of an earlier run")
    p_replay.add_argument("state", help="call number, state ID, or recovery trial ID")
    p_replay.add_argument("-c", "--command", help="run this command on the guest instead of "
                                                  "opening an interactive shell")

    p_report = sub.add_parser("report", help="judge a saved run again and rewrite its reports")
    p_report.add_argument("results", help="results directory of an earlier run")

    p_cut = sub.add_parser("cut", help="really cut the power at one call and see what comes back")
    p_cut.add_argument("results", help="results directory of an earlier run")
    p_cut.add_argument("--after", type=int, required=True, metavar="K",
                       help="cut right after call K (0: before the first call)")
    cut_timing_options = p_cut.add_mutually_exclusive_group()
    cut_timing_options.add_argument("--wait", action="store_true",
                                    help="wait past the snapshot period at the cut boundary")
    cut_timing_options.add_argument("--snapshot-after", type=int, metavar="S",
                                    help="pause after the earlier call S until Power-Safe commits, then resume")

    p_compare = sub.add_parser("compare", help="one page showing two saved runs together")
    p_compare.add_argument("first", help="results directory, for example the buggy build's run")
    p_compare.add_argument("second", help="results directory, for example the fixed build's run")
    p_compare.add_argument("-o", "--out", help="HTML file to write (default: beside the first run)")

    p_confirm = sub.add_parser("confirm", help="run a real power cut for every finding that has one")
    p_confirm.add_argument("results", help="results directory of an earlier run")
    p_confirm.add_argument("-j", "--jobs", type=int, default=2, help="cuts to run at once (default 2)")
    for subparser in (p_run, p_report, p_confirm):
        subparser.add_argument("-v", "--verbose", action="store_true", help="print the full timeline")

    p_gate = sub.add_parser("gate", help="check a candidate run for new findings or lost evidence")
    p_gate.add_argument("baseline", help="saved baseline run")
    p_gate.add_argument("candidate", help="saved candidate run")

    p_recovery = sub.add_parser("recovery-cut", help="trace recovery or cut power during it")
    p_recovery.add_argument("results", help="saved run")
    p_recovery.add_argument("state", type=int, help="workload call whose disk state starts recovery")
    p_recovery.add_argument("--after", type=int, metavar="K", help="cut after recovery call K (omit to list calls)")
    p_recovery.add_argument("--workload-cut", type=int, metavar="T",
                            help="workload cut that led to the state (defaults to the state call)")
    p_recovery.add_argument("--wait", action="store_true", help="wait for the timer before cutting power")

    args = parser.parse_args(argv)
    if args.command == "recovery-cut" and args.wait and args.after is None:
        p_recovery.error("--wait requires --after")
    try:
        say = lambda s: print("  " + s, file=sys.stderr)  # noqa: E731
        if args.command == "doctor":
            res = pipeline.doctor()
            print_doctor(res, as_json=args.json)
            return 0 if res["ok"] else 2
        if args.command == "compare":
            print(pipeline.compare(args.first, args.second, args.out))
            return 0
        if args.command == "gate":
            docs = []
            for path in (args.baseline, args.candidate):
                with open(os.path.join(path, "results.json")) as f:
                    docs.append(pipeline.judge_doc(json.load(f)))
            status, lines = pipeline.check_regression(*docs)
            print("\n".join(lines))
            return status
        if args.command == "recovery-cut":
            with pipeline.edit_run(args.results):
                doc, result = pipeline.recovery_cut(args.results, GuestImage.locate(), args.state,
                                                    args.after, args.workload_cut, args.wait, say)
            if args.after is None:
                print("Recovery calls for workload state %d" % args.state)
                for call in result.calls:
                    print("  %d  %s %s" % (call.k, call.name, call.detail))
                if not result.calls:
                    print("  No file-changing calls were recorded.")
                return 0
            print("Recovery cut after call %d · %s" % (args.after, result["trial"]))
            for name, outcome in result["rules"].items():
                print("  %s  %s" % ("PASS" if outcome["ok"] else "FAIL", name))
            if not result["analysed"]:
                print("  " + result["unanalysed_reason"])
            print("  " + replay_command(args.results, result["trial"]))
            print("  Report " + os.path.join(args.results, "report.html"))
            return 3 if not result["analysed"] else int(bool(result["violations"]))
        if args.command == "report":
            with pipeline.edit_run(args.results):
                doc = pipeline.rereport(args.results)
        elif args.command == "cut":
            with pipeline.edit_run(args.results):
                doc, result = pipeline.cut(args.results, GuestImage.locate(), args.after, args.wait, say,
                                           snapshot_after=args.snapshot_after)
            return print_cut(doc, result)
        elif args.command == "confirm":
            with pipeline.edit_run(args.results):
                doc = pipeline.confirm(args.results, GuestImage.locate(), args.jobs, say)
        elif args.command == "run":
            scn = scenario.load(args.scenario)
            image = GuestImage.locate()
            out_dir = args.out or _default_output(scn.name)
            doc = pipeline.run(scn, out_dir, image, max(1, args.jobs), say)
            if args.confirm and doc["findings"]:
                with pipeline.edit_run(out_dir):
                    doc = pipeline.confirm(out_dir, image, min(2, max(1, args.jobs)), say)
        else:
            return pipeline.replay(args.results, args.state, GuestImage.locate(),
                                   command=args.command, say=lambda s: print(s, file=sys.stderr))
        print_summary(doc, verbose=args.verbose)
        return exit_status(doc)
    except KeyboardInterrupt:
        guest._kill_leftovers()
        print("\nblackout: interrupted", file=sys.stderr)
        return 130
    except (scenario.ScenarioError, pipeline.PipelineError, GuestError, wlog.LogError,
            OSError, ValueError, subprocess.SubprocessError) as exc:
        print("blackout: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
