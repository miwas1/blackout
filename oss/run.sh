#!/usr/bin/env bash
# Run the open-source scenarios on real QNX 8.0 guests, cut the power for real for every
# finding that has a cut, and compare with the predictions in oss/expected.json.
#
#   oss/run.sh flashdb            every scenario under oss/flashdb/
#   oss/run.sh flashdb lmdb vim   several projects
#
# Build first with oss/build.sh. Reports land in runs/<scenario-name>/report.html.
cd "$(dirname "$0")/.." || exit 1
. "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh" >/dev/null
mkdir -p runs
names=""
for project in "$@"; do
    for scenario in oss/"$project"/*.yml; do
        name=$(sed -n 's/^name:[[:space:]]*//p' "$scenario")
        printf 'running %-36s' "$name"
        ./bin/blackout run "$scenario" >"runs/$name.out" 2>"runs/$name.err"
        code=$?
        if [ "$code" -eq 1 ]; then
            ./bin/blackout confirm "runs/$name" >>"runs/$name.out" 2>>"runs/$name.err"
            echo "findings; real power cuts done"
        elif [ "$code" -eq 2 ]; then
            echo "did not run: $(tail -1 "runs/$name.err")"
        else
            echo "exit $code"
        fi
        names="$names $name"
    done
done
echo
# shellcheck disable=SC2086
python3 oss/check.py $names
