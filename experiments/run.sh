#!/usr/bin/env bash
set -Eeuo pipefail
OUT="${UR_EXPERIMENT_OUTPUT_DIR:?}"
mkdir -p "$OUT" "$HOME/build"
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get -o Acquire::Retries=3 install -y --no-install-recommends xvfb pkg-config libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxfixes-dev libxkbcommon-dev libwayland-dev libasound2-dev libpulse-dev libxss-dev libxtst-dev
python3 tools/verify_rom.py reference/roms/retail/Uniracers_USA.sfc
python3 tools/bootstrap_toolchain.py --offline --tool snesrecomp --clone-only
python3 tools/bootstrap_toolchain.py --offline --tool sdl3 --clone-only
FRAMEWORK="$GITHUB_WORKSPACE/.tools/src/snesrecomp"
TMP="$HOME/build"
SNESRECOMP_ROOT="$FRAMEWORK" sh "$FRAMEWORK/tools/new_project/setup_project.sh" --rom "$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc" --dir "$TMP" --name Uniracers --players 2 --yes --no-ci --no-fetch-boxart --no-recomp-ui --no-netplay --no-github --no-submodules --no-generate --no-build
ROOT="$TMP/UniracersSNESRecomp"
python3 tools/prepare_native_widescreen_product.py --framework "$FRAMEWORK" --project "$ROOT" --rom "$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc" --json-out "$OUT/prepare.json"
python3 tools/patch_modern_product_host.py "$ROOT/src/main.c" --game-rtl "$ROOT/src/game_rtl.c" --cmake "$ROOT/CMakeLists.txt"
cmake -S "$ROOT" -B "$ROOT/build" -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_ROOT="$FRAMEWORK" -DSNESRECOMP_SDL_BACKEND=SDL3 -DSNESRECOMP_SDL3_FETCH=ON -DSNESRECOMP_SDL3_SOURCE_DIR="$GITHUB_WORKSPACE/.tools/src/sdl3/SDL3-3.4.10"
cmake --build "$ROOT/build" -j"$(nproc)"
# Original J04 first fixture inputs, unchanged; the only new observer is
# the binding-detail diagnostic already committed in 6941c229.
WORK="$HOME/qa03-j04"
PREF="$WORK/prefs/gamesbyian/UR-Recomp"
mkdir -p "$PREF" "$WORK/multiplayer-runs"
printf 'UR-PROFILE-CATALOG/1\njoin.alpha|0|MIKE\njoin.bravo|1|ANDREW\njoin.charlie|2|MARTIN\n' >"$PREF/profiles-v1.txt"
printf 'seen-v1\n' >"$PREF/onboarding-v1.seen"
printf 'UR-HOST-STATE/6\nprofile=\npause_on_focus_loss=0\nvibration_enabled=1\n' >"$WORK/host-state.txt"
INPUT="$GITHUB_WORKSPACE/tests/input/two-player-joined-records-acceptance.input"
sha256sum "$INPUT" >"$OUT/stock-input.sha256"
set +e
env -u UR_MULTIPLAYER_MATCH_ACCEPTANCE -u UR_LOCAL_TOURNAMENT_NATIVE_ACCEPTANCE \
  SDL_AUDIODRIVER=dummy XDG_DATA_HOME="$WORK/prefs" \
  UR_HOST_STATE_PATH="$WORK/host-state.txt" \
  UR_MULTIPLAYER_MATCH_CAPTURE_DIRECTORY="$WORK/multiplayer-runs" \
  UR_LOCAL_MULTIPLAYER_JOIN_ACCEPTANCE=capture \
  UR_LOCAL_TOURNAMENT_PANEL_ACCEPTANCE=j04_first \
  UR_PRODUCT_DIAGNOSTICS=1 \
  SNESRECOMP_INPUT_FILE="$INPUT" timeout 480s xvfb-run -a \
  "$ROOT/build/UniracersSNESRecomp" \
  "$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc" \
  --script "$GITHUB_WORKSPACE/tests/input/two-player-records-acceptance.script" >"$OUT/j04-first.log" 2>&1
rc=$?
set -e
printf '%s\n' "$rc" >"$OUT/exit-code.txt"
grep -E 'UR_LOCAL_TOURNAMENT|UR_MULTIPLAYER_MATCH|UR_LOCAL_MULTIPLAYER_JOIN_ACCEPTANCE' "$OUT/j04-first.log" | tail -n 100
python3 - "$WORK" "$OUT" <<'PY'
import json, pathlib, hashlib, base64, re, sys
root,out=map(pathlib.Path,sys.argv[1:])
log=(out/'j04-first.log').read_text(errors='replace')
assert 'DONE ready=1 overlay=0 p1=join.bravo p2=join.charlie' in log
assert 'CREATED entrants=3 fixtures=3 courses=2 legs=1' in log
assert 'ARMED fixture=0 course=course:01' in log
assert 'CAPTURE_STARTED' in log
detail=re.findall(r'UR_MULTIPLAYER_MATCH BIND_DETAIL context=(\d+) participant=(\d+) expected_riders=(\d+)/(\d+) observed_riders=(\d+)/(\d+)',log)
receipts=list(root.rglob('fixture-*.urfixture'))
pairs=list(root.rglob('*.urrun.urmatch'))
if detail:
    assert len(detail)==1 and 'PARTICIPANT_BIND_REJECTED' in log
    assert not receipts and not pairs and 'FIXTURE_COMMITTED' not in log
    result='observed_binding_rejection'
else:
    assert log.count('FIXTURE_COMMITTED')==1 and len(receipts)==len(pairs)==1
    assert 'course=course:01 p1=join.bravo p2=join.charlie' in log
    result='genuine_first_fixture'
    for p in receipts+pairs+[pathlib.Path(str(pairs[0]).removesuffix('.urmatch'))]:
        data=p.read_bytes()
        assert 0<len(data)<=1024*1024
        (out/p.name).write_bytes(data)
(out/'binding-observation.json').write_text(json.dumps({'result':result,'detail':detail,'log_sha256':hashlib.sha256((out/'j04-first.log').read_bytes()).hexdigest(),'gate_credit':0},indent=2))
print('J04_STOCK_BINDING_OBSERVATION',result,detail,'gate_credit=0')
PY
