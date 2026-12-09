#!/usr/bin/env bash
# Build the QNX 8.0 x86_64 guest image Blackout boots, using QNX's mkqnximage.
# Output goes to guest/ (ignored by git: it contains QNX software and must not be committed).
# Needs QNX SDP 8.0; override its location with QNX_BASE=/path/to/qnx800.
set -e
cd "$(dirname "$0")/.."
. "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh" >/dev/null

mkdir -p guest/keys guest/base
if [ ! -f guest/keys/id_ed25519 ]; then
    ssh-keygen -q -t ed25519 -N "" -C blackout-guest -f guest/keys/id_ed25519
fi
cd guest/base
mkqnximage --type=qemu --arch=x86_64 --hostname=blackout --ip=dhcp --cpu=2 --ram=1G \
    --graphics=no --ssh-ident="$PWD/../keys/id_ed25519.pub" --noprompt
echo "Guest image ready in guest/base/output"
