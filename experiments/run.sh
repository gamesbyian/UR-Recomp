#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 experiments/zoo_pixels.py selftest > "$OUT/pixel-unit.log"
python3 experiments/zoo_rgb565_patch.py --selftest >> "$OUT/pixel-unit.log"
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
# Only extend the scoped presentation to math-enabled half-flag pixels.
# Direct colour, subtractive math, hires and all existing included paths stay unchanged.
python3 - "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c" <<'PY' > "$OUT/half-isolation.txt"
import hashlib, sys
from pathlib import Path
sys.path.insert(0, "experiments")
from zoo_rgb565_patch import HELPER
p = Path(sys.argv[1])
old = p.read_text()
decl = "static void ppu_render_pixel(Ppu *ppu, int x, int y);"
guard = "!(mathEnabled && PPU_halfColor(ppu))"
anchor = "      unsigned red = ur_rgb565_channel"
assert all(old.count(x) == 1 for x in (decl, guard, anchor))
extra = """
      if (mathEnabled && PPU_halfColor(ppu)) {
        unsigned colour = (unsigned)r | ((unsigned)g << 5) | ((unsigned)b << 10);
        unsigned other = sub ?
          ((unsigned)r2 | ((unsigned)g2 << 5) | ((unsigned)b2 << 10)) :
          (PPU_fixedColorR(ppu) | (PPU_fixedColorG(ppu) << 5) | (PPU_fixedColorB(ppu) << 10));
        bool half = secondLayer != 5 || !PPU_addSubscreen(ppu);
        unsigned pixel = ur_ref_pixel(colour, other, 31, br, 1, half, 0);
        uint8 *out = &ppu->renderBuffer[(y - 1) * ppu->renderPitch + (x + ppu->extraLeftRight) * 4];
        out[0] = pixel; out[1] = pixel >> 8; out[2] = pixel >> 16; out[3] = 0;
        return;
      }
"""
new = old.replace(decl, HELPER + "\n" + decl, 1).replace(guard, "true", 1).replace(anchor, extra + anchor, 1)
assert new != old and new.count("!PPU_directColor(ppu)") == old.count("!PPU_directColor(ppu)")
print("control", hashlib.sha256(old.encode()).hexdigest())
print("half-only", hashlib.sha256(new.encode()).hexdigest())
p.write_text(new)
PY
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3 > "$OUT/treatment-build.log" 2>&1
for course in zoom-zoo; do
  run_case treatment "$course"
  grep -F "new_renderer=0" "$OUT/treatment/$course/native.log"
  if grep -Fq "UR_LEGACY_RGB565" "$OUT/treatment/$course/native.log"; then exit 1; fi
done
python3 experiments/visual_cross_course.py review "$OUT" > "$OUT/cross-course-review.json"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
