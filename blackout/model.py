"""The power-cut model for a program on QNX's Power-Safe filesystem. Pure logic.

After a power cut an fs-qnx6 filesystem comes back as its last stable snapshot. A snapshot
is taken when the program calls fsync or fdatasync on a file in it, and from a periodic
timer that can fire between any two calls.

Number the run's file-changing calls 1..N. D(k) is the disk with calls 1..k durable and
nothing after; D(0) is the disk before the first call.

  * s(t) is the last call at or before t that was the program's own sync (0 if none).
  * A cut after call t recovers to D(k) for some k with s(t) <= k <= t.
  * D(s(t)) is what the cut recovers to when the timer has not fired since that sync.
    Any later k needs the timer to have fired after call k and before call k+1.
  * No snapshot can be taken while the program holds snapshots off, so a call made under
    a hold has no D(k) unless the hold is released before the next call.
  * An ack that the program wrote after call t has already reached the outside world for
    every cut after t.

Findings come in three classes:

  own-sync gap                  the program's own sync made a rule-breaking state durable
  acknowledged but not durable  an ack went out, and a state a later cut can recover to
                                lacks what the ack promised
  timer gap                     only the periodic snapshot can make the state durable
"""
from dataclasses import dataclass, field

OWN_SYNC = "own-sync gap"
ACKED = "acknowledged but not durable"
TIMER = "timer gap"
BASELINE = "broken before the workload"


@dataclass
class Finding:
    cls: str
    rule: str
    state: str            # id of the first rebuilt disk state that breaks the rule
    calls: list           # consecutive k whose D(k) breaks the rule in this way
    first_cut: int        # the cuts that can recover to it: after call first_cut ...
    last_cut: int         # ... up to after call last_cut
    certain: bool         # True: no help from the timer is needed
    ack: str = None
    ack_after: int = None
    detail: str = ""      # what the rule's check command printed
    recovery: str = ""    # what the program's recovery command printed on that state
    states: list = field(default_factory=list)  # every distinct state among those calls

    def to_json(self):
        return dict(self.__dict__, **{"class": self.cls})


@dataclass
class Verdict:
    findings: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    pairs_checked: int = 0      # reachable (k, t) pairs that had an analysed state
    pairs_unanalysed: int = 0


class Model:
    def __init__(self, n_calls, sync_points):
        self.n = n_calls
        self.sync_points = sorted(k for k in set(sync_points) if 1 <= k <= n_calls)

    def last_sync(self, t):
        """s(t): the last own sync at or before call t, or 0."""
        best = 0
        for k in self.sync_points:
            if k <= t:
                best = k
        return best

    def next_sync(self, k):
        """The first own sync after call k, or N+1 when there is none."""
        for j in self.sync_points:
            if j > k:
                return j
        return self.n + 1

    def is_sync(self, k):
        return k == 0 or k in self.sync_points

    def cuts_recovering_to(self, k):
        """(first, last) t such that a cut after call t can recover to D(k)."""
        return k, self.next_sync(k) - 1

    def reachable_pairs(self):
        for t in range(self.n + 1):
            for k in range(self.last_sync(t), t + 1):
                yield k, t


def judge(n_calls, states, sync_points, acks, rules, results):
    """Apply the model.

    states       list of N+1 entries; states[k] is the id of D(k), or None when no
                 snapshot could exist after call k (the call was made under a hold)
    sync_points  the k that were the program's own fsync or fdatasync
    acks         {ack name: t}, the ack text was written after call t
    rules        objects with .name and .after_ack
    results      {state id: {"analysed": bool, "rules": {rule name: {"ok": bool, "output": str}}}}
    """
    model = Model(n_calls, sync_points)
    verdict = Verdict()

    def analysed(k):
        return states[k] is not None and results.get(states[k], {}).get("analysed", False)

    for k, _t in model.reachable_pairs():
        if states[k] is None:
            continue
        if analysed(k):
            verdict.pairs_checked += 1
        else:
            verdict.pairs_unanalysed += 1

    open_findings = {}  # (class, rule, certain) -> the finding that call k-1 extended

    def add(cls, rule, k, first_cut, last_cut, certain, ack=None, ack_after=None):
        outcome = results[states[k]]["rules"][rule.name]
        key = (cls, rule.name, certain)
        f = open_findings.get(key)
        if f is None or f.calls[-1] != k - 1:
            # Consecutive calls that break the same rule in the same way are one finding.
            f = open_findings[key] = Finding(
                cls, rule.name, states[k], [], first_cut, last_cut, certain, ack, ack_after,
                outcome.get("output", ""), results[states[k]].get("recover", {}).get("output", ""))
            verdict.findings.append(f)
        f.calls.append(k)
        if states[k] not in f.states:
            f.states.append(states[k])
        f.first_cut = min(f.first_cut, first_cut)
        f.last_cut = max(f.last_cut, last_cut)

    def broken(rule, k):
        return analysed(k) and not results[states[k]]["rules"][rule.name]["ok"]

    for rule in rules:
        if rule.after_ack:
            if rule.after_ack not in acks:
                verdict.notes.append("rule %r was not checked: the ack %r never appeared in the "
                                     "program's output" % (rule.name, rule.after_ack))
                continue
            t_ack = acks[rule.after_ack]
            for k in range(model.last_sync(t_ack), n_calls + 1):
                if broken(rule, k):
                    first, last = model.cuts_recovering_to(k)
                    add(ACKED, rule, k, max(first, t_ack), last, model.is_sync(k),
                        rule.after_ack, t_ack)
        else:
            for k in range(n_calls + 1):
                if broken(rule, k):
                    first, last = model.cuts_recovering_to(k)
                    if k == 0:
                        add(BASELINE, rule, k, first, last, True)
                    elif model.is_sync(k):
                        add(OWN_SYNC, rule, k, first, last, True)
                    else:
                        add(TIMER, rule, k, first, last, False)

    order = {BASELINE: 0, OWN_SYNC: 1, ACKED: 2, TIMER: 3}
    verdict.findings.sort(key=lambda f: (order[f.cls], not f.certain, f.calls[0], f.rule))
    return verdict
