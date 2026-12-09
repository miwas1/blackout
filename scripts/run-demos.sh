#!/usr/bin/env bash
# Run every demo scenario on a real QNX 8.0 guest and print one line per scenario,
# then confirm the findings with real power cuts and write the comparison pages.
# Every number quoted in the README comes from this script's output and the reports it
# leaves in runs/. Needs: make (target binaries), scripts/build-guest.sh (guest image).
cd "$(dirname "$0")/.." || exit 1
. "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh" >/dev/null
make -s || exit 1

scenarios="demos/meterd/recharge-buggy.yml demos/meterd/recharge-fixed.yml
           demos/config/update-buggy.yml demos/config/update-fixed.yml"
# The SQLite demo is optional: it needs the upstream source, which demos/sqlite/fetch.sh downloads.
if [ -f demos/sqlite/vendor/sqlite3.c ]; then
    make -s sqlite || exit 1
    scenarios="$scenarios demos/sqlite/ledger-sync-off.yml demos/sqlite/ledger-sync-full.yml
               demos/sqlite/ledger-sync-extra.yml"
else
    echo "(skipping the SQLite demo: run demos/sqlite/fetch.sh to include it)"
fi

mkdir -p runs
status=0
for scenario in $scenarios; do
    ./bin/blackout run "$scenario" >/dev/null 2>runs/demo.err
    code=$?
    [ $code -eq 2 ] && { cat runs/demo.err; status=2; }
    # For every finding that has one, really cut the power and see whether QNX comes back
    # the way the reconstruction said.
    name=$(sed -n 's/^name:[[:space:]]*//p' "$scenario")
    [ $code -eq 1 ] && ./bin/blackout confirm "runs/$name" >/dev/null 2>>runs/demo.err
    python3 - "$scenario" "$code" <<'PY'
import json, re, sys
scenario, code = sys.argv[1], sys.argv[2]
name = re.search(r"^name:\s*(\S+)", open(scenario).read(), re.M).group(1)
try:
    d = json.load(open("runs/%s/results.json" % name))
except FileNotFoundError:
    print("%-34s did not run (exit %s)" % (name, code)); sys.exit()
classes = {}
for f in d["findings"]:
    classes[f["class"]] = classes.get(f["class"], 0) + 1
states = sum(1 for c in d["calls"] if c["state"]) + 1
print("%-34s exit %s  calls %-2d states %-2d distinct %-2d pairs %-2d findings %d%s" % (
    name, code, len(d["calls"]), states, len(d["states"]), d["pairs_checked"], len(d["findings"]),
    "  (" + ", ".join("%d %s" % (n, c) for c, n in classes.items()) + ")" if classes else ""))
cuts = d.get("live_cuts", [])
if cuts:
    planned = [f for f in d["findings"] if f.get("live")]
    confirmed = sum(1 for f in planned if f["live"]["status"] == "confirmed")
    print("%-34s real power cuts %d; findings confirmed by one: %d of %d that have a cut"
          % ("", len(cuts), confirmed, len(planned)))
PY
done

# Before-and-after pages for the two demos that have a buggy and a fixed build.
./bin/blackout compare runs/prepaid-meter-recharge runs/prepaid-meter-recharge-fixed
./bin/blackout compare runs/gateway-config-update runs/gateway-config-update-fixed
rm -f runs/demo.err
exit $status
