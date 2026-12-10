"""Linux-only unit tests of pure host logic (the power-cut model). They do not touch QNX.

The verdicts Blackout reports about a program always come from real QNX guests; these
tests only check that the model in blackout/model.py classifies given results correctly.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from blackout import model  # noqa: E402
from blackout.scenario import Rule  # noqa: E402

CONSISTENT = Rule("consistent", "check-consistent")
ACKED = Rule("acked data survives", "check-acked", after_ack="ok")


def results(table):
    """{state: (consistent ok, acked ok)} -> the structure judge() expects."""
    return {sid: {"analysed": True,
                  "recover": {"output": ""},
                  "rules": {"consistent": {"ok": a, "output": "c"},
                            "acked data survives": {"ok": b, "output": "a"}}}
            for sid, (a, b) in table.items()}


class Timeline(unittest.TestCase):
    def test_last_and_next_sync(self):
        m = model.Model(5, [2, 5])
        self.assertEqual([m.last_sync(t) for t in range(6)], [0, 0, 2, 2, 2, 5])
        self.assertEqual([m.next_sync(k) for k in range(6)], [2, 2, 5, 5, 5, 6])

    def test_cuts_recovering_to(self):
        m = model.Model(5, [2, 5])
        self.assertEqual(m.cuts_recovering_to(0), (0, 1))
        self.assertEqual(m.cuts_recovering_to(2), (2, 4))
        self.assertEqual(m.cuts_recovering_to(3), (3, 4))
        self.assertEqual(m.cuts_recovering_to(5), (5, 5))

    def test_reachable_pairs(self):
        m = model.Model(3, [2])
        self.assertEqual(list(m.reachable_pairs()),
                         [(0, 0), (0, 1), (1, 1), (2, 2), (2, 3), (3, 3)])

    def test_no_calls(self):
        m = model.Model(0, [])
        self.assertEqual(list(m.reachable_pairs()), [(0, 0)])


class Judge(unittest.TestCase):
    def test_three_classes(self):
        # write token, fsync token, truncate balance, write balance, ACK, fsync balance
        states = ["s0", "s1", "s1", "s3", "s4", "s4"]
        res = results({"s0": (True, False), "s1": (False, False), "s3": (False, False),
                       "s4": (True, True)})
        v = model.judge(5, states, [2, 5], {"ok": 4}, [CONSISTENT, ACKED], res)
        got = sorted((f.cls, f.rule, tuple(f.calls), f.certain) for f in v.findings)
        self.assertEqual(got, sorted([
            (model.OWN_SYNC, "consistent", (2,), True),
            (model.TIMER, "consistent", (1,), False),
            (model.TIMER, "consistent", (3,), False),
            (model.ACKED, "acked data survives", (2,), True),
            (model.ACKED, "acked data survives", (3,), False),
        ]))
        own = next(f for f in v.findings if f.cls == model.OWN_SYNC)
        self.assertEqual((own.first_cut, own.last_cut), (2, 4))
        certain_ack = next(f for f in v.findings if f.cls == model.ACKED and f.certain)
        self.assertEqual((certain_ack.first_cut, certain_ack.last_cut), (4, 4))
        self.assertEqual(v.pairs_checked, 10)

    def test_ack_rule_ignores_states_before_the_ack(self):
        # The acked rule fails on the initial state, which is before the ack: no finding.
        states = ["s0", "s1", "s1", "s2"]
        res = results({"s0": (True, False), "s1": (True, True), "s2": (True, True)})
        v = model.judge(3, states, [2], {"ok": 2}, [CONSISTENT, ACKED], res)
        self.assertEqual(v.findings, [])

    def test_ack_before_any_sync_reaches_back_to_the_start(self):
        states = ["s0", "s1"]
        res = results({"s0": (True, False), "s1": (True, True)})
        v = model.judge(1, states, [], {"ok": 1}, [ACKED], res)
        self.assertEqual([(f.cls, f.calls, f.certain) for f in v.findings],
                         [(model.ACKED, [0], True)])

    def test_missing_ack_is_a_note_not_a_finding(self):
        states = ["s0", "s1"]
        res = results({"s0": (True, False), "s1": (True, False)})
        v = model.judge(1, states, [], {}, [ACKED], res)
        self.assertEqual(v.findings, [])
        self.assertEqual(len(v.notes), 1)
        self.assertEqual(len(v.incomplete), 1)

    def test_failed_workload_marks_run_incomplete(self):
        states = ["s0"]
        res = results({"s0": (True, True)})
        v = model.judge(0, states, [], {}, [CONSISTENT], res, workload_status=2)
        self.assertEqual(v.findings, [])
        self.assertTrue(any("exited with status 2" in s for s in v.incomplete))

    def test_missing_rule_status_is_not_a_confirmed_finding(self):
        states = ["s0"]
        res = {"s0": {"analysed": True, "recover": {"output": ""},
                      "rules": {"consistent": {"ok": False, "status": None, "output": ""}}}}
        v = model.judge(0, states, [], {}, [CONSISTENT], res)
        self.assertEqual(v.findings, [])
        self.assertEqual(len(v.incomplete), 1)
        self.assertIn("did not produce an exit status", v.incomplete[0])

    def test_retry_rules_pass_and_fail(self):
        retry_rule = Rule("credited once after retry", "meterctl verify")
        states = ["s0", "s1"]
        res = results({"s0": (True, False), "s1": (True, True)})
        res["s0"]["retry"] = {"analysed": True, "recover": {"output": "ok"},
                              "rules": {"credited once after retry": {"ok": True, "status": 0, "output": "OK"}}}
        res["s1"]["retry"] = {"analysed": True, "recover": {"output": "ok"},
                              "rules": {"credited once after retry": {"ok": False, "status": 1, "output": "DOUBLE"}}}
        v = model.judge(1, states, [1], {"ok": 1}, [CONSISTENT], res, retry_rules=[retry_rule])
        self.assertEqual([(f.cls, f.calls, f.certain, f.detail) for f in v.findings],
                         [(model.RETRY, [1], True, "DOUBLE")])

    def test_calls_under_a_hold_have_no_state(self):
        # Two writes under a hold, then release and fsync: only D(0) and D(3) exist.
        states = ["s0", None, None, "s3"]
        res = results({"s0": (True, False), "s3": (True, True)})
        v = model.judge(3, states, [3], {"ok": 3}, [CONSISTENT, ACKED], res)
        self.assertEqual(v.findings, [])
        self.assertEqual(v.pairs_checked, 4)  # (0,0) (0,1) (0,2) (3,3)

    def test_rule_broken_before_the_workload(self):
        states = ["s0", "s0"]
        res = results({"s0": (False, True)})
        v = model.judge(1, states, [], {}, [CONSISTENT], res)
        self.assertEqual(sorted(f.cls for f in v.findings), sorted([model.BASELINE, model.TIMER]))

    def test_unanalysed_states_are_excluded(self):
        states = ["s0", "s1"]
        res = results({"s0": (True, True), "s1": (False, False)})
        res["s1"]["analysed"] = False
        v = model.judge(1, states, [], {}, [CONSISTENT], res)
        self.assertEqual(v.findings, [])
        self.assertEqual((v.pairs_checked, v.pairs_unanalysed), (2, 1))  # (0,0) (0,1) | (1,1)

    def test_consecutive_breaks_merge_even_across_different_states(self):
        states = ["s0", "s1", "s2", "s3", "s4"]
        res = results({"s0": (True, True), "s1": (False, True), "s2": (False, True),
                       "s3": (True, True), "s4": (False, True)})
        v = model.judge(4, states, [], {}, [CONSISTENT], res)
        self.assertEqual([(f.cls, f.calls, f.states) for f in v.findings],
                         [(model.TIMER, [1, 2], ["s1", "s2"]), (model.TIMER, [4], ["s4"])])
        self.assertEqual((v.findings[0].first_cut, v.findings[0].last_cut), (1, 4))

    def test_identical_states_merge_into_one_finding(self):
        states = ["s0", "s1", "s1", "s1", "s4"]
        res = results({"s0": (True, True), "s1": (False, True), "s4": (True, True)})
        v = model.judge(4, states, [], {}, [CONSISTENT], res)
        self.assertEqual([(f.cls, f.calls) for f in v.findings], [(model.TIMER, [1, 2, 3])])


if __name__ == "__main__":
    unittest.main()
