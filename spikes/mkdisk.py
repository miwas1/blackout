#!/usr/bin/env python3
"""Throwaway (Phase 1): create a sparse raw data disk with an MBR and two partitions.

  partition 1, type 179: the fs-qnx6 filesystem under test  -> /dev/hd1t179 on the guest
  partition 2, type 218: small raw area for marker blocks   -> /dev/hd1t218 on the guest

Usage: mkdisk.py <path> <size-MiB>
Prints: fs_start fs_sectors marker_start marker_sectors (512-byte sectors)
"""
import struct
import sys

SECTOR = 512
FS_TYPE = 179
MARKER_TYPE = 218
MARKER_SECTORS = 2048


def layout(size_mib):
    total = size_mib * 1024 * 1024 // SECTOR
    fs_start = 2048
    marker_start = total - MARKER_SECTORS
    return fs_start, marker_start - fs_start, marker_start, MARKER_SECTORS


def mkdisk(path, size_mib):
    fs_start, fs_len, mk_start, mk_len = layout(size_mib)
    mbr = bytearray(SECTOR)

    def entry(i, ptype, start, length):
        off = 446 + 16 * i
        mbr[off:off + 16] = struct.pack("<B3sB3sII", 0, b"\xfe\xff\xff", ptype,
                                        b"\xfe\xff\xff", start, length)

    entry(0, FS_TYPE, fs_start, fs_len)
    entry(1, MARKER_TYPE, mk_start, mk_len)
    mbr[510:512] = b"\x55\xaa"
    with open(path, "wb") as f:
        f.truncate(size_mib * 1024 * 1024)
        f.write(mbr)
    return fs_start, fs_len, mk_start, mk_len


if __name__ == "__main__":
    print(*mkdisk(sys.argv[1], int(sys.argv[2])))
