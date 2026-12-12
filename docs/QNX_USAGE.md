# Where Blackout uses QNX

Blackout runs on a Linux host, but everything it decides comes from real QNX 8.0 guests and
from code built for QNX with `qcc`. This page maps each QNX-specific mechanism to the file and
function that uses it, so a reviewer can verify the connection.

Tested with: QNX SDP 8.0 (QNX OS 8.0.0), target x86_64 in QEMU, toolchain `qcc` 12.2.0 with
`-Vgcc_ntox86_64`.

How the pieces fit together is in [DESIGN.md](DESIGN.md).

## The Power-Safe filesystem (fs-qnx6)

| Mechanism | Where | What it does there |
| --- | --- | --- |
| Snapshot semantics: after a power cut the filesystem is its last stable snapshot; a snapshot is taken on `fsync` and from a periodic timer | [blackout/model.py](../blackout/model.py): `Model`, `judge` | The whole verdict. `Model.last_sync` is the last snapshot the program forced itself; `cuts_recovering_to` says which power cuts come back to which state; `judge` sorts broken states into own-sync gap, acknowledged but not durable, and timer gap. |
| Forcing a snapshot with `fsync()` on a descriptor in the filesystem | [target/libblackout.c](../target/libblackout.c): `settle`; [target/blackout-helper.c](../target/blackout-helper.c): `settle` | After every file-changing call the interposer makes the current state the stable snapshot, so one recorded run yields the disk a power cut would leave after each call. The descriptor is opened on the mount point, which also covers calls that have no descriptor (`rename`, `unlink`, `mkdir`). |
| Snapshot hold: `devctl()` with `DCMD_FSYS_FILE_FLAGS`, flag `QNX6FS_SNAPSHOT_HOLD` in `mask[FS_FLAGS_FSYS]`, and the filesystem-wide `FS_FLAGS_COMMITTING` | [target/libblackout.c](../target/libblackout.c): `devctl`, `close`, `released`, `held` | The interposer watches the program take and release holds. Under a hold no snapshot is forced and no marker is written, because none can exist; the last call made under the hold gets its snapshot when the hold is released. Closing the descriptor releases its holds. If termination releases a hold outside the wrappers, unresolved writes make the verdict incomplete. |
| The same hold, used as a fix | [demos/config/cfgupd.c](../demos/config/cfgupd.c): `snapshot_hold`, `cmd_apply` (built with `-DCFG_HOLD`) | The demo's all-or-nothing update: two files rewritten inside a hold, then one `fsync`. |
| Headers `<sys/dcmd_blk.h>`, `<sys/fs_qnx6.h>`, `<devctl.h>` | both files above | `struct fs_fileflags`, `FS_FLAGS_FSYS`, `FS_FLAGS_GENERIC`, the flag values. |
| `mkqnx6fs` formats the disk under test on the guest | [blackout/pipeline.py](../blackout/pipeline.py): `record` | Every recording starts from a freshly formatted fs-qnx6 partition. The tool is copied from the user's own SDP at run time. |
| `chkqnx6fs` before a state is judged | [blackout/pipeline.py](../blackout/pipeline.py): `_recover_script`, `recover_one` | Each rebuilt disk is checked and mounted on a fresh guest first. If either step fails the state is marked "not analysed" and left out of every verdict. |
| `mount -t qnx6` of QNX partition type 179; device names `/dev/hd1t179` and `/dev/hd1t218` | [blackout/disk.py](../blackout/disk.py): `create`, `GUEST_FS_DEV`, `GUEST_MARKER_DEV` | The host writes a partition table QNX's `devb-eide` enumerates: one fs-qnx6 partition and one raw partition for marker blocks. |

## Interposing on a QNX process

| Mechanism | Where | What it does there |
| --- | --- | --- |
| `LD_PRELOAD` honoured by the QNX runtime linker | [blackout/pipeline.py](../blackout/pipeline.py): `record` | The workload runs with `LD_PRELOAD=libblackout.so` and three `BLACKOUT_*` variables. |
| One libc function calling another through the same exported names (`creat` calls `open`, `remove` calls `unlink` or `rmdir`) | [target/libblackout.c](../target/libblackout.c): `REAL`, `inside` | While a wrapper's real call runs, wrapped functions that libc calls on the way are passed through, so each call the program makes is traced once. `remove`, `renameat`, `unlinkat`, `mkdirat` and `symlink` are wrapped as well. |
| `dlsym(RTLD_NEXT, ...)` against QNX libc | [target/libblackout.c](../target/libblackout.c): `bo_setup` | Finds the real `open`, `write`, `pwrite`, `writev`, `ftruncate`, `rename`, `unlink`, `mkdir`, `link`, `fsync`, `fdatasync`, `sync`, `devctl` and others. |
| QNX libc's `fopen` does not call the exported `open` | [target/libblackout.c](../target/libblackout.c): `fopen`, `freopen` | Found by experiment on the guest: stdio's writes reach the `write` wrapper, its opens do not reach `open`. So `fopen` and `freopen` are wrapped as well. |
| Raw block device write with `O_SYNC` | [target/libblackout.c](../target/libblackout.c): `write_marker` | A 512-byte marker goes to the raw partition of the same disk after each forced snapshot. It lands in the host's write log in order, which is how the host finds "after call k". |
| Stopping a QNX process at an exact call, for a real power cut | [target/libblackout.c](../target/libblackout.c): `maybe_cut`, `calls_so_far`; [blackout/pipeline.py](../blackout/pipeline.py): `_stop_for_cut` | In cut mode (`BLACKOUT_CUT_BEFORE`) the interposer forces nothing. It counts the run's calls across processes and stops whichever process is about to make the chosen one. A process that only exits is never stopped, so a helper or a client can finish and report. For a cut after the last call the host lets the workload end and kills the guest then. |
| `sync()` is not treated as durable | [target/libblackout.c](../target/libblackout.c): `sync` | POSIX lets `sync()` return before the data is written. It is traced as an ordinary call; only `fsync` and `fdatasync` count as the program's own sync. |
| Writable shared `mmap` detection (`PROT_WRITE \| MAP_SHARED`) | [target/libblackout.c](../target/libblackout.c): `mmap`; [blackout/pipeline.py](../blackout/pipeline.py): `judge_doc` | Writes through a memory map bypass `write()` interposition. The interposer emits an `mmap` event for descriptors on the target `fs-qnx6` mount and the host marks the run incomplete (`exit 3`). |

## The guest and the toolchain

| Mechanism | Where | What it does there |
| --- | --- | --- |
| `qcc -Vgcc_ntox86_64` | [Makefile](../Makefile) | Builds `libblackout.so`, `blackout-helper` and the demo programs for QNX 8.0 x86_64. |
| `fork`, `setpgid`, `waitpid`, `kill` on a process group | [target/blackout-helper.c](../target/blackout-helper.c): `limit` | Gives the recovery command and each check a time limit on the guest, which has no `timeout` utility, and kills everything the command started when it runs out. |
| `mkqnximage --type=qemu --arch=x86_64` | [scripts/build-guest.sh](../scripts/build-guest.sh) | Builds the QNX 8.0 image every guest boots: `ifs.bin` and a system disk with `sshd`. |
| Booting the image's IFS with QEMU's `-kernel`, system disk on IDE | [blackout/guest.py](../blackout/guest.py): `Guest.start` | Each guest boots on a throwaway overlay of the system disk. |
| `devb-eide` passes filesystem flushes to the device | [blackout/guest.py](../blackout/guest.py): `logged_disk` | The disk under test is the second IDE disk, attached through QEMU's `blklogwrites`, so the host log holds every write and flush the guest issued. |
| A power cut | [blackout/guest.py](../blackout/guest.py): `Guest.kill` | QEMU is killed; the guest gets no chance to shut down. |
| A real power cut at a chosen call, and what QNX comes back with | [blackout/pipeline.py](../blackout/pipeline.py): `live_cut`, `link_live` | `blackout cut` and `blackout confirm` run the workload again with nothing forced, kill QEMU at the chosen call, boot a fresh QNX guest on the disk that was left, and compare the outcome with the rebuilt state the model predicted. |
| The periodic snapshot, for real | [blackout/pipeline.py](../blackout/pipeline.py): `SNAPSHOT_WAIT`, `live_plan` | To show a timer-gap finding for real, the stopped guest is left alone for longer than fs-qnx6's documented default snapshot period (`snapshot=`, 10 seconds) before the cut. |
| Interrupted recovery and reboot | [blackout/pipeline.py](../blackout/pipeline.py): `recovery_cut` | A QNX guest mounts a copied fs-qnx6 snapshot and runs the application's recovery command under the interposer. The host kills QEMU at the selected recovery boundary and boots another QNX guest to check the application's rules. |
| Running the program's own recovery and the rules on QNX | [blackout/pipeline.py](../blackout/pipeline.py): `recover_one` | One fresh QNX guest per distinct disk state, several at a time. |
| Dropping the developer into QNX on an exact disk | [blackout/pipeline.py](../blackout/pipeline.py): `replay` | `blackout replay <run> <k>` boots QNX on the disk after call k and opens a shell. |

## Demo programs (C, built with qcc, run on QNX)

| Program | Where | QNX-relevant behaviour |
| --- | --- | --- |
| `meterd`, `meterctl` | [demos/meterd/](../demos/meterd/) | A prepaid meter's recharge path on fs-qnx6. The buggy build's own `fsync` commits a half-finished recharge; the fixed build makes one commit record durable before it answers. |
| `cfgupd`, `cfgcheck` | [demos/config/](../demos/config/) | A two-file configuration update. The buggy build replaces each file with temp-file, `fsync`, `rename`; because a snapshot covers the whole filesystem, the second file's `fsync` makes the first file's rename durable on its own. The fixed build uses the snapshot hold. |
| `appupd`, `applaunch` | [demos/appupdate/](../demos/appupdate/) | An infotainment app update: bundle files plus an active-version pointer. The buggy build's `fsync` of the pointer makes a snapshot while the bundle is half written. The fixed build makes the bundle durable first, replaces the pointer with `rename`, and fsyncs the directory. |
| `diaglog`, `diagread` | [demos/diaglog/](../demos/diaglog/) | Log rotation by `rename` with an index file. The buggy build's next `fsync` of the new active log makes the rename durable while the index still leaves the segment out. The fixed build replaces the index by `rename` first, and its recovery rebuilds the index with `opendir`/`readdir`. |
| `tqueue`, `tqcheck` | [demos/tqueue/](../demos/tqueue/) | An append-only queue with a separate count file. The buggy build fsyncs the record and answers before the count is rewritten, and rewrites it with `O_TRUNC`. In the fixed build each record carries a checksum and recovery rebuilds the count from the records. |
| `alarmd`, `alarmcheck` | [demos/alarm/](../demos/alarm/) | A fixed-width status record updated in place with `pwrite`, and an append-only audit log. The buggy build fsyncs the status and answers before the audit record exists. The fixed build makes the audit record durable first and replays it at recovery. |
| `ledger` on upstream SQLite 3.55.0 | [demos/sqlite/](../demos/sqlite/) | The amalgamation is compiled with `qcc` and runs on the guest. Upstream SQLite's Unix layer has its own QNX code path: `setDeviceCharacteristics` in `sqlite3.c` asks `fstatvfs` for `f_basetype` and has a branch for `"qnx6"`. Blackout records what that build really does on fs-qnx6 under each `PRAGMA synchronous` setting. |

## What does not touch QNX

The unit tests in [tests/](../tests/) are Linux-only and say so. They cover the scenario
parser, the write-log reader and rebuilder, the trace parser and the model, using synthetic
input. No verdict about a program is ever produced without real QNX guests.

## What is not in the repository

No QNX binaries, headers, images or licence files. The guest image and `mkqnx6fs` come from
the user's own QNX SDP 8.0 install (free for non-commercial use through QNX Everywhere);
`scripts/build-guest.sh` builds the image and `guest/` is ignored by git.
