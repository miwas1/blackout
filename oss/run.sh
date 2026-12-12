#!/usr/bin/env bash
# Run one or more projects (flashdb vim) or individual scenarios (oss/vim/wq.yml).
# Build first with oss/build.sh. Every invocation owns a new evidence directory.
set -eo pipefail
cd "$(dirname "$0")/.."
(( $# )) || { echo "Usage: oss/run.sh PROJECT|SCENARIO.yml ..." >&2; exit 2; }
shopt -s nullglob
scenarios=()
for project in "$@"; do
    case "$project" in
        *.yml) inputs=("$project") ;;
        *) inputs=(oss/"$project"/*.yml) ;;
    esac
    (( ${#inputs[@]} )) || { echo "No scenarios for $project" >&2; exit 2; }
    scenarios+=("${inputs[@]}")
done
# Parse before starting any VM. Never use an unchecked name as a path.
names_text=$(python3 - "${scenarios[@]}" <<'PY'
import re
import sys
from blackout import scenario

seen = set()
for path in sys.argv[1:]:
    try:
        name = scenario.load(path).name
    except (OSError, scenario.ScenarioError) as error:
        sys.exit(str(error))
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name) or name in seen:
        sys.exit("Unsafe or duplicate scenario name in " + path)
    seen.add(name)
    print(name)
PY
)
mapfile -t names <<< "$names_text"
. "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh" >/dev/null
mkdir -p runs
root=$(mktemp -d runs/oss-XXXXXXXX)
echo "Saving evidence in $root"
for i in "${!scenarios[@]}"; do
    name=${names[i]}
    printf 'running %-36s' "$name"
    code=0
    ./bin/blackout run --confirm --out "$root/$name" "${scenarios[i]}" >"$root/$name.out" 2>"$root/$name.err" || code=$?
    case $code in
        0) echo "no findings" ;;
        1) echo "findings, checking confirmations" ;;
        *) echo "exit $code" >&2; tail "$root/$name.err" >&2; exit "$code" ;;
    esac
done
python3 oss/check.py --runs "$root" "${names[@]}"
