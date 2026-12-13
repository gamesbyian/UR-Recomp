#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 tests/unit/test_baldosa_decode_symbol_cycle_patch.py > "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_probe_original_event_complete.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_rf095_event_pcm.py >> "$OUT/unit.log" 2>&1
python3 experiments/zoo_pcm_compare.py selftest >> "$OUT/unit.log"
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa" rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2
python3 experiments/zoo_pcm_capture.py --root "$TMP/baldosa" --side original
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
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
python3 tools/baldosa_dsp_signed_mix_patch.py --game "$TMP/baldosa" --reference "$GITHUB_WORKSPACE/third_party/src/snes9x-libretro" --apply
python3 experiments/zoo_pcm_capture.py --root "$TMP/baldosa" --side native
python3 experiments/zoo_rational_clock.py "$TMP/baldosa" "$GITHUB_WORKSPACE/third_party/src/snes9x-libretro/apu/apu.cpp" | tee "$OUT/clock-oracle-prebuild.log"
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"
# Same pinned native source, control and experimental ratio treatment.
run_case() {
  local arm="$1" rc=0
  mkdir -p "$OUT/$arm"
  python3 tools/probe_original_event_complete.py --case zoom-zoo --native-backend pinned-baldosa --source-followthrough --zoo-next-bowl --qa01-frame-start 5039 --qa01-frame-end 5056 --qa01-frame-max-retained 18 --work-dir "$TMP/$arm" --json-out "$OUT/$arm/report.json" --rom "$ROM" --native "$NATIVE" --snesref "$REF" --core "$CORE" > "$OUT/$arm/paired.log" 2>&1 || rc=$?
  test "$rc" -eq 0 || test "$rc" -eq 1
  test -s "$OUT/$arm/report.json"
  printf '%s\n' "$rc" > "$OUT/$arm/producer-exit.txt"
  sha256sum "$CORE" "$NATIVE" "$REF" "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/$arm/binaries.sha256"
  local replay="$TMP/$arm/zoom-zoo/replay"
  cp "$replay"/{ref.input,pinned-baldosa.input,complete.script,reference.log,native.log} "$OUT/$arm/"
  for side in ref native; do
    mkdir -p "$OUT/$arm/$side"
    for raw in "$replay/$side"/{race-entered,result-onset,result-stable,original-follow-*,zoo-next-bowl-*}.wram.bin; do
      tag="$(basename "$raw" .wram.bin)"
      cp "$raw" "$replay/$side/$tag.regs.json" "$OUT/$arm/$side/"
      if test -f "$replay/$side/$tag.sram.bin"; then cp "$replay/$side/$tag.sram.bin" "$OUT/$arm/$side/"; fi
    done
  done
}
export SNESREF_PCM_FRAME_MAP=rf095-original-map.csv
export UR_QA01_RF095_NATIVE_PCM=rf095-native.pcm
export UR_QA01_RF095_NATIVE_MAP=rf095-native-map.csv
capture_arm() {
  local arm="$1"
  run_case "$arm"
  local replay="$TMP/$arm/zoom-zoo/replay"
  cp "$replay"/{snesref_audio.wav,rf095-original-map.csv,rf095-native.pcm,rf095-native-map.csv} "$OUT/$arm/"
  python3 experiments/zoo_pcm_compare.py "$OUT/$arm" > "$OUT/$arm/pcm-review.json"
  python3 - "$OUT/$arm" <<'PY'
import gzip, hashlib, json, sys, wave
from pathlib import Path
p=Path(sys.argv[1])
r=json.loads((p/'pcm-review.json').read_text())
import csv
with (p/'rf095-original-map.csv').open() as f:
    m={int(x['frame']):int(x['samples']) for x in csv.DictReader(f)}
with wave.open(str(p/'snesref_audio.wav'),'rb') as w:
    assert w.getnchannels()==2 and w.getsampwidth()==2
    w.setpos(m[1017]); a=w.readframes(m[6457]-m[1017])
b=(p/'rf095-native.pcm').read_bytes()
assert hashlib.sha256(a).hexdigest()==r['original_window_sha256']
assert hashlib.sha256(b).hexdigest()==r['native_pcm_sha256']
assert len(a)==4*r['original_samples'] and len(b)==4*r['native_samples']
manifest={}
for name,raw in [('original-window.pcm',a),('native-window.pcm',b)]:
    dst=p/(name+'.gz')
    with gzip.open(dst,'wb',compresslevel=6) as f: f.write(raw)
    with gzip.open(dst,'rb') as f: assert f.read()==raw
    manifest[dst.name]={'raw_bytes':len(raw),'raw_sha256':hashlib.sha256(raw).hexdigest()}
for name in ('rf095-original-map.csv','rf095-native-map.csv'):
    raw=(p/name).read_bytes()
    manifest[name]={'raw_bytes':len(raw),'raw_sha256':hashlib.sha256(raw).hexdigest()}
(p/'bounded-pcm-manifest.json').write_text(json.dumps(manifest,sort_keys=True)+'\n')
(p/'snesref_audio.wav').unlink()
(p/'rf095-native.pcm').unlink()
PY
  test "$(du -sb "$OUT" | cut -f1)" -lt 62914560

}
capture_arm baseline
python3 experiments/zoo_rational_clock.py "$TMP/baldosa" "$GITHUB_WORKSPACE/third_party/src/snes9x-libretro/apu/apu.cpp" --apply > "$OUT/clock-oracle.log" 2>&1
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3 > "$OUT/candidate-build.log" 2>&1
capture_arm candidate
python3 - "$OUT" <<'PY'
import json, sys
from pathlib import Path
p=Path(sys.argv[1])
a,b=(json.loads((p/x/"pcm-review.json").read_text()) for x in ("baseline","candidate"))
assert a["frames"]==b["frames"]==5440
assert a["original_window_sha256"]==b["original_window_sha256"], "original arm changed"
assert a["original_samples"]==b["original_samples"]
print("baseline",a["native_samples"],"candidate",b["native_samples"],"original callback",a["original_samples"])
print("candidate reduces sample gap:",abs(b["native_samples"]-b["original_samples"])<abs(a["native_samples"]-a["original_samples"]))
# Deliberately no waveform or course equivalence from count improvement.
PY
# Retain only exact raw PCM windows, maps, input, selected WRAM/SRAM and registers.
# No large full-frame raster evidence or generic bulk archive.
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
