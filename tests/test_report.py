"""Linux-only unit tests of pure host logic: HTML report, JUnit XML, comparison view,
recovery outcome parsing, CLI exit codes and doctor output. They do not touch QNX.
"""
import io
import json
import os
import sys
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from blackout import cli, explain, model, pipeline, report, scenario, trace  # noqa: E402


def sample_doc(findings=None, not_analysed=None, incomplete=None, workload_status=0,
               name="meter-demo", rule_name="balance holds"):
    states = {
        "aaaa1111bbbb": {
            "analysed": True,
            "chkqnx6fs": {"status": 0, "output": ""},
            "mount": {"status": 0, "output": ""},
            "recover": {"status": 0, "output": "ok"},
            "rules": {rule_name: {"ok": not findings, "status": 1 if findings else 0,
                                  "output": "FAIL <script>alert(1)</script>" if findings else "OK"}},
        }
    }
    if not_analysed:
        for sid in not_analysed:
            states[sid] = {
                "analysed": False,
                "unanalysed_reason": "chkqnx6fs failed (status 1)",
                "chkqnx6fs": {"status": 1, "output": "bad fs"},
                "mount": {"status": None, "output": ""},
                "recover": {"status": None, "output": ""},
                "rules": {rule_name: {"ok": False, "status": None, "output": ""}},
            }
    return {
        "blackout": 1,
        "scenario": {
            "name": name,
            "source": "demo.yml",
            "disk_mib": 64,
            "mount": "/meter",
            "setup": "meterd init",
            "workload": "meterd recharge",
            "recover": "meterd recover",
            "acks": {"ok": "RECHARGE OK"},
            "rules": [{"name": rule_name, "check": "meterctl verify",
                       "after_ack": "ok" if incomplete else None,
                       "applies_from": None if incomplete else 0}],
        },
        "target": {"os": "QNX 8.0", "arch": "x86_64", "filesystem": "fs-qnx6", "machine": "QEMU"},
        "workload_status": workload_status,
        "program_output": "hello <b>world</b>\n",
        "calls": [{"k": 1, "name": "write", "detail": "/meter/x bytes=1", "ret": 1, "errno": 0,
                   "own_sync": True, "under_hold": False, "state": "aaaa1111bbbb"}],
        "initial_state": "aaaa1111bbbb",
        "events": [],
        "acks": [] if incomplete else [{"name": "ok", "after_call": 1}],
        "write_log": {"entries": 2, "writes": 1, "flushes": 1},
        "states": states,
        "not_analysed": list(not_analysed or []),
        "pairs_checked": 2,
        "pairs_unanalysed": 0,
        "findings": list(findings or []),
        "notes": list(incomplete or []),
        "incomplete": list(incomplete or []),
        "live_cuts": [],
        "results_dir": "runs/demo",
    }


class ReportTests(unittest.TestCase):
    def test_html_escaping_offline_and_hash_navigation(self):
        f = {"cls": model.OWN_SYNC, "class": model.OWN_SYNC, "rule": "r<script>",
             "state": "aaaa1111bbbb", "calls": [1], "first_cut": 1, "last_cut": 1,
             "certain": True, "ack": None, "ack_after": None,
             "detail": "<img src=x onerror=alert(1)>", "recovery": "</script><script>x()</script>",
             "states": ["aaaa1111bbbb"]}
        doc = sample_doc(findings=[f], name="demo<script>", rule_name="r<script>")
        html_out = report.render_html(doc, "runs/demo")
        self.assertNotIn("<script>alert(1)</script>", html_out)
        self.assertNotIn("<img src=x", html_out)
        self.assertNotIn("http://", html_out)
        self.assertNotIn("https://", html_out)
        self.assertIn("&lt;script&gt;", html_out)
        self.assertIn("hashCall()", html_out)
        self.assertIn("#call-", html_out)
        self.assertIn("before the workload", html_out)
        self.assertIn("Math.max(8,", html_out)

    def test_junit_marks_incomplete_evidence_as_errors_not_skipped(self):
        doc = sample_doc(not_analysed=["deadbeef0000"],
                         incomplete=["rule 'balance holds' was not checked: the ack 'ok' never appeared"],
                         workload_status=2)
        xml_out = report.render_junit(doc, "runs/demo")
        suite = ET.fromstring(xml_out)
        self.assertEqual(suite.attrib["errors"], "3")
        self.assertEqual(suite.attrib["skipped"], "0")
        error_types = sorted(e.attrib["type"] for e in suite.findall(".//error"))
        self.assertEqual(error_types, ["missing_ack", "not_analysed", "workload_failed"])

    def test_compare_flags_incomplete_run_as_bad(self):
        doc_a = sample_doc(incomplete=["the workload exited with status 2"], workload_status=2)
        doc_b = sample_doc()
        html_out = report.render_compare(doc_a, doc_b, "runs/a", "runs/b")
        self.assertIn('class="verdict bad incomplete"', html_out)
        self.assertIn("Incomplete run:", html_out)

    def test_paired_cuts_show_observed_versions_and_rule_effects(self):
        doc = sample_doc()
        rule = doc["scenario"]["rules"][0]
        rule.update(after_ack="ok", applies_from=1)
        state = doc["states"][doc["initial_state"]]
        immediate = dict(state, after_call=1, waited_for_timer=False, program_output="RECHARGE OK",
                         matching_calls=[0], match="exact",
                         recover={"status": 0, "output": "a.conf version 2, b.conf version 1, 0 leftovers"},
                         rules={rule["name"]: {"ok": False, "status": 1, "output": "<failed>"}})
        waited = dict(immediate, waited_for_timer=True, matching_calls=[1],
                      recover={"status": 0, "output": "a.conf version 2, b.conf version 2, 0 leftovers"},
                      rules={rule["name"]: {"ok": True, "status": 0}})
        staged = dict(immediate, snapshot_after=0, program_output="STAGED")
        doc["live_cuts"] = [immediate, staged, waited]
        rendered = report.render_html(doc, doc["results_dir"])
        pair = rendered.split('id="cut-pair-1" open>', 1)[1].split("</details>", 1)[0]
        self.assertIn("Both cuts observed <code>RECHARGE OK</code>", pair)
        self.assertIn('<tr class="changed"><th scope="row"><code>b.conf</code></th><td>Version 1</td><td>Version 2', pair)
        self.assertIn('<span class="outcome failed">Failed</span>', pair)
        self.assertIn("Inspect initial candidate", pair)
        self.assertIn("Inspect candidate at call 1", pair)
        self.assertNotIn("STAGED", pair)
        self.assertIn("&lt;failed&gt;", rendered)

        waited.update(acks=[], ack_differences=["missing ok"])
        rendered = report.render_html(doc, doc["results_dir"])
        pair = rendered.split('id="cut-pair-1" open>', 1)[1].split("</details>", 1)[0]
        self.assertIn("Not applicable", pair)
        self.assertIn("missing ok", pair)
        self.assertNotIn("Inspect candidate at call 1", pair)

    def test_uninterpreted_output_and_unavailable_evidence_are_visible(self):
        doc = sample_doc()
        state = doc["states"][doc["initial_state"]]
        immediate = dict(state, after_call=1, waited_for_timer=False, program_output="",
                         analysed=False, unanalysed_reason="Check did not finish",
                         matching_calls=[], recover={"status": None, "output": ""})
        waited = dict(state, after_call=1, waited_for_timer=True, program_output="",
                      analysed=True, matching_calls=[1], match="verdicts",
                      recover={"status": 0, "output": "<custom output>"})
        doc["live_cuts"] = [immediate, waited]
        rendered = report.render_html(doc, doc["results_dir"])
        self.assertIn("Check did not finish", rendered)
        self.assertIn("Not analysed", rendered)
        self.assertIn("<pre>&lt;custom output&gt;</pre>", rendered)
        self.assertNotIn("Inspect candidate at call 1", rendered)


class RecoveryParsingTests(unittest.TestCase):
    def test_recover_script_gates_on_chk_and_mount(self):
        scn = scenario.Scenario(name="s", workload="w", mount="/meter", recover="meterd recover",
                                rules=[scenario.Rule("r1", "meterctl verify")])
        script = pipeline._recover_script(scn)
        self.assertIn("if [ $chk_rc -eq 0 ]; then", script)
        self.assertIn("if [ $mnt_rc -eq 0 ]; then", script)

    def test_missing_rule_or_failed_recover_marks_not_analysed(self):
        scn = scenario.Scenario(name="s", workload="w", mount="/meter", recover="meterd recover",
                                rules=[scenario.Rule("r1", "meterctl verify")])
        out_missing = (b"@@BLACKOUT chk 0\n@@BLACKOUT mount 0\n@@BLACKOUT recover 0\n"
                       b"@@BLACKOUT-FILE chk\n@@BLACKOUT-FILE mount\n@@BLACKOUT-FILE recover\n")
        res, _, _ = pipeline._parse_recovery_outcome(scn, out_missing)
        self.assertFalse(res["analysed"])
        self.assertIn("did not finish", res["unanalysed_reason"])

        out_bad_rec = (b"@@BLACKOUT chk 0\n@@BLACKOUT mount 0\n@@BLACKOUT recover 139\n"
                       b"@@BLACKOUT rule0 0\n@@BLACKOUT-FILE recover\nsegfault\n")
        res2, _, _ = pipeline._parse_recovery_outcome(scn, out_bad_rec)
        self.assertFalse(res2["analysed"])
        self.assertIn("recover command failed", res2["unanalysed_reason"])


class DeveloperWorkflowTests(unittest.TestCase):
    def test_missing_snapshot_is_an_error_in_the_timeline_and_junit(self):
        doc = sample_doc()
        doc["calls"][0]["state"] = None
        pipeline.judge_doc(doc)
        self.assertEqual(cli.exit_status(doc), 3)
        self.assertEqual(doc["pairs_unanalysed"], 1)
        self.assertEqual(explain.cell_statuses(doc)["balance holds"], ["ok", "unknown"])
        self.assertIn("could not be reconstructed", report.render_junit(doc, "runs/demo"))

    def test_retry_must_exit_with_an_accepted_status(self):
        doc = sample_doc()
        doc["scenario"].update(retry="reapply", retry_rules=[{"name": "once", "check": "verify"}])
        state = doc["states"][doc["initial_state"]]
        state["retry"] = {"analysed": True, "retry_command": {"status": 127},
                          "rules": {"once": {"ok": True, "status": 0}}}
        pipeline.judge_doc(doc)
        self.assertEqual(cli.exit_status(doc), 3)
        state["retry"]["retry_command"]["status"] = 4
        doc["scenario"]["retry_statuses"] = [0, 4]
        pipeline.judge_doc(doc)
        self.assertEqual(cli.exit_status(doc), 0)

    def test_operation_is_confirmed_only_if_the_live_cut_saw_that_id(self):
        doc = sample_doc()
        base = scenario.Rule("queued once", 'check "$BLACKOUT_ACK_ID"', after_ack="accepted")
        patterns = {"accepted": r"accepted (?P<id>[^\n]+)"}
        outputs = [trace.Output(0, "accepted "), trace.Output(1, "alpha\naccepted alpha\n"),
                   trace.Output(2, "accepted beta\n")]
        acks = trace.Trace([], [], outputs).acknowledgments(patterns)
        self.assertEqual(acks, [{"name": "accepted", "id": "alpha", "after_call": 1},
                                {"name": "accepted", "id": "beta", "after_call": 2}])
        rule = pipeline.expand_rules([base], acks[:1])[0]
        doc["scenario"].update(rules=[rule.to_json()], acks=patterns)
        doc["acks"] = acks[:1]
        state = doc["states"][doc["initial_state"]]
        state["rules"] = {rule.name: {"ok": False, "status": 1, "output": "missing"}}
        cut = dict(state, after_call=1, waited_for_timer=False,
                   acks=[{"name": "accepted", "id": "beta", "after_call": 1}])
        doc["live_cuts"] = [cut]
        pipeline.judge_doc(doc)
        finding = doc["findings"][0]
        self.assertEqual(finding["operation_id"], "alpha")
        self.assertEqual(finding["live"]["status"], "ack missing")
        cut["acks"] = acks[:1]
        pipeline.judge_doc(doc)
        self.assertEqual(doc["findings"][0]["live"]["status"], "confirmed")

    def test_gate_detects_contract_changes_missing_operations_and_new_findings(self):
        baseline = pipeline.judge_doc(sample_doc())
        candidate = pipeline.judge_doc(sample_doc())
        self.assertEqual(pipeline.check_regression(baseline, candidate)[0], 0)
        baseline["acks"] = [{"name": "ok", "id": "a", "after_call": 1}]
        self.assertEqual(pipeline.check_regression(baseline, candidate)[0], 3)
        candidate["acks"] = baseline["acks"]
        candidate["findings"] = [{"class": model.OWN_SYNC, "rule": "balance holds", "certain": True}]
        self.assertEqual(pipeline.check_regression(baseline, candidate)[0], 1)
        candidate["scenario"]["rules"][0]["after_ack"] = "ok"
        self.assertEqual(pipeline.check_regression(baseline, candidate)[0], 2)

    def test_recovery_uses_only_acknowledgments_seen_by_the_workload_cut(self):
        rules = [scenario.Rule("structural", "check")]
        rules += [scenario.Rule("request " + op, "check", "accepted", op) for op in ("a", "b")]
        scn = scenario.Scenario("example", "run", rules)
        acks = [{"name": "accepted", "id": "a", "after_call": 2},
                {"name": "accepted", "id": "b", "after_call": 5}]
        self.assertEqual(pipeline.applicable_rules(scn, acks, 3), rules[:2])

    def test_shared_writable_mmap_marks_run_incomplete_and_fails_gate(self):
        doc = sample_doc()
        doc["events"] = [{"after_call": 1, "name": "mmap", "detail": "/meter/data.mdb len=4096"}]
        pipeline.judge_doc(doc)
        self.assertEqual(cli.exit_status(doc), 3)
        self.assertTrue(any("shared memory map" in s and "/meter/data.mdb" in s for s in doc["incomplete"]))
        self.assertIn("shared memory map", report.render_junit(doc, "runs/demo"))
        self.assertIn("shared memory map", report.render_html(doc, "runs/demo"))
        baseline = pipeline.judge_doc(sample_doc())
        self.assertEqual(pipeline.check_regression(baseline, doc)[0], 3)

    def test_gate_catches_hung_recovery_regression(self):
        scn = scenario.Scenario(name="t", workload="w", recover="rec", timeout=5,
                                rules=[scenario.Rule("balance holds", "meterctl verify")])
        baseline = pipeline.judge_doc(sample_doc())
        baseline["scenario"]["timeout"] = 5
        candidate = pipeline.judge_doc(sample_doc())
        candidate["scenario"]["timeout"] = 5
        raw = (b"@@BLACKOUT chk 0\n@@BLACKOUT mount 0\n@@BLACKOUT recover 124\n"
               b"@@BLACKOUT-FILE recover\ndid not finish within 5 seconds\n")
        hung, _, _ = pipeline._parse_recovery_outcome(scn, raw)
        candidate["states"]["bbbb2222cccc"] = hung
        candidate["calls"][0]["state"] = "bbbb2222cccc"
        pipeline.judge_doc(candidate)
        self.assertEqual(cli.exit_status(candidate), 1)
        rc, lines = pipeline.check_regression(baseline, candidate)
        self.assertEqual(rc, 1)
        self.assertTrue(any("balance holds" in line for line in lines))


class CliAndExplainTests(unittest.TestCase):
    def test_multiple_own_syncs_and_incomplete_exit_status(self):
        f = {"class": model.OWN_SYNC, "calls": [2, 3], "first_cut": 2, "last_cut": 4, "certain": True}
        s = explain.finding_sentences(f, 5)
        self.assertIn("calls 2 to 3", s[0])

        doc = sample_doc(incomplete=["the workload exited with status 1"], workload_status=1)
        self.assertEqual(cli.exit_status(doc), 3)
        self.assertIn("Incomplete run", explain.headline(doc))

    def test_doctor_and_keyboard_interrupt(self):
        fake = {"ok": True, "checks": [{"name": "qemu", "ok": True, "detail": "ok", "fix": ""}]}
        buf = io.StringIO()
        with mock.patch.object(pipeline, "doctor", return_value=fake), \
                mock.patch("sys.stdout", buf):
            rc = cli.main(["doctor", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["ok"], True)

        with mock.patch.object(pipeline, "doctor", side_effect=KeyboardInterrupt):
            self.assertEqual(cli.main(["doctor"]), 130)


if __name__ == "__main__":
    unittest.main()
