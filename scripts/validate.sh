#!/usr/bin/env bash
# Test Blackout itself on real QNX 8.0 guests.
#
# Runs every scenario that demos/expected.json has an expectation for, cuts the power for
# real for every finding that has a cut, then compares what Blackout reported with what was
# written down beforehand (scripts/validate.py). Exit status 0 means every scenario matched.
#
#   scripts/validate.sh                 all scenarios
#   scripts/validate.sh demos/alarm     only the scenarios under one demo directory
cd "$(dirname "$0")/.." || exit 1
. "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh" >/dev/null
make -s || exit 1

dirs="${*:-demos/meterd demos/config demos/appupdate demos/diaglog demos/tqueue demos/alarm demos/sqlite}"
mkdir -p runs
: > runs/validate.codes
names=""
for dir in $dirs; do
    if [ "$dir" = demos/sqlite ]; then
        # Optional: needs the upstream source that demos/sqlite/fetch.sh downloads.
        [ -f demos/sqlite/vendor/sqlite3.c ] || { echo "(skipping demos/sqlite: run demos/sqlite/fetch.sh to include it)"; continue; }
        make -s sqlite || exit 1
    fi
    for scenario in "$dir"/*.yml; do
        name=$(sed -n 's/^name:[[:space:]]*//p' "$scenario")
        printf 'running %-34s' "$name"
        ./bin/blackout run "$scenario" >/dev/null 2>runs/validate.err
        code=$?
        echo "$name $code" >> runs/validate.codes
        if [ "$code" -eq 2 ]; then
            echo "did not run:"; cat runs/validate.err
        elif [ "$code" -eq 1 ]; then
            ./bin/blackout confirm "runs/$name" >/dev/null 2>>runs/validate.err
            echo "findings; real power cuts done"
        else
            echo "exit $code"
        fi
        names="$names $name"
    done
done
echo
# shellcheck disable=SC2086
python3 scripts/validate.py --codes runs/validate.codes $names
