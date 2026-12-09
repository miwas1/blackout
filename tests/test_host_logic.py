"""Linux-only unit tests of pure host logic: the scenario parser, the write-log reader and
rebuilder, and the trace parser. They do not touch QNX; the logs here are synthetic.
"""
import os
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


if __name__ == "__main__":
    unittest.main()
