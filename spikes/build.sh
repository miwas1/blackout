#!/bin/bash
# Throwaway (Phase 1): build the target-side test tools with qcc for QNX 8.0 x86_64.
set -e
cd "$(dirname "$0")"
. "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh" >/dev/null
mkdir -p build
for src in t/*.c; do
    name=$(basename "$src" .c)
    case "$name" in
    lib*) qcc -Vgcc_ntox86_64 -Wall -O1 -shared -fPIC -o "build/$name.so" "$src" ;;
    *) qcc -Vgcc_ntox86_64 -Wall -O1 -o "build/$name" "$src" ;;
    esac
    echo "built $name"
done
