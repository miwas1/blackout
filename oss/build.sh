#!/usr/bin/env bash
# Build the projects fetched by oss/fetch.sh, and our small drivers for them, for QNX 8.0
# x86_64. Everything lands in build/oss/, which git ignores.
#
#   oss/build.sh                 build everything
#   oss/build.sh flashdb lmdb    build only these
#
# FlashDB and LMDB are compiled directly with qcc. The other four use the recipes in QNX's
# ports catalogue (oss/vendor/build-files) and install into build/oss/stage, never into the SDP.
set -eu
cd "$(dirname "$0")/.."
. "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh" >/dev/null
ROOT=$PWD
V=$ROOT/oss/vendor
OUT=$ROOT/build/oss
STAGE=$OUT/stage
QCC="qcc -Vgcc_ntox86_64"
mkdir -p "$OUT/logs" "$STAGE"

port() {  # port <name>: run the ports-catalogue recipe for one project
    QNX_PROJECT_ROOT=$V/$1 make -C "$V/build-files/ports/$1/nto-x86_64-o" install \
        INSTALL_ROOT_nto="$STAGE" USE_INSTALL_ROOT=true JLEVEL=3 > "$OUT/logs/$1.log" 2>&1 \
        || { echo "$1: build failed, see build/oss/logs/$1.log" >&2; exit 1; }
}

build_flashdb() {
    mkdir -p "$OUT/flashdb"
    # The driver in both of FlashDB's file variants: POSIX calls, and stdio.
    $QCC -O2 -Wall -Ioss/flashdb -I"$V/flashdb/inc" -o "$OUT/flashdb/fdbdrv" \
        oss/flashdb/fdbdrv.c "$V"/flashdb/src/*.c
    $QCC -O2 -Wall -DFDBDRV_LIBC_MODE -Ioss/flashdb -I"$V/flashdb/inc" -o "$OUT/flashdb/fdbdrv-libc" \
        oss/flashdb/fdbdrv.c "$V"/flashdb/src/*.c
}

build_lmdb() {
    local src=$V/lmdb/libraries/liblmdb
    mkdir -p "$OUT/lmdb"
    $QCC -O2 -W -Wall -Wno-unused-parameter -I"$src" -c "$src/mdb.c" -o "$OUT/lmdb/mdb.o"
    $QCC -O2 -W -Wall -Wno-unused-parameter -I"$src" -c "$src/midl.c" -o "$OUT/lmdb/midl.o"
    for tool in mdb_load mdb_copy mdb_dump mdb_stat; do   # LMDB's own tools, unchanged
        $QCC -O2 -I"$src" -o "$OUT/lmdb/$tool" "$src/$tool.c" "$OUT/lmdb/mdb.o" "$OUT/lmdb/midl.o"
    done
    $QCC -O2 -Wall -I"$src" -o "$OUT/lmdb/lmdbdrv" oss/lmdb/lmdbdrv.c "$OUT/lmdb/mdb.o" "$OUT/lmdb/midl.o"
}

build_tools() {   # fcheck, the file checker the scenarios without a checker of their own use
    mkdir -p "$OUT/tools"
    $QCC -O2 -Wall -o "$OUT/tools/fcheck" oss/tools/fcheck.c
}

build_vim() { port vim; }

for name in ${*:-tools flashdb lmdb vim}; do
    echo "building $name"
    "build_$(echo "$name" | tr '-' '_')"
done
