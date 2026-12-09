#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 tests/unit/test_baldosa_beam_execution_state_patch.py > "$OUT/unit.log" 2>&1
python3 tests/unit/test_baldosa_apu_rollback_clock_patch.py >> "$OUT/unit.log" 2>&1
python3 tests/unit/test_baldosa_decode_symbol_cycle_patch.py >> "$OUT/unit.log" 2>&1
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
cmake -S "$TMP/baldosa/snesrecomp/tools/snesref" -B "$TMP/snesref" -DCMAKE_BUILD_TYPE=Release
cmake --build "$TMP/snesref" -j2
python3 tools/baldosa_dram_refresh_beam_rate_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa" --verify-gen | tee "$OUT/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' "$OUT/rf017-generated-source.txt"
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
# Independently repair rollback of the existing clock; no beam timing treatment.
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
test "$(git hash-object "$TMP/baldosa/snesrecomp/runner/src/apu_frame_clock.h")" = f00c233438db217c18779e0e0c2024d304aa4871
test "$(git hash-object "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c")" = f47a42b5df4293a9936b7b68726bfe0861a9dd7d
SRC="$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
cp "$SRC" "$TMP/common_rtl.pristine"
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
cp "$TMP/baldosa/build/UniracersSNESRecomp" "$TMP/baldosa/build/UniracersSNESRecomp-control"
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
cp "$TMP/baldosa/build/UniracersSNESRecomp" "$TMP/baldosa/build/UniracersSNESRecomp-beam"
python3 tools/baldosa_apu_rollback_clock_patch.py "$SRC"
diff -u "$TMP/common_rtl.pristine" "$SRC" > "$OUT/production.patch" || test "$?" -eq 1
sha256sum "$SRC" > "$OUT/production-source.sha256"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
CONTROL="$TMP/baldosa/build/UniracersSNESRecomp-control"
printf '[Sound]\nEnableAudio = 0\n' > "$TMP/config.ini"
BEAM="$TMP/baldosa/build/UniracersSNESRecomp-beam"
# Exercise the APU private tail in the now-functional real runahead path.
printf 'wait 20\ndump f020\nwait 40\ndump f060\nwait 60\ndump f120\nwait 480\ndump f600\nwait 60\ndump f660\nquit\n' > "$TMP/boot.script"
for mode in beam-ordinary beam-ahead combined-ordinary combined-ahead; do
  bin="$BEAM"; ahead=0
  if [[ "$mode" == combined-* ]]; then bin="$NATIVE"; fi
  if [[ "$mode" == *-ahead ]]; then ahead=1; fi
  mkdir -p "$TMP/$mode" "$OUT/$mode"
  (cd "$TMP/$mode"; env SDL_AUDIODRIVER=dummy SNESRECOMP_RUNAHEAD="$ahead" SNESRECOMP_FRAMEDUMP_PIXELS=0 SNESRECOMP_DUMP_DIR="$OUT/$mode" timeout 180s xvfb-run -a "$bin" --no-launcher --config "$TMP/config.ini" --script "$TMP/boot.script" "$ROM") > "$OUT/$mode/host.log" 2>&1
  find "$OUT/$mode" -type f ! -name '*.wram.bin' ! -name '*.sram.bin' ! -name '*.info.json' ! -name '*.regs.json' ! -name 'host.log' -delete
done
python3 - "$OUT" <<'PY'
from pathlib import Path
import json,sys,hashlib
p=Path(sys.argv[1])
modes=('beam-ordinary','beam-ahead','combined-ordinary','combined-ahead')
rows=[]
for f in sorted((p/modes[0]).glob('*.bin')):
    data=[(p/m/f.name).read_bytes() for m in modes]
    assert all(len(x)==(131072 if '.wram.' in f.name else 8192) for x in data)
    rows.append(dict(file=f.name,sha256=[hashlib.sha256(x).hexdigest() for x in data],
                     differing=[sum(x!=y for x,y in zip(data[0],v)) for v in data[1:]]))
assert len(rows)==10
logs={m:(p/m/'host.log').read_text() for m in modes}
report={'modes':modes,'frames':rows,'first_brk':{m:next((l for l in log.splitlines() if '[brk]' in l),None) for m,log in logs.items()}}
(p/'boot-comparison.json').write_text(json.dumps(report,indent=2))
assert all('snapshot buffer is' in logs[m] for m in modes if m.endswith('-ahead'))
assert all('rollback load FAILED' not in l for l in logs.values())
assert all(v is None for v in report['first_brk'].values()), report['first_brk']
PY
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
REF="$TMP/snesref/snesref"
# Both arms in the same experiment: previous Bowl optional observer rejected
# different host anchors before saving a report. Use the underlying strict
# complete-event comparison, without that extra same-host assertion.
failed=0
for course in bowl dragster; do
  for side in control beam repair; do
    name="$course-$side"
    bin="$CONTROL"; if [ "$side" = beam ]; then bin="$BEAM"; elif [ "$side" = repair ]; then bin="$NATIVE"; fi
    mkdir -p "$OUT/$name"
    args=()
    if [ "$course" = bowl ]; then
      args+=(--observe-one-frame-stunt-lead)
    else
      args+=(--source-followthrough --dragster-next-zoo)
    fi
    rc=0
    python3 tools/probe_original_event_complete.py --case "$course" --native-backend pinned-baldosa "${args[@]}" --snesref "$REF" --core "$CORE" --native "$bin" --rom "$ROM" --work-dir "$TMP/$name" --json-out "$OUT/$name/report.json" > "$OUT/$name/producer.log" 2>&1 || rc=$?
    printf '%s\n' "$rc" > "$OUT/$name/producer-exit.txt"
    if [ "$rc" -gt 1 ] || [ ! -s "$OUT/$name/report.json" ]; then failed=1; fi
    replay="$TMP/$name/$course/replay"
    for engine in ref native; do
      mkdir -p "$OUT/$name/$engine"
      if [ -d "$replay/$engine" ]; then
        find "$replay/$engine" -maxdepth 1 -type f \( -name 'race-entered.wram.bin' -o -name 'result-onset.wram.bin' -o -name 'result-stable.wram.bin' -o -name 'result-tally.wram.bin' -o -name 'original-follow-*.wram.bin' -o -name 'dragster-next-zoo-*.wram.bin' -o -name 'race-entered.sram.bin' -o -name 'result-*.sram.bin' \) -exec cp {} "$OUT/$name/$engine/" \;
      fi
    done
    for file in reference.log native.log ref.input pinned-baldosa.input complete.script; do
      if [ -f "$replay/$file" ]; then cp "$replay/$file" "$OUT/$name/"; fi
    done
  done
done
sha256sum "$CORE" "$REF" "$NATIVE" "$CONTROL" "$BEAM" "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/binaries-source.sha256"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
# A successful experiment is not course acceptance. Missing evidence fails.
test "$failed" -eq 0
