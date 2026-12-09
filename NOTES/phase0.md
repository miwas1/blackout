# Phase 0: environment

Run on 9 Dec 2026. Output is quoted as captured, except that the local account name is
replaced by `user`. Host: Ubuntu 26.04.1 LTS on WSL2, kernel 6.18.33.2-microsoft-standard-WSL2,
8 CPUs, 15 GB RAM. Re-check at any time with `scripts/check-env.sh`.

## Status

First pass (morning of 9 Dec) found no QNX SDP, no QEMU and no KVM access. The owner then
installed all three. Current state:

| Item | Result |
| --- | --- |
| QNX SDP 8.0 | Installed at `~/qnx800` through QNX Software Center 2.0.4 (QNX Everywhere licence). |
| qcc builds for x86_64 | Pass. qcc 12.2.0, target `gcc_ntox86_64`. |
| QEMU installed | Pass. QEMU 10.2.1 from Ubuntu. |
| QEMU has blklogwrites | Pass. |
| KVM usable | Pass, with a note: see "KVM in this session" below. |
| QNX guest boots and is reachable | Pass. QNX 8.0.0 x86_64 under KVM, SSH as root with a project key. |
| qcc-built program runs on the guest | Pass. |

`scripts/check-env.sh` reports every item PASS.

## Evidence from the first pass (before the installs)

### No QNX SDP on the machine

```
$ ls -d ~/qnx* /opt/qnx* ~/QNX*            # nothing
$ find / -xdev -maxdepth 5 \( -name qnxsdp-env.sh -o -name qnx800 -o -name 'qnxsoftwarecenter*' -o -name .qnx \)
                                           # nothing
$ which qcc q++ ntox86_64-gcc mkqnximage   # nothing
```

The Windows side (`/mnt/c/Users/*`, `/mnt/c/Program Files`) has no QNX directory either.

### QEMU not installed, sudo needs a password

```
$ which qemu-system-x86_64 qemu-img qemu-io
$ apt-cache policy qemu-system-x86
qemu-system-x86:
  Installed: (none)
  Candidate: 1:10.2.1+ds-1ubuntu3.4
$ sudo -n true
sudo: interactive authentication is required
```

### KVM present but not accessible

```
$ ls -l /dev/kvm
crw-rw---- 1 root kvm 10, 232 Dec  7 08:12 /dev/kvm
$ id
uid=1000(user) gid=1000(user) groups=1000(user),4(adm),24(cdrom),27(sudo),30(dip),46(plugdev),100(users)
$ getent group kvm
kvm:x:991:
$ grep -m1 -o -E 'vmx|svm' /proc/cpuinfo
vmx
$ cat /sys/module/kvm_intel/parameters/nested
Y
```

### The Ubuntu QEMU package supports blklogwrites

The package and its missing libraries were fetched with `apt-get download` and unpacked with
`dpkg -x` into a scratch directory, then run with `LD_LIBRARY_PATH`. Nothing was installed.

```
$ qemu-system-x86_64 --version
QEMU emulator version 10.2.1 (Debian 1:10.2.1+ds-1ubuntu3.4)
$ qemu-system-x86_64 -drive format=help | tr ' ' '\n' | grep -E '^(blklogwrites|blkdebug|qcow2|raw)$'
blkdebug
blklogwrites
qcow2
raw
$ qemu-system-x86_64 -accel help
Accelerators supported in QEMU binary: tcg mshv kvm
```

### blklogwrites log format, checked with qemu-io (host only, no guest)

```
$ truncate -s 8M disk.raw; truncate -s 64M log.raw
$ qemu-io --image-opts driver=blklogwrites,file.driver=file,file.filename=disk.raw,\
log.driver=file,log.filename=log.raw,log-super-update-interval=1 \
  -c "write -P 0xaa 0 4k" -c "write -P 0xbb 64k 8k" -c "flush" -c "write -P 0xcc 1M 512"
```

Parsed with a throwaway Python reader:

```
header: magic=0x6a736677736872 version=1 nr_entries=6 sectorsize=512
entry 0: sector=0 nr_sectors=8 flags=0(write) data_len_field=0 payload_bytes=4096 first_byte=aa
entry 1: sector=128 nr_sectors=16 flags=0(write) data_len_field=0 payload_bytes=8192 first_byte=bb
entry 2: sector=0 nr_sectors=0 flags=1(FLUSH) data_len_field=0 payload_bytes=0 first_byte=-
entry 3: sector=0 nr_sectors=0 flags=1(FLUSH) data_len_field=0 payload_bytes=0 first_byte=-
entry 4: sector=2048 nr_sectors=1 flags=0(write) data_len_field=0 payload_bytes=512 first_byte=cc
entry 5: sector=0 nr_sectors=0 flags=1(FLUSH) data_len_field=0 payload_bytes=0 first_byte=-
log bytes consumed: 16384
```

What this confirms and corrects against the brief:

- Header magic, version, entry count and sector size are as the brief says.
- With `log-super-update-interval=1` the header's entry count was current (6 of 6).
- **Correction:** the per-entry `data_len` field is 0 for ordinary writes. The payload that
  follows an entry is `nr_sectors * sectorsize` bytes. Flush entries carry no payload.
  A first attempt that trusted `data_len` mis-parsed the second entry. See NOTES/decisions.md.
- One explicit flush produced two FLUSH entries, and closing the image produced another.
  Rebuild must tolerate repeated flushes; de-duplicating states by hash covers it.
- Not exercised here: DISCARD and write-zeroes entries. Check their layout when the guest
  produces them.

## From the QNX 8.0 documentation (read, not yet tested on a guest)

Sources: `fs-qnx6.so` in the Utilities Reference, and "Snapshots" in the User's Guide
(https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.user_guide/topic/fsystems_QNX6_snapshots.html).

- Snapshots are made on a global `sync()`, on `fsync()` of any file in the filesystem, on
  `mount -ur`, and from the `snapshot=` timer (default 10 seconds).
- Holding snapshots off uses the `DCMD_FSYS_FILE_FLAGS` devctl. Per file descriptor it adjusts
  a `QNX6FS_SNAPSHOT_HOLD` count; the filesystem takes no snapshot while the sum of all counts
  is non-zero. Holds are undone when the descriptor closes or the process exits. A global
  switch also exists (`FS_FLAGS_COMMITTING`, or `chattr -snapshot <mountpoint>`).
- The mount option `hold=allow|root|deny` says who may hold; the default is `root`.
- While a hold is active, an explicit snapshot attempt fails with `EAGAIN` unless the
  filesystem was mounted with `hold-eagain=1`.
- The documentation advises an `fsync()` before disabling and after re-enabling snapshots.
- `sync=mandatory` is the default: a read/write mount needs a device that supports flush.

Consequences to carry into Phase 1 and the model:

- The fixed meterd can hold snapshots across its two writes, release, then `fsync`.
- The interposer must trace hold and release. It cannot force a snapshot inside a hold, and
  the timer cannot land there either, so those positions are unreachable rather than unknown.
- `mkqnximage` documents QEMU on an Ubuntu host for x86-64 guests, and images it builds
  include `root` and `qnxuser` with `sshd` running.

## Evidence after the installs

### Toolchain

```
$ ./scripts/check-env.sh
PASS  QNX SDP environment script found at /home/user/qnx800/qnxsdp-env.sh
PASS  qcc builds for x86_64 (ELF 64-bit LSB pie executable, x86-64)
PASS  mkqnximage found
PASS  QEMU emulator version 10.2.1 (Debian 1:10.2.1+ds-1ubuntu3.4)
PASS  QEMU supports the blklogwrites block driver
PASS  qemu-img found
PASS  qemu-io found
PASS  KVM: user is in group kvm (not active in this shell; use 'sg kvm -c ...' or log in again)
Environment ready.
$ qcc -V
cc: targets available in /home/user/qnx800/host/linux/x86_64/etc/qcc:
	12.2.0,gcc_ntox86_64_gpp
	12.2.0,gcc_ntoaarch64le_cxx
	12.2.0,gcc_ntoaarch64le
	12.2.0,gcc_ntox86_64_cxx
	12.2.0,gcc_ntox86_64	(default)
	12.2.0,gcc_ntoaarch64le_gpp
```

The Software Center installer was checked before running: `cksum` gave `3909697355 104701288`
and `md5sum` gave `bca161a97ab3e14189cf8e7c8227fb7d`, both equal to the values on QNX's
download page for `qnx-setup-2.0.4-202501021438-linux.run`.

### Guest image

Built with mkqnximage into `guest/base/` (ignored by git):

```
$ ssh-keygen -q -t ed25519 -N "" -C blackout-guest -f guest/keys/id_ed25519
$ cd guest/base
$ mkqnximage --type=qemu --arch=x86_64 --hostname=blackout --ip=dhcp --cpu=2 --ram=1G \
             --graphics=no --ssh-ident=../keys/id_ed25519.pub --noprompt
...
Target type: qemu
Architecture: x86_64
```

What the generated image does at boot (from `output/build/startup.sh` and `mount_fs.sh`):
serial console on `/dev/ser1`, `devb-eide` for the disk, three fs-qnx6 partitions
(`/dev/hd0t177` on `/boot`, `t178` on `/system`, `t179` on `/data`), `io-sock` with the
virtio network driver, DHCP, `sshd`.

### Boot and reach

We start QEMU ourselves rather than with `mkqnximage --run` (see NOTES/decisions.md):

```
$ qemu-img create -q -f qcow2 -b guest/base/output/disk-qemu -F raw sys.qcow2
$ qemu-system-x86_64 -smp 2 -enable-kvm -cpu host -m 1G \
    -drive file=sys.qcow2,if=ide,id=drv0 \
    -netdev user,id=net0,hostfwd=tcp:127.0.0.1:2222-:22 \
    -device virtio-net-pci,netdev=net0,mac=52:54:00:b6:2e:2d \
    -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 \
    -kernel guest/base/output/ifs.bin \
    -display none -serial file:console.out -monitor none \
    -qmp unix:qmp.sock,server=on,wait=off -pidfile qemu.pid -daemonize
```

Console tail and SSH:

```
---> Starting Networking
---> Starting sshd
---> Starting misc
Process count:23
Startup complete
QNX blackout 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64

$ ssh -i guest/keys/id_ed25519 -p 2222 root@127.0.0.1 uname -a
QNX blackout 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64
```

### A qcc-built program on the guest

```
$ qcc -Vgcc_ntox86_64 -Wall -o hello hello.c
$ scp -P 2222 hello root@127.0.0.1:/data/hello
$ ssh -p 2222 root@127.0.0.1 /data/hello
hello from QNX 8.0.0 on x86pc
```

### What the stock image has and lacks

Present on the guest: `chkqnx6fs`, `fdisk`, `sync`, `devb-eide`, `devb-loopback`.
Not in the image but present in the SDP (`$QNX_TARGET/x86_64`), so they can be added:
`mkqnx6fs`, `chattr`, `devb-ahci`.
Not in this SDP install at all: `devb-virtio`. The Software Center documentation names a
separate package for the virtio drivers; it is only needed if both the IDE and AHCI paths fail gate 1.

### KVM in this session

The shell this session runs in started before the user was added to group `kvm`, and this
Ubuntu has no `sg` or `newgrp`. A fresh WSL session does have the group:

```
$ wsl.exe -d Ubuntu-26.04 -e bash -c 'id -nG; test -w /dev/kvm && echo writable'
user adm cdrom sudo dip plugdev users kvm
writable
```

So in this session QEMU is launched through `wsl.exe -d "$WSL_DISTRO_NAME" -e <script>`.
Any newly opened terminal needs no such step.
