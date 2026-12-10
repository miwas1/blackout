"""The host-side write log and the disk states rebuilt from it.

QEMU's blklogwrites driver records every write and flush the guest issues, in the
dm-log-writes format: a header sector, then for each entry one sector of
{sector, nr_sectors, flags, data_len} followed by the written data. In QEMU's logs
data_len is 0; the data is nr_sectors * sectorsize bytes, and flush and discard entries
carry none.

A disk state is the initial image plus the first n entries. `Rebuilder` walks the log once
and can name and write out the state at any position along the way.
"""
import errno
import hashlib
import os
import struct
from dataclasses import dataclass

from .disk import BLOCK

MAGIC = 0x6A736677736872
FLUSH, FUA, DISCARD = 1, 2, 4
MARK_MAGIC = b"BLKOUTMK"


class LogError(Exception):
    pass


@dataclass(frozen=True)
class Entry:
    index: int
    sector: int
    nr_sectors: int
    flags: int
    data_offset: int  # where the entry's data starts in the log file
    data_bytes: int

    @property
    def is_flush(self):
        return bool(self.flags & FLUSH) and self.nr_sectors == 0


def read_log(path):
    """Return (sector_size, [Entry...]) for a blklogwrites log."""
    entries = []
    with open(path, "rb") as f:
        head = f.read(28)
        if len(head) < 28:
            return 512, entries
        magic, _version, count, ssz = struct.unpack("<QQQI", head)
        if magic == 0:
            return 512, entries  # QEMU writes the header with the first entry
        if magic != MAGIC:
            raise LogError("%s is not a dm-log-writes log (magic %#x)" % (path, magic))
        off = ssz
        for i in range(count):
            f.seek(off)
            raw = f.read(32)
            if len(raw) < 32:
                raise LogError("%s: entry %d is cut short" % (path, i))
            sector, nsec, flags, _data_len = struct.unpack("<QQQQ", raw)
            if flags & ~(FLUSH | FUA | DISCARD):
                raise LogError("%s: entry %d has unknown flags %#x" % (path, i, flags))
            nbytes = 0 if flags & DISCARD else nsec * ssz
            entries.append(Entry(i, sector, nsec, flags, off + ssz, nbytes))
            off += ssz + nbytes
    return ssz, entries


def find_markers(path, entries, sector_size, layout):
    """Marker blocks in the log: {(pid, seq): index of the marker's entry}.

    The disk state "after that call" is everything before the marker's entry.
    Duplicate (pid, seq) markers are rejected rather than silently overwritten.
    """
    found = {}
    with open(path, "rb") as f:
        for e in entries:
            if e.data_bytes and e.sector >= layout.marker_start:
                f.seek(e.data_offset)
                blk = f.read(16)
                if blk[:8] == MARK_MAGIC:
                    pid, seq = struct.unpack("<II", blk[8:16])
                    if (pid, seq) in found:
                        raise LogError("duplicate marker for pid=%d seq=%d at entry %d (first at %d)"
                                       % (pid, seq, e.index, found[(pid, seq)]))
                    found[(pid, seq)] = e.index
    return found


class Rebuilder:
    """Replays a write log onto the initial image, one prefix at a time."""

    def __init__(self, base_path, log_path, layout):
        self.base_path = base_path
        self.log_path = log_path
        self.layout = layout
        self.sector_size, self.entries = read_log(log_path)
        self._log = open(log_path, "rb")
        self._base = open(base_path, "rb")
        self._blocks = {}  # block number -> bytes, for every block written so far
        self._digest = 0   # XOR of per-block hashes over the filesystem partition
        self.position = 0  # number of entries applied

    def close(self):
        self._log.close()
        self._base.close()

    def _base_block(self, bno):
        self._base.seek(bno * BLOCK)
        return self._base.read(BLOCK).ljust(BLOCK, b"\0")

    @staticmethod
    def _hash(bno, data):
        return int.from_bytes(hashlib.sha256(struct.pack("<Q", bno) + data).digest()[:16], "little")

    def _counts(self, bno):
        return self.layout.in_fs(bno * BLOCK // 512)

    def _write(self, offset, data):
        end = offset + len(data)
        pos = offset
        while pos < end:
            bno, inner = divmod(pos, BLOCK)
            take = min(BLOCK - inner, end - pos)
            base_blk = self._base_block(bno)
            old = self._blocks.get(bno)
            if old is None:
                cur = base_blk
            else:
                cur = old
                if self._counts(bno):
                    self._digest ^= self._hash(bno, old)
            new = cur[:inner] + data[pos - offset:pos - offset + take] + cur[inner + take:]
            if new == base_blk:
                self._blocks.pop(bno, None)
            else:
                self._blocks[bno] = new
                if self._counts(bno):
                    self._digest ^= self._hash(bno, new)
            pos += take

    def advance(self, upto):
        """Apply entries so that exactly the first `upto` are applied."""
        if upto < self.position:
            raise LogError("the rebuilder only moves forward")
        if upto > len(self.entries):
            raise LogError("log has %d entries, asked for %d" % (len(self.entries), upto))
        for e in self.entries[self.position:upto]:
            if e.nr_sectors == 0:
                continue
            if e.flags & DISCARD:
                data = b"\0" * (e.nr_sectors * self.sector_size)
            else:
                self._log.seek(e.data_offset)
                data = self._log.read(e.data_bytes)
            self._write(e.sector * self.sector_size, data)
        self.position = upto

    def state_id(self):
        """A name for the filesystem partition's current contents (marker area excluded)."""
        return "%032x" % self._digest

    def _copy_base_sparse(self, out):
        """Copy non-hole regions of base.raw into out, with a portable fallback."""
        fd = self._base.fileno()
        pos = 0
        chunk = 1024 * 1024
        while True:
            try:
                start = os.lseek(fd, pos, os.SEEK_DATA)
                stop = os.lseek(fd, start, os.SEEK_HOLE)
            except OSError as exc:
                if exc.errno == errno.ENXIO:
                    return
                # Filesystem does not support SEEK_DATA/SEEK_HOLE: stream in chunks.
                self._base.seek(0)
                offset = 0
                while True:
                    buf = self._base.read(chunk)
                    if not buf:
                        return
                    if any(buf):
                        out.seek(offset)
                        out.write(buf)
                    offset += len(buf)
            rem = stop - start
            self._base.seek(start)
            out.seek(start)
            while rem > 0:
                buf = self._base.read(min(rem, chunk))
                if not buf:
                    break
                out.write(buf)
                rem -= len(buf)
            pos = stop

    def materialise(self, out_path):
        """Write the current state as a sparse raw image. The marker area is left empty."""
        size = self.layout.size_mib * 1024 * 1024
        tmp = out_path + ".tmp"
        with open(tmp, "wb") as out:
            out.truncate(size)
            # Copy whatever the initial image holds (the partition table), skipping holes.
            self._copy_base_sparse(out)
            for bno in sorted(self._blocks):
                if self._counts(bno):
                    out.seek(bno * BLOCK)
                    out.write(self._blocks[bno])
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, out_path)
