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
from bisect import bisect_right

OWN_SYNC = "own-sync gap"
ACKED = "acknowledged but not durable"
TIMER = "timer gap"
BASELINE = "broken before the workload"
RETRY = "retry failed"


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
    operation_id: str = None
    rule_template: str = None

    def to_json(self):
        return dict(self.__dict__, **{"class": self.cls})


@dataclass
class Verdict:
    findings: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    incomplete: list = field(default_factory=list)  # reasons the run cannot be declared clean
    pairs_checked: int = 0      # reachable (k, t) pairs that had an analysed state
    pairs_unanalysed: int = 0


class Model:
    def __init__(self, n_calls, sync_points):
        self.n = n_calls
        self.sync_points = sorted(k for k in set(sync_points) if 1 <= k <= n_calls)

    def last_sync(self, t):
        """s(t): the last own sync at or before call t, or 0."""
        idx = bisect_right(self.sync_points, t)
        return self.sync_points[idx - 1] if idx else 0

    def next_sync(self, k):
        """The first own sync after call k, or N+1 when there is none."""
        idx = bisect_right(self.sync_points, k)
        return self.sync_points[idx] if idx < len(self.sync_points) else self.n + 1

    def is_sync(self, k):
        return self.last_sync(k) == k

    def cuts_recovering_to(self, k):
        """(first, last) t such that a cut after call t can recover to D(k)."""
        return k, self.next_sync(k) - 1

    def reachable_pairs(self):
        for t in range(self.n + 1):
            for k in range(self.last_sync(t), t + 1):
                yield k, t


def ack_key(name, operation_id=None):
    return name if operation_id is None else (name, operation_id)


def judge(n_calls, states, sync_points, acks, rules, results, workload_status=0, retry_rules=None,
          retry_statuses=None, missing_snapshots=()):
    """Apply the model.

    states           list of N+1 entries; states[k] is the id of D(k), or None when no
                     snapshot could exist after call k (the call was made under a hold)
    sync_points      the k that were the program's own fsync or fdatasync
    acks             {ack name: t}, the ack text was written after call t
    rules            objects with .name and .after_ack
    results          {state id: {"analysed": bool, "rules": {rule name: {"ok": bool, "output": str}}}}
    workload_status  exit status of the recorded workload (non-zero marks the run incomplete)
    retry_rules      optional rules evaluated on each state after recovery + retry + cold reboot
    """
    model = Model(n_calls, sync_points)
    verdict = Verdict()

    if workload_status not in (0, None):
        msg = ("the workload exited with status %d (a failing workload cannot produce a passing verdict)"
               % workload_status)
        verdict.notes.append(msg)
        verdict.incomplete.append(msg)

    def analysed(k):
        return states[k] is not None and results.get(states[k], {}).get("analysed", False)

    for k, sid in enumerate(states):
        if sid is None and k not in missing_snapshots:
            continue
        first, last = model.cuts_recovering_to(k)
        if analysed(k):
            verdict.pairs_checked += last - first + 1
        else:
            verdict.pairs_unanalysed += last - first + 1

    open_findings = {}  # (class, rule, certain) -> the finding that call k-1 extended

    def add(cls, rule, k, first_cut, last_cut, certain, ack=None, ack_after=None,
            outcome=None, recovery=None):
        if outcome is None:
            outcome = results[states[k]]["rules"][rule.name]
        if recovery is None:
            recovery = results[states[k]].get("recover", {}).get("output", "")
        key = (cls, rule.name, certain)
        f = open_findings.get(key)
        if f is None or f.calls[-1] != k - 1:
            # Consecutive calls that break the same rule in the same way are one finding.
            f = open_findings[key] = Finding(
                cls, rule.name, states[k], [], first_cut, last_cut, certain, ack, ack_after,
                outcome.get("output", ""), recovery)
            f.operation_id = rule.operation_id
            f.rule_template = rule.template
            verdict.findings.append(f)
        f.calls.append(k)
        if states[k] not in f.states:
            f.states.append(states[k])
        f.first_cut = min(f.first_cut, first_cut)
        f.last_cut = max(f.last_cut, last_cut)

    missing_rule_status = []

    def broken(rule, k):
        if not analysed(k):
            return False
        sid = states[k]
        outcome = results[sid]["rules"].get(rule.name)
        if outcome is None or ("status" in outcome and outcome["status"] is None):
            entry = (rule.name, sid)
            if entry not in missing_rule_status:
                missing_rule_status.append(entry)
            return False
        return not outcome["ok"]

    for rule in rules:
        if rule.after_ack:
            key = ack_key(rule.after_ack, rule.operation_id)
            if key not in acks:
                msg = ("rule %r was not checked: the ack %r never appeared in the "
                       "program's output" % (rule.name, rule.after_ack))
                verdict.notes.append(msg)
                verdict.incomplete.append(msg)
                continue
            t_ack = acks[key]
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

    for rule_name, sid in missing_rule_status:
        msg = "rule %r did not produce an exit status on state %s" % (rule_name, sid)
        verdict.notes.append(msg)
        verdict.incomplete.append(msg)

    if retry_rules:
        unanalysed_retry = {}
        for k in range(n_calls + 1):
            if not analysed(k):
                continue
            sid = states[k]
            retry_res = results[sid].get("retry")
            if not retry_res:
                unanalysed_retry[sid] = "retry or reboot did not finish"
                continue
            status = retry_res.get("retry_command", {}).get("status")
            if retry_statuses is not None and status not in retry_statuses:
                unanalysed_retry[sid] = "retry command exited with status %s (expected %s)" % (
                    status, ", ".join(map(str, retry_statuses)))
                continue
            if not retry_res.get("analysed", False):
                unanalysed_retry[sid] = retry_res.get("unanalysed_reason", "retry or reboot did not finish")
                continue
            for rule in retry_rules:
                outcome = retry_res.get("rules", {}).get(rule.name)
                if outcome is None or outcome.get("status") is None:
                    unanalysed_retry[sid] = "a retry rule did not finish"
                elif not outcome["ok"]:
                    first, last = model.cuts_recovering_to(k)
                    add(RETRY, rule, k, first, last, model.is_sync(k), outcome=outcome,
                        recovery=retry_res.get("recover", {}).get("output", ""))
        if unanalysed_retry:
            msg = ("retry check could not be analysed on %d state(s): %s"
                   % (len(unanalysed_retry), ", ".join("%s (%s)" % (sid, reason)
                                                      for sid, reason in sorted(unanalysed_retry.items()))))
            verdict.notes.append(msg)
            verdict.incomplete.append(msg)

    order = {BASELINE: 0, OWN_SYNC: 1, ACKED: 2, RETRY: 3, TIMER: 4}
    verdict.findings.sort(key=lambda f: (order[f.cls], not f.certain, f.calls[0], f.rule))
    return verdict
