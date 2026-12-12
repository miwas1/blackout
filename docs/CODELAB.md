# Keep a gateway update together on QNX 8.0

A field gateway stores the server address in `network.conf` and the matching key in
`credentials.conf`. After a remote update it must reconnect without a service visit.
You will reproduce an interrupted update, inspect the files on QNX, change the commit
protocol and make CI catch a rollback.

You need a Linux x86_64 host, Python 3.9+, Make, an OpenSSH client, QEMU with
`blklogwrites`, its disk utilities, and your own QNX SDP 8.0 installation. KVM speeds up
the many guest boots. Allow extra time without acceleration. All data is synthetic.
You can also [inspect a saved run offline](demo-report/gateway-buggy.html#call-7)
by opening the HTML from a clone.

## 1. Build a local test device

Run these commands at the repository root in Bash. Use a fresh checkout for the named
output directories. Blackout protects previously recorded evidence.

```sh
source "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh"
./scripts/build-guest.sh
make
./bin/blackout doctor
```

The build uses `mkqnximage` and `qcc -Vgcc_ntox86_64`. The guest is QNX OS 8.0.0 on
x86_64 in QEMU. Check reported setup errors before continuing.
[Installation help](../README.md#quick-start)

## 2. Predict the failure

Read the [update code](../demos/config/cfgupd.c) and [scenario](../demos/config/update-buggy.yml).
The updater writes and syncs a temporary file, renames it, then repeats the process for
the second file. The two active versions must agree. After `CONFIG APPLIED` both must
also be version 2. Which of those promises could fail if the device loses power between
the second sync and the second rename?

```sh
./bin/blackout run demos/config/update-buggy.yml --confirm --out runs/before
```

Expect exit 1, three findings and two distinct problems. Check the confirmation results
individually. Open `runs/before/report.html`, select call 7 and use the right arrow to
move to call 8. A column represents a potential snapshot. The marker at call 8 shows
when the program said it was done.

## 3. Read the reconstructed disk on QNX

```sh
./bin/blackout replay runs/before 7 -c 'uname -sr; grep version /cfg/network.conf /cfg/credentials.conf; cfgcheck consistent'
```

The replay boots a fresh VM with a disposable overlay. These are the version lines
before application recovery. The checker exits 1.

```text
QNX 8.0.0
/cfg/network.conf:version=2
/cfg/credentials.conf:version=1
FAIL: network.conf is version 2 but credentials.conf is version 1
```

The first rename happened at call 4. The second file's sync at call 7 can make that
first rename durable across the filesystem. The new credentials are still in a
temporary file. Power-Safe can preserve a valid snapshot of an invalid configuration.

## 4. Change only the timing

```sh
./bin/blackout cut runs/before --after 8
./bin/blackout cut runs/before --after 8 --wait
```

Both runs should print `CONFIG APPLIED version=2`. In our demonstration the immediate
cut failed with v2/v1. The second cut waited 13 seconds and passed with v2/v2. A periodic
snapshot can land before even the immediate cut. If both pass, inspect the call 7 replay
again. Why can one application boundary lead to two allowed outcomes? Compare the live
rule output and acknowledgment, since the checks alone cannot identify disk bytes.

## 5. Fix the protocol and test the rollback

In [cfgupd.c](../demos/config/cfgupd.c), the `CFG_HOLD` build calls `snapshot_hold` with
`devctl`, `DCMD_FSYS_FILE_FLAGS` and `QNX6FS_SNAPSHOT_HOLD`. It writes both files,
releases the hold on the same descriptor, calls `fsync` on the directory, then reports
success. This affects the whole filesystem. The disposable guest runs with the required
privileges. Check access to the filesystem command on a custom image. Keep the hold
short and handle errors before exposing this pattern to other writers.
[QNX snapshot semantics](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.user_guide/topic/fsystems_QNX6_snapshots.html)

```sh
./bin/blackout run demos/config/update-fixed.yml --out runs/after -v
./bin/blackout replay runs/after 5 -c 'uname -sr; cfgcheck consistent'
./bin/blackout compare runs/before runs/after
./bin/blackout gate runs/before runs/after
./bin/blackout gate runs/after runs/before
```

Look for five calls, two distinct images, a passing consistency check and gate exits
**0 then 1**. [Open the sample comparison](demo-report/gateway-compare.html) from the
clone. The forward comparison accepts the fix. The reverse comparison proves that the
same gate catches a rollback. A gate can also accept unchanged findings. Use `run`
when every finding must block release.

## 6. Recognize a coverage failure

```sh
./bin/blackout run tests/qnx/mmap-incomplete.yml --out runs/mapped
```

Expect exit 3 and a JUnit error despite the passing placeholder check. A shared writable
mapping bypasses the traced writes. An empty capture or held writes with no observed
release also block a clean result. Inspect the trace before making a release decision.

For your own application, pick one success message and write a check that reads the data
a customer would need after that message. Add one check that always applies, even before
success. [Scenario guide](../README.md#test-your-own-application)
