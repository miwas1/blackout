"""Linux-only unit tests of pure host logic: the wording of findings and the timeline cells.
They do not touch QNX.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from blackout import cli, explain, model  # noqa: E402


def finding(cls, calls, first, last, certain, ack=None, ack_after=None):
    return {"class": cls, "rule": "r", "calls": calls, "first_cut": first, "last_cut": last,
            "certain": certain, "ack": ack, "ack_after": ack_after}


class Problems(unittest.TestCase):
    """Findings grouped by the rule broken and what its check said."""

    def doc(self):
        def f(cls, rule, detail, status=None):
            return {"class": cls, "rule": rule, "detail": detail,
                    "live": {"status": status} if status else None}
        return {"findings": [
            f(model.OWN_SYNC, "defaults exist", "FAIL: key 'a' is missing\nmore", "confirmed"),
            f(model.TIMER, "defaults exist", "FAIL: key 'a' is missing", "confirmed"),
            f(model.TIMER, "defaults exist", "FAIL: key 'b' is missing", "not run"),
            f(model.ACKED, "saved value is there", "FAIL: value is old"),
            f(model.OWN_SYNC, "defaults exist", "FAIL: key 'a' is missing"),
        ]}

    def test_groups_by_rule_and_first_line_of_the_check(self):
        groups = explain.problems(self.doc())
        self.assertEqual([(g["rule"], g["message"], g["findings"]) for g in groups], [
            ("defaults exist", "FAIL: key 'a' is missing", [0, 1, 4]),
            ("defaults exist", "FAIL: key 'b' is missing", [2]),
            ("saved value is there", "FAIL: value is old", [3]),
        ])
        self.assertEqual(groups[0]["classes"], {model.OWN_SYNC: 2, model.TIMER: 1})
        self.assertEqual(groups[0]["confirmed"], 2)

    def test_counts_sentence(self):
        groups = explain.problems(self.doc())
        self.assertEqual(explain.problem_counts(groups[0]),
                         "2 own-sync gap, 1 timer gap; 2 confirmed by a real power cut")
        self.assertEqual(explain.problem_counts(groups[2]), "1 acknowledged but not durable")

    def test_no_findings_no_groups(self):
        self.assertEqual(explain.problems({"findings": []}), [])


class Wording(unittest.TestCase):
    def test_cut_range(self):
        self.assertEqual(explain.cut_range(0, 0, 5), "before the first call")
        self.assertEqual(explain.cut_range(2, 2, 5), "after call 2")
        self.assertEqual(explain.cut_range(2, 4, 5), "after call 2 through after call 4")
        self.assertEqual(explain.cut_range(0, 5, 5), "before the first call through the end of the run")

    def test_own_sync(self):
        s = explain.finding_sentences(finding(model.OWN_SYNC, [2], 2, 4, True), 5)
        self.assertEqual(s[0], "The program's own sync at call 2 makes this state durable.")
        self.assertEqual(s[1], "A power cut after call 2 through after call 4 can recover this state before a later snapshot.")

    def test_ack_before_any_sync_names_the_starting_disk(self):
        s = explain.finding_sentences(finding(model.ACKED, [0], 16, 16, True, "ok", 16), 16)
        self.assertIn("the disk as it was before the workload", s[1])

    def test_ack_timer_variant_gives_the_window(self):
        s = explain.finding_sentences(finding(model.ACKED, list(range(1, 16)), 16, 16, False, "ok", 16), 16)
        self.assertIn("last fired after call 1 and before call 16", s[1])

    def test_timer_gap_at_the_last_call(self):
        s = explain.finding_sentences(finding(model.TIMER, [5], 5, 5, False), 5)
        self.assertEqual(s[0], "Only the periodic snapshot can make this state durable: "
                               "it has to fire after call 5.")

    def test_call_label_drops_the_mount_point(self):
        call = {"name": "rename", "detail": "/cfg/a.tmp -> /cfg/a"}
        self.assertEqual(explain.call_label(call, "/cfg"), "rename a.tmp -> a")


class ExitStatus(unittest.TestCase):
    def test_exit_status(self):
        self.assertEqual(cli.exit_status({"findings": [], "not_analysed": []}), 0)
        self.assertEqual(cli.exit_status({"findings": [{}], "not_analysed": []}), 1)
        self.assertEqual(cli.exit_status({"findings": [{}], "not_analysed": ["s1"]}), 1)
        self.assertEqual(cli.exit_status({"findings": [], "not_analysed": ["s1"]}), 3)


class Cells(unittest.TestCase):
    def test_statuses(self):
        doc = {
            "initial_state": "s0",
            "calls": [{"k": 1, "state": None, "under_hold": True}, {"k": 2, "state": "s2"},
                      {"k": 3, "state": "s3"}],
            "states": {"s0": {"analysed": True}, "s2": {"analysed": True}, "s3": {"analysed": False}},
            "scenario": {"rules": [{"name": "plain", "applies_from": 0},
                                   {"name": "acked", "applies_from": 2},
                                   {"name": "unseen", "applies_from": None}]},
            "findings": [{"rule": "plain", "calls": [2], "certain": False},
                         {"rule": "acked", "calls": [2], "certain": True}],
        }
        cells = explain.cell_statuses(doc)
        self.assertEqual(cells["plain"], ["ok", "hold", "timer", "unknown"])
        self.assertEqual(cells["acked"], ["na", "hold", "certain", "unknown"])
        self.assertEqual(cells["unseen"], ["na", "hold", "na", "unknown"])


if __name__ == "__main__":
    unittest.main()
