#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 -m unittest discover -s tests/unit -p test_qa01_switcher_entry_clock.py > "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_switcher_entry_trace.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_switcher_upload_start.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_switcher_block.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_switcher_pointer_candidate.py >> "$OUT/unit.log" 2>&1
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
python3 tools/qa01_switcher_entry_trace_patch.py --original .tools/src/snes9x-libretro --native "$TMP/baldosa/snesrecomp"
python3 tools/qa01_switcher_upload_start_patch.py --original .tools/src/snes9x-libretro --native "$TMP/baldosa/snesrecomp"
python3 tools/qa01_switcher_block_patch.py --original .tools/src/snes9x-libretro/cpuexec.cpp --generated "$TMP/baldosa/src/gen/bank01_part07_v2.c"
python3 tools/qa01_switcher_pointer_candidate.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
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
python3 tools/qa01_switcher_entry_clock.py --work "$TMP/launch" --out "$OUT" --native "$NATIVE" --rom "$ROM" --snesref "$REF" --core "$CORE" > "$OUT/launch.log" 2>&1
for tag in URSWUPLOADORIG URSWUPLOADREAD URSWUPLOADSYNC; do
  if [[ "$tag" == URSWUPLOADORIG ]]; then log="$OUT/original/route.log"; else log="$OUT/native/route.log"; fi
  grep -q "^$tag seq=" "$log"
  ! grep -q "${tag}_TRUNCATED" "$log"
done
grep -q "^URSWEARLY seq=" "$OUT/original/route.log"
! grep -q "URSWEARLY_TRUNCATED" "$OUT/original/route.log"
python3 - "$OUT/original/route.log" <<'PY'
import re,sys
rows=re.findall(r"^URSWEARLY seq=(\d+) cpu_f=(\d+) .*",open(sys.argv[1]).read(),re.M)
assert [int(n) for n,f in rows]==list(range(1,len(rows)+1))
assert {int(f) for n,f in rows}==set(range(871,1004)), "missing original early frame coverage"
PY
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
python3 - "$OUT/native-writers.log" <<'PY'
import re,sys
rows=open(sys.argv[1]).read().splitlines()
assert 0<len(rows)<100000, "writer cap exhausted"
frames=[]
for line in rows:
    m=re.fullmatch(r"f(\d+)\s+([0-9A-Fa-f]+):([0-9A-Fa-f]+)=([0-9A-Fa-f]+) w(\d+) (.+)",line)
    assert m, line
    f,b,a,v,width,src=m.groups()
    a,width=int(a,16),int(width)
    assert any(a<=t<a+width for t in (0x9f,0x83,0x6f)), line
    frames.append(int(f))
assert min(frames)<=872 and max(frames)>=1003, "writer journal missing early or upload coverage"
print("TARGET_WRITER_ROWS",len(rows),"FIRST_LAST",min(frames),max(frames))
PY

python3 tools/qa01_switcher_decomp_clock.py "$OUT/original/route.log" "$OUT/native/route.log" > "$OUT/decomp-clock.json"

python3 tools/qa01_switcher_block_report.py "$OUT/original/route.log" "$OUT/native/route.log" > "$OUT/block-clock.json"
