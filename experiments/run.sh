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
  if test -d "$TMP/route"; then
    for log in "$TMP"/route/*/log.txt; do
      test -f "$log" || continue
      name="$(basename "$(dirname "$log")")"
      grep -E 'UR_QA11_(SWITCHER|GHOST_INPUT)|UR_BALDOSA_SOURCE_GHOST |UR_BALDOSA_(PRIVATE_REPLAY|NATIVE_RESULT observed=|NATIVE_RUN CAPTURED=|NATIVE_GHOST saved=|NATIVE_TOUR |LIVE_TOUR_SAVE |LIVE_CIRCUIT_SAVE |MODERN_ROOT records_opened=|NATIVE_PROFILE (APPLIED|CHECKPOINT))|practice_sram_restored=|^script f=[0-9]+ (dump|quit|timeout)' "$log" | cut -c1-500 | head -n 400 > "$OUT/$name.filtered.log"
    done
    for name in tour-snapshots switcher-snapshots bowl-snapshots zoo-snapshots; do
      if test -f "$TMP/route/$name.json"; then cp "$TMP/route/$name.json" "$OUT/"; fi
    done
  fi
  printf '%s\n' "$status" > "$OUT/recipe-exit.txt"
  rm -rf -- "$TMP"
  exit "$status"
}
trap retain EXIT
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 -m py_compile experiments/live_camera.py
# Compile the exact staged callback against synthetic PPU data, not game assets.
PYTHONPATH=tools python3 - "$TMP" <<'PY'
import sys
from pathlib import Path
from baldosa_modern_profile_activation_spike import patch_source_obj_read, SOURCE_OBJ_ANCHOR
s = patch_source_obj_read(SOURCE_OBJ_ANCHOR)
callback = s[s.index("int ur_baldosa_source_obj_palette("):s.index(SOURCE_OBJ_ANCHOR)]
Path(sys.argv[1], "palette.c").write_text("""
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
static struct { unsigned inidisp; uint16_t cgram[256]; } ppu, *g_ppu;
""" + callback + """
int main(void) {
  uint16_t out[16];
  assert(!ur_baldosa_source_obj_palette(out));
  g_ppu = &ppu;
  assert(!ur_baldosa_source_obj_palette(0));
  unsigned cases = 0;
  for (unsigned d = 0; d < 256; ++d) {
    ppu.inidisp = d;
    for (unsigned c = 0; c < 32; ++c) {
      for (unsigned i = 0; i < 16; ++i) {
        ppu.cgram[176+i] = 0x8000u | c | (((c+i)%32u)<<5) | (((c+2*i)%32u)<<10);
        out[i] = 0xffffu;
      }
      unsigned br = d & 15u;
      int admit = !(d & 128u) && br != 0;
      assert(ur_baldosa_source_obj_palette(out) == admit);
      for (unsigned i = 0; i < 16; ++i) {
        if (!admit) { assert(out[i] == 0xffffu); continue; }
        for (unsigned sh = 0; sh < 15; sh += 5) {
          unsigned src = (ppu.cgram[176+i] >> sh) & 31u;
          /* Independent nearest-integer rounding; denominator 15 is odd. */
          unsigned want = (2u * src * br + 15u) / 30u;
          assert(((out[i] >> sh) & 31u) == want);
        }
        assert(!(out[i] & 0x8000u));
        if (br == 15u) assert(out[i] == (ppu.cgram[176+i] & 0x7fffu));
      }
      ++cases;
    }
  }
  printf("palette callback: %u synthetic display/colour cases passed\\n", cases);
  return 0;
}
""")
PY
cc -std=c99 -Wall -Wextra -Werror "$TMP/palette.c" -o "$TMP/palette"
"$TMP/palette" > "$OUT/palette-unit.log"
python3 tests/unit/test_baldosa_native_first_racer_real_run_probe.py > "$OUT/unit.log" 2>&1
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
python3 tools/bootstrap_toolchain.py --offline --tool sdl3 --clone-only
set -euo pipefail
# Exact bounded movie input, staged before other pinned host edits.
python tools/baldosa_nogap_script_candidate.py --host baldosa/snesrecomp/runner/src/desktop/host_main.c --apply
# RF-015: source-qualified DRAM-refresh beam correction.
python tools/baldosa_dram_refresh_beam_rate_patch.py --game baldosa
# RF-017: source-qualified in-order CPU I/O clocks.
# The existing Windows bridge must regenerate exact USA game source,
# not link RF-015-only code.
python tools/baldosa_io_access_clock_order_patch.py --game baldosa
(cd baldosa && bash tools/regen.sh --cfg-roots \
  --rom "$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc")
python tools/baldosa_io_access_clock_order_patch.py \
  --game baldosa --verify-gen | tee "$RUNNER_TEMP/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' \
  "$RUNNER_TEMP/rf017-generated-source.txt"
python tools/baldosa_decode_symbol_cycle_patch.py baldosa/src/gen/bank01_part07_v2.c
python tools/baldosa_upload_pair_bus_order_patch.py --game baldosa
python tools/baldosa_beam_execution_state_patch.py --game baldosa
python tools/baldosa_apu_rollback_clock_patch.py baldosa/snesrecomp/runner/src/common_rtl.c
python tools/baldosa_persistent_execution_patch.py --game baldosa
python tools/baldosa_joy_word_timing_patch.py baldosa/snesrecomp/runner/src/cpu_state.c
python tools/baldosa_hvbjoy_operand_patch.py baldosa/src/gen/bank80_part0f_v2.c
python tools/baldosa_legacy_rgb565_patch.py baldosa/snesrecomp/runner/src/snes/ppu_legacy.c
python tools/baldosa_dsp_signed_mix_patch.py --game baldosa --reference third_party/src/snes9x-libretro --apply
python tools/baldosa_dsp_streaming_patch.py --game baldosa
python tools/baldosa_guest_adapter_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_product_execution_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_product_pause_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_modern_user_data_spike.py --game baldosa
python tools/baldosa_modern_user_data_spike.py --game baldosa
python tools/baldosa_modern_profile_activation_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_modern_profile_activation_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_modern_options_spike.py --game baldosa
python tools/baldosa_modern_options_spike.py --game baldosa
python tools/baldosa_sdl_controller_lifecycle_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_sdl_controller_lifecycle_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
# After the Options seam: SDL3 exclusive/borderless and display events.
python tools/baldosa_sdl_display_lifecycle_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
python tools/baldosa_sdl_display_lifecycle_spike.py --game baldosa --ur-root "$GITHUB_WORKSPACE"
# After the display seam: exit-time saves also on session end / console close.
python tools/baldosa_session_end_spike.py --game baldosa
python tools/baldosa_session_end_spike.py --game baldosa
# Observe the existing completed-frame word only for explicit opt-in scripts.
python tools/baldosa_nogap_script_candidate.py --host baldosa/snesrecomp/runner/src/desktop/host_main.c --witness
# No second native core, ROM or alternate product frontend.
test -s baldosa/src/main.c
test -s baldosa/snesrecomp/runner/src/desktop/host_main.c
# Record only definition/reference locations, no game data or generated binaries.
{ grep -R -n --include='*.c' --include='*.cpp' --include='*.h' --include='*.hpp' 'ur_baldosa_source_obj_palette' baldosa/src baldosa/snesrecomp/runner/src tools native || true; } | cut -c1-300 | head -n 100 > "$OUT/palette-symbol-locations.txt"
cmake -S baldosa -B baldosa/build-ur-linux -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_ENABLE_TRACE=OFF -DSNESRECOMP_SDL_BACKEND=SDL3 -DSNESRECOMP_SDL3_FETCH=ON -DSNESRECOMP_SDL3_SOURCE_DIR="$GITHUB_WORKSPACE/.tools/src/sdl3/SDL3-3.4.10"
cmake --build baldosa/build-ur-linux --target UniracersSNESRecomp ur-baldosa-modern-profile-fixture -j3
) > "$OUT/build.log" 2>&1
EXE="$GITHUB_WORKSPACE/baldosa/build-ur-linux/UniracersSNESRecomp"
FIXTURE="$GITHUB_WORKSPACE/baldosa/build-ur-linux/ur-baldosa-modern-profile-fixture"
test -x "$EXE" && test -x "$FIXTURE"
sha256sum "$EXE" "$FIXTURE" > "$OUT/binaries.sha256"
PYTHONPATH="$GITHUB_WORKSPACE/tools" xvfb-run -a python3 experiments/live_camera.py --exe "$EXE" --rom "$ROM" --work "$TMP/route" --receipt "$OUT/live-camera-receipt.json" > "$OUT/route.log" 2>&1
