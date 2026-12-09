#!/usr/bin/env bash
# Phase 0 environment check for Blackout (Linux host).
# Prints PASS or FAIL for each prerequisite and exits non-zero if any is missing.
# Changes nothing on the machine. Override the SDP location with QNX_BASE=/path/to/qnx800.
set -u

QNX_BASE="${QNX_BASE:-$HOME/qnx800}"
fail=0
pass() { printf 'PASS  %s\n' "$1"; }
miss() { printf 'FAIL  %s\n      fix: %s\n' "$1" "$2"; fail=1; }

# 1. QNX SDP 8.0 and its environment script
if [ -f "$QNX_BASE/qnxsdp-env.sh" ]; then
    # shellcheck disable=SC1091
    . "$QNX_BASE/qnxsdp-env.sh" >/dev/null 2>&1
    pass "QNX SDP environment script found at $QNX_BASE/qnxsdp-env.sh"
else
    miss "QNX SDP 8.0 not found at $QNX_BASE" \
         "install it with QNX Software Center (see README), or set QNX_BASE"
fi

# 2. qcc cross-compiles a program for QNX x86_64
if command -v qcc >/dev/null 2>&1; then
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    printf '#include <stdio.h>\nint main(void){puts("hello");return 0;}\n' >"$tmp/hello.c"
    if qcc -Vgcc_ntox86_64 -o "$tmp/hello" "$tmp/hello.c" 2>"$tmp/err"; then
        kind="built"
        command -v file >/dev/null 2>&1 && kind=$(file -b "$tmp/hello" | cut -d, -f1-2)
        pass "qcc builds for x86_64 ($kind)"
    else
        miss "qcc could not build for x86_64" "$(head -n 3 "$tmp/err" | tr '\n' ' ')"
    fi
else
    miss "qcc is not on PATH" "source $QNX_BASE/qnxsdp-env.sh"
fi

# 3. mkqnximage, used to build the guest image
if command -v mkqnximage >/dev/null 2>&1; then
    pass "mkqnximage found"
else
    miss "mkqnximage is not on PATH" "it ships with QNX SDP 8.0; source qnxsdp-env.sh"
fi

# 4. QEMU with the blklogwrites block driver
if command -v qemu-system-x86_64 >/dev/null 2>&1; then
    pass "$(qemu-system-x86_64 --version | head -n 1)"
    if qemu-system-x86_64 -drive format=help 2>&1 | tr ' ' '\n' | grep -qx blklogwrites; then
        pass "QEMU supports the blklogwrites block driver"
    else
        miss "this QEMU build lacks blklogwrites" "use a distribution build of QEMU 4.0 or later"
    fi
else
    miss "qemu-system-x86_64 is not installed" "sudo apt-get install -y qemu-system-x86 qemu-utils"
fi
for tool in qemu-img qemu-io; do
    if command -v "$tool" >/dev/null 2>&1; then
        pass "$tool found"
    else
        miss "$tool is not installed" "sudo apt-get install -y qemu-utils"
    fi
done

# 5. KVM
if [ ! -e /dev/kvm ]; then
    miss "/dev/kvm does not exist" "enable hardware virtualisation (on WSL2: nestedVirtualization=true)"
elif [ -r /dev/kvm ] && [ -w /dev/kvm ]; then
    pass "KVM is usable by $(id -un)"
elif getent group kvm | cut -d: -f4 | tr ',' '\n' | grep -qx "$(id -un)"; then
    pass "KVM: $(id -un) is in group kvm (not active in this shell; use 'sg kvm -c ...' or log in again)"
else
    miss "/dev/kvm is not accessible to $(id -un)" "sudo usermod -aG kvm $(id -un)"
fi

if [ "$fail" -eq 0 ]; then
    echo "Environment ready."
else
    echo "Environment not ready: fix the FAIL lines above and run this again."
fi
exit "$fail"
