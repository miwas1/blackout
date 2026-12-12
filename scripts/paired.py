"""Count paired outcomes from an existing 15-scenario Blackout sweep. Reads files only.

From the repository root, run
    python3 scripts/paired.py runs/sweep-2026-12-10

For a new campaign, pass its sweep directory and keep it separate from older runs.
Only immediate and waited boundary cuts are counted. Staged cuts and post-retry
checks answer different questions. Missing evidence stops the count.
"""
import argparse
import csv
from collections import Counter
import json
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inspect(doc, rows=None):
    name = doc["scenario"]["name"]
    require(doc["workload_status"] == 0 and not doc["not_analysed"] and not doc.get("incomplete"),
            f"{name} has an incomplete recording")
    calls, rules = doc["calls"], doc["scenario"]["rules"]
    require(rules and len({r["name"] for r in rules}) == len(rules), f"{name} has invalid rules")
    states = [doc["initial_state"]] + [call["state"] for call in calls]
    cuts = [c for c in doc["live_cuts"] if c.get("snapshot_after") is None]
    actual = Counter((c["after_call"], c["waited_for_timer"]) for c in cuts)
    expected = Counter((i, wait) for i in range(len(states)) for wait in (False, True))
    require(actual == expected, f"{name} has missing or duplicate cuts, or cuts outside the trace")
    counts = Counter()
    for cut in cuts:
        t = cut["after_call"]
        label = f"{name}, call {t}, wait={cut['waited_for_timer']}"
        require(cut["analysed"] and not cut.get("ack_differences"), label + " lacks evidence")
        seen = {(a["name"], a.get("id")) for a in cut["acks"] if a["after_call"] <= t}
        recorded = {(a["name"], a.get("id")) for a in doc["acks"] if a["after_call"] <= t}
        require(seen == recorded, label + " diverged from the recorded acknowledgments")
        counts["cuts"] += 1
        healthy = all(cut[step]["status"] == 0 for step in ("chkqnx6fs", "mount", "recover"))
        counts["healthy"] += int(healthy)
        plain, ack = False, False
        for rule in rules:
            item = cut["rules"][rule["name"]]
            require(item["status"] is not None and item["ok"] == (item["status"] == 0),
                    label + " lacks a consistent rule result")
            if not item["ok"]:
                if not rule.get("after_ack"):
                    plain = True
                elif (rule["after_ack"], rule.get("operation_id")) in seen:
                    ack = True
        if healthy and (plain or ack):
            counts["missed"] += 1
            counts["plain" if plain else "ack_only"] += 1
        # Independently compare saved output at all eligible positions.
        last = max([0] + [c["k"] for c in calls[:t] if c["own_sync"]])
        matches = set()
        for sid in set(states[last:t+1]) - {None}:
            state = doc["states"][sid]
            if (state["analysed"] and state["recover"]["output"] == cut["recover"]["output"]
                and all((state["rules"][r["name"]][k] == cut["rules"][r["name"]][k])
                        for r in rules for k in ("ok", "output"))):
                matches.add(sid)
        require(matches == {states[i] for i in cut["matching_calls"]} and matches,
                label + " lacks the reported exact output match")
        counts["ambiguous"] += int(len(matches) > 1)
        if rows is not None:
            rows.append([name, t, int(cut["waited_for_timer"]), int(healthy),
                         int(plain), int(ack and not plain), len(matches)])
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sweep", type=Path)
    parser.add_argument("--expected", type=Path, default=Path("demos/expected.json"))
    parser.add_argument("--csv", type=Path, help="export one sanitized row per boot")
    args = parser.parse_args()
    rows = [["scenario", "after_call", "waited", "healthy", "plain_failed",
             "ack_only_failed", "compatible_images"]]
    names = sorted(k for k in json.loads(args.expected.read_text()) if not k.startswith("_"))
    require(len(names) == 15, "This audit expects the reviewed 15-scenario suite.")
    totals = Counter()
    columns = ("cuts", "healthy", "plain", "ack_only", "missed", "ambiguous")
    print("Scenario".ljust(34), *(k.rjust(9) for k in columns))
    for name in names:
        doc = json.loads((args.sweep / name / "results.json").read_text())
        require(doc["scenario"]["name"] == name, f"Wrong scenario in {name}")
        counts = inspect(doc, rows)
        print(name.ljust(34), *(str(counts[k]).rjust(9) for k in columns))
        totals.update(counts)
        totals["affected"] += int(bool(counts["missed"]))
    if args.csv:
        with args.csv.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)
    print("Total".ljust(34), *(str(totals[k]).rjust(9) for k in columns))
    print("Scenarios with missed failures", totals["affected"], "of", len(names))
    print("Missed = healthy boots failing a plain rule or only an applicable acknowledgment rule.")
    print("Ambiguous = recovery and rule output match more than one distinct reconstructed state.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise SystemExit(f"Cannot verify the sweep. {exc}")
