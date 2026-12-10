#!/usr/bin/env bash
# Run the open-source scenarios on real QNX 8.0 guests, cut the power for real for every
# finding that has a cut, and compare with the predictions in oss/expected.json.
#
#   oss/run.sh flashdb            every scenario under oss/flashdb/
#   oss/run.sh flashdb vim        several projects
#   oss/run.sh oss/vim/wq.yml     one scenario file
#
# Build first with oss/build.sh. Reports land in runs/<scenario-name>/report.html.
cd "$(dirname "$0")/.." || exit 1
. "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh" >/dev/null
mkdir -p runs
names=""
for project in "$@"; do
    case "$project" in *.yml) list=$project ;; *) list=$(echo oss/"$project"/*.yml) ;; esac
    for scenario in $list; do
        name=$(sed -n 's/^name:[[:space:]]*//p' "$scenario")
        printf 'running %-36s' "$name"
        # Blackout does not overwrite an earlier run; a second run would land in a folder
        # with a random suffix. Remove the earlier one so the result is always runs/<name>.
        rm -rf "runs/$name"
        ./bin/blackout run --out "runs/$name" "$scenario" >"runs/$name.out" 2>"runs/$name.err"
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
