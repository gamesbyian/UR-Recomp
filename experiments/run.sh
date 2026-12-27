#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 -m py_compile experiments/two-seat-outcome.py
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa" rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2
make -C "$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro" -j2 GIT_VERSION=+1bcc369
cmake -S "$TMP/baldosa/snesrecomp/tools/snesref" -B "$TMP/snesref" -DCMAKE_BUILD_TYPE=Release
cmake --build "$TMP/snesref" -j2
python3 tools/baldosa_dram_refresh_beam_rate_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa" --verify-gen | tee "$OUT/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' "$OUT/rf017-generated-source.txt"
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
python3 tools/baldosa_upload_pair_bus_order_patch.py --game "$TMP/baldosa" > "$OUT/upload-repair.txt"
python3 tools/baldosa_hvbjoy_operand_patch.py "$TMP/baldosa/src/gen/bank80_part0f_v2.c" --qualify
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
# Qualify the pristine DSP blob before adding the RF095 observation hooks.
python3 tools/baldosa_dsp_signed_mix_patch.py --game "$TMP/baldosa" --reference third_party/src/snes9x-libretro --apply
python3 tools/baldosa_dsp_streaming_patch.py --game "$TMP/baldosa"
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
REF="$TMP/snesref/snesref"

sha256sum "$CORE" "$REF" "$NATIVE" > "$OUT/binaries.sha256"
ROUTE="$GITHUB_WORKSPACE/reference/imported/reverse-engineering/baldosa-uniracers-recomp/tests/routes/race_2p.txt"
cmp "$ROUTE" "$TMP/baldosa/tests/routes/race_2p.txt"
sha256sum "$ROUTE" >> "$OUT/binaries.sha256"
python3 - "$ROUTE" "$TMP/route.script" <<'PY'
from pathlib import Path
import sys
src,dst=map(Path,sys.argv[1:])
s=src.read_text()
assert s.count("until 0E1F != 00\n")==1
assert s.count("press right+p2:right 1500\n")==1
s=s.replace("turbo on\n","").replace("until 0E1F != 00\n","until 0E1F != 00\ndump race-entry\n")
s=s.replace("press right+p2:right 1500\n","press right+p2:right 400\ndump result-a\npress right+p2:right 100\ndump result-b\npress right+p2:right 1000\n")
dst.write_text(s)
PY
sha256sum "$TMP/route.script" >> "$OUT/binaries.sha256"
mkdir -p "$TMP/ref/state" "$TMP/native/state"
printf '[General]\nDisableFrameDelay = 1\n[Graphics]\nNewRenderer = 0\n[Sound]\nEnableAudio = 0\n' > "$TMP/native/config.ini"
(cd "$TMP/ref"; SNESREF_HEADLESS=1 SNESREF_FAST=1 SNESREF_WRAM_FILL=0 SNESREF_SCRIPT="$TMP/route.script" SNESREF_DUMP_DIR="$TMP/ref/state" SDL_AUDIODRIVER=dummy timeout 300 "$REF" "$CORE" "$ROM") > "$OUT/ref.log" 2>&1
(cd "$TMP/native"; SDL_AUDIODRIVER=dummy SNESRECOMP_DUMP_DIR="$TMP/native/state" timeout 300 xvfb-run -a "$NATIVE" --no-launcher --config "$TMP/native/config.ini" --script "$TMP/route.script" "$ROM") > "$OUT/native.log" 2>&1
PYTHONPATH="$GITHUB_WORKSPACE/tools" python3 experiments/two-seat-outcome.py "$TMP" "$OUT"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
