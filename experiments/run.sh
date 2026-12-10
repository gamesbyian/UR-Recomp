#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 tests/unit/test_baldosa_decode_symbol_cycle_patch.py > "$OUT/unit.log" 2>&1
python3 tests/unit/test_baldosa_joy_word_timing_patch.py >> "$OUT/unit.log" 2>&1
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
make -C .tools/src/snes9x-libretro/libretro -j2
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
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
cp "$TMP/baldosa/build/UniracersSNESRecomp" "$TMP/control"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
REF="$TMP/snesref/snesref"
mkdir -p "$OUT/cross"
for course in bowl dragster; do
  for side in control candidate; do
    bin="$NATIVE"; if [ "$side" = control ]; then bin="$TMP/control"; fi
    name="$course-$side"
    mkdir -p "$OUT/cross/$name"
    args=()
    if [ "$course" = bowl ]; then args+=(--observe-one-frame-stunt-lead); else args+=(--source-followthrough --dragster-next-zoo); fi
    rc=0
    python3 tools/probe_original_event_complete.py --case "$course" --native-backend pinned-baldosa "${args[@]}" --snesref "$REF" --core "$CORE" --native "$bin" --rom "$ROM" --work-dir "$TMP/$name" --json-out "$OUT/cross/$name/report.json" > "$OUT/cross/$name/producer.log" 2>&1 || rc=$?
    printf '%s\n' "$rc" > "$OUT/cross/$name/exit.txt"
    test "$rc" -le 1
    test -s "$OUT/cross/$name/report.json"
    replay="$TMP/$name/$course/replay"
    for engine in ref native; do
      mkdir -p "$OUT/cross/$name/$engine"
      find "$replay/$engine" -maxdepth 1 -type f \( -name '*.wram.bin' -o -name '*.sram.bin' \) -exec cp {} "$OUT/cross/$name/$engine/" \;
    done
  done
done
python3 - "$OUT/cross" <<'PY'
from pathlib import Path
import sys,json,hashlib
p=Path(sys.argv[1]); report={}
for course in ('bowl','dragster'):
    for engine in ('ref','native'):
        a=p/(course+'-control')/engine; b=p/(course+'-candidate')/engine
        aa={f.name for f in a.glob('*.bin')}; bb={f.name for f in b.glob('*.bin')}
        assert aa==bb and len(aa)>=4,(course,engine,aa,bb)
        for name in sorted(aa):
            x,y=(a/name).read_bytes(),(b/name).read_bytes()
            assert len(x)==len(y)==(131072 if '.wram.' in name else 8192)
            report[course+'/'+engine+'/'+name]=[hashlib.sha256(x).hexdigest(),hashlib.sha256(y).hexdigest()]
(p/'comparison.json').write_text(json.dumps(report,indent=2))
assert all(a==b for a,b in report.values()),'cross-course patch changes guest data'
PY
sha256sum "$CORE" "$REF" "$TMP/control" "$NATIVE" > "$OUT/cross/binaries.sha256"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
