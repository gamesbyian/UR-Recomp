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
python3 - "$GITHUB_WORKSPACE/tests/input/race-finish-dragster.script" "$ROUTE" <<'PY'
import sys
from pathlib import Path
source = Path(sys.argv[1]).read_text().splitlines()
assert source[-1] == "quit"
needle = "until 009F == 99 600"
assert source.count(needle) == 1
commands = []
last = 0
for offset in (480, 500, 501, 502, 503, 504, 505, 506, 507, 530, 535, 536, 537, 538, 539, 540, 541):
    commands.extend([f"wait {offset-last}", f"dump writer-{offset:03d}"])
    last = offset
commands.extend(["until 0313 != 01 600", "dump race-flag-cleared", needle, "dump result-menu-entered"])
i = source.index(needle)
Path(sys.argv[2]).write_text("\n".join(source[:i] + commands + source[i+1:-1]) + "\n")
PY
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
# Instrument only the disposable reference core; preserve clean replay as oracle.
python3 - <<'PY'
from pathlib import Path
from tools import instrument_snesref_zoo_menu_writes as probe
# Observe adjacent timer bytes without assigning them semantics.
probe.TARGETS = (0x009E, 0x009F, 0x00C6, 0x00C7, 0x00C8, 0x00C9, 0x0313)
p = Path(".tools/src/snes9x-libretro/cpuexec.cpp")
p.write_text(probe.patch(p.read_text()))
PY
make -C .tools/src/snes9x-libretro/libretro -j2 >> "$OUT/core-build.log" 2>&1
original_base="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["frame"])' "$OUT/dumps/finish-probe-terminal.info.json")"
mkdir -p "$RUNNER_TEMP/original-traced"
UR_QA_ZOO_TRACE_FIRST="$((original_base + 475))" UR_QA_ZOO_TRACE_LAST="$((original_base + 550))" SNESREF_HEADLESS=1 SNESREF_FAST=1 SNESREF_WRAM_FILL=0 SNESREF_SCRIPT="$ROUTE" SNESREF_DUMP_DIR="$RUNNER_TEMP/original-traced" SDL_AUDIODRIVER=dummy timeout --signal=TERM --kill-after=10s 780s "$EXE" "$CORE" "$ROM" > "$RUNNER_TEMP/original-traced.log" 2>&1
for tag in finish-probe-terminal writer-480 writer-500 writer-501 writer-502 writer-503 writer-504 writer-505 writer-506 writer-507 writer-530 writer-535 writer-536 writer-537 writer-538 writer-539 writer-540 writer-541 race-flag-cleared result-menu-entered after-result-confirm; do
  for suffix in wram.bin sram.bin; do cmp "$OUT/dumps/$tag.$suffix" "$RUNNER_TEMP/original-traced/$tag.$suffix"; sha256sum "$OUT/dumps/$tag.$suffix" "$RUNNER_TEMP/original-traced/$tag.$suffix" >> "$OUT/original-control-digests.txt"; done
done
grep 'ZOOPCWRITE f=' "$RUNNER_TEMP/original-traced.log" | grep -E 'addr=(009E|009F|00C[6789]|0313)' > "$OUT/original-menu-writers.log" || true
sha256sum "$CORE" > "$OUT/instrumented-core.sha256"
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

# Retain the actual logger scope definition and interpreter callsite context.
grep -n -C 5 -E 'interp@|wlog_addr_note_via' "$FRAMEWORK/runner/src/cpu_state.c" > "$OUT/native-logger-scope.txt" || true
python3 tools/baldosa_qa_native_writer_window_patch.py --framework-cpu-state "$FRAMEWORK/runner/src/cpu_state.c"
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
native_base="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["frame"])' "$OUT/native/finish-probe-terminal.info.json")"
mkdir -p "$RUNNER_TEMP/native-traced" "$RUNNER_TEMP/native-user"
printf '[General]\nDisableFrameDelay = 1\n' > "$RUNNER_TEMP/native-user/config.ini"
UR_QA_ZOO_NATIVE_WRITE_FIRST="$((native_base + 475))" UR_QA_ZOO_NATIVE_WRITE_LAST="$((native_base + 550))" SNESRECOMP_WLOG_ADDR="009D:00C9:$OUT/native-menu-writers.log" SNESRECOMP_WLOG_ADDR_CAP=100000 UR_EXECUTION_MODE=authentic SNESRECOMP_USER_DATA_DIR="$RUNNER_TEMP/native-user" SNESRECOMP_DUMP_DIR="$RUNNER_TEMP/native-traced" SDL_AUDIODRIVER=dummy timeout 180s xvfb-run -a "$EXE" "$ROM" --script "$ROUTE" > "$RUNNER_TEMP/native-traced.log" 2>&1
for tag in finish-probe-terminal writer-480 writer-500 writer-501 writer-502 writer-503 writer-504 writer-505 writer-506 writer-507 writer-530 writer-535 writer-536 writer-537 writer-538 writer-539 writer-540 writer-541 race-flag-cleared result-menu-entered after-result-confirm; do
  for suffix in wram.bin sram.bin; do cmp "$OUT/native/$tag.$suffix" "$RUNNER_TEMP/native-traced/$tag.$suffix"; sha256sum "$OUT/native/$tag.$suffix" "$RUNNER_TEMP/native-traced/$tag.$suffix" >> "$OUT/native-control-digests.txt"; done
done
# No writer candidate is still a useful negative diagnostic, not proof of no write.
if [ -f "$OUT/native-menu-writers.log" ]; then test "$(wc -l < "$OUT/native-menu-writers.log")" -lt 100000; fi
printf 'original_terminal_frame=%s\nnative_terminal_frame=%s\ntraced_wram_sram_controls_equal=1\n' "$original_base" "$native_base" > "$OUT/writer-controls.txt"
python3 "$GITHUB_WORKSPACE/tools/compare_dragster_guest_result.py" --original "$OUT/dumps" --native "$OUT/native" --out "$OUT/paired-progression.json"
python3 "$GITHUB_WORKSPACE/tools/compare_dragster_score_clock.py" --original "$OUT/dumps" --native "$OUT/native" --out "$OUT/score-clock.json"
# This is a narrowly scoped original/native guest-state regression, not full QA01.
echo 'DRAGSTER_PAIRED_GUEST_RESULT=PASS_DIAGNOSTIC_ONLY'

python3 - "$OUT" <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0,"tools")
from compare_dragster_score_clock import sample
root=Path(sys.argv[1])
for side in ("dumps","native"):
    directory=root/side
    base=sample(directory,"finish-probe-terminal")["frame"]
    for offset in (480,500,501,502,503,504,505,506,507,530,535,536,537,538,539,540,541):
        tag=f"writer-{offset:03d}"
        row=sample(directory,tag)
        assert row["frame"]-base==offset
        assert row["checksum_valid"] and row["track"]==0
        wram = (directory / (tag+".wram.bin")).read_bytes()
        print(side,offset,row["menu"],row["in_race"],wram[0xC6:0xCA].hex())
        for path in directory.glob(tag+".*"):
            if not path.name.endswith((".wram.bin",".sram.bin",".info.json")): path.unlink()
assert sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) < 60*1024*1024
PY
