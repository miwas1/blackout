#!/usr/bin/env python3
"""Throwaway (Phase 1): read a QEMU blklogwrites log (dm-log-writes format) and replay it.

  logparse.py count   <log>                      number of entries in the header
  logparse.py list    <log> [first [last]]       one line per entry
  logparse.py replay  <base> <log> <n> <out>     out = base + first n entries
  logparse.py markers <log> <marker_start>       marker blocks: "k entry_index"

Payload size is nr_sectors * sectorsize; the data_len field is 0 in QEMU's logs.
"""
import shutil
import struct
import sys

MAGIC = 0x6A736677736872
FLUSH, FUA, DISCARD = 1, 2, 4
KNOWN_FLAGS = FLUSH | FUA | DISCARD
MARK_MAGIC = b"BLKOUTMK"


def header(f):
    f.seek(0)
    magic, version, nr, ssz = struct.unpack("<QQQI", f.read(28))
    if magic == 0:
        return 0, 0, 512  # QEMU writes the header with the first entry; empty until then
    if magic != MAGIC:
        raise SystemExit("not a dm-log-writes log: magic %#x" % magic)
    return version, nr, ssz


def entries(f):
    """Yield (index, sector, nr_sectors, flags, payload_offset, payload_bytes)."""
    _, nr, ssz = header(f)
    off = ssz
    for i in range(nr):
        f.seek(off)
        sector, nsec, flags, _dlen = struct.unpack("<QQQQ", f.read(32))
        if flags & ~KNOWN_FLAGS:
            raise SystemExit("entry %d: unknown flags %#x, parse is off" % (i, flags))
        nbytes = 0 if (flags & DISCARD) else nsec * ssz
        yield i, sector, nsec, flags, off + ssz, nbytes
        off += ssz + nbytes


def flag_names(flags):
    names = [n for b, n in ((FLUSH, "FLUSH"), (FUA, "FUA"), (DISCARD, "DISCARD")) if flags & b]
    return "|".join(names) or "-"


def cmd_list(path, first=0, last=None):
    with open(path, "rb") as f:
        _, nr, ssz = header(f)
        print("# entries=%d sectorsize=%d" % (nr, ssz))
        for i, sector, nsec, flags, _poff, _n in entries(f):
            if i < first or (last is not None and i > last):
                continue
            if nsec == 0:
                print("%6d  %s" % (i, flag_names(flags)))
            else:
                print("%6d  write sector=%-8d n=%-5d %s" % (i, sector, nsec, flag_names(flags)))


def cmd_replay(base, log, n, out):
    shutil.copyfile(base, out)
    applied = 0
    with open(log, "rb") as f, open(out, "r+b") as o:
        _, nr, ssz = header(f)
        if n > nr:
            raise SystemExit("asked for %d entries, log has %d" % (n, nr))
        for i, sector, nsec, flags, poff, nbytes in entries(f):
            if i >= n:
                break
            if nsec == 0:
                continue
            o.seek(sector * ssz)
            if flags & DISCARD:
                o.write(b"\0" * (nsec * ssz))
            else:
                f.seek(poff)
                o.write(f.read(nbytes))
            applied += 1
    print("replayed %d of %d entries (%d writes) into %s" % (n, nr, applied, out))


def cmd_markers(log, marker_start):
    with open(log, "rb") as f:
        for i, sector, nsec, flags, poff, nbytes in list(entries(f)):
            if nsec and sector >= marker_start and not flags & DISCARD:
                f.seek(poff)
                blk = f.read(16)
                if blk[:8] == MARK_MAGIC:
                    print(struct.unpack("<Q", blk[8:16])[0], i)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "count":
        with open(a[1], "rb") as fh:
            print(header(fh)[1])
    elif a[0] == "list":
        cmd_list(a[1], *(int(x) for x in a[2:]))
    elif a[0] == "replay":
        cmd_replay(a[1], a[2], int(a[3]), a[4])
    elif a[0] == "markers":
        cmd_markers(a[1], int(a[2]))
    else:
        raise SystemExit(__doc__)
