"""Words for a verdict: the same sentences in the terminal, the HTML report and JUnit."""
import shlex

from . import model

CLASS_BLURB = {
    model.OWN_SYNC: "The program's own sync makes a rule-breaking state durable. Always reproducible.",
    model.ACKED: "The program acknowledged the operation before the cut. Recovery breaks its durability rule.",
    model.RETRY: "Retrying the request after recovery and rebooting again left the program breaking this rule.",
    model.TIMER: "Only the periodic snapshot can land here. Intermittent in the field.",
    model.BASELINE: "The rule is already broken before the workload starts.",
}


def cut_range(first, last, n):
    """The cuts t = first..last, in words."""
    def one(t):
        return "before the first call" if t == 0 else "after call %d" % t
    if first == last:
        return one(first)
    return "%s through %s" % (one(first), "the end of the run" if last >= n else "after call %d" % last)


def call_range(ks):
    if len(ks) == 1:
        return "call %d" % ks[0]
    if ks == list(range(ks[0], ks[-1] + 1)):
        return "calls %d to %d" % (ks[0], ks[-1])
    return "calls " + ", ".join(map(str, ks))


def call_label(call, mount):
    """A call as shown to the user, with paths relative to the filesystem under test."""
    return "%s %s" % (call["name"], call["detail"].replace(mount.rstrip("/") + "/", ""))


def _between(ks, n):
    """Where the periodic snapshot must land to make one of the states D(ks) durable."""
    after, before = ks[0], ks[-1] + 1
    if before > n:
        return "after call %d" % after
    return "after call %d and before call %d" % (after, before)


def finding_sentences(f, n):
    """Plain sentences saying when a finding happens. f is a finding from results.json."""
    cuts = cut_range(f["first_cut"], f["last_cut"], n)
    ks = f["calls"]
    k = ks[0]
    if f["class"] == model.OWN_SYNC:
        if len(ks) == 1:
            first_line = "The program's own sync at call %d makes this state durable." % k
        else:
            first_line = "The program's own syncs at %s make these states durable." % call_range(ks)
        return [first_line, "A power cut %s can recover this state before a later snapshot." % cuts]
    if f["class"] == model.ACKED:
        operation = f.get("operation_id")
        name = "%s [id=%s]" % (f["ack"], operation) if operation is not None else f["ack"]
        first = "The acknowledgment '%s' went out after call %d." % (name, f["ack_after"])
        if f["certain"]:
            if len(ks) == 1:
                where = ("the disk as it was before the workload" if k == 0
                         else "the state after call %d" % k)
            else:
                where = "the states at %s" % call_range(ks)
            return [first, "A power cut %s can recover %s before a later snapshot. There the rule fails." % (cuts, where)]
        return [first, "If the periodic snapshot last fired %s, a power cut %s can recover a "
                       "state that breaks the rule." % (_between(ks, n), cuts)]
    if f["class"] == model.RETRY:
        if f["certain"]:
            where = ("the disk as it was before the workload" if ks == [0]
                     else "the state after %s" % call_range(ks))
            return ["After recovering %s, retrying the request and rebooting broke this rule." % where,
                    "A power cut %s can reach this state." % cuts]
        return ["After recovering a timer snapshot (%s), retrying the request and rebooting broke this rule."
                % _between(ks, n),
                "A power cut %s can reach this state." % cuts]
    if f["class"] == model.TIMER:
        return ["Only the periodic snapshot can make this state durable: it has to fire %s."
                % _between(ks, n),
                "Then a power cut %s can recover this state before a later snapshot." % cuts]
    return ["The rule already fails on the disk before the workload starts. Check the setup."]


def cut_timing(cut):
    if cut.get("snapshot_after") is not None:
        return ", after waiting for a snapshot at call %d and resuming" % cut["snapshot_after"]
    if cut["waited_for_timer"]:
        return ", after waiting past the snapshot period"
    return ""


def live_sentence(f):
    """What a real power cut showed for a finding, or None if there is nothing to say."""
    live = f.get("live")
    if not live or live["status"] == "not run":
        return None
    where = ("before the first call" if live["after_call"] == 0
             else "right after call %d" % live["after_call"])
    if live.get("snapshot_after") is not None:
        how = ("Blackout paused after call %d, waited for Power-Safe to finish committing, then "
               "resumed the workload and killed the virtual machine %s.") % (live["snapshot_after"], where)
    elif live["waited_for_timer"]:
        how = ("The program was stopped %s and left for longer than the snapshot period, then the "
               "virtual machine was killed.") % where
    else:
        how = "The virtual machine was killed %s." % where
    if live["status"] == "confirmed":
        kind = "Recovery and check output matched" if live.get("match") == "exact" else "Only rule verdicts matched"
        n = live.get("compatible_images", 1)
        return ("Confirmed by a real power cut. %s %s %d reconstructed image%s. "
                "Disk bytes were not compared." % (how, kind, n, "" if n == 1 else "s"))
    if live["status"] == "other state":
        return ("A real power cut was tried. %s The outcome matched a candidate after call %d, "
                "which the model also allows there." % (how, live["matching_calls"][0]))
    if live["status"] == "not analysed":
        return "A real power cut was tried. %s The disk it left could not be analysed." % how
    if live["status"] == "ack missing":
        return "The live rerun did not emit this acknowledgment before the cut. The finding remains unconfirmed."
    return ("A real power cut was tried. %s The guest reported an outcome the model did not "
            "predict for that point." % how)


def ack_label(event):
    return "%s [id=%s]" % (event["name"], event["id"]) if "id" in event else event["name"]


def replay_command(out_dir, call):
    return shlex.join(["./bin/blackout", "replay", out_dir, str(call)])


def problems(doc):
    """The findings grouped by what went wrong: the rule that is broken and what its check said.

    One mistake in a program usually shows up as several findings, because the program's own
    syncs and the gaps between them alternate along the run and each stretch is a finding of
    its own. A group lists its findings by their position in doc["findings"]."""
    groups, where = [], {}
    for i, f in enumerate(doc["findings"]):
        message = (f.get("detail") or "").strip().splitlines()[0] if (f.get("detail") or "").strip() else ""
        key = (f["rule"], message)
        if key not in where:
            where[key] = len(groups)
            groups.append({"rule": f["rule"], "message": message, "findings": [], "classes": {},
                           "confirmed": 0})
        group = groups[where[key]]
        group["findings"].append(i)
        group["classes"][f["class"]] = group["classes"].get(f["class"], 0) + 1
        if (f.get("live") or {}).get("status") == "confirmed":
            group["confirmed"] += 1
    return groups


def problem_counts(group):
    """"18 own-sync gap, 19 timer gap; 37 confirmed by a real power cut"."""
    order = ["own-sync gap", "acknowledged but not durable", "timer gap"]
    names = [c for c in order if c in group["classes"]] + sorted(c for c in group["classes"] if c not in order)
    text = ", ".join("%d %s" % (group["classes"][c], c) for c in names)
    if group["confirmed"]:
        text += "; %d confirmed by a real power cut" % group["confirmed"]
    return text


def headline(doc):
    count = len(doc["findings"]) + sum(len(cut["violations"]) for cut in doc.get("recovery_cuts", []))
    incomplete = doc.get("incomplete") or []
    not_analysed = doc.get("not_analysed") or []
    if count:
        base = "%d finding%s: a power cut can leave this program in a state that breaks its rules." \
            % (count, "" if count == 1 else "s")
        if incomplete or not_analysed:
            return base + " (Coverage is incomplete; see notes.)"
        return base
    if not_analysed and incomplete:
        return ("Incomplete run: %d state(s) could not be analysed and %d check issue(s) occurred."
                % (len(not_analysed), len(incomplete)))
    if not_analysed:
        return "No findings on the states that could be analysed; %d could not." % len(not_analysed)
    if incomplete:
        return "Incomplete run: %s" % incomplete[0]
    return "No findings. All applicable checks passed on the states modeled for this trace."


def cell_statuses(doc):
    """For each rule, the status of every position 0..N on the timeline.

    ok         the rule holds on D(k)
    certain    broken, and the program's own sync (or the initial state) makes it durable
    timer      broken, reachable only if the periodic snapshot lands after call k
    na         the rule does not apply to this state (its ack had not gone out)
    hold       no snapshot can land after call k: the program was holding snapshots off
    unknown    the state could not be analysed
    """
    n = len(doc["calls"])
    states = [doc["initial_state"]] + [c["state"] for c in doc["calls"]]
    missing = {entry["call"] for entry in doc.get("missing_snapshots", [])}
    broken = {}
    for f in doc["findings"]:
        for k in f["calls"]:
            key = (f["rule"], k)
            if broken.get(key) != "certain":
                broken[key] = "certain" if f["certain"] else "timer"
    table = {}
    for rule in doc["scenario"]["rules"]:
        start = rule.get("applies_from", 0)
        row = []
        for k in range(n + 1):
            sid = states[k]
            if sid is None:
                row.append("hold" if k and doc["calls"][k - 1].get("under_hold")
                           and k not in missing else "unknown")
            elif not doc["states"][sid]["analysed"]:
                row.append("unknown")
            elif start is None or k < start:
                row.append("na")
            else:
                row.append(broken.get((rule["name"], k), "ok"))
        table[rule["name"]] = row
    return table
