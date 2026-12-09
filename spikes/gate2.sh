#!/bin/bash
# Throwaway (Phase 1), gate 2: what is on disk after a power cut (SIGKILL to QEMU)?
#   a) write A, write B, fsync A only, cut
#   b) write A, cut at once
#   c) write A, wait past the snapshot period, cut
# Usage: gate2.sh <a|b|c> <trials>
cd "$(dirname "$0")/.." || exit 1
. "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh" >/dev/null
. spikes/lib.sh

case "$1" in
a) ACTION='echo AAA > /bo/A; echo BBB > /bo/B; /data/bo/fsyncf /bo/A' ;;
b) ACTION='echo AAA > /bo/A' ;;
c) ACTION='echo AAA > /bo/A; sleep 13' ;;
*) echo "usage: gate2.sh <a|b|c> <trials>"; exit 2 ;;
esac
TRIALS=${2:-1}

for t in $(seq 1 "$TRIALS"); do
    R=$GUEST/g2/$1$t
    rm -rf "$R"
    mkdir -p "$R"
    python3 spikes/mkdisk.py "$R/data.raw" 64 >/dev/null
    guest_start "$R" 2241 $(plain_disk_args data.raw) || exit 1
    guest_tools 2241
    # Format, mount, and make the empty filesystem the stable snapshot.
    guest_ssh 2241 '/data/bo/mkqnx6fs -q /dev/hd1t179 && mount -t qnx6 /dev/hd1t179 /bo &&
                    echo base > /bo/base && /data/bo/fsyncf /bo/base >/dev/null' || exit 1
    guest_ssh 2241 "$ACTION" >/dev/null
    guest_kill "$R"

    guest_start "$R/v" 2242 $(plain_disk_args "$R/data.raw") || exit 1
    printf 'case %s trial %d: ' "$1" "$t"
    guest_ssh 2242 'chkqnx6fs /dev/hd1t179 >/dev/null 2>&1; c=$?
        mount -t qnx6 /dev/hd1t179 /bo || echo MOUNT-FAILED
        for f in base A B; do [ -e /bo/$f ] && printf "%s=present " $f || printf "%s=absent " $f; done
        echo "chkqnx6fs=$c"'
    guest_kill "$R/v"
done
