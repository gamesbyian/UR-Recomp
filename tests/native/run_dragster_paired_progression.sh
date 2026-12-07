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
# Extend the exact verified route without changing any preceding input.
ROUTE="$RUNNER_TEMP/dragster-progression.script"
sed '$d' "$GITHUB_WORKSPACE/tests/input/race-finish-dragster.script" | sed '/^until 009F == 99 600$/i\
wait 30\
dump terminal-trace-030\
wait 30\
dump terminal-trace-060\
wait 30\
dump terminal-trace-090\
wait 30\
dump terminal-trace-120\
wait 1\
dump terminal-trace-121\
wait 1\
dump terminal-trace-122\
wait 1\
dump terminal-trace-123\
wait 1\
dump terminal-trace-124\
wait 1\
dump terminal-trace-125\
wait 1\
dump terminal-trace-126\
wait 1\
dump terminal-trace-127\
wait 1\
dump terminal-trace-128\
wait 1\
dump terminal-trace-129\
wait 1\
dump terminal-trace-130\
wait 1\
dump terminal-trace-131\
wait 1\
dump terminal-trace-132\
wait 1\
dump terminal-trace-133\
wait 1\
dump terminal-trace-134\
wait 1\
dump terminal-trace-135\
wait 1\
dump terminal-trace-136\
wait 1\
dump terminal-trace-137\
wait 1\
dump terminal-trace-138\
wait 1\
dump terminal-trace-139\
wait 1\
dump terminal-trace-140\
wait 1\
dump terminal-trace-141\
wait 1\
dump terminal-trace-142\
wait 1\
dump terminal-trace-143\
wait 1\
dump terminal-trace-144\
wait 1\
dump terminal-trace-145\
wait 1\
dump terminal-trace-146\
wait 1\
dump terminal-trace-147\
wait 1\
dump terminal-trace-148\
wait 1\
dump terminal-trace-149\
wait 1\
dump terminal-trace-150\
wait 1\
dump terminal-trace-151\
wait 1\
dump terminal-trace-152\
wait 1\
dump terminal-trace-153\
wait 1\
dump terminal-trace-154\
wait 1\
dump terminal-trace-155\
wait 1\
dump terminal-trace-156\
wait 1\
dump terminal-trace-157\
wait 1\
dump terminal-trace-158\
wait 1\
dump terminal-trace-159\
wait 1\
dump terminal-trace-160\
wait 1\
dump terminal-trace-161\
wait 1\
dump terminal-trace-162\
wait 1\
dump terminal-trace-163\
wait 1\
dump terminal-trace-164\
wait 1\
dump terminal-trace-165\
wait 1\
dump terminal-trace-166\
wait 1\
dump terminal-trace-167\
wait 1\
dump terminal-trace-168\
wait 1\
dump terminal-trace-169\
wait 1\
dump terminal-trace-170\
wait 1\
dump terminal-trace-171\
wait 1\
dump terminal-trace-172\
wait 1\
dump terminal-trace-173\
wait 1\
dump terminal-trace-174\
wait 1\
dump terminal-trace-175\
wait 1\
dump terminal-trace-176\
wait 1\
dump terminal-trace-177\
wait 1\
dump terminal-trace-178\
wait 1\
dump terminal-trace-179\
wait 1\
dump terminal-trace-180\
wait 30\
dump terminal-trace-210\
wait 30\
dump terminal-trace-240\
wait 30\
dump terminal-trace-270\
wait 30\
dump terminal-trace-300\
wait 30\
dump terminal-trace-330\
wait 30\
dump terminal-trace-360\
wait 30\
dump terminal-trace-390\
wait 1\
dump terminal-trace-391\
wait 1\
dump terminal-trace-392\
wait 1\
dump terminal-trace-393\
wait 1\
dump terminal-trace-394\
wait 1\
dump terminal-trace-395\
wait 1\
dump terminal-trace-396\
wait 1\
dump terminal-trace-397\
wait 1\
dump terminal-trace-398\
wait 1\
dump terminal-trace-399\
wait 1\
dump terminal-trace-400\
wait 1\
dump terminal-trace-401\
wait 1\
dump terminal-trace-402\
wait 1\
dump terminal-trace-403\
wait 1\
dump terminal-trace-404\
wait 1\
dump terminal-trace-405\
wait 1\
dump terminal-trace-406\
wait 1\
dump terminal-trace-407\
wait 1\
dump terminal-trace-408\
wait 1\
dump terminal-trace-409\
wait 1\
dump terminal-trace-410\
wait 1\
dump terminal-trace-411\
wait 1\
dump terminal-trace-412\
wait 1\
dump terminal-trace-413\
wait 1\
dump terminal-trace-414\
wait 1\
dump terminal-trace-415\
wait 1\
dump terminal-trace-416\
wait 1\
dump terminal-trace-417\
wait 1\
dump terminal-trace-418\
wait 1\
dump terminal-trace-419\
wait 1\
dump terminal-trace-420\
wait 30\
dump terminal-trace-450\
wait 30\
dump terminal-trace-480\
wait 1\
dump terminal-trace-481\
wait 1\
dump terminal-trace-482\
wait 1\
dump terminal-trace-483\
wait 1\
dump terminal-trace-484\
wait 1\
dump terminal-trace-485\
wait 1\
dump terminal-trace-486\
wait 1\
dump terminal-trace-487\
wait 1\
dump terminal-trace-488\
wait 1\
dump terminal-trace-489\
wait 1\
dump terminal-trace-490\
wait 1\
dump terminal-trace-491\
wait 1\
dump terminal-trace-492\
wait 1\
dump terminal-trace-493\
wait 1\
dump terminal-trace-494\
wait 1\
dump terminal-trace-495\
wait 1\
dump terminal-trace-496\
wait 1\
dump terminal-trace-497\
wait 1\
dump terminal-trace-498\
wait 1\
dump terminal-trace-499\
wait 1\
dump terminal-trace-500\
wait 1\
dump terminal-trace-501\
wait 1\
dump terminal-trace-502\
wait 1\
dump terminal-trace-503\
wait 1\
dump terminal-trace-504\
wait 1\
dump terminal-trace-505\
wait 1\
dump terminal-trace-506\
wait 1\
dump terminal-trace-507\
wait 1\
dump terminal-trace-508\
wait 1\
dump terminal-trace-509\
wait 1\
dump terminal-trace-510\
wait 1\
dump terminal-trace-511\
wait 1\
dump terminal-trace-512\
wait 1\
dump terminal-trace-513\
wait 1\
dump terminal-trace-514\
wait 1\
dump terminal-trace-515\
wait 1\
dump terminal-trace-516\
wait 1\
dump terminal-trace-517\
wait 1\
dump terminal-trace-518\
wait 1\
dump terminal-trace-519\
wait 1\
dump terminal-trace-520\
wait 1\
dump terminal-trace-521\
wait 1\
dump terminal-trace-522\
wait 1\
dump terminal-trace-523\
wait 1\
dump terminal-trace-524\
wait 1\
dump terminal-trace-525\
wait 1\
dump terminal-trace-526\
wait 1\
dump terminal-trace-527\
wait 1\
dump terminal-trace-528\
wait 1\
dump terminal-trace-529\
wait 1\
dump terminal-trace-530\
wait 1\
dump terminal-trace-531\
wait 1\
dump terminal-trace-532\
wait 1\
dump terminal-trace-533\
wait 1\
dump terminal-trace-534\
wait 1\
dump terminal-trace-535\
wait 1\
dump terminal-trace-536\
wait 1\
dump terminal-trace-537\
wait 1\
dump terminal-trace-538\
wait 1\
dump terminal-trace-539\
wait 1\
dump terminal-trace-540\
until 0313 != 01 600\
dump race-flag-cleared
/^until 009F == 99 600$/a\
dump result-menu-entered
' > "$ROUTE"
cat >> "$ROUTE" <<'EOF'
press a 2
wait 120
dump after-result-confirm
press a 2
wait 120
dump after-second-confirm
press a 2
wait 120
dump after-third-confirm
quit
EOF
sha256sum "$ROUTE" > "$OUT/progression-route.sha256"
mkdir -p "$OUT/dumps"
if ! pkg-config --exists sdl2; then
 sudo apt-get -o Acquire::Retries=3 update > "$OUT/apt.log" 2>&1
 sudo apt-get -o Acquire::Retries=3 install -y --no-install-recommends libsdl2-dev >> "$OUT/apt.log" 2>&1
fi
git submodule update --init --recursive snesrecomp > "$OUT/submodule.log" 2>&1
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2 > "$OUT/core-build.log" 2>&1
cmake -S snesrecomp/tools/snesref -B /tmp/ur-dragster-snesref -DCMAKE_BUILD_TYPE=Release > "$OUT/cmake.log" 2>&1
cmake --build /tmp/ur-dragster-snesref -j2 >> "$OUT/cmake.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
EXE=/tmp/ur-dragster-snesref/snesref
sha256sum "$CORE" "$EXE" >> "$OUT/route.sha256"
set +e
SNESREF_HEADLESS=1 SNESREF_FAST=1 SNESREF_WRAM_FILL=0 SNESREF_SCRIPT="$ROUTE" SNESREF_DUMP_DIR="$OUT/dumps" SDL_AUDIODRIVER=dummy timeout --signal=TERM --kill-after=10s 780s "$EXE" "$CORE" "$ROM" > "$OUT/original.log" 2>&1
original_status=$?
set -e
test "$original_status" = 0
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
# The source and native player have completed the SAME real guest input.
# Reject any failed execution before comparing their independent snapshots.
test "$status" -eq 0
python3 "$GITHUB_WORKSPACE/tools/compare_dragster_guest_result.py" --original "$OUT/dumps" --native "$OUT/native" --out "$OUT/paired-progression.json"
python3 "$GITHUB_WORKSPACE/tools/compare_dragster_score_clock.py" --original "$OUT/dumps" --native "$OUT/native" --out "$OUT/score-clock.json"
# This is a narrowly scoped original/native guest-state regression, not full QA01.
echo 'DRAGSTER_PAIRED_GUEST_RESULT=PASS_DIAGNOSTIC_ONLY'
