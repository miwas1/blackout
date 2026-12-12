"""Regression checks for cases which could otherwise produce a green CI result."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from blackout import cli, evidence, guest, pipeline, report, trace
from scripts import sweep, validate
from test_report import sample_doc


class CaptureTests(unittest.TestCase):
    def test_writer_exit_with_unsettled_hold_blocks_report_and_gate(self):
        doc = sample_doc()
        doc["calls"][0].update(under_hold=True, own_sync=False, state=None)
        doc["events"] = [dict(name="hold", after_call=0, detail="/meter")]
        pipeline.judge_doc(doc)
        self.assertEqual(cli.exit_status(doc), 3)
        self.assertIn("no observed release", doc["incomplete"][0])
        self.assertIn('errors="1"', report.render_junit(doc, "run"))
        self.assertEqual(pipeline.check_regression(pipeline.judge_doc(sample_doc()), doc)[0], 3)

    def test_released_hold_can_settle_multiple_calls(self):
        doc = sample_doc()
        doc["calls"][0].update(under_hold=True, own_sync=False)
        doc["calls"].append(dict(doc["calls"][0], k=2))
        doc["calls"][0]["state"] = None
        doc["events"] = [dict(name="hold", after_call=0, detail="/meter"),
                         dict(name="release", after_call=2, detail="devctl settles=3")]
        self.assertEqual(cli.exit_status(pipeline.judge_doc(doc)), 0)

    def test_empty_capture_is_incomplete_even_if_setup_passes(self):
        doc = dict(sample_doc(), calls=[], acks=[])
        self.assertEqual(cli.exit_status(pipeline.judge_doc(doc)), 3)
        self.assertIn("LD_PRELOAD", doc["incomplete"][0])

    def test_live_rerun_requires_same_path_size_and_hold_transitions(self):
        doc = sample_doc()
        tr = trace.Trace([trace.Call(1, 43, 2, "write", 1, 0, "S", "/meter/x bytes=1")], [], [])
        pipeline._check_live_trace(doc, tr, 1)
        for field, value in [("detail", "/meter/y bytes=1"), ("ret", 0), ("name", "pwrite"),
                             ("flags", "H")]:
            changed = deepcopy(tr)
            setattr(changed.calls[0], field, value)
            with self.subTest(field=field), self.assertRaises(pipeline.PipelineError):
                pipeline._check_live_trace(doc, changed, 1)
        tr.events.append(trace.Event(1, 43, "hold", "/meter"))
        with self.assertRaises(pipeline.PipelineError):
            pipeline._check_live_trace(doc, tr, 1)

    def test_cleanup_never_uses_stale_pidfile(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(guest.os, "kill") as kill:
            vm = guest.Guest(tmp, None, [])
            Path(vm.pidfile).write_text("1234567")
            vm.kill()
            vm.kill()
            kill.assert_not_called()
            self.assertTrue(Path(vm.pidfile).exists())


class GateTests(unittest.TestCase):
    def test_timeout_and_checker_are_part_of_contract(self):
        d = pipeline.judge_doc(sample_doc())
        b = deepcopy(d)
        b["scenario"]["timeout"] = 180
        self.assertEqual(pipeline.check_regression(d, b)[0], 2)
        b = dict(d, provenance={"checks": {"meterctl": "changed"}})
        self.assertEqual(pipeline.check_regression(d, b)[0], 2)

    def test_recovery_trials_have_multiplicity_and_phase(self):
        d = pipeline.judge_doc(sample_doc())
        cut = dict(analysed=True, waited_for_timer=False, state_after=1, workload_cut=1,
                   recovery_after=1, violations=[], rules={"balance holds": {"ok": True}})
        d["recovery_cuts"] = [cut, dict(cut, recovery_after=2)]
        for trials in [[cut], [cut, cut], [cut, dict(cut, recovery_after=2, state_after=0)]]:
            self.assertEqual(pipeline.check_regression(d, dict(d, recovery_cuts=trials))[0], 3)

    def test_confirmation_required_if_defect_persists(self):
        d = pipeline.judge_doc(sample_doc())
        f = dict(rule="rule", certain=True, live={"status": "confirmed"})
        f["class"] = "own-sync gap"
        b = dict(d, findings=[f])
        self.assertEqual(pipeline.check_regression(b, dict(d, findings=[dict(f, live=None)]))[0], 3)
        self.assertEqual(pipeline.check_regression(b, d)[0], 0)


class CampaignTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "source" / "demo"
        (self.src / "files").mkdir(parents=True)
        self.work = self.root / "cache" / "demo"
        self.doc = pipeline.judge_doc(sample_doc())
        engine = evidence.inputs({p.name: p for p in Path(sweep.ROOT, "blackout").glob("*.py")})
        self.doc["provenance"] = dict(files={}, engine=engine, guest={"ifs": "digest"})
        self.save(self.src, self.doc)

    def save(self, path, doc):
        (path / "results.json").write_text(json.dumps(doc))

    def test_incomplete_validation_with_findings_is_an_error(self):
        self.doc["rule_templates"] = self.doc["scenario"]["rules"]
        self.doc["findings"] = [{"class": "own-sync gap", "rule": "test", "calls": [1]}]
        self.doc["incomplete"] = ["missing evidence"]
        self.save(self.src, self.doc)
        got = validate.actual("demo", str(self.src.parent))
        self.assertEqual(got["exit"], 3)
        self.assertIn("recording or checks incomplete", got["errors"])

    def test_changed_run_and_timer_cannot_reuse_old_cache(self):
        sweep._prepare(self.src, self.work, True, False)
        with self.assertRaisesRegex(ValueError, "stale"):
            sweep._prepare(self.src, self.work, False, True)
        self.doc["calls"][0]["detail"] = "different workload"
        self.save(self.src, self.doc)
        with self.assertRaisesRegex(ValueError, "stale"):
            sweep._prepare(self.src, self.work, True, False)

    def test_empty_duplicate_and_ack_divergence_cannot_pass(self):
        sweep._prepare(self.src, self.work, False, False)
        self.assertTrue(sweep.summarise(self.work)["failed"])
        state = self.doc["states"][self.doc["initial_state"]]
        cuts = [dict(state, after_call=k, waited_for_timer=False,
                     acks=self.doc["acks"] if k else []) for k in [0, 1]]
        self.doc["live_cuts"] = cuts
        self.save(self.work, pipeline.judge_doc(self.doc))
        self.assertFalse(sweep.summarise(self.work)["failed"])
        self.assertTrue(sweep.summarise(self.work, timer=True)["failed"])
        self.save(self.work, dict(self.doc, live_cuts=cuts+[cuts[1]]))
        self.assertTrue(sweep.summarise(self.work)["failed"])
        cuts[1]["acks"] = []
        self.save(self.work, self.doc)
        self.assertTrue(sweep.summarise(self.work)["failed"])

    def test_unsafe_runner_inputs_leave_unrelated_work_intact(self):
        # Exercise a copy with a disposable runs/ tree and no SDK.
        import shutil
        root = self.root
        (root / "oss").mkdir()
        shutil.copy(Path(sweep.ROOT, "oss", "run.sh"), root / "oss/run.sh")
        shutil.copytree(Path(sweep.ROOT, "blackout"), root / "blackout")
        (root / "runs").mkdir()
        sentinel = root / "runs/previous"
        sentinel.write_text("preserve")
        for name in ["", "name: ..", "name: ../other", "name: /"]:
            (root / "case.yml").write_text(name + "\nworkload: true\nrules:\n  - name: ok\n    check: true\n")
            for arg in ["missing", "case.yml"]:
                p = subprocess.run(["bash", "oss/run.sh", arg], cwd=root, capture_output=True)
                self.assertNotEqual(p.returncode, 0)
                self.assertEqual(sentinel.read_text(), "preserve")
