"""Read-only inputs, temporary outputs. Test reporting logic without booting a guest.

Run from the repository root. These tests edit copies of real gateway results in
memory or in a temporary directory. They make no claims about new guest runs.
"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd()))
from blackout import pipeline
from scripts import sweep, validate


def load(name):
    return json.loads((Path(__file__).parent / "evidence" / name).read_text())


def trial(k):
    return dict(analysed=True, waited_for_timer=False, state_after=0, workload_cut=0,
                recovery_after=k, violations=[], rules={"same rule": {"ok": True}})


def main():
    buggy = pipeline.judge_doc(load("gateway-buggy.json"))
    fixed = pipeline.judge_doc(load("gateway-fixed.json"))

    def gate(label, first, second):
        code, lines = pipeline.check_regression(first, second)
        print(label, "gate exit", code, *lines)

    gate("Positive control", buggy, fixed)
    gate("Regression control", fixed, buggy)
    candidate = deepcopy(fixed)
    candidate["scenario"]["timeout"] = 180
    gate("Changed timeout", fixed, candidate)
    gate("Dropped recovery trial", dict(fixed, recovery_cuts=[trial(1), trial(2)]),
         dict(fixed, recovery_cuts=[trial(1)]))
    gate("Removed live confirmations", buggy, pipeline.judge_doc(dict(deepcopy(buggy), live_cuts=[])))

    with tempfile.TemporaryDirectory() as tmp, patch.object(sweep, "ROOT", tmp):
        name = buggy["scenario"]["name"]
        source = Path(tmp) / "input" / name
        source.mkdir(parents=True)
        changed = dict(buggy, incomplete=["Injected missing evidence"])
        (source / "results.json").write_text(json.dumps(changed))
        print("Incomplete run with known findings, validator exit", validate.main(["--runs", str(source.parent), name]))
        cache = Path(tmp) / "runs" / "sweep" / name
        cache.mkdir(parents=True)
        (cache / "results.json").write_text(json.dumps(dict(buggy, live_cuts=[])))
        print("Empty sweep report exit", sweep.main(["--report", str(source)]))
        # Fabricate only the cache keys to isolate the resume logic. No QNX verdict
        # is being tested. Intercept any attempted subprocess before it can start.
        keys = [dict(after_call=k, waited_for_timer=w, analysed=True, matching_calls=[0], match="exact")
                for k in range(len(buggy["calls"]) + 1) for w in (False, True)]
        (cache / "results.json").write_text(json.dumps(dict(buggy, live_cuts=keys)))
        (source / "results.json").write_text(json.dumps(fixed))
        try:
            with patch.object(sweep.subprocess, "run", side_effect=RuntimeError("New cut requested")):
                _, counts = sweep.sweep_one(str(source), True)
        except (ValueError, OSError, RuntimeError) as exc:
            print("Cached evidence rejected", exc)
            return
        print("Replacement trace has", len(fixed["calls"]), "calls. Sweep returned",
              counts["calls"], "calls and", counts["cuts"], "cached cuts.")


if __name__ == "__main__":
    main()
