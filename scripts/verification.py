"""Independent acceptance checks for stored validation and OSS runs."""
from copy import deepcopy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from blackout import evidence, pipeline, scenario  # noqa: E402


def issues(doc, name, path, group):
    errors = []
    scn = doc["scenario"]
    if not scn.get("rules") or not doc.get("rule_templates"):
        return ["missing application rule contract"]
    if scn["name"] != name:
        errors.append("scenario name does not match the requested run")
    if (doc.get("incomplete") or doc["not_analysed"] or doc.get("pairs_unanalysed")
            or doc["workload_status"] != 0 or not doc["calls"]):
        errors.append("recording or checks incomplete")
    source = (ROOT / scn["source"]).resolve()
    if not source.is_relative_to(ROOT / group) or not source.is_file():
        return errors + ["missing scenario source"]
    prov = doc.get("provenance", {})
    if prov.get("scenario_sha256") != evidence.digest(source):
        errors.append("missing or different scenario fingerprint")
    files = {p.name: p for p in (Path(path).parent / "files").iterdir() if p.is_file()}
    if prov.get("files") != evidence.inputs(files):
        errors.append("missing or different archived file fingerprints")
    try:
        raw = scenario.parse_text(source.read_text(encoding="utf-8"))
    except scenario.ScenarioError as exc:
        return errors + ["invalid scenario file: %s" % exc]
    if not isinstance(raw, dict):
        return errors + ["invalid scenario file"]
    if any(scn.get(k, "") != raw.get(k, "") for k in ("workload", "setup", "recover", "retry")):
        errors.append("scenario commands changed")
    if (scn.get("timeout", 60) != int(raw.get("timeout", 60))
            or scn.get("acks", {}) != (raw.get("acks") or {})):
        errors.append("check budget or acknowledgment contract changed")
    if raw["name"] != name or set(raw.get("files") or {}) != set(files):
        errors.append("wrong scenario or file set")
    if scn.get("retry", ""):
        retry = [scenario.Rule.from_json(r) for r in scn.get("retry_rules", [])]
        wanted = [scenario.Rule.from_json(r) for r in raw.get("retry_rules", [])]
        if not wanted:
            wanted = [scenario.Rule(r["name"], r["check"]) for r in raw["rules"]]
        if retry != wanted or scn.get("retry_statuses", [0]) != [int(n) for n in raw.get("retry_statuses", [0])]:
            errors.append("retry checks or accepted exit statuses changed")
    templates = [scenario.Rule.from_json(r) for r in raw["rules"]]
    expected = pipeline.expand_rules(templates, doc["acks"])
    actual = [scenario.Rule.from_json(r) for r in scn["rules"]]
    if expected != actual or doc["rule_templates"] != [r.to_json() for r in templates]:
        errors.append("rule definitions or bound operations differ")
    if set(scn["acks"]) != {a["name"] for a in doc["acks"]}:
        errors.append("missing or unexpected acknowledgment")
    names = {r.name for r in expected}
    for state in doc["states"].values():
        if (not state["analysed"] or set(state["rules"]) != names or
                any(r.get("status") is None or r["ok"] != (r["status"] == 0)
                    for r in state["rules"].values())):
            errors.append("unanalysed state or missing rule outcome")
            break
    cuts = doc.get("live_cuts", [])
    if any(not c["analysed"] or c.get("ack_differences") or not c.get("matching_calls")
           or set(c["rules"]) != names for c in cuts):
        errors.append("unresolved live cut")
    if len({pipeline._live_key(c) for c in cuts}) != len(cuts):
        errors.append("duplicate live cuts")
    if any(pipeline.live_plan(f) and (f.get("live") or {}).get("status") != "confirmed"
           for f in doc["findings"]):
        errors.append("missing required confirmation")
    if not errors:
        checked = pipeline.judge_doc(deepcopy(doc))
        if checked["incomplete"] or checked["findings"] != doc["findings"]:
            errors.append("saved verdict differs from re-evaluation")
    return errors
