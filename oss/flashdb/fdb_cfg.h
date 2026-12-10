/*
 * FlashDB configuration for the Blackout test driver. This file is ours; FlashDB itself is
 * fetched by oss/fetch.sh and is not changed.
 *
 * Same choices as FlashDB's own Linux demo (demos/linux/applications/fdb_cfg.h): key-value
 * and time-series databases, sectors kept as ordinary files through the POSIX file API.
 * Two differences: debug output is off, and a failed assertion aborts instead of spinning
 * forever, so that a check on a recovered disk ends.
 */
#ifndef _FDB_CFG_H_
#define _FDB_CFG_H_

#define FDB_USING_KVDB
#define FDB_USING_TSDB

#ifdef FDBDRV_LIBC_MODE
#define FDB_USING_FILE_LIBC_MODE  /* FlashDB's stdio variant: fflush where the other fsyncs */
#else
#define FDB_USING_FILE_POSIX_MODE
#endif

#define FDB_USING_NATIVE_ASSERT
#define FDB_PRINT(...) ((void)0)

#endif /* _FDB_CFG_H_ */
