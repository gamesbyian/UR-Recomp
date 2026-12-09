#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 tests/unit/test_baldosa_apu_rollback_clock_patch.py > "$OUT/unit.log" 2>&1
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
# Test-only hooks for actual persistent RTLS save/load. Keep the baseline
# and candidate instrumentation identical; the production patch has no hooks.
cat > "$TMP/persist-probe.py" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text()
a="  snes_rb_probe_after_frame(inputs);\n#endif\n\n  return false;"
b=r'''  snes_rb_probe_after_frame(inputs);
#endif
  if (snes_frame_counter == 600 && getenv("UR_PERSIST_SAVE")) {
    const char *path = getenv("UR_PERSIST_SAVE");
    if (!RtlSaveSnapshot(path)) exit(71);
    FILE *f = fopen(getenv("UR_PERSIST_RAW"), "wb");
    if (!f || fwrite(g_ram,1,0x20000,f)!=0x20000 || fclose(f)) exit(72);
    fprintf(stderr,"PERSIST_SAVE_PASS\n");
  }
  if (snes_frame_counter == 660 && getenv("UR_PERSIST_LOAD")) {
    uint8 *expected = malloc(0x20000);
    FILE *f = fopen(getenv("UR_PERSIST_RAW"), "rb");
    if (!expected || !f || fread(expected,1,0x20000,f)!=0x20000 || fclose(f)) exit(73);
    if (!memcmp(expected,g_ram,0x20000)) exit(74);
    if (!RtlLoadSnapshot(getenv("UR_PERSIST_LOAD"))) exit(75);
    if (memcmp(expected,g_ram,0x20000)) exit(76);
    free(expected);
    fprintf(stderr,"PERSIST_LOAD_RAW_PASS\n");
    exit(0);
  }

  return false;'''
assert s.count(a)==1
p.write_text(s.replace(a,b))
PY
python3 "$TMP/persist-probe.py" "$SRC"
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
cp "$TMP/baldosa/build/UniracersSNESRecomp" "$TMP/baldosa/build/UniracersSNESRecomp-control"
cp "$TMP/common_rtl.pristine" "$SRC"
python3 tools/baldosa_apu_rollback_clock_patch.py "$SRC"
# Verify production diff independently before adding diagnostic hooks.
diff -u "$TMP/common_rtl.pristine" "$SRC" > "$OUT/production.patch" || test "$?" -eq 1
sha256sum "$SRC" > "$OUT/production-source.sha256"
python3 "$TMP/persist-probe.py" "$SRC"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
CONTROL="$TMP/baldosa/build/UniracersSNESRecomp-control"
printf '[Sound]\nEnableAudio = 0\n' > "$TMP/config.ini"
printf 'wait 600\ndump before\nwait 60\ndump after\nquit\n' > "$TMP/normal.script"
printf 'wait 600\ndump before\nreset\nwait 180\ndump after-reset\nquit\n' > "$TMP/reset.script"
printf 'wait 700\nquit\n' > "$TMP/persist.script"
run() {
  local name="$1" bin="$2" script="$3"
  shift 3
  mkdir -p "$TMP/$name" "$OUT/$name"
  (cd "$TMP/$name"; env SDL_AUDIODRIVER=dummy SNESRECOMP_FRAMEDUMP_PIXELS=0 SNESRECOMP_DUMP_DIR="$OUT/$name" "$@" timeout 180s xvfb-run -a "$bin" --no-launcher --config "$TMP/config.ini" --script "$script" "$ROM") > "$OUT/$name/host.log" 2>&1
}
# Normal host frame loop and real run-ahead, not nested diagnostic RtlRunFrame.
run ordinary-control "$CONTROL" "$TMP/normal.script" SNESRECOMP_DSPOUT="$OUT/ordinary-control/dsp.pcm"
run ordinary-repair "$NATIVE" "$TMP/normal.script" SNESRECOMP_DSPOUT="$OUT/ordinary-repair/dsp.pcm"
run ahead-control "$CONTROL" "$TMP/normal.script" SNESRECOMP_RUNAHEAD=1
run ahead-repair "$NATIVE" "$TMP/normal.script" SNESRECOMP_RUNAHEAD=1
run reset-control "$CONTROL" "$TMP/reset.script"
run reset-repair "$NATIVE" "$TMP/reset.script"
for side in control repair; do
  bin="$CONTROL"; other="$NATIVE"
  if [ "$side" = repair ]; then bin="$NATIVE"; other="$CONTROL"; fi
  run "persist-$side-save" "$bin" "$TMP/persist.script" UR_PERSIST_SAVE="$TMP/$side.rtls" UR_PERSIST_RAW="$TMP/$side.raw"
  grep -Fx PERSIST_SAVE_PASS "$OUT/persist-$side-save/host.log"
  run "persist-$side-load" "$other" "$TMP/persist.script" UR_PERSIST_LOAD="$TMP/$side.rtls" UR_PERSIST_RAW="$TMP/$side.raw"
  grep -Fx PERSIST_LOAD_RAW_PASS "$OUT/persist-$side-load/host.log"
  sha256sum "$TMP/$side.rtls" >> "$OUT/persistent.sha256"
  od -An -tx1 -N8 "$TMP/$side.rtls" >> "$OUT/persistent-header.txt"
done
# Raw comparisons: report mismatches honestly; fail if ordinary no-rollback
# execution changed or either native host silently disabled run-ahead.
python3 - "$OUT" <<'PY'
from pathlib import Path
import sys, hashlib, json
p=Path(sys.argv[1])
report={}
for a,b in [('ordinary-control','ordinary-repair'),('reset-control','reset-repair'),('ordinary-repair','ahead-repair'),('ordinary-control','ahead-control')]:
    rows=[]
    for f in sorted((p/a).glob('*.bin')):
        g=p/b/f.name
        if g.exists():
            x,y=f.read_bytes(),g.read_bytes()
            rows.append({'file':f.name,'size':[len(x),len(y)],'equal':x==y,
                         'sha256':[hashlib.sha256(z).hexdigest() for z in (x,y)]})
    report[a+':'+b]=rows
    assert any(r['file'].endswith('.wram.bin') for r in rows), (a,b,rows)
    if a.startswith(('ordinary-control','reset-control')) and b in ('ordinary-repair','reset-repair'):
        assert all(r['equal'] for r in rows if r['file'].endswith(('.wram.bin','.sram.bin'))), (a,b,rows)
for side in ('control','repair'):
    log=(p/('ahead-'+side)/'host.log').read_text()
    assert '[runahead] 1 frame(s)' in log and 'snapshot buffer is' in log and 'rollback load FAILED' not in log
    assert '[snes_rewind] snapshot is' in log
a=(p/'ordinary-control/dsp.pcm').read_bytes(); b=(p/'ordinary-repair/dsp.pcm').read_bytes()
report['pcm']={'size':[len(a),len(b)],'equal':a==b,'sha256':[hashlib.sha256(z).hexdigest() for z in (a,b)]}
(p/'normal-comparison.json').write_text(json.dumps(report,indent=2))
assert a and a==b, report['pcm']
PY
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
REF="$TMP/snesref/snesref"
# Only changed native arm; baseline evidence already retained in runs 48192430057 and 48182897248.
for course in bowl dragster; do
  mkdir -p "$OUT/$course"
  args=()
  if [ "$course" = bowl ]; then
    args+=(--observe-one-frame-stunt-lead --bowl-tally-phase)
  else
    args+=(--source-followthrough --dragster-next-zoo)
  fi
  rc=0
  python3 tools/probe_original_event_complete.py --case "$course" --native-backend pinned-baldosa "${args[@]}" --snesref "$REF" --core "$CORE" --native "$NATIVE" --rom "$ROM" --work-dir "$TMP/$course" --json-out "$OUT/$course/report.json" > "$OUT/$course/producer.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" > "$OUT/$course/producer-exit.txt"
  test "$rc" -eq 0 || test "$rc" -eq 1
  test -s "$OUT/$course/report.json"
  replay="$TMP/$course/$course/replay"
  cp "$replay"/{reference.log,native.log,ref.input,pinned-baldosa.input,complete.script} "$OUT/$course/"
  for side in ref native; do
    mkdir -p "$OUT/$course/$side"
    for tag in race-entered result-onset result-stable; do
      cp "$replay/$side/$tag.wram.bin" "$OUT/$course/$side/"
    done
    if [ "$course" = bowl ]; then
      cp "$replay/$side/result-tally.wram.bin" "$OUT/$course/$side/"
    fi
    find "$replay/$side" -maxdepth 1 -type f \( -name 'original-follow-*.wram.bin' -o -name 'dragster-next-zoo-*.wram.bin' -o -name 'race-entered.sram.bin' -o -name 'result-*.sram.bin' \) -exec cp {} "$OUT/$course/$side/" \;
  done
done
sha256sum "$CORE" "$REF" "$NATIVE" "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/binaries-source.sha256"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
