#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 -m unittest discover -s tests/unit -p test_qa01_switcher_pointer_candidate.py > "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_switcher_terminal_trace.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_switcher_late_nmi_candidate.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_switcher_resource_clock.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_probe_original_event_complete.py >> "$OUT/unit.log" 2>&1
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
python3 tools/qa01_switcher_pointer_candidate.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
python3 tools/qa01_switcher_terminal_trace.py patch .tools/src/snes9x-libretro/cpuexec.cpp "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c" "$TMP/baldosa/snesrecomp/runner/src/beam_frame_driver.c"
python3 tools/qa01_switcher_late_nmi_candidate.py "$TMP/baldosa/snesrecomp/runner/src" .tools/src/snes9x-libretro/cpuexec.cpp > "$OUT/late-nmi-candidate.txt"
python3 tools/qa01_switcher_resource_clock.py patch .tools/src/snes9x-libretro/cpuexec.cpp "$TMP/baldosa/src/gen/bank02_v2.c"
make -C .tools/src/snes9x-libretro/libretro -j2
cmake -S "$TMP/baldosa/snesrecomp/tools/snesref" -B "$TMP/snesref" -DCMAKE_BUILD_TYPE=Release
cmake --build "$TMP/snesref" -j2
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"
sha256sum "$CORE" "$NATIVE" "$REF" > "$OUT/binaries.sha256"
set +e
python3 tools/qa01_switcher_terminal_trace.py replay --case switcher --native-backend pinned-baldosa --source-followthrough --source-horizon 22000 --work-dir "$TMP/race" --json-out "$TMP/race/producer-report.json" --rom "$ROM" --native "$NATIVE" --snesref "$REF" --core "$CORE" > "$OUT/paired.log" 2>&1
RC=$?
set -e
test "$RC" -eq 0 || test "$RC" -eq 1
test -s "$TMP/race/producer-report.json"
cp "$TMP/race/producer-report.json" "$OUT/"
printf '%s\n' "$RC" > "$OUT/producer-exit.txt"
REPLAY="$TMP/race/switcher/replay"
cp "$REPLAY"/{ref.input,pinned-baldosa.input,complete.script,reference.log,native.log} "$OUT/"
cp "$REPLAY/native/terminal-writers.log" "$OUT/"
python3 tools/qa01_switcher_terminal_trace.py validate "$OUT/reference.log" "$OUT/terminal-writers.log" "$OUT/native.log" > "$OUT/trace-validation.txt"
for pair in ref:original native:native; do
  folder="${pair%%:*}"; side="${pair##*:}"
  mkdir -p "$OUT/$side"
  for tag in race-entered scene-04653 scene-04663 scene-04664 scene-04665 scene-04666 scene-04697 scene-04698 scene-04699 scene-04700 scene-04701 result-onset result-stable; do
    cp "$REPLAY/$folder/$tag.wram.bin" "$OUT/$side/"
  done
done
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
python3 tools/qa01_switcher_resource_clock.py report "$OUT/reference.log" "$OUT/native.log" > "$OUT/resource-clock.txt"
