#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 tests/unit/test_baldosa_decode_symbol_cycle_patch.py > "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_probe_original_event_complete.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_rf095_event_pcm.py >> "$OUT/unit.log" 2>&1
python3 experiments/zoo_pcm_compare.py selftest >> "$OUT/unit.log"
python3 experiments/spc_game_compare.py selftest >> "$OUT/unit.log"
bash -n experiments/run.sh
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa" rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2
python3 experiments/zoo_pcm_capture.py --root "$TMP/baldosa" --side original
cmake -S "$TMP/baldosa/snesrecomp/tools/snesref" -B "$TMP/snesref" -DCMAKE_BUILD_TYPE=Release
cmake --build "$TMP/snesref" -j2
python3 tools/baldosa_dram_refresh_beam_rate_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa" --verify-gen | tee "$OUT/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' "$OUT/rf017-generated-source.txt"
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
python3 tools/baldosa_hvbjoy_operand_patch.py "$TMP/baldosa/src/gen/bank80_part0f_v2.c" --qualify
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
# Qualify the pristine DSP blob before adding the RF095 observation hooks.
python3 tools/baldosa_dsp_signed_mix_patch.py --game "$TMP/baldosa" --reference third_party/src/snes9x-libretro --apply
SPC="$TMP/baldosa/snesrecomp/runner/src/snes/spc.c"
cp "$SPC" "$TMP/spc-pristine.c"
test "$(git hash-object "$SPC")" = 3013d7b9a31dbfa1886aeb30f523c046a44b7dd7
python3 tools/baldosa_dsp_streaming_patch.py --game "$TMP/baldosa"
cp "$SPC" "$TMP/spc-fixed.c"
sha256sum "$TMP/spc-pristine.c" "$TMP/spc-fixed.c" > "$OUT/spc-source.sha256"
python3 experiments/spc_game_instrument.py "$TMP/spc-pristine.c" "$TMP/spc-fixed.c" "$TMP/spc-before.c" "$TMP/spc-after.c"
cp "$TMP/spc-before.c" "$SPC"
sha256sum tools/baldosa_dsp_streaming_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/dsp.c" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp.h" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp_shadow.c" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp_shadow.h" "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c" "$TMP/baldosa/snesrecomp/runner/src/snes/snes.c" "${TMP}/baldosa/src/game_rtl.c" "$TMP/baldosa/snesrecomp/runner/src/snes/apu.c" "$TMP/baldosa/snesrecomp/runner/src/snes/apu.h" > "$OUT/streaming-source.sha256"
python3 experiments/zoo_pcm_capture.py --root "$TMP/baldosa" --side native
make -C .tools/src/snes9x-libretro/libretro -j2
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
mkdir "$TMP/baseline"
cp "$TMP/baldosa/build/UniracersSNESRecomp" "$TMP/baseline/UniracersSNESRecomp"
cp "$TMP/spc-after.c" "$SPC"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
sha256sum "$TMP/spc-before.c" "$TMP/spc-after.c" > "$OUT/spc-instrumented.sha256"
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"
BASELINE="$TMP/baseline/UniracersSNESRecomp"
sha256sum "$CORE" "$BASELINE" "$NATIVE" "$REF" > "$OUT/binaries.sha256"
python3 experiments/spc_game_compare.py --work "$TMP/av" --out "$OUT" --rom "$ROM" --native "$NATIVE" --baseline "$BASELINE" --core "$CORE" --snesref "$REF" > "$OUT/av.log" 2>&1
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
