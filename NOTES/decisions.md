# Decisions that differ from the brief

Newest last. Each entry: what the brief says, what we do instead, why.

## 2026-12-09: payload size in the write log comes from nr_sectors, not data_len

Brief: each log entry is one sector holding {sector, nr_sectors, flags, data_len} "followed
by the data", listed among the verified facts.

Observed on QEMU 10.2.1: the entry layout is right, but `data_len` is 0 for ordinary writes.
The data that follows is `nr_sectors * sectorsize` bytes, and flush entries have none.

So the parser sizes each payload from `nr_sectors` and treats `data_len` as informational.
Evidence: the qemu-io run in NOTES/phase0.md.

## 2026-12-09: we start QEMU ourselves instead of using `mkqnximage --run`

Brief: get a guest booting with mkqnximage.

We use mkqnximage to build the image, then launch QEMU with our own command line.
Its runner sets up bridged networking, which needs root on the host, and it gives no way to
attach the logged data disk or a QMP socket. Our command copies its machine, disk, kernel and
random-device arguments and replaces the bridge with QEMU user-mode networking and a
forwarded SSH port. The system disk is always a throwaway qcow2 overlay, so the built image
is never modified.

## 2026-12-09: "after call k" is found by marker blocks, not by pausing the VM

Brief: two candidates, choose by experiment.

The data disk carries a second, small raw partition. After call k the interposer writes a
marker block there. The write goes through the same logged disk, so it sits in the write log
in order with everything else, and D(k) is the log replayed up to that entry. No host and
guest coordination and no QMP pause are needed. The data disk's partition table is written
on the host before the first boot; rebuild starts from that initial image, not from zeros.

Consequence: two states with the same files can differ in the marker block, so states are
de-duplicated by hashing the filesystem partition only.

## 2026-12-09: only fsync and fdatasync count as the program's own sync

Brief: s(t) is "the last sync the program itself issued", and the traced calls include sync.

POSIX lets sync() return before the data is written. So Blackout traces a program's sync()
call but does not treat it as a point after which earlier calls are durable. The interposer
forces its own snapshots with fsync on a descriptor in the filesystem.

## 2026-12-09: calls made while the program holds snapshots are not recovery points

Brief: the model lets the timer land in any gap between calls.

The QNX documentation describes a per-descriptor snapshot hold (DCMD_FSYS_FILE_FLAGS with
QNX6FS_SNAPSHOT_HOLD): while any hold is active no snapshot is made. The interposer therefore
traces hold and release. A position inside a hold is treated as unreachable by any cut, and
a program's own fsync issued inside a hold does not count as a sync. This is what lets the
fixed meterd report zero findings.

## 2026-12-09: scenario files name a mount point and the files to install

Brief: the sample scenario runs `/data/meterd ...` and has no key for where the disk under
test is mounted or which binaries to put on the guest.

On the mkqnximage guest `/data` is a partition of the system disk and is in use, so the disk
under test cannot be mounted there. Scenarios therefore have two extra keys: `mount` (where
the fs-qnx6 data disk is mounted, e.g. `/meter`) and `files` (guest name: host path, relative
to the scenario file). The files are copied to a directory on the guest's PATH, so commands
are written `meterd init` rather than `/data/meterd init`. Everything else is as in the brief.

## 2026-12-09: the fixed meterd uses a commit log, and no snapshot hold

Brief: the fixed build "writes one commit record carrying both, makes it durable, then acks",
and the hold devctl is "wanted for the fixed demo".

The fixed build does exactly the first: one write of one record, fsync, ack; recovery replays
the log. That needs no hold, and it is the portable fix. The hold is tracked by the
interposer and the model and was checked in Phase 1; a third build that fixes the meter with
a hold instead is left for Phase 3.

## 2026-12-09: program output and trace share one append-only file

Brief: the interposer "records ack events".

The interposer does not look at the program's output. Blackout points the program's stdout
and stderr, and the interposer's trace, at one file opened for append on the guest's system
disk. The order of bytes in that file is the order of events, so the host places each ack
between two calls by matching the scenario's pattern against the output. An ack counts from
the moment its bytes leave the process, which for buffered stdio is the flush.

## 2026-12-09: for SQLite, "safe settings" means synchronous=EXTRA, not the default

Brief: the SQLite demo should pass "with safe settings" and fail with synchronous=OFF.

In rollback-journal mode SQLite commits by deleting the journal. With synchronous=FULL, its
default, it does not sync the directory afterwards, so the commit is not durable when COMMIT
returns; SQLite's own documentation says so and offers EXTRA for it. Blackout reports FULL as
"acknowledged but not durable" (one finding) and EXTRA as clean. The demo therefore has three
scenarios: OFF (fails), FULL (fails on the acknowledged transfer only), EXTRA (passes). The
database stays consistent in all three.

WAL mode is left out: it shares state through mmap, which the interposer does not see.

## 2026-12-09: ideas taken from the owner's implementation plan, on the brief's engine

The owner's implementation plan (now in `docs/plan/`) arrived in the repository during
Phase 2. It describes a
different engine (a host disk service over NBD, a guest agent, receipts relayed by an external
client) and a larger product. After comparing the two with the owner, work continued on the
brief's engine, which is built and is the one that produces a state for every call.

Taken from the plan:

- A real power cut to confirm a finding (`blackout cut`, `blackout confirm`): the plan's
  "observed VM interruption" beside the "reconstructed disk state".
- Exit status 3 when nothing was found but some states could not be analysed.
- A comparison page for a buggy and a fixed run (`blackout compare`).
- A stated scope in every report: one recorded run, under the model.
- The plan's meter numbers: an opening balance of 10,000 and a recharge to 60,000.

Not taken: the NBD disk service and guest agent; torn-write, reorder, I/O-error and capacity
profiles (the brief says not now, and they would test the filesystem rather than the program);
the SQLite index, FastAPI service, React report and AI diagnosis (the brief's rules exclude a
server, a database and AI features); host-side decoders per application.
