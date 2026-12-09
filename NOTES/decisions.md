# Decisions that differ from the brief

Newest last. Each entry: what the brief says, what we do instead, why.

## 2026-12-09: payload size in the write log comes from nr_sectors, not data_len

Brief: each log entry is one sector holding {sector, nr_sectors, flags, data_len} "followed
by the data", listed among the verified facts.

Observed on QEMU 10.2.1: the entry layout is right, but `data_len` is 0 for ordinary writes.
The data that follows is `nr_sectors * sectorsize` bytes, and flush entries have none.

So the parser sizes each payload from `nr_sectors` and treats `data_len` as informational.
Evidence: the qemu-io run in NOTES/phase0.md.
