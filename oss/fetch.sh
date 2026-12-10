#!/usr/bin/env bash
# Download the open-source projects that Blackout is to be tested on, each at a pinned commit.
#
# Nothing here is ours and none of it is committed: the sources land in oss/vendor/<name>/,
# which git ignores. Four of the six come from QNX's own ports catalogue
# (https://github.com/qnx-ports/build-files), so they are known to build for QNX SDP 8.0.
#
#   oss/fetch.sh            fetch all six, and the port build recipes
#   oss/fetch.sh lmdb vim   fetch only these
#
# Each project is fetched as one commit (no history) and the script fails if the commit that
# arrives is not the one pinned below.
set -eu
cd "$(dirname "$0")"

#        name        repository                                      pinned commit                              what it is
PROJECTS="
mosquitto   https://github.com/qnx-ports/mosquitto.git      35aa903edcceedc2c8010c4c47c7a316a89c9725   Eclipse~Mosquitto~2.0.15,~QNX~port~branch~qnx_v2.0.15
dlt-daemon  https://github.com/qnx-ports/dlt-daemon.git     d71e62ee50a42bd578b85db7eaaf56d25471b8c5   COVESA~DLT~daemon~2.18.10,~QNX~port~branch~qnx-v2.18.10
dnsmasq     https://github.com/qnx-ports/dnsmasq.git        54dc09186eda564ad5321afa45dd3af395fc126f   dnsmasq~2.92,~QNX~port~branch~qnx-v2.92
vim         https://github.com/vim/vim.git                  f209dcd3defb95bae21b2740910e6aa7bb940531   Vim~9.1.1198,~the~version~the~QNX~port~builds
lmdb        https://github.com/LMDB/lmdb.git                028f61b6832032174f893484719ed4848d8d60db   LMDB~0.9.36
flashdb     https://github.com/armink/FlashDB.git           65a87640bf816effc84ca161f5254878677232b8   FlashDB~2.2.0
build-files https://github.com/qnx-ports/build-files.git   788a1aaf72d07ca65610f0aa5ebd4bdb22f0c6fc   QNX~ports~catalogue~build~recipes
cjson       https://github.com/DaveGamble/cJSON.git         acc76239bee01d8e9c858ae2cab296704e52d916   cJSON~1.7.18,~needed~by~the~Mosquitto~dynamic-security~plugin
"

want="$*"
echo "$PROJECTS" | while read -r name url commit what; do
    [ -n "$name" ] || continue
    if [ -n "$want" ] && ! echo " $want " | grep -q " $name "; then
        continue
    fi
    dir="vendor/$name"
    if [ -d "$dir/.git" ] && [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null)" = "$commit" ]; then
        echo "$name: already at $commit"
        continue
    fi
    rm -rf "$dir"
    mkdir -p "$dir"
    git -C "$dir" init -q
    git -C "$dir" remote add origin "$url"
    git -C "$dir" fetch -q --depth 1 origin "$commit"
    git -C "$dir" -c advice.detachedHead=false checkout -q FETCH_HEAD
    got=$(git -C "$dir" rev-parse HEAD)
    if [ "$got" != "$commit" ]; then
        echo "$name: expected $commit, got $got" >&2
        exit 1
    fi
    echo "$name: $(echo "$what" | tr '~' ' ') at $commit"
done
