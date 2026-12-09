#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 tests/unit/test_baldosa_decode_symbol_cycle_patch.py > "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_probe_original_event_complete.py >> "$OUT/unit.log" 2>&1
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa" rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2
cmake -S "$TMP/baldosa/snesrecomp/tools/snesref" -B "$TMP/snesref" -DCMAKE_BUILD_TYPE=Release
cmake --build "$TMP/snesref" -j2
python3 tools/baldosa_dram_refresh_beam_rate_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa" --verify-gen | tee "$OUT/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' "$OUT/rf017-generated-source.txt"
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
# Qualify the exact treatment from the completed Zoo experiment on other original-USA courses.
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
test "$(git hash-object "$TMP/baldosa/snesrecomp/runner/src/apu_frame_clock.h")" = f00c233438db217c18779e0e0c2024d304aa4871
test "$(git hash-object "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c")" = f47a42b5df4293a9936b7b68726bfe0861a9dd7d
python3 tools/baldosa_apu_beam_clock_experiment.py "$TMP/baldosa/snesrecomp/runner/src"
cc -std=c11 -Wall -Wextra -Werror -I"$TMP/baldosa/snesrecomp/runner/src" experiments/test_apu_beam_clock.c -o "$TMP/apu-clock-test"
"$TMP/apu-clock-test"
echo BEAM_APU_CLOCK_C_REGRESSION_PASS > "$OUT/clock-test.txt"
sha256sum "$TMP/baldosa/snesrecomp/runner/src/"{apu_frame_clock.h,common_rtl.c} > "$OUT/clock-sources.sha256"
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"
# Only changed native arm; baseline evidence already retained in runs 48192430057 and 48182897248.
for course in bowl dragster; do
  mkdir -p "$OUT/$course"
  args=()
  if [ "$course" = bowl ]; then
    args+=(--observe-one-frame-stunt-lead --bowl-tally-phase)
  else
    args+=(--source-followthrough --dragster-next-zoo)
  fi
  rc=0
  python3 tools/probe_original_event_complete.py --case "$course" --native-backend pinned-baldosa "${args[@]}" --snesref "$REF" --core "$CORE" --native "$NATIVE" --rom "$ROM" --work-dir "$TMP/$course" --json-out "$OUT/$course/report.json" > "$OUT/$course/producer.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" > "$OUT/$course/producer-exit.txt"
  test "$rc" -eq 0 || test "$rc" -eq 1
  test -s "$OUT/$course/report.json"
  replay="$TMP/$course/$course/replay"
  cp "$replay"/{reference.log,native.log,ref.input,pinned-baldosa.input,complete.script} "$OUT/$course/"
  for side in ref native; do
    mkdir -p "$OUT/$course/$side"
    for tag in race-entered result-onset result-stable; do
      cp "$replay/$side/$tag.wram.bin" "$OUT/$course/$side/"
    done
    if [ "$course" = bowl ]; then
      cp "$replay/$side/result-tally.wram.bin" "$OUT/$course/$side/"
    fi
    find "$replay/$side" -maxdepth 1 -type f \( -name 'original-follow-*.wram.bin' -o -name 'dragster-next-zoo-*.wram.bin' -o -name 'race-entered.sram.bin' -o -name 'result-*.sram.bin' \) -exec cp {} "$OUT/$course/$side/" \;
  done
done
sha256sum "$CORE" "$REF" "$NATIVE" "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/binaries-source.sha256"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
