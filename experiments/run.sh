#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 -m unittest discover -s tests/unit -p test_qa01_guest_pad_reads.py > "$OUT/unit.log" 2>&1
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
python3 tools/instrument_qa01_guest_pad_reads.py --original .tools/src/snes9x-libretro/ppu.cpp --native "$TMP/baldosa/snesrecomp/runner/src/snes/snes.c" --frontend "$TMP/baldosa/snesrecomp/tools/snesref/frontend.cpp"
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
mkdir "$TMP/off"
set +e
python3 tools/probe_original_event_complete.py --case zoom-zoo --native-backend pinned-baldosa --source-followthrough --snesref "$REF" --core "$CORE" --native "$NATIVE" --rom "$ROM" --work-dir "$TMP/off" --json-out "$TMP/off/producer-report.json" > "$OUT/producer.log" 2>&1
rc=$?
set -e
printf '%s\n' "$rc" > "$OUT/producer-exit.txt"
test -s "$TMP/off/producer-report.json"
cp "$TMP/off/producer-report.json" "$OUT/"
python3 tools/qa01_guest_pad_reads.py --baseline "$TMP/off" --traced "$TMP/on" --out "$OUT" --snesref "$REF" --core "$CORE" --native "$NATIVE" --rom "$ROM"
cat "$OUT/controller-read-report.json"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
