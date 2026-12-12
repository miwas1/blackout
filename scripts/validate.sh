#!/usr/bin/env bash
# All 15 scenarios by default. Supply demo directories for a targeted run.
set -eo pipefail
cd "$(dirname "$0")/.."
. "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh" >/dev/null
make -s
if (( !$# )); then
    set -- demos/meterd demos/config demos/appupdate demos/diaglog demos/tqueue demos/alarm demos/sqlite
fi
for dir in "$@"; do
    if [[ ${dir%/} == demos/sqlite ]]; then
        [[ -f demos/sqlite/vendor/sqlite3.c ]] || {
            echo "Full validation requires SQLite. Run ./demos/sqlite/fetch.sh first." >&2
            exit 2
        }
        make -s sqlite
    fi
done
mkdir -p runs
run_root=$(mktemp -d runs/validation-XXXXXXXX)
echo "Saving validation runs in $run_root"
names=()
for dir in "$@"; do
    for scenario in "$dir"/*.yml; do
        name=$(sed -n 's/^name:[[:space:]]*//p' "$scenario")
        [[ $name =~ ^[a-zA-Z0-9][.a-zA-Z0-9_-]*$ && ! -e $run_root/$name ]] || exit 2
        printf 'running %-34s' "$name"
        code=0
        ./bin/blackout run "$scenario" --out "$run_root/$name" --confirm >"$run_root/$name.out" 2>"$run_root/$name.err" || code=$?
        echo "$name $code" >> "$run_root/validate.codes"
        echo "exit $code"
        if (( code > 1 )); then tail "$run_root/$name.err" >&2; fi
        names+=("$name")
    done
done
echo "Saved validation runs in $run_root"
python3 scripts/validate.py --runs "$run_root" --codes "$run_root/validate.codes" "${names[@]}"
