"""The data disk under test: a raw image with a partition table and two partitions.

  partition 1, type 179   the fs-qnx6 filesystem under test    (/dev/hd1t179 on the guest)
  partition 2, type 218   a small raw area for marker blocks   (/dev/hd1t218 on the guest)

The partition table is written on the host before the first boot, so the image the guest
starts from is known exactly and every later state is that image plus a prefix of the
write log.
"""
import struct
from dataclasses import dataclass

SECTOR = 512
BLOCK = 4096
FS_TYPE = 179
MARKER_TYPE = 218
MARKER_SECTORS = 2048
FS_START = 2048

# Names the QNX guest gives the data disk when it is the second IDE disk.
GUEST_FS_DEV = "/dev/hd1t%d" % FS_TYPE
GUEST_MARKER_DEV = "/dev/hd1t%d" % MARKER_TYPE


@dataclass(frozen=True)
class Layout:
    size_mib: int

    @property
    def total_sectors(self):
        return self.size_mib * 1024 * 1024 // SECTOR

    @property
    def fs_start(self):
        return FS_START

    @property
    def fs_sectors(self):
        return self.marker_start - FS_START

    @property
    def marker_start(self):
        return self.total_sectors - MARKER_SECTORS

    def in_fs(self, sector):
        return self.fs_start <= sector < self.marker_start


def create(path, size_mib):
    """Create a sparse raw image of size_mib MiB holding only the partition table."""
    if size_mib < 8:
        raise ValueError("the data disk must be at least 8 MiB")
    layout = Layout(size_mib)
    mbr = bytearray(SECTOR)

    def entry(index, ptype, start, length):
        off = 446 + 16 * index
        mbr[off:off + 16] = struct.pack("<B3sB3sII", 0, b"\xfe\xff\xff", ptype, b"\xfe\xff\xff",
                                        start, length)

    entry(0, FS_TYPE, layout.fs_start, layout.fs_sectors)
    entry(1, MARKER_TYPE, layout.marker_start, MARKER_SECTORS)
    mbr[510:512] = b"\x55\xaa"
    with open(path, "wb") as f:
        f.truncate(size_mib * 1024 * 1024)
        f.write(mbr)
    return layout
