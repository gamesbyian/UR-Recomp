#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 experiments/zoo_pixels.py selftest > "$OUT/pixel-unit.log"
python3 tests/unit/test_baldosa_decode_symbol_cycle_patch.py > "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_probe_original_event_complete.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_rf095_event_pcm.py >> "$OUT/unit.log" 2>&1
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa" rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2
python3 tests/unit/test_baldosa_legacy_rgb565_source.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c" "$GITHUB_WORKSPACE/third_party/src/snes9x-libretro" > "$OUT/source-oracle.log" 2>&1
cmake -S "$TMP/baldosa/snesrecomp/tools/snesref" -B "$TMP/snesref" -DCMAKE_BUILD_TYPE=Release
cmake --build "$TMP/snesref" -j2
python3 tools/baldosa_dram_refresh_beam_rate_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa" --verify-gen | tee "$OUT/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' "$OUT/rf017-generated-source.txt"
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
make -C .tools/src/snes9x-libretro/libretro -j2
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"

# Same source, same input, fresh per-arm process; baseline is built before the treatment.
run_case() {
  local arm="$1" course="$2" rc=0
  local dest="$OUT/$arm/$course"
  mkdir -p "$dest"
  python3 tools/probe_original_event_complete.py --case "$course" --native-backend pinned-baldosa --source-followthrough --work-dir "$TMP/$arm/$course" --json-out "$dest/report.json" --rom "$ROM" --native "$NATIVE" --snesref "$REF" --core "$CORE" > "$dest/paired.log" 2>&1 || rc=$?
  test "$rc" -eq 0 || test "$rc" -eq 1
  test -s "$dest/report.json"
  printf '%s\n' "$rc" > "$dest/producer-exit.txt"
  sha256sum "$CORE" "$NATIVE" "$REF" > "$dest/binaries.sha256"
  local replay="$TMP/$arm/$course/$course/replay"
  cp "$replay"/{ref.input,pinned-baldosa.input,complete.script,reference.log,native.log} "$dest/"
  python3 experiments/visual_cross_course.py collect "$replay" "$dest"
}
for course in zoom-zoo; do
  run_case control "$course"
done
# Only change the direct-color exclusion. All other exclusions and arithmetic remain unchanged.
python3 - "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c" <<'PY' > "$OUT/direct-isolation.txt"
import hashlib, sys
from pathlib import Path
p = Path(sys.argv[1])
old = p.read_bytes()
needle = b"!PPU_directColor(ppu) && PPU_mode(ppu) != 5"
replacement = b"PPU_mode(ppu) != 5"
assert old.count(needle) == 1
new = old.replace(needle, replacement, 1)
assert new != old and new.count(replacement) == old.count(replacement)
print("control", hashlib.sha256(old).hexdigest())
print("direct-only", hashlib.sha256(new).hexdigest())
p.write_bytes(new)
PY
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3 > "$OUT/treatment-build.log" 2>&1
for course in zoom-zoo; do
  run_case treatment "$course"
  grep -F "new_renderer=0" "$OUT/treatment/$course/native.log"
  if grep -Fq "UR_LEGACY_RGB565" "$OUT/treatment/$course/native.log"; then exit 1; fi
done
python3 experiments/visual_cross_course.py review "$OUT" > "$OUT/cross-course-review.json"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
