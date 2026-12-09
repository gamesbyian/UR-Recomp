#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 tests/unit/test_baldosa_decode_symbol_cycle_patch.py > "$OUT/unit.log" 2>&1
python3 tests/unit/test_qa01_bowl_clock_pair.py >> "$OUT/unit.log" 2>&1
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
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"
for arm in baseline repair; do
  mkdir -p "$OUT/$arm"
  if [ "$arm" = repair ]; then
    python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/patch.txt"
    cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3 > "$OUT/rebuild.log" 2>&1
  fi
  sha256sum "$CORE" "$REF" "$NATIVE" "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/$arm/binaries-source.sha256"
  rc=0
  python3 tools/probe_original_event_complete.py --case bowl --native-backend pinned-baldosa --observe-one-frame-stunt-lead --bowl-tally-phase --snesref "$REF" --core "$CORE" --native "$NATIVE" --rom "$ROM" --work-dir "$TMP/$arm" --json-out "$OUT/$arm/report.json" > "$OUT/$arm/producer.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" > "$OUT/$arm/producer-exit.txt"
  replay="$TMP/$arm/bowl/replay"
  cp "$replay"/{reference.log,native.log,ref.input,pinned-baldosa.input,complete.script} "$OUT/$arm/"
  for side in ref native; do
    mkdir -p "$OUT/$arm/$side"
    for tag in race-entered result-tally result-onset result-stable; do
      cp "$replay/$side/$tag.wram.bin" "$OUT/$arm/$side/"
    done
  done
  python3 tools/qa01_bowl_clock_pair.py "$OUT/$arm" > "$OUT/$arm/anchors.json"
done
cmp "$OUT/baseline/ref.input" "$OUT/repair/ref.input"
cmp "$OUT/baseline/pinned-baldosa.input" "$OUT/repair/pinned-baldosa.input"
cmp "$OUT/baseline/complete.script" "$OUT/repair/complete.script"
for tag in race-entered result-tally result-onset result-stable; do
  cmp "$OUT/baseline/ref/$tag.wram.bin" "$OUT/repair/ref/$tag.wram.bin"
done
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
