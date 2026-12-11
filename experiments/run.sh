#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 experiments/countdown_layers.py selftest > "$OUT/pixel-unit.log"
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
python3 - "$TMP/baldosa/snesrecomp/runner/src/snes/ppu.c" "$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/gfx.cpp" <<'PYTRACE'
from pathlib import Path
import sys
native,ref=map(Path,sys.argv[1:])
def insert(path,anchor,extra):
    s=path.read_text()
    if s.count(anchor)!=1:
        raise ValueError(f"{path}: trace anchor not unique")
    path.write_text(s.replace(anchor,anchor+extra))
insert(native,"void ppu_runLine(Ppu* ppu, int line) {",r"""
  static FILE *ur_bg_trace;
  static int ur_bg_trace_init;
  if (!ur_bg_trace_init) {
    const char *path = getenv("UR_BG_LINE_TRACE");
    if (path) ur_bg_trace = fopen(path, "w");
    ur_bg_trace_init = 1;
  }
  if (ur_bg_trace && line >= 1 && line <= 224)
    fprintf(ur_bg_trace, "%llu,%d,%u,%u,%u,%u,%u,%u\n",
      (unsigned long long)snes_frame_counter, line-1,
      (unsigned)ppu->hScroll[0], (unsigned)ppu->vScroll[0],
      (unsigned)ppu->hScroll[1], (unsigned)ppu->vScroll[1],
      (unsigned)PPU_mode(ppu), (unsigned)PPU_brightness(ppu));
""")
# RenderLine uses zero-based C, while native draws line-1; compare raw
# scroll rather than the reference's already-biased VOffset + 1.
insert(ref,"void RenderLine (uint8 C)\n{",r"""
    static FILE *ur_bg_trace;
    static bool ur_bg_trace_init = false;
    if (!ur_bg_trace_init) {
        const char *path = getenv("UR_BG_LINE_TRACE");
        if (path) ur_bg_trace = fopen(path, "w");
        ur_bg_trace_init = true;
    }
    if (ur_bg_trace && IPPU.RenderThisFrame && C < 224)
        fprintf(ur_bg_trace, "%llu,%u,%u,%u,%u,%u,%u,%u\n",
            (unsigned long long)IPPU.TotalEmulatedFrames, (unsigned)C,
            (unsigned)PPU.BG[0].HOffset, (unsigned)PPU.BG[0].VOffset,
            (unsigned)PPU.BG[1].HOffset, (unsigned)PPU.BG[1].VOffset,
            (unsigned)PPU.BGMode, (unsigned)PPU.Brightness);
""")
PYTRACE
make -C .tools/src/snes9x-libretro/libretro -j2
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cp "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c" "$TMP/legacy-raw.c"
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"

python3 experiments/countdown_layers.py --work "$TMP/layers" --out "$OUT/layers" --rom "$ROM" --native "$NATIVE" --core "$CORE" --snesref "$REF" > "$OUT/layer-execution.log" 2>&1
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
