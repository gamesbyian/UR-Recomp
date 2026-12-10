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
python3 tools/qa01_zoo_stack_witness.py patch "$TMP/baldosa/snesrecomp/runner/src/state_dump.c" .tools/src/snes9x-libretro/libretro/snesref_debug.cpp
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
python3 tools/qa01_zoo_shipping_apu.py patch "$TMP/baldosa/snesrecomp/runner/src" .tools/src/snes9x-libretro/cpuexec.cpp "$TMP/baldosa/src/gen/bank02_v2.c"
python3 experiments/patch_apu_byte_bus.py reference .tools/src/snes9x-libretro/ppu.cpp
python3 experiments/patch_apu_write_commit.py instrument "$TMP/baldosa/snesrecomp/runner/src"
make -C .tools/src/snes9x-libretro/libretro -j2
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"
# Compare queued writes against synchronous commit at the existing mapped target.
run_case() {
  local arm="$1" rc=0
  mkdir -p "$OUT/$arm"
  UR_QA01_RF058_ORIG_BOWL_WRAM=1 UR_QA01_RF044_STACK_BUS=1 python3 tools/qa01_zoo_shipping_apu.py replay --case zoom-zoo --native-backend pinned-baldosa --source-followthrough --zoo-next-bowl --qa01-frame-start 5039 --qa01-frame-end 5056 --qa01-frame-max-retained 18 --work-dir "$TMP/$arm" --json-out "$OUT/$arm/report.json" --rom "$ROM" --native "$NATIVE" --snesref "$REF" --core "$CORE" > "$OUT/$arm/paired.log" 2>&1 || rc=$?
  test "$rc" -eq 0 || test "$rc" -eq 1
  test -s "$OUT/$arm/report.json"
  printf '%s\n' "$rc" > "$OUT/$arm/producer-exit.txt"
  sha256sum "$CORE" "$NATIVE" "$REF" "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/$arm/binaries.sha256"
  local replay="$TMP/$arm/zoom-zoo/replay"
  cp "$replay"/{ref.input,pinned-baldosa.input,complete.script,reference.log,native.log} "$OUT/$arm/"
  for side in ref native; do
    mkdir -p "$OUT/$arm/$side"
    for raw in "$replay/$side"/{race-entered,result-onset,result-stable,original-follow-*,zoo-next-bowl-*}.wram.bin; do
      tag="$(basename "$raw" .wram.bin)"
      cp "$raw" "$replay/$side/$tag.regs.json" "$OUT/$arm/$side/"
      if test -f "$replay/$side/$tag.sram.bin"; then cp "$replay/$side/$tag.sram.bin" "$OUT/$arm/$side/"; fi
    done
  done
  python3 tools/qa01_zoo_stack_witness.py report "$OUT/$arm" > "$OUT/$arm/stack.json"
  cp -r "$replay/qa01-frame-evidence" "$OUT/$arm/bounded-raw"
  cp "$replay/native/shipping-dp-writers.log" "$OUT/$arm/"
  (cd "$replay" && find ref native -maxdepth 1 -name "qa01-frame-*.regs.json" -print0 | tar --null -T - -czf "$OUT/$arm/frame-registers.tar.gz")
  # Treatment may move the poll window; retain evidence and do not claim verifier success.
  local witness=0
  python3 tools/qa01_zoo_shipping_apu.py verify "$OUT/$arm" > "$OUT/$arm/apu-witness.json" 2>"$OUT/$arm/apu-witness-error.txt" || witness=$?
  printf "%s\n" "$witness" > "$OUT/$arm/apu-witness-exit.txt"
  # A moved/missing poll is a failed witness, not a reason to lose the second arm.
  return 0
}
run_case control
SRC="$TMP/baldosa/snesrecomp/runner/src"
python3 experiments/patch_apu_write_commit.py candidate "$SRC" "$TMP/write-commit-test.c"
cc -std=c11 -Wall -Wextra -Werror -fsanitize=undefined "$TMP/write-commit-test.c" -o "$TMP/write-commit-test"
"$TMP/write-commit-test" | tee "$OUT/write-commit-test.txt"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3 >> "$OUT/build.log" 2>&1
run_case write-commit
for arm in control write-commit; do
  grep -q '^URBUS_ORIG R ' "$OUT/$arm/reference.log"
  grep -q '^URWRITE_APPLIED ' "$OUT/$arm/native.log"
  ! grep -q 'URBUS_TRUNCATED\|URDIRECT_TRUNCATED\|URWRITE_TRUNCATED\|URWRITE_COMMIT_TIMEOUT' "$OUT/$arm/reference.log" "$OUT/$arm/native.log"
done
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
