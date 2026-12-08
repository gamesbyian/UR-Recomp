#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 -m unittest discover -s tests/unit -p test_qa01_switcher_pointer_candidate.py > "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_probe_original_event_complete.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_switcher_late_nmi_candidate.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_zoo_late_nmi_candidate.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_zoo_dp_clock.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_zoo_apu_poll.py >> "$OUT/unit.log" 2>&1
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
python3 tools/qa01_zoo_dp_clock.py patch "$TMP/baldosa/snesrecomp/runner/src" .tools/src/snes9x-libretro/cpuexec.cpp
python3 tools/qa01_zoo_apu_poll.py patch "$TMP/baldosa/src/gen/bank02_v2.c"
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

export UR_QA01_RF058_ORIG_BOWL_WRAM=1 UR_QA01_RF044_STACK_BUS=1
rc=0
python3 tools/qa01_zoo_dp_clock.py replay --case zoom-zoo --native-backend pinned-baldosa --zoo-race-mesh --zoo-dp-window --zoo-terminal-phase --work-dir "$TMP/treated" --json-out "$OUT/report.json" --rom "$ROM" --native "$NATIVE" --snesref "$REF" --core "$CORE" > "$OUT/paired.log" 2>&1 || rc=$?
test "$rc" -eq 0 || test "$rc" -eq 1
test -s "$OUT/report.json"
printf '%s\n' "$rc" > "$OUT/producer-exit.txt"
replay="$TMP/treated/zoom-zoo/replay"
cp "$replay"/{ref.input,pinned-baldosa.input,complete.script,reference.log,native.log} "$OUT/"
phase="$TMP/treated/zoom-zoo/zoo-terminal-phase"
mkdir -p "$OUT/phase"
cp "$phase"/{fixed-window.script,reference.log,native.log,ref.input,pinned-baldosa.input} "$OUT/phase/"
for side in ref native; do
  mkdir -p "$OUT/$side" "$OUT/phase/$side"
  for tag in race-entered result-onset result-stable $(printf "scene-%05d " $(seq 5034 5046)); do
    cp "$replay/$side/$tag.wram.bin" "$OUT/$side/"
  done
  for f in $(printf "%05d " $(seq 5156 5186)); do
    cp "$phase/$side/zoo-phase-$f.wram.bin" "$OUT/phase/$side/"
  done
done
cp "$replay/native/dp-clock-writers.log" "$OUT/"
python3 tools/qa01_zoo_late_nmi_candidate.py verify "$OUT" > "$OUT/raw-phase.json"
python3 tools/qa01_zoo_dp_clock.py verify "$OUT" > "$OUT/dp-clock-validation.json"
python3 tools/qa01_zoo_apu_poll.py verify "$OUT" > "$OUT/apu-poll-validation.json"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
