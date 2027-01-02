#!/usr/bin/env bash
set -euo pipefail
cd "$GITHUB_WORKSPACE"
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
export RUNNER_TEMP="$TMP"
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
retain() {
  local status=$?
  trap - EXIT
  set +e
  printf '%s\n' "$status" > "$OUT/recipe-exit.txt"
  rm -rf -- "$TMP"
  exit "$status"
}
trap retain EXIT
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 -m py_compile experiments/jumps_outcome.py
python3 -m unittest discover -s tests/unit -p test_probe_original_non_dragster_course_entry.py > "$OUT/entry-unit.log" 2>&1
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxfixes-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev libxtst-dev xvfb
test ! -e baldosa
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git baldosa
git -C baldosa checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C baldosa submodule update --init --recursive
test "$(git -C baldosa rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
test "$(git -C baldosa/snesrecomp rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2
cmake -S baldosa/snesrecomp/tools/snesref -B "$TMP/snesref" -DCMAKE_BUILD_TYPE=Release
cmake --build "$TMP/snesref" -j2
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
REF="$TMP/snesref/snesref"
test -f "$CORE" && test -x "$REF"
sha256sum "$CORE" "$REF" > "$OUT/binaries.sha256"
PYTHONPATH="$GITHUB_WORKSPACE/tools" xvfb-run -a python3 experiments/jumps_outcome.py --snesref "$REF" --core "$CORE" --rom "$ROM" --work "$TMP/route" --receipt "$OUT/jumps-head-bounce.json" > "$OUT/route.log" 2>&1
