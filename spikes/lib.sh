#!/bin/bash
# Throwaway helpers for the Phase 1 gates. Source it:  . spikes/lib.sh
# Needs the image built into guest/base and the key in guest/keys (see NOTES/phase0.md).

SPIKES=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(dirname "$SPIKES")
GUEST=$ROOT/guest
KEY=$GUEST/keys/id_ed25519
SSHO=(-i "$KEY" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null
      -o LogLevel=ERROR -o ConnectTimeout=8)
MAC=52:54:00:b6:2e:2d

# guest_start <rundir> <ssh-port> [extra qemu args...]
# Boots a fresh QNX guest on a throwaway overlay of the built system disk.
guest_start() {
    local run=$1 port=$2
    shift 2
    mkdir -p "$run"
    rm -f "$run/qemu.pid" "$run/console.out" "$run/qmp.sock" "$run/sys.qcow2"
    qemu-img create -q -f qcow2 -b "$GUEST/base/output/disk-qemu" -F raw "$run/sys.qcow2" || return 1
    local args=(-smp 2 -enable-kvm -cpu host -m 1G
        -drive file=sys.qcow2,if=ide,id=drv0
        -netdev "user,id=net0,hostfwd=tcp:127.0.0.1:$port-:22"
        -device "virtio-net-pci,netdev=net0,mac=$MAC"
        -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0
        -kernel "$GUEST/base/output/ifs.bin"
        -display none -serial file:console.out -monitor none
        -qmp unix:qmp.sock,server=on,wait=off
        -pidfile qemu.pid -daemonize "$@")
    {
        echo '#!/bin/bash'
        printf 'cd %q || exit 1\n' "$run"
        printf 'exec qemu-system-x86_64'
        printf ' %q' "${args[@]}"
        echo
    } >"$run/start.sh"
    chmod +x "$run/start.sh"
    if [ -w /dev/kvm ]; then
        "$run/start.sh" || return 1
    else
        # This shell predates the kvm group membership; a fresh WSL session has it.
        /mnt/c/Windows/System32/wsl.exe -d "$WSL_DISTRO_NAME" -e "$run/start.sh" 2>&1 | tr -d '\r\0'
    fi
    guest_wait "$port"
}

guest_wait() {
    local port=$1 i
    for i in $(seq 1 80); do
        guest_ssh "$port" true 2>/dev/null && return 0
        sleep 0.5
    done
    echo "guest on port $port did not answer" >&2
    return 1
}

guest_ssh() {
    local port=$1
    shift
    ssh -p "$port" "${SSHO[@]}" root@127.0.0.1 "$@"
}

# guest_put <port> <guest-dir> <files...>
guest_put() {
    local port=$1 dest=$2
    shift 2
    guest_ssh "$port" "mkdir -p $dest" && scp -q -P "$port" "${SSHO[@]}" "$@" "root@127.0.0.1:$dest/"
}

# guest_kill <rundir>: the power cut. SIGKILL to QEMU, no guest shutdown.
guest_kill() {
    local run=$1 pid
    pid=$(cat "$run/qemu.pid" 2>/dev/null) || return 0
    kill -9 "$pid" 2>/dev/null
    while kill -0 "$pid" 2>/dev/null; do sleep 0.05; done
}

# Data disk through blklogwrites: data.raw and data.log in the run directory.
# $1 = bus kind: ide (default) or ahci.
logged_disk_args() {
    local dev="ide-hd,drive=dlogged,bus=ide.0,unit=1"
    local pre=()
    if [ "${1:-ide}" = ahci ]; then
        pre=(-device ahci,id=ahci0)
        dev="ide-hd,drive=dlogged,bus=ahci0.0"
    fi
    echo "${pre[@]}" \
        -blockdev driver=file,filename=data.raw,node-name=dfile \
        -blockdev driver=file,filename=data.log,node-name=dlog \
        -blockdev driver=blklogwrites,node-name=dlogged,file=dfile,log=dlog,log-super-update-interval=1 \
        -device "$dev"
}

# Data disk attached directly, no logging. $1 = image path.
plain_disk_args() {
    echo -drive "file=$1,format=raw,if=none,id=d1" -device ide-hd,drive=d1,bus=ide.0,unit=1
}

# Tools copied to every guest: our qcc builds plus SDP tools the stock image lacks.
guest_tools() {
    local port=$1
    guest_put "$port" /data/bo "$SPIKES"/build/* \
        "$QNX_TARGET/x86_64/sbin/mkqnx6fs" "$QNX_TARGET/x86_64/usr/bin/chattr"
}
