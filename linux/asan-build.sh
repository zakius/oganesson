#!/usr/bin/env bash
# Builds the browser and dubna's unit tests with AddressSanitizer in out/Asan,
# inside the builder container (started by oganesson.py build --asan). It uses
# the tree as the release build prepared it.
# Apart from container-build.sh, whose every change prepares the tree again.
#   asan-build.sh TARGET...
set -euo pipefail

cd /work/helium-linux/build/src
out=out/Asan
mkdir -p "$out"
cat /work/helium-tree/flags.gn /oganesson/linux/helium-linux/flags.linux.gn \
    /oganesson/flags.gn /oganesson/linux/flags.gn /oganesson/linux/asan.gn > "$out/args.gn"
echo 'target_cpu = "x64"' >> "$out/args.gn"
./buildtools/linux64/gn gen "$out" --fail-on-unused-args
# Without ASan, as a Rust library: first, since it takes minutes, not hours.
bash /oganesson/linux/build-sync-lib.sh "$PWD" build "$PWD/$out"
export SISO_PATH="$PWD/third_party/siso/cipd/siso"
python3 third_party/depot_tools/autoninja.py -C "$out" ${OGANESSON_JOBS:+-j "$OGANESSON_JOBS"} -k 0 "$@"
