#!/usr/bin/env bash
# Copies the release build's browser from work/ to DEST, replacing DEST, without what only the
# compiler needs. The copy shares its blocks with the original (btrfs), so it takes seconds and
# almost no space. Run it with the builds lock held since the build.
# Usage: linux/keep-build.sh DEST
set -euo pipefail
out="$(cd "$(dirname "$0")/.." && pwd -P)/work/helium-linux/build/src/out/Release"
dest="$1"
rm -rf "${dest:?}"
mkdir -p "$dest"
find "$out" -mindepth 1 -maxdepth 1 ! -name obj ! -name gen ! -name 'clang_*' ! -name '*-dwo' \
    ! -name '*.ninja' ! -name '*.runtime_deps' \
    -exec cp -a --reflink=always -t "$dest" {} +
