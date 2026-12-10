"""Linux-only unit tests of pure host logic: how a live power cut's outcome is matched to the
rebuilt states and to findings. The outcomes here are synthetic; they do not touch QNX.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from blackout import explain, model, pipeline  # noqa: E402


def state(ok, text, recover="r"):
    return {"analysed": True, "recover": {"output": recover},
            "rules": {"consistent": {"ok": ok, "output": text}}}


def live(after, waited, ok, text, recover="r", analysed=True):
    return dict(state(ok, text, recover), after_call=after, waited_for_timer=waited,
                analysed=analysed, program_output="")


def doc(live_cuts):
    """write, fsync (own sync), truncate, write: D(1)=D(2) broken, D(3) broken differently."""
    d = {
        "scenario": {"rules": [{"name": "consistent", "check": "c", "after_ack": None}], "acks": {}},
        "initial_state": "s0",
        "calls": [{"k": 1, "own_sync": False, "state": "s1"}, {"k": 2, "own_sync": True, "state": "s1"},
                  {"k": 3, "own_sync": False, "state": "s3"}, {"k": 4, "own_sync": False, "state": "s4"}],
        "acks": [],
        "states": {"s0": state(True, "ok"), "s1": state(False, "balance 10000"),
                   "s3": state(False, "balance 0", "reset"), "s4": state(True, "ok")},
        "live_cuts": live_cuts,
    }
    return pipeline.judge_doc(d)


def finding(d, cls):
    return next(f for f in d["findings"] if f["class"] == cls)


class LivePlan(unittest.TestCase):
    def test_which_cut_shows_which_finding(self):
        d = doc([])
        self.assertEqual(pipeline.live_plan(finding(d, model.OWN_SYNC)), (2, False, None))
        timer = [f for f in d["findings"] if f["class"] == model.TIMER]
        self.assertEqual(sorted(pipeline.live_plan(f) for f in timer), [(1, True, None), (3, True, None)])

    def test_timer_ack_plans_snapshot_then_cut_or_waits_at_the_cut(self):
        f = {"class": model.ACKED, "certain": False, "first_cut": 4, "calls": [3]}
        self.assertEqual(pipeline.live_plan(f), (4, False, 3))
        self.assertEqual(pipeline.live_plan(dict(f, first_cut=3)), (3, True, None))


class LinkLive(unittest.TestCase):
    def test_not_run(self):
        f = finding(doc([]), model.OWN_SYNC)
        self.assertEqual(f["live"]["status"], "not run")
        self.assertIsNone(explain.live_sentence(f))

    def test_confirmed_by_exact_output(self):
        d = doc([live(2, False, False, "balance 10000")])
        f = finding(d, model.OWN_SYNC)
        self.assertEqual(f["live"]["status"], "confirmed")
        self.assertEqual(d["live_cuts"][0]["match"], "exact")
        self.assertEqual(d["live_cuts"][0]["matching_calls"], [2])
        self.assertIn("Confirmed by a real power cut", explain.live_sentence(f))

    def test_same_verdict_but_other_text_is_a_weaker_match(self):
        d = doc([live(2, False, False, "balance 9999")])
        self.assertEqual(d["live_cuts"][0]["match"], "verdicts")
        self.assertEqual(finding(d, model.OWN_SYNC)["live"]["status"], "confirmed")

    def test_timer_cut_that_lands_on_an_earlier_allowed_state(self):
        # Cut after call 3 with a wait, but the guest came back to the own-sync state D(2).
        d = doc([live(3, True, False, "balance 10000")])
        f = next(f for f in d["findings"] if f["class"] == model.TIMER and f["calls"] == [3])
        self.assertEqual(f["live"]["status"], "other state")
        self.assertEqual(f["live"]["matching_calls"], [2])

    def test_outcome_no_allowed_state_gives(self):
        d = doc([live(2, False, True, "ok")])
        f = finding(d, model.OWN_SYNC)
        self.assertEqual(f["live"]["status"], "unexpected")
        self.assertIn("did not predict", explain.live_sentence(f))

    def test_unanalysed_cut(self):
        d = doc([live(2, False, False, "x", analysed=False)])
        self.assertEqual(finding(d, model.OWN_SYNC)["live"]["status"], "not analysed")

    def test_staged_cut_requires_the_ack_and_keeps_plain_cut_separate(self):
        ack = {"name": "accepted", "id": "42", "after_call": 4}
        staged = dict(live(4, False, False, "balance 0", "reset"), snapshot_after=3, acks=[ack])
        plain = dict(live(4, False, True, "ok"), acks=[ack])
        d = doc([])
        d["scenario"]["rules"][0].update(after_ack="accepted", operation_id="42")
        d["acks"] = [ack]
        pipeline._store_live(d, staged)
        pipeline._store_live(d, plain)
        pipeline.judge_doc(d)
        f = next(f for f in d["findings"] if f["class"] == model.ACKED and not f["certain"])
        self.assertEqual(f["live"]["status"], "confirmed")
        self.assertEqual(staged["allowed_calls"], [3, 4])
        self.assertEqual(len(d["live_cuts"]), 2)
        self.assertIn("paused after call 3", explain.live_sentence(f))
        staged.update(live(4, False, False, "balance 10000"))
        pipeline.judge_doc(d)
        self.assertEqual(finding_by_call(d, 3)["live"]["status"], "unexpected")
        staged.update(live(4, False, False, "balance 0", "reset"))
        staged["acks"] = [dict(ack, id="43")]
        pipeline.judge_doc(d)
        self.assertEqual(finding_by_call(d, 3)["live"]["status"], "ack missing")


def finding_by_call(d, k):
    return next(f for f in d["findings"] if f["class"] == model.ACKED and k in f["calls"])


if __name__ == "__main__":
    unittest.main()
