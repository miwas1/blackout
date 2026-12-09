"""Words for a verdict: the same sentences in the terminal, the HTML report and JUnit."""
from . import model

CLASS_BLURB = {
    model.OWN_SYNC: "The program's own sync makes a rule-breaking state durable. Always reproducible.",
    model.ACKED: "The program said it was done, and a power cut can still come back without it.",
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
    k = f["calls"][0]
    if f["class"] == model.OWN_SYNC:
        return ["The program's own sync at call %d makes this state durable." % k,
                "A power cut %s comes back to it." % cuts]
    if f["class"] == model.ACKED:
        first = "The ack '%s' went out after call %d." % (f["ack"], f["ack_after"])
        if f["certain"]:
            where = ("the disk as it was before the workload" if k == 0
                     else "the state after call %d" % k)
            return [first, "A power cut %s comes back to %s, which lacks it." % (cuts, where)]
        return [first, "If the periodic snapshot last fired %s, a power cut %s comes back to a "
                       "state that lacks it." % (_between(f["calls"], n), cuts)]
    if f["class"] == model.TIMER:
        return ["Only the periodic snapshot can make this state durable: it has to fire %s."
                % _between(f["calls"], n),
                "Then a power cut %s comes back to it." % cuts]
    return ["The rule already fails on the disk before the workload starts. Check the setup."]


def live_sentence(f):
    """What a real power cut showed for a finding, or None if there is nothing to say."""
    live = f.get("live")
    if not live or live["status"] == "not run":
        return None
    where = ("before the first call" if live["after_call"] == 0
             else "right after call %d" % live["after_call"])
    how = ("The program was stopped %s and left for longer than the snapshot period, then the "
           "virtual machine was killed." if live["waited_for_timer"]
           else "The virtual machine was killed %s.") % where
    if live["status"] == "confirmed":
        return "Confirmed by a real power cut. %s A fresh QNX guest came back to this state." % how
    if live["status"] == "other state":
        return ("A real power cut was tried. %s The guest came back to the state after call %d, "
                "which the model also allows there." % (how, live["matching_calls"][0]))
    if live["status"] == "not analysed":
        return "A real power cut was tried. %s The disk it left could not be analysed." % how
    return ("A real power cut was tried. %s The guest came back to a state the model did not "
            "predict for that point." % how)


def headline(doc):
    count = len(doc["findings"])
    if count:
        return "%d finding%s: a power cut can leave this program in a state that breaks its rules." \
            % (count, "" if count == 1 else "s")
    if doc["not_analysed"]:
        return "No findings on the states that could be analysed; %d could not." % len(doc["not_analysed"])
    return "No findings. Every rule holds on every disk a power cut can leave in this run."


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
                row.append("hold")
            elif not doc["states"][sid]["analysed"]:
                row.append("unknown")
            elif start is None or k < start:
                row.append("na")
            else:
                row.append(broken.get((rule["name"], k), "ok"))
        table[rule["name"]] = row
    return table
