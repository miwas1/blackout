#!/usr/bin/env bash
# Run the meter and gateway demos plus optional SQLite on a real QNX 8.0 guest and print one line per scenario,
# then confirm the findings with real power cuts and write the comparison pages.
# For all 15 scenarios, use scripts/validate.sh.
cd "$(dirname "$0")/.." || exit 1
. "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh" >/dev/null
make -s || exit 1

# Each entry is "<scenario>:<expected-exit-code>" so regressions (like a buggy demo
# unexpectedly passing with exit 0) fail this script.
scenarios="demos/meterd/recharge-buggy.yml:1 demos/meterd/recharge-fixed.yml:0
           demos/config/update-buggy.yml:1 demos/config/update-fixed.yml:0"
# The SQLite demo is optional: it needs the upstream source, which demos/sqlite/fetch.sh downloads.
if [ -f demos/sqlite/vendor/sqlite3.c ]; then
    make -s sqlite || exit 1
    scenarios="$scenarios demos/sqlite/ledger-sync-off.yml:1 demos/sqlite/ledger-sync-full.yml:1
               demos/sqlite/ledger-sync-extra.yml:0"
else
    echo "(skipping the SQLite demo: run demos/sqlite/fetch.sh to include it)"
fi

mkdir -p runs
status=0
run_root=$(mktemp -d runs/demos-XXXXXX) || exit 1
names=()
for entry in $scenarios; do
    scenario="${entry%:*}"
    expected="${entry##*:}"
    name=$(sed -n 's/^name:[[:space:]]*//p' "$scenario")
    ./bin/blackout run "$scenario" --out "$run_root/$name" --confirm >/dev/null 2>"$run_root/demo.err"
    code=$?
    names+=("$name")
    echo "$name $code" >> "$run_root/validate.codes"
    if [ "$code" -eq 2 ]; then
        cat "$run_root/demo.err"
        status=2
    elif [ "$code" -ne "$expected" ]; then
        echo "ASSERTION FAILED: $scenario exited $code, expected $expected" >&2
        [ "$status" -eq 0 ] && status=1
    fi
    python3 - "$scenario" "$code" "$run_root" <<'PY2'
import json, os, re, sys
scenario, code = sys.argv[1], sys.argv[2]
name = re.search(r"^name:\s*(\S+)", open(scenario).read(), re.M).group(1)
try:
    d = json.load(open(os.path.join(run_root, name, "results.json")))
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
PY2
done

python3 scripts/validate.py --runs "$run_root" --codes "$run_root/validate.codes" "${names[@]}" || exit 1
# Before-and-after pages for the two demos that have a buggy and a fixed build.
./bin/blackout compare "$run_root/prepaid-meter-recharge" "$run_root/prepaid-meter-recharge-fixed"
./bin/blackout compare "$run_root/gateway-config-update" "$run_root/gateway-config-update-fixed"
echo "Saved demo runs in $run_root"
exit $status
