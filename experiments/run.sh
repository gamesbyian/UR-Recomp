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
  cp -r "$replay/qa01-frame-evidence" "$OUT/$arm/bounded-raw"
  (cd "$replay" && find ref native -maxdepth 1 -name "qa01-frame-*.regs.json" -print0 | tar --null -T - -czf "$OUT/$arm/frame-registers.tar.gz")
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
  (cd "$OUT/$arm" && tar -czf pcm.tar.gz snesref_audio.wav rf095-original-map.csv rf095-native.pcm rf095-native-map.csv && rm snesref_audio.wav rf095-original-map.csv rf095-native.pcm rf095-native-map.csv)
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
python3 - "$OUT" "$TMP" <<'PY'
import hashlib, json, shutil, sys, tarfile
from pathlib import Path
out, tmp = map(Path, sys.argv[1:3])
limit = 60*1024*1024
archive=tmp/'complete-evidence.tar.xz'
files=sorted(p for p in out.rglob('*') if p.is_file())
assert files and not any(p.is_symlink() for p in out.rglob('*'))
def digest(f): return hashlib.file_digest(f,'sha256').hexdigest()
manifest={}
with tarfile.open(archive,'w:xz',preset=6) as t:
    for p in files:
        name=p.relative_to(out).as_posix()
        with p.open('rb') as f: manifest[name]={'size':p.stat().st_size,'sha256':digest(f)}
        t.add(p,arcname=name,recursive=False)
with tarfile.open(archive,'r:xz') as t:
    assert sorted(t.getnames())==sorted(manifest)
    for m in t:
        assert m.isfile() and m.size==manifest[m.name]['size']
        with t.extractfile(m) as f: assert digest(f)==manifest[m.name]['sha256']
with archive.open('rb') as f: archive_sha=digest(f)
summary=tmp/'retained'; summary.mkdir()
for arm in ('baseline','candidate'):
    for name in ('report.json','pcm-review.json','binaries.sha256','producer-exit.txt'):
        src=out/arm/name
        if src.is_file():
            dst=summary/arm/name; dst.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(src,dst)
info={'files':manifest,'archive_sha256':archive_sha,'archive_size':archive.stat().st_size,'uncompressed_size':sum(v['size'] for v in manifest.values())}
(summary/'complete-evidence-manifest.json').write_text(json.dumps(info,sort_keys=True)+'\n')
fits=archive.stat().st_size+sum(p.stat().st_size for p in summary.rglob('*') if p.is_file()) < limit
if fits: shutil.move(archive,summary/archive.name)
else: (summary/'RAW-EVIDENCE-OVER-BUDGET.txt').write_text('Verified raw archive exceeded the artifact budget; only summary retained, no qualification.\n')
for p in out.iterdir():
    if p.is_dir(): shutil.rmtree(p)
    else: p.unlink()
for p in summary.iterdir(): shutil.move(p,out/p.name)
print('Verified archive:',len(files),'files;',info['uncompressed_size'],'raw bytes;',info['archive_size'],'compressed bytes; retained:',fits,flush=True)
if not fits: raise SystemExit(1)
PY
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
