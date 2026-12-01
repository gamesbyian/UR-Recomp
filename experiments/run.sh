#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
mkdir -p "$OUT/native" "$OUT/user"
# Hosted experiment sandbox does not export GitHub runner internals.
RUNNER_TEMP="$(mktemp -d)"
trap 'rm -rf -- "$RUNNER_TEMP"' EXIT
ROUTE="$GITHUB_WORKSPACE/tests/input/race-finish-dragster.script"
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
test "$(git hash-object "$ROUTE")" = "c4b013d4154c412e6cb8f3a69ff0312738044b8f"
sha256sum "$ROUTE" > "$OUT/route.sha256"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
(
# cmake and Ninja are part of the GitHub-hosted Ubuntu image. Avoid
# downloading them again on every run; fail clearly if the image contract changes.
cmake --version
ninja --version
sudo apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=30 update
sudo apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=30 install -y --no-install-recommends \
  pkg-config xvfb xdotool \
  libgl-dev libx11-dev libxext-dev libxrandr-dev \
  libxcursor-dev libxi-dev libxfixes-dev libxkbcommon-dev \
  libwayland-dev libasound2-dev libpulse-dev libxss-dev libxtst-dev

set -euo pipefail
python3 tools/bootstrap_toolchain.py --offline --tool snesrecomp --clone-only
# Canonical desktop backend (docs/PLATFORM-TARGETS.md): exact SDL3 source, staged offline.
python3 tools/bootstrap_toolchain.py --offline --tool sdl3 --clone-only
test -f .tools/src/sdl3/SDL3-3.4.10/CMakeLists.txt
test -f .tools/src/snesrecomp/tools/new_project/setup_project.sh
test -f .tools/src/snesrecomp/runner/runner.cmake
test ! -e .tools/src/snesrecomp/lib/recomp-net/CMakeLists.txt
test ! -e .tools/src/snesrecomp/lib/retcomm-rbengine/CMakeLists.txt

set -euo pipefail
FRAMEWORK="$GITHUB_WORKSPACE/.tools/src/snesrecomp"
TMP="$RUNNER_TEMP/ur-recomp-build"
mkdir -p "$TMP"

SNESRECOMP_ROOT="$FRAMEWORK" \
  sh "$FRAMEWORK/tools/new_project/setup_project.sh" \
    --rom "$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc" \
    --dir "$TMP" \
    --name "Uniracers" \
    --players 2 \
    --yes \
    --no-ci \
    --no-fetch-boxart \
    --no-recomp-ui \
    --no-netplay \
    --no-github \
    --no-submodules \
    --no-generate \
    --no-build

ROOT="$TMP/UniracersSNESRecomp"
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 "$GITHUB_WORKSPACE/tools/prepare_native_widescreen_product.py" \
  --framework "$FRAMEWORK" \
  --project "$ROOT" \
  --rom "$ROM" \
  --json-out "$RUNNER_TEMP/widescreen-product-prepare.json"
grep -q '"product_ready": true' "$RUNNER_TEMP/widescreen-product-prepare.json"

python3 "$GITHUB_WORKSPACE/tools/patch_modern_product_host.py" \
  "$ROOT/src/main.c" \
  --game-rtl "$ROOT/src/game_rtl.c" \
  --cmake "$ROOT/CMakeLists.txt"
grep -q "ur_uniracers_product_after_run_frame" "$ROOT/src/main.c"
grep -q "ur_uniracers_product_system_key_down" "$ROOT/src/main.c"
grep -q "ur_uniracers_product_system_gamepad_button" "$ROOT/src/main.c"
grep -q "ur_uniracers_product_system_overlay" "$ROOT/src/main.c"
grep -q "ur_uniracers_modern_native_widescreen_enabled" "$ROOT/src/main.c"
grep -q "uniracers_modern_host.cpp" "$ROOT/CMakeLists.txt"
grep -q "\.session_reset = &GameSessionReset" "$ROOT/src/game_rtl.c"

cmake -S "$ROOT" -B "$ROOT/build" \
  -DCMAKE_BUILD_TYPE=Release \
  -DSNESRECOMP_ROOT="$FRAMEWORK" \
  -DSNESRECOMP_SDL_BACKEND=SDL3 \
  -DSNESRECOMP_SDL3_FETCH=ON \
  -DSNESRECOMP_SDL3_SOURCE_DIR="$GITHUB_WORKSPACE/.tools/src/sdl3/SDL3-3.4.10"
cmake --build "$ROOT/build" -j"$(nproc)"
test -x "$ROOT/build/UniracersSNESRecomp"

) > "$OUT/build.log" 2>&1
EXE="$RUNNER_TEMP/ur-recomp-build/UniracersSNESRecomp/build/UniracersSNESRecomp"
printf '[General]\nDisableFrameDelay = 1\n' > "$OUT/user/config.ini"
set +e
UR_EXECUTION_MODE=authentic SNESRECOMP_USER_DATA_DIR="$OUT/user" SNESRECOMP_DUMP_DIR="$OUT/native" SDL_AUDIODRIVER=dummy timeout 180s xvfb-run -a "$EXE" "$ROM" --script "$ROUTE" > "$OUT/native.log" 2>&1
status=$?
set -e
python3 - "$OUT" "$status" <<'PY'
import pathlib,sys,json,hashlib
root=pathlib.Path(sys.argv[1])
rows=[]
for p in sorted((root/'native').glob('*.wram.bin')):
 w=p.read_bytes()
 rows.append(dict(tag=p.name.split('.')[0],menu=w[0x9f],track=w[0xce],race=w[0x313],selected=w[0x9b],sha256=hashlib.sha256(w).hexdigest()))
result=dict(original_run=45293798231,native_exit=int(sys.argv[2]),checkpoints=rows,usa_course_credit=0,progression_verified=False)
(root/'native-result.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result))
assert int(sys.argv[2])==0
assert any(r['tag']=='race-results' and r['menu']==0x99 for r in rows)
PY
