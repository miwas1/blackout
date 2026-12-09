#!/usr/bin/env bash
# Fetch the upstream SQLite amalgamation (public domain) that the ledger demo is built from.
# The version and hash are pinned; the hash is the SHA3-256 published on
# https://www.sqlite.org/download.html. The source lands in demos/sqlite/vendor/, which git
# ignores. This is upstream SQLite compiled by us with qcc, not any copy shipped with QNX.
set -e
VERSION=3550000
YEAR=2026
SHA3=d1ae05ff834bde94ce8d795034d3727ea12fae09711b96703539ba580b824214

cd "$(dirname "$0")"
if [ -f vendor/sqlite3.c ] && [ -f vendor/sqlite3.h ]; then
    echo "SQLite amalgamation already present in demos/sqlite/vendor"
    exit 0
fi
mkdir -p vendor
zip="vendor/sqlite-amalgamation-$VERSION.zip"
curl -sS -f -m 300 -o "$zip" "https://www.sqlite.org/$YEAR/sqlite-amalgamation-$VERSION.zip"
python3 -I - "$zip" "$SHA3" <<'PY'
import hashlib, sys, zipfile, os
path, want = sys.argv[1], sys.argv[2]
got = hashlib.sha3_256(open(path, "rb").read()).hexdigest()
if got != want:
    sys.exit("SQLite download hash mismatch:\n  expected %s\n  got      %s" % (want, got))
with zipfile.ZipFile(path) as z:
    for name in z.namelist():
        base = os.path.basename(name)
        if base in ("sqlite3.c", "sqlite3.h"):
            with open(os.path.join(os.path.dirname(path), base), "wb") as out:
                out.write(z.read(name))
print("SQLite amalgamation verified (SHA3-256 matches) and unpacked")
PY
rm -f "$zip"
