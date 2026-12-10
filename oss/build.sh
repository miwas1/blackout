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
# Mosquitto's and dlt-daemon's CMake files ask for a CMake older than a current host has;
# this setting lets a current CMake accept them.
export CMAKE_POLICY_VERSION_MINIMUM=3.5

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

build_dnsmasq() { port dnsmasq; }

build_dlt_daemon() { port dlt-daemon; }

build_mosquitto() {
    # The ports recipe builds Mosquitto without cJSON, which leaves out the dynamic-security
    # plugin and mosquitto_ctrl. Build cJSON as a static library and turn it on. The recipe's
    # install target also builds Mosquitto's test suite, which is not needed here, so the
    # two steps are run by hand.
    local recipe=$V/build-files/ports/mosquitto cj=$OUT/cjson
    mkdir -p "$cj/include/cjson"
    cp "$V/cjson/cJSON.h" "$cj/include/cjson/"
    $QCC -O2 -fPIC -c "$V/cjson/cJSON.c" -o "$cj/cJSON.o"
    ntox86_64-ar rcs "$cj/libcjson.a" "$cj/cJSON.o"
    # cJSON calls isinf(), so the math library is added to the recipe's linker flags.
    git -C "$V/build-files" checkout -q -- ports/mosquitto/common.mk
    sed -i "s|-DWITH_CJSON=OFF|-DWITH_CJSON=ON -DCJSON_INCLUDE_DIR=$cj/include -DCJSON_LIBRARY=$cj/libcjson.a|" "$recipe/common.mk"
    {
        QNX_PROJECT_ROOT=$V/mosquitto make -C "$recipe/nto-x86_64-o" mosquitto_all \
            INSTALL_ROOT_nto="$STAGE" USE_INSTALL_ROOT=true JLEVEL=3 MAKE_ARGS=-j3 LDFLAGS="-lsocket -lm" &&
        make -C "$recipe/nto-x86_64-o/build" install
    } > "$OUT/logs/mosquitto.log" 2>&1 || { echo "mosquitto: build failed, see build/oss/logs/mosquitto.log" >&2; exit 1; }
}

for name in ${*:-tools flashdb lmdb vim mosquitto dnsmasq dlt-daemon}; do
    echo "building $name"
    "build_$(echo "$name" | tr '-' '_')"
done
