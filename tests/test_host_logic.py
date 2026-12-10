"""Linux-only unit tests of pure host logic: the scenario parser, the write-log reader and
rebuilder, and the trace parser. They do not touch QNX; the logs here are synthetic.
"""
import os
import random
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from blackout import disk, scenario, trace, wlog  # noqa: E402


def make_log(path, entries, sector_size=512):
    """Write a dm-log-writes log. entries: (sector, flags, data); data_len stays 0 as in QEMU."""
    with open(path, "wb") as f:
        f.write(struct.pack("<QQQI", wlog.MAGIC, 1, len(entries), sector_size).ljust(sector_size, b"\0"))
        for sector, flags, data in entries:
            assert len(data) % sector_size == 0
            f.write(struct.pack("<QQQQ", sector, len(data) // sector_size, flags, 0).ljust(sector_size, b"\0"))
            f.write(data)


def marker(pid, seq):
    return (wlog.MARK_MAGIC + struct.pack("<II", pid, seq)).ljust(512, b"\0")


class ScenarioFile(unittest.TestCase):
    TEXT = """\
name: prepaid-meter-recharge
disk_size: 64M
setup:    meterd init
workload: meterd recharge --token 4417-0092-5530 --amount 50000
recover:  meterd recover
acks:
  recharge-ok: 'RECHARGE OK'        # regex on the program's output
rules:
  - name: token used implies balance credited
    check: meterctl verify
  - name: an acknowledged recharge survives
    after_ack: recharge-ok
    check: meterctl has-credit 50000
"""

    def test_parse(self):
        doc = scenario.parse_text(self.TEXT)
        self.assertEqual(doc["name"], "prepaid-meter-recharge")
        self.assertEqual(doc["workload"], "meterd recharge --token 4417-0092-5530 --amount 50000")
        self.assertEqual(doc["acks"], {"recharge-ok": "RECHARGE OK"})
        self.assertEqual(len(doc["rules"]), 2)
        self.assertEqual(doc["rules"][1], {"name": "an acknowledged recharge survives",
                                           "after_ack": "recharge-ok",
                                           "check": "meterctl has-credit 50000"})

    def test_load(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.yml")
            with open(path, "w") as f:
                f.write(self.TEXT + "mount: /meter\n")
            scn = scenario.load(path)
        self.assertEqual((scn.disk_mib, scn.mount, scn.setup), (64, "/meter", "meterd init"))
        self.assertEqual(scn.rules[1].after_ack, "recharge-ok")
        self.assertIsNone(scn.rules[0].after_ack)

    def test_hash_inside_quotes_is_not_a_comment(self):
        self.assertEqual(scenario.parse_text("a: 'x # y'   # real comment")["a"], "x # y")

    def test_unknown_ack_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.yml")
            with open(path, "w") as f:
                f.write("name: n\nworkload: w\nrules:\n  - name: r\n    check: c\n    after_ack: nope\n")
            with self.assertRaises(scenario.ScenarioError):
                scenario.load(path)

    def test_duplicate_yaml_key_rejected(self):
        with self.assertRaises(scenario.ScenarioError):
            scenario.parse_text("name: a\nname: b\n")
        with self.assertRaises(scenario.ScenarioError):
            scenario.parse_text("rules:\n  - name: r\n    name: r2\n    check: c\n")

    def test_duplicate_rule_name_and_bad_sizes_and_paths_rejected(self):
        cases = [
            "name: n\nworkload: w\nrules:\n  - name: r\n    check: c1\n  - name: r\n    check: c2\n",
            "name: n\ndisk_size: 4M\nworkload: w\nrules:\n  - name: r\n    check: c\n",
            "name: n\nmount: /\nworkload: w\nrules:\n  - name: r\n    check: c\n",
            "name: n\nmount: /a/../b\nworkload: w\nrules:\n  - name: r\n    check: c\n",
            "name: n\nworkload: w\nrules: not-a-list\n",
            "name: n\nworkload: w\nfiles:\n  ../evil: foo\nrules:\n  - name: r\n    check: c\n",
            "name: n\nworkload: w\nretry_rules:\n  - name: r\n    check: c\nrules:\n  - name: r\n    check: c\n",
        ]
        for body in cases:
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "s.yml")
                with open(path, "w") as f:
                    f.write(body)
                with self.assertRaises(scenario.ScenarioError, msg=body):
                    scenario.load(path)

    def test_retry_and_retry_rules_load(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.yml")
            with open(path, "w") as f:
                f.write(self.TEXT + "retry: meterd recharge --token T --amount 50000\n"
                                    "retry_rules:\n  - name: after retry\n    check: meterctl verify\n")
            scn = scenario.load(path)
        self.assertEqual(scn.retry, "meterd recharge --token T --amount 50000")
        self.assertEqual([(r.name, r.check) for r in scn.retry_rules],
                         [("after retry", "meterctl verify")])


class WriteLog(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.base = os.path.join(self.dir.name, "base.raw")
        self.log = os.path.join(self.dir.name, "data.log")
        self.layout = disk.create(self.base, 8)

    def tearDown(self):
        self.dir.cleanup()

    def test_layout(self):
        lay = self.layout
        self.assertEqual(lay.total_sectors, 16384)
        self.assertEqual((lay.fs_start, lay.marker_start), (2048, 16384 - 2048))
        with open(self.base, "rb") as f:
            mbr = f.read(512)
        self.assertEqual(mbr[510:], b"\x55\xaa")
        self.assertEqual(mbr[446 + 4], disk.FS_TYPE)
        self.assertEqual(mbr[446 + 16 + 4], disk.MARKER_TYPE)

    def test_empty_log(self):
        with open(self.log, "wb") as f:
            f.truncate(4096)
        self.assertEqual(wlog.read_log(self.log), (512, []))

    def test_read_sizes_payload_from_nr_sectors(self):
        make_log(self.log, [(2048, 0, b"a" * 1024), (0, wlog.FLUSH, b""), (2050, 0, b"b" * 512)])
        ssz, entries = wlog.read_log(self.log)
        self.assertEqual(ssz, 512)
        self.assertEqual([(e.sector, e.nr_sectors, e.data_bytes) for e in entries],
                         [(2048, 2, 1024), (0, 0, 0), (2050, 1, 512)])
        self.assertTrue(entries[1].is_flush)

    def test_markers_and_rebuild(self):
        lay = self.layout
        ms = lay.marker_start
        make_log(self.log, [
            (ms, 0, marker(0, 0)),                 # 0: initial state
            (2048, 0, b"A" * 4096),                # 1
            (0, wlog.FLUSH, b""),                  # 2
            (ms, 0, marker(7, 1)),                 # 3: after call (7,1)
            (ms, 0, marker(7, 2)),                 # 4: nothing changed between calls 1 and 2
            (2056, 0, b"B" * 512),                 # 5: part of the next block
            (ms, 0, marker(7, 3)),                 # 6
            (2056, 0, b"\0" * 512),                # 7: that write undone
            (ms, 0, marker(7, 4)),                 # 8
        ])
        rb = wlog.Rebuilder(self.base, self.log, lay)
        marks = wlog.find_markers(self.log, rb.entries, rb.sector_size, lay)
        self.assertEqual(marks, {(0, 0): 0, (7, 1): 3, (7, 2): 4, (7, 3): 6, (7, 4): 8})

        ids = {}
        for key, index in sorted(marks.items(), key=lambda kv: kv[1]):
            rb.advance(index)
            ids[key] = rb.state_id()
            if key == (7, 3):
                out = os.path.join(self.dir.name, "s3.raw")
                rb.materialise(out)
        # Marker blocks differ between (7,1) and (7,2) but the filesystem does not.
        self.assertEqual(ids[(7, 1)], ids[(7, 2)])
        # Undoing the write at index 7 restores the exact filesystem state of (7,1).
        self.assertEqual(ids[(7, 1)], ids[(7, 4)])
        self.assertNotEqual(ids[(0, 0)], ids[(7, 1)])
        self.assertNotEqual(ids[(7, 1)], ids[(7, 3)])
        rb.close()

        with open(out, "rb") as f:
            image = f.read()
        self.assertEqual(len(image), 8 * 1024 * 1024)
        self.assertEqual(image[510:512], b"\x55\xaa")                    # partition table kept
        self.assertEqual(image[2048 * 512:2048 * 512 + 4096], b"A" * 4096)
        self.assertEqual(image[2056 * 512:2056 * 512 + 512], b"B" * 512)
        self.assertEqual(image[ms * 512:], b"\0" * (2048 * 512))         # marker area left empty

    def test_rebuilder_only_moves_forward(self):
        make_log(self.log, [(2048, 0, b"A" * 512)])
        rb = wlog.Rebuilder(self.base, self.log, self.layout)
        rb.advance(1)
        with self.assertRaises(wlog.LogError):
            rb.advance(0)
        rb.close()

    def test_bad_magic(self):
        with open(self.log, "wb") as f:
            f.write(b"not a log".ljust(512, b"x"))
        with self.assertRaises(wlog.LogError):
            wlog.read_log(self.log)

    def test_duplicate_marker_rejected(self):
        ms = self.layout.marker_start
        make_log(self.log, [(ms, 0, marker(5, 1)), (ms, 0, marker(5, 1))])
        ssz, entries = wlog.read_log(self.log)
        with self.assertRaises(wlog.LogError):
            wlog.find_markers(self.log, entries, ssz, self.layout)

    def test_rebuilder_matches_byte_array_oracle_random(self):
        """Randomized overlapping writes, zeroing and flushes match a byte-array oracle."""
        rng = random.Random(12345)
        lay = self.layout
        fs_start, fs_end = lay.fs_start, lay.marker_start
        # Work on a small sector window inside the filesystem partition so overlaps happen often.
        win_start, win_sectors = fs_start, 64
        with open(self.base, "rb") as f:
            oracle = bytearray(f.read())

        log_entries = []
        snapshots = []
        for step in range(80):
            kind = rng.choice(["write", "write", "zero", "flush"])
            if kind == "flush":
                log_entries.append((0, wlog.FLUSH, b""))
            else:
                nsec = rng.randint(1, 10)
                sec = rng.randint(win_start, win_start + win_sectors - nsec)
                if kind == "zero":
                    data = b"\0" * (nsec * 512)
                else:
                    data = bytes(rng.getrandbits(8) for _ in range(nsec * 512))
                log_entries.append((sec, 0, data))
                off = sec * 512
                oracle[off:off + len(data)] = data
            if step % 16 == 15:
                snapshots.append((len(log_entries), bytes(oracle)))

        # Also revert everything back to zeros at the end to confirm state_id matches initial.
        log_entries.append((win_start, 0, b"\0" * (win_sectors * 512)))
        oracle[win_start * 512:(win_start + win_sectors) * 512] = b"\0" * (win_sectors * 512)
        snapshots.append((len(log_entries), bytes(oracle)))

        make_log(self.log, log_entries)
        rb = wlog.Rebuilder(self.base, self.log, lay)
        initial_id = rb.state_id()
        for upto, expected in snapshots:
            rb.advance(upto)
            out = os.path.join(self.dir.name, "snap-%d.raw" % upto)
            rb.materialise(out)
            with open(out, "rb") as f:
                self.assertEqual(f.read(), expected)
        self.assertEqual(rb.state_id(), initial_id)
        rb.close()


class TraceFile(unittest.TestCase):
    DATA = (b"\x01BO\t41\t1\tC\twrite\t21\t0\tFM\t/meter/tokens.used bytes=21\n"
            b"\x01BO\t41\t2\tC\tfsync\t0\t0\tSM\t/meter/tokens.used\n"
            b"\x01BO\t41\t3\tE\thold\t0\t0\t-\t/meter/balance\n"
            b"\x01BO\t41\t4\tC\twrite\t6\t0\tH\t/meter/balance bytes=6\n"
            b"RECHARGE OK token=4417 credited=50000 balance=50000\n"
            b"\x01BO\t41\t5\tE\trelease\t0\t0\tFM\tdevctl settles=4\n"
            b"\x01BO\t41\t6\tC\tfsync\t0\t0\tSM\t/meter/balance\n"
            b"bye\n")

    def test_parse(self):
        tr = trace.parse(self.DATA)
        self.assertEqual([(c.k, c.seq, c.name) for c in tr.calls],
                         [(1, 1, "write"), (2, 2, "fsync"), (3, 4, "write"), (4, 6, "fsync")])
        self.assertEqual([c.own_sync for c in tr.calls], [False, True, False, True])
        self.assertEqual([c.held for c in tr.calls], [False, False, True, False])
        self.assertEqual([(e.name, e.after_call) for e in tr.events], [("hold", 2), ("release", 3)])
        self.assertEqual(tr.program_output(),
                         "RECHARGE OK token=4417 credited=50000 balance=50000\nbye\n")

    def test_acks_are_placed_between_calls(self):
        tr = trace.parse(self.DATA)
        self.assertEqual(tr.find_acks({"ok": "RECHARGE OK", "bye": "^bye", "never": "NOPE"}),
                         {"ok": 3, "bye": 4})

    def test_output_without_trailing_newline(self):
        tr = trace.parse(b"partial" + self.DATA[:self.DATA.index(b"\n") + 1])
        self.assertEqual(tr.outputs[0].text, "partial")
        self.assertEqual(tr.outputs[0].after_call, 0)
        self.assertEqual(len(tr.calls), 1)


class TimeLimit(unittest.TestCase):
    """What the host makes of a recovery command or a check that ran out of time."""

    def scn(self):
        return scenario.Scenario(name="t", workload="w", recover="rec", timeout=7,
                                 rules=[scenario.Rule("r1", "c1"), scenario.Rule("r2", "c2")])

    def output(self, statuses, files):
        from blackout import pipeline
        lines = ["%s %s %d" % (pipeline.TAG, name, rc) for name, rc in statuses]
        for name, text in files.items():
            lines += ["%s-FILE %s" % (pipeline.TAG, name), text]
        return "\n".join(lines).encode()

    def test_every_command_runs_under_the_limit(self):
        from blackout import pipeline
        script = pipeline._recover_script(self.scn())
        self.assertIn("blackout-helper limit 7 sh -c 'rec' > recover.out", script)
        self.assertIn("blackout-helper limit 7 sh -c 'c1' > rule0.out", script)
        self.assertIn("blackout-helper limit 7 sh -c 'c2' > rule1.out", script)

    def test_a_check_that_runs_out_of_time_is_a_failed_check(self):
        from blackout import pipeline
        out = self.output([("chk", 0), ("mount", 0), ("recover", 0), ("rule0", pipeline.TIMED_OUT), ("rule1", 0)],
                          {"rule0": "did not finish within 7 seconds", "rule1": "OK"})
        result, _status, _files = pipeline._parse_recovery_outcome(self.scn(), out)
        self.assertTrue(result["analysed"])
        self.assertFalse(result["rules"]["r1"]["ok"])
        self.assertIn("did not finish", result["rules"]["r1"]["output"])
        self.assertTrue(result["rules"]["r2"]["ok"])

    def test_a_recovery_that_runs_out_of_time_breaks_every_rule(self):
        from blackout import cli, explain, pipeline, report
        out = self.output([("chk", 0), ("mount", 0), ("recover", pipeline.TIMED_OUT)],
                          {"recover": "did not finish within 7 seconds"})
        result, _status, _files = pipeline._parse_recovery_outcome(self.scn(), out)
        self.assertTrue(result["analysed"])
        for name in ("r1", "r2"):
            self.assertFalse(result["rules"][name]["ok"])
            self.assertEqual(result["rules"][name]["status"], pipeline.TIMED_OUT)
            self.assertIn("recovery command did not finish within 7 seconds", result["rules"][name]["output"])
        # End-to-end composition through judge_doc, timeline cells, JUnit, and CLI exit code.
        doc = {
            "blackout": 2,
            "scenario": self.scn().to_json(),
            "initial_state": "s0",
            "calls": [{"k": 1, "name": "write", "detail": "/t/x bytes=4", "ret": 4, "errno": 0,
                       "own_sync": True, "under_hold": False, "state": "s1"}],
            "events": [],
            "acks": [],
            "states": {
                "s0": {"analysed": True, "chkqnx6fs": {"status": 0, "output": ""},
                       "mount": {"status": 0, "output": ""}, "recover": {"status": 0, "output": "ok"},
                       "rules": {"r1": {"ok": True, "status": 0, "output": "OK"},
                                 "r2": {"ok": True, "status": 0, "output": "OK"}}},
                "s1": result,
            },
            "results_dir": "runs/hung",
        }
        pipeline.judge_doc(doc)
        self.assertEqual(len(doc["findings"]), 2)
        self.assertEqual(cli.exit_status(doc), 1)
        cells = explain.cell_statuses(doc)
        self.assertEqual(cells["r1"], ["ok", "certain"])
        self.assertEqual(cells["r2"], ["ok", "certain"])
        self.assertIn('failures="2"', report.render_junit(doc, "runs/hung"))

    def test_a_recovery_that_fails_outright_is_still_not_analysed(self):
        from blackout import pipeline
        out = self.output([("chk", 0), ("mount", 0), ("recover", 3)], {})
        result, _status, _files = pipeline._parse_recovery_outcome(self.scn(), out)
        self.assertFalse(result["analysed"])

    def test_timeout_key(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.yml")
            body = "name: t\nworkload: w\nrules:\n  - name: r\n    check: c\n"
            with open(path, "w") as f:
                f.write(body + "timeout: 20\n")
            self.assertEqual(scenario.load(path).timeout, 20)
            self.assertEqual(scenario.load(path).to_json()["timeout"], 20)
            with open(path, "w") as f:
                f.write(body)
            self.assertEqual(scenario.load(path).timeout, 60)
            with open(path, "w") as f:
                f.write(body + "timeout: soon\n")
            with self.assertRaises(scenario.ScenarioError):
                scenario.load(path)


if __name__ == "__main__":
    unittest.main()
