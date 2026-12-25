#!/usr/bin/env bash
set -euo pipefail
cd "$GITHUB_WORKSPACE"
RUNNER_TEMP="$(mktemp -d)"
export RUNNER_TEMP
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
mkdir -p "$OUT"
retain() {
  local status=$?
  trap - EXIT
  set +e
  for log in "$RUNNER_TEMP"/*.log; do
    test -f "$log" || continue
    grep -E 'UR_RUN_(RECORD CAPTURED|REPLAY_COMPARE|REPLAY_REHYDRATE|GHOSTS BOUND|GHOST_TRACE (PLAYBACK_BOUND|PLAYBACK_UNAVAILABLE|CHECK|COMPARE)|GHOST DRAWN)|^DIFF |^INFO |^record load failed|script .* (dump .*results|timeout)' "$log" > "$OUT/$(basename "$log").filtered"
  done
  printf '%s\n' "$status" > "$OUT/recipe-exit.txt"
  exit "$status"
}
trap retain EXIT
cmake --version
sudo apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=30 update
sudo apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=30 install -y --no-install-recommends \
  pkg-config xvfb \
  libgl1-mesa-dev libx11-dev libxext-dev libxrandr-dev \
  libxcursor-dev libxi-dev libxfixes-dev libxkbcommon-dev \
  libwayland-dev libasound2-dev libpulse-dev libxss-dev libxtst-dev
python3 tools/verify_rom.py "reference/roms/retail/Uniracers_USA.sfc"
set -euo pipefail
python3 tools/bootstrap_toolchain.py --offline --tool snesrecomp --clone-only
python3 tools/bootstrap_toolchain.py --offline --tool sdl3 --clone-only
set -euo pipefail
FRAMEWORK="$GITHUB_WORKSPACE/.tools/src/snesrecomp"
TMP="$RUNNER_TEMP/ur-run-replay"
mkdir -p "$TMP"

SNESRECOMP_ROOT="$FRAMEWORK"             sh "$FRAMEWORK/tools/new_project/setup_project.sh"               --rom "$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"               --dir "$TMP"               --name "Uniracers"               --players 2               --yes               --no-ci               --no-fetch-boxart               --no-recomp-ui               --no-netplay               --no-github               --no-submodules               --no-generate               --no-build

ROOT="$TMP/UniracersSNESRecomp"
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 "$GITHUB_WORKSPACE/tools/prepare_native_widescreen_product.py"             --framework "$FRAMEWORK"             --project "$ROOT"             --rom "$ROM"             --json-out "$RUNNER_TEMP/widescreen-product-prepare.json"
python3 "$GITHUB_WORKSPACE/tools/patch_modern_product_host.py"             "$ROOT/src/main.c"             --game-rtl "$ROOT/src/game_rtl.c"             --cmake "$ROOT/CMakeLists.txt"

grep -q "completed_run_record.cpp" "$ROOT/CMakeLists.txt"
grep -q "uniracers_course_identity.cpp" "$ROOT/CMakeLists.txt"

cmake -S "$ROOT" -B "$ROOT/build"             -DCMAKE_BUILD_TYPE=Release             -DSNESRECOMP_ROOT="$FRAMEWORK"             -DSNESRECOMP_SDL_BACKEND=SDL3             -DSNESRECOMP_SDL3_FETCH=ON             -DSNESRECOMP_SDL3_SOURCE_DIR="$GITHUB_WORKSPACE/.tools/src/sdl3/SDL3-3.4.10"
cmake --build "$ROOT/build" -j2
test -x "$ROOT/build/UniracersSNESRecomp"
set -euo pipefail
ROOT="$RUNNER_TEMP/ur-run-replay/UniracersSNESRecomp"
printf '[General]\nDisableFrameDelay = 1\n' > "$ROOT/build/config.ini"
grep -Fq 'DisableFrameDelay = 1' "$ROOT/build/config.ini"
EXE="$ROOT/build/UniracersSNESRecomp"
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
REPLAY="$GITHUB_WORKSPACE/tests/input/completed-run-replay-dragster.script"
ORIGINAL="$GITHUB_WORKSPACE/tests/input/race-finish-dragster.script"
python3 - "$ORIGINAL" "$RUNNER_TEMP/delayed.script" <<'PY'
import pathlib, sys
src = pathlib.Path(sys.argv[1]).read_text()
anchor = "dump race-entered\n"
assert src.count(anchor) == 1
pathlib.Path(sys.argv[2]).write_text(src.replace(anchor, anchor + "wait 30\n"))
PY
capture() {
  local name="$1" route="$2"
  mkdir -p "$RUNNER_TEMP/$name-user"
  cp "$ROOT/build/config.ini" "$RUNNER_TEMP/$name-user/config.ini"
  SDL_AUDIODRIVER=dummy SNESRECOMP_USER_DATA_DIR="$RUNNER_TEMP/$name-user" \
    UR_RECOMP_USER_DATA_ROOT="$RUNNER_TEMP/$name-user" \
    UR_RUN_RECORD_CAPTURE_PATH="$RUNNER_TEMP/$name.urrun" UR_PRODUCT_DIAGNOSTICS=1 \
    timeout 180s xvfb-run -a "$EXE" "$ROM" --script "$route" >"$RUNNER_TEMP/$name.log" 2>&1
  test -s "$RUNNER_TEMP/$name.urrun"
  test -s "$RUNNER_TEMP/$name.urrun.urghost"
  grep -q "UR_RUN_RECORD CAPTURED.*course=course:01" "$RUNNER_TEMP/$name.log"
  cp "$RUNNER_TEMP/$name.urrun" "$RUNNER_TEMP/$name.urrun.urghost" "$OUT/"
}
capture baseline "$ORIGINAL"
capture delayed "$RUNNER_TEMP/delayed.script"
g++ -std=c++17 -Wall -Wextra -Werror -pedantic -I native/product \
  native/product/completed_run_record.cpp tests/native/completed_run_replay_compare.cpp \
  -o "$RUNNER_TEMP/compare-runs"
g++ -std=c++17 -Wall -Wextra -Werror -pedantic -I native/product \
  native/product/completed_run_record.cpp native/product/completed_run_replay.cpp \
  tests/native/completed_run_replay_rehydrate.cpp -o "$RUNNER_TEMP/rehydrate"
g++ -std=c++17 -Wall -Wextra -Werror -pedantic -I native/product -I tests/native \
  native/product/completed_run_record.cpp native/product/completed_run_ghost.cpp \
  native/product/completed_run_ghost_trace.cpp tests/native/completed_run_ghost_trace_compare.cpp \
  -o "$RUNNER_TEMP/compare-traces"
for name in baseline delayed; do
  "$RUNNER_TEMP/rehydrate" "$RUNNER_TEMP/$name.urrun" "$RUNNER_TEMP/$name.input" > "$RUNNER_TEMP/$name-rehydrate.log"
  cmp "$RUNNER_TEMP/$name.input" "$RUNNER_TEMP/$name.urrun.input"
done
ticks() { awk '$1=="elapsed_ticks60"{print $2}' "$1"; }
baseline_ticks=$(ticks "$RUNNER_TEMP/baseline.urrun")
delayed_ticks=$(ticks "$RUNNER_TEMP/delayed.urrun")
test "$baseline_ticks" -ne "$delayed_ticks"
if (( baseline_ticks < delayed_ticks )); then pb=baseline; previous=delayed; else pb=delayed; previous=baseline; fi
printf 'baseline_ticks=%s\ndelayed_ticks=%s\npb=%s\nprevious=%s\n' "$baseline_ticks" "$delayed_ticks" "$pb" "$previous" > "$OUT/selection.txt"
compare() {
  local name="$1" source="$2" rec="$3"
  cp "$rec" "$OUT/$name.urrun"
  cp "$rec.urghost" "$OUT/$name.urrun.urghost"
  "$RUNNER_TEMP/compare-runs" "$RUNNER_TEMP/$source.urrun" "$rec" > "$RUNNER_TEMP/$name-compare.log" 2>&1
  "$RUNNER_TEMP/compare-traces" "$RUNNER_TEMP/$source.urrun" "$RUNNER_TEMP/$source.urrun.urghost" \
    "$rec" "$rec.urghost" > "$RUNNER_TEMP/$name-trace.log" 2>&1
}
mkdir -p "$RUNNER_TEMP/other-user"
cp "$ROOT/build/config.ini" "$RUNNER_TEMP/other-user/config.ini"
SDL_AUDIODRIVER=dummy SNESRECOMP_USER_DATA_DIR="$RUNNER_TEMP/other-user" \
  UR_RECOMP_USER_DATA_ROOT="$RUNNER_TEMP/other-user" \
  SNESRECOMP_INPUT_FILE="$RUNNER_TEMP/$previous.input" SNESRECOMP_INPUT_RELATIVE=1 \
  UR_RUN_RECORD_CAPTURE_PATH="$RUNNER_TEMP/other.urrun" UR_PRODUCT_DIAGNOSTICS=1 \
  timeout 180s xvfb-run -a "$EXE" "$ROM" --script "$REPLAY" > "$RUNNER_TEMP/other.log" 2>&1
compare other "$previous" "$RUNNER_TEMP/other.urrun"
# Separate fresh ordinary profile sessions. No diagnostic ghost source override.
for scenario in valid missing replaced; do
  USER_ROOT="$RUNNER_TEMP/$scenario-user"
  PROFILE_ROOT="$RUNNER_TEMP/$scenario-profile"
  RUNS="$USER_ROOT/runs/default"
  STATE="$RUNNER_TEMP/$scenario-state.txt"
  mkdir -p "$RUNS" "$PROFILE_ROOT"
  cp "$ROOT/build/config.ini" "$USER_ROOT/config.ini"
  SEED="$RUNS/run-0000000000000001-0001.urrun"
  NEWER="$RUNS/run-0000000000000002-0001.urrun"
  cp "$RUNNER_TEMP/$pb.urrun" "$SEED"
  cp "$RUNNER_TEMP/$previous.urrun" "$NEWER"
  cp "$RUNNER_TEMP/$previous.urrun.urghost" "$NEWER.urghost"
  case "$scenario" in
    valid) cp "$RUNNER_TEMP/$pb.urrun.urghost" "$SEED.urghost";;
    missing) test ! -e "$SEED.urghost";;
    replaced) cp "$NEWER.urghost" "$SEED.urghost";;
  esac
  sha256sum "$SEED" "$NEWER" "$NEWER.urghost" > "$RUNNER_TEMP/$scenario.seed-sha"
  if test -f "$SEED.urghost"; then sha256sum "$SEED.urghost" >> "$RUNNER_TEMP/$scenario.seed-sha"; fi
  printf '%s\n' 'UR-HOST-STATE/6' 'profile=default' 'regional_presentation=north_america' \
    'pause_on_focus_loss=1' 'vibration_enabled=1' 'display_mode=windowed' 'vsync=on' \
    'presentation_fps=game' 'output_resolution=native' 'widescreen=original' 'internal_render_scale=4x' > "$STATE"
  printf '%s\n' 'UR-HOST-PROFILE/5' 'profile=default' 'generation=0' 'stock_sram=' 'tour_resume=' \
    'ghost_target=personal-best' 'racer_name=' 'racer_index=' 'recent_track=' > "$PROFILE_ROOT/host-profile.txt"
  LOG="$RUNNER_TEMP/$scenario.log"
  SDL_AUDIODRIVER=dummy SNESRECOMP_USER_DATA_DIR="$USER_ROOT" \
    UR_RECOMP_USER_DATA_ROOT="$USER_ROOT" UR_PROFILE_SAVE_ROOT="$PROFILE_ROOT" UR_HOST_STATE_PATH="$STATE" \
    SNESRECOMP_INPUT_FILE="$RUNNER_TEMP/$pb.input" SNESRECOMP_INPUT_RELATIVE=1 \
    UR_RUN_GHOST_DRAW_DIAGNOSTICS=1 UR_PRODUCT_DIAGNOSTICS=1 \
    timeout 180s xvfb-run -a "$EXE" "$ROM" --script "$REPLAY" > "$LOG" 2>&1
  sha256sum -c "$RUNNER_TEMP/$scenario.seed-sha"
  test "$(find "$RUNS" -maxdepth 1 -type f -name '*.urrun' | wc -l)" -eq 3
  REC="$(find "$RUNS" -maxdepth 1 -type f -name '*.urrun' ! -name "$(basename "$SEED")" ! -name "$(basename "$NEWER")" -print -quit)"
  grep -q "UR_RUN_GHOSTS BOUND compatible=2 previous_ticks60=$(ticks "$NEWER") pb_ticks60=$(ticks "$SEED")" "$LOG"
  compare "$scenario" "$pb" "$REC"
  if test "$scenario" = valid; then
    grep -q "UR_RUN_GHOST_TRACE PLAYBACK_BOUND target=personal-best" "$LOG"
    grep -q "UR_RUN_GHOST DRAWN" "$LOG"
  else
    grep -q "UR_RUN_GHOST_TRACE PLAYBACK_UNAVAILABLE target=personal-best" "$LOG"
    if grep -Eq "UR_RUN_GHOST_TRACE PLAYBACK_BOUND|UR_RUN_GHOST DRAWN" "$LOG"; then exit 3; fi
    if test "$scenario" = missing; then test ! -e "$SEED.urghost"; fi
  fi
  printf '%s\n' "$scenario pass" >> "$OUT/scenarios.txt"
done
