#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
COMMON="$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa" rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/baldosa_dram_refresh_beam_rate_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa" --verify-gen | tee "$OUT/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' "$OUT/rf017-generated-source.txt"

python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c"
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_dsp_signed_mix_patch.py --game "$TMP/baldosa" --reference third_party/src/snes9x-libretro --apply
python3 - "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text()
a='    NoteStateFrame();\n    g_audio_producer_active = false;'
assert s.count(a)==1
p.write_text(s.replace(a,'''    NoteStateFrame();
    if (frameCtr==600) {
      extern void RtlWitnessStreamingHost(void);
      RtlWitnessStreamingHost();
    }
    g_audio_producer_active = false;'''))
PY
cp "$COMMON" "$TMP/common-before-witness.c"
cat experiments/stream-host-witness.c >> "$COMMON"
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build-v10.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
printf '[Sound]\nEnableAudio = 0\n' > "$TMP/config.ini"
printf 'wait 720\nquit\n' > "$TMP/long.script"
run() {
  local name="$1"
  mkdir -p "$TMP/$name"
  (cd "$TMP/$name"; env SDL_AUDIODRIVER=dummy SNESRECOMP_RUNAHEAD=0 UR_WITNESS_OLD="$TMP/old.rtls" UR_WITNESS_OLD11="$TMP/old11.rtls" UR_WITNESS_OLD12="$TMP/old12.rtls" UR_WITNESS_OLD13="$TMP/old13.rtls" UR_WITNESS_NEW="$TMP/new.rtls" UR_WITNESS_BAD="$TMP/bad.rtls" timeout 180s xvfb-run -a "$NATIVE" --no-launcher --config "$TMP/config.ini" --script "$TMP/long.script" "$ROM") > "$OUT/$name.log" 2>&1
}
run baseline
grep -Fx HOST_STREAM_ACTUAL_V10_SAVED "$OUT/baseline.log"
test -s "$TMP/old.rtls"
# Use historical v11 transform then restore v10 sources before exact v12.
cp "$TMP/common-before-witness.c" "$COMMON"
cp -a "$TMP/baldosa/snesrecomp/runner/src/snes" "$TMP/snes-before-stream"
cp "$TMP/baldosa/src/game_rtl.c" "$TMP/game-before-stream.c"
PYTHONPATH="$GITHUB_WORKSPACE/tools" python3 experiments/streaming-v11.py --game "$TMP/baldosa" > "$OUT/stage-v11.log"
printf '\n#define UR_LEGACY11 1\n' >> "$COMMON"
cat experiments/stream-host-witness.c >> "$COMMON"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3 > "$OUT/build-v11.log" 2>&1
run legacy11
grep -Fx HOST_STREAM_ACTUAL_V11_SAVED "$OUT/legacy11.log"
test -s "$TMP/old11.rtls"
cp "$TMP/common-before-witness.c" "$COMMON"
cp -a "$TMP/snes-before-stream/." "$TMP/baldosa/snesrecomp/runner/src/snes/"
cp "$TMP/game-before-stream.c" "$TMP/baldosa/src/game_rtl.c"
touch "$TMP/baldosa/snesrecomp/runner/src/snes/"{dsp.c,dsp.h,dsp_shadow.c,dsp_shadow.h,apu.c,apu.h,snes.c} "$TMP/baldosa/src/game_rtl.c"
PYTHONPATH="$GITHUB_WORKSPACE/tools" python3 experiments/streaming-v12.py --game "$TMP/baldosa" > "$OUT/stage-v12.log"
printf '\n#define UR_LEGACY12 1\n' >> "$COMMON"
cat experiments/stream-host-witness.c >> "$COMMON"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3 > "$OUT/build-v12.log" 2>&1
run legacy12
grep -Fx HOST_BEND_ACTUAL_V12_SAVED "$OUT/legacy12.log"
test -s "$TMP/old12.rtls"
cp "$TMP/common-before-witness.c" "$COMMON"
cp -a "$TMP/snes-before-stream/." "$TMP/baldosa/snesrecomp/runner/src/snes/"
cp "$TMP/game-before-stream.c" "$TMP/baldosa/src/game_rtl.c"
touch "$TMP/baldosa/snesrecomp/runner/src/snes/"{dsp.c,dsp.h,dsp_shadow.c,dsp_shadow.h,apu.c,apu.h,snes.c} "$TMP/baldosa/src/game_rtl.c"
PYTHONPATH="$GITHUB_WORKSPACE/tools" python3 experiments/streaming-v13.py --game "$TMP/baldosa" > "$OUT/stage-v13.log"
printf '\n#define UR_LEGACY13 1\n' >> "$COMMON"
cat experiments/stream-host-witness.c >> "$COMMON"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3 > "$OUT/build-v13.log" 2>&1
run legacy13
grep -Fx HOST_EPOCH_ACTUAL_V13_SAVED "$OUT/legacy13.log"
test -s "$TMP/old13.rtls"
cp "$TMP/common-before-witness.c" "$COMMON"
cp -a "$TMP/snes-before-stream/." "$TMP/baldosa/snesrecomp/runner/src/snes/"
cp "$TMP/game-before-stream.c" "$TMP/baldosa/src/game_rtl.c"
touch "$TMP/baldosa/snesrecomp/runner/src/snes/"{dsp.c,dsp.h,dsp_shadow.c,dsp_shadow.h,apu.c,apu.h,snes.c} "$TMP/baldosa/src/game_rtl.c"
PYTHONPATH="$GITHUB_WORKSPACE/tools" python3 experiments/streaming-v14.py --game "$TMP/baldosa" > "$OUT/stage-v14.log"
printf '\n#define UR_STREAM_WITNESS 1\n' >> "$COMMON"
cat experiments/stream-host-witness.c >> "$COMMON"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3 > "$OUT/build-v14.log" 2>&1
run candidate
grep -Fx HOST_STREAM_V10_ACTUAL_FILE_MEMORY_POISON_PASS "$OUT/candidate.log"
grep -Fx HOST_TIMER_V11_ACTUAL_FILE_MEMORY_PASS "$OUT/candidate.log"
grep -Fx HOST_BEND_V12_FILE_MEMORY_POISON_PASS "$OUT/candidate.log"
grep -Fx HOST_EPOCH_V13_FILE_MEMORY_POISON_PASS "$OUT/candidate.log"
grep -Fx HOST_EPOCH_V14_UNKNOWN_FILE_MEMORY_ROLLBACK_PASS "$OUT/candidate.log"
grep -Fx HOST_BEND_V14_UNKNOWN_ROUNDTRIP_PASS "$OUT/candidate.log"
grep -Fx 'HOST_BEND_V14_FILE_MEMORY_ROLLBACK_PASS ticks=65' "$OUT/candidate.log"
grep -Fx 'HOST_STREAM_GUARDED_REJECT_UNCHANGED_PASS controls=44' "$OUT/candidate.log"
sha256sum "$TMP/old.rtls" "$TMP/old11.rtls" "$TMP/old12.rtls" "$TMP/old13.rtls" "$TMP/new.rtls" | sed "s|$TMP/||" > "$OUT/snapshot-digests.txt"
printf 'Actual guarded v10/v11/v12/v13 migration and v14 epoch/bend file/memory/rollback controls passed. No snapshots retained.\n' | tee "$OUT/result.txt"
