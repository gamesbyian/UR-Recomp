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
# Compare the independently observed native traces with original actual ports.
# Rebuild the bootstrap-patched reference core from clean objects, not stale includes.
python3 - "$GITHUB_WORKSPACE/.tools/src/snes9x-libretro" <<'PY'
from pathlib import Path
import sys
root=Path(sys.argv[1])
def once(s,a,b):
    if s.count(a)!=1: raise ValueError("reference source anchor drift: "+a)
    return s.replace(a,b,1)
p=root/"apu/apu.cpp"; q=root/"libretro/libretro.cpp"
s=p.read_text(); t=q.read_text()
decl=r'''
#include <cstdio>
#include <cstdlib>
static unsigned ur_ref_frame;
static unsigned long long ur_ref_rows;
static long long ur_ref_cycles;
static FILE *ur_ref_file;
static void ur_ref_trace(char kind,int port,unsigned value) {
    if (ur_ref_frame<740 || ur_ref_frame>1020) return;
    if (!ur_ref_file) {
        if (!std::getenv("UR_REF_APU_TRACE")) return;
        ur_ref_file=std::fopen("ur-ref-apu-phase.csv","w");
        if (!ur_ref_file || std::fputs("frame,kind,port,value,cpu,spc,remainder,smp_clock\n",ur_ref_file)<0) std::abort();
    }
    if (std::fprintf(ur_ref_file,"%u,%c,%d,%u,%d,%lld,%u,%d\n",ur_ref_frame,kind,port,value,
        (int)CPU.Cycles,ur_ref_cycles,(unsigned)spc::remainder,(int)SNES::smp.clock)<0) std::abort();
    ++ur_ref_rows;
}
extern "C" void ur_ref_apu_boundary() {
    ++ur_ref_frame;
    if (ur_ref_frame==1021 && ur_ref_file) {
        if (std::fprintf(ur_ref_file,"# complete,%llu\n",ur_ref_rows)<0 || std::fclose(ur_ref_file)) std::abort();
        ur_ref_file=nullptr;
    }
    ur_ref_trace('B',-1,1);
}
'''
def transform(s,t):
    s=once(s,"uint8 S9xAPUReadPort(int port)",decl+"\nuint8 S9xAPUReadPort(int port)")
    s=once(s,"    return ((uint8)SNES::smp.port_read(port & 3));","    const uint8 result = (uint8)SNES::smp.port_read(port & 3);\n    ur_ref_trace('R',port & 3,result);\n    return result;")
    s=once(s,"    SNES::cpu.port_write(port & 3, byte);","    SNES::cpu.port_write(port & 3, byte);\n    ur_ref_trace('W',port & 3,byte);")
    s=once(s,"    int cycles = S9xAPUGetClock(CPU.Cycles);","    int cycles = S9xAPUGetClock(CPU.Cycles);\n    ur_ref_cycles += cycles;")
    t=once(t,"#include <stdio.h>","#include <stdio.h>\nextern \"C\" void ur_ref_apu_boundary();")
    t=once(t,"    report_buttons();\n    S9xMainLoop();","    report_buttons();\n    S9xMainLoop();\n    ur_ref_apu_boundary();")
    return s,t
u,v=transform(s,t)
try: transform(u,v)
except ValueError: pass
else: raise AssertionError("duplicate instrumentation accepted")
p.write_text(u);q.write_text(v)
PY
make -C "$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro" clean
make -C "$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro" -j3 GIT_VERSION=+1bcc369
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
python3 experiments/zoo_apu_port_phase.py apply "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
cp "$TMP/baldosa/build/UniracersSNESRecomp" "$TMP/baseline"
# Retain actual generated instruction context; indirect/dynamic sites remain
# subject to separate opcode-semantics audit before production.
python3 - "$TMP/baldosa/src/gen" "$OUT/word-opcode-sites.txt" <<'PY'
import re,sys
from pathlib import Path
root=Path(sys.argv[1])
with open(sys.argv[2],"w") as out:
    n=0
    for path in sorted(root.glob("*.c")):
        lines=path.read_text().splitlines()
        for i,line in enumerate(lines):
            if re.search(r'cpu_(?:read|write)16_paced\(',line) and re.search(r'0x21[4-7][0-9a-fA-F]',line):
                n+=1
                out.write(f"{path.name}:{i+1}\n"+"\n".join(lines[max(0,i-12):i+5])+"\n\n")
    assert n>0
    out.write(f"literal APU word call sites: {n}\n")
PY
cp "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c" "$TMP/nominal-cpu-state.c"
python3 experiments/zoo_apu_word_bus.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c" | tee "$OUT/word-bus-oracle.log"
diff -u "$TMP/nominal-cpu-state.c" "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c" > "$OUT/isolated-word-bus.diff" || test "$?" -eq 1
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
CANDIDATE="$TMP/baldosa/build/UniracersSNESRecomp"
NATIVE="$TMP/baseline"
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
export UR_QA_APU_PORT_TRACE=1
capture_trace() {
  local arm="$1"
  run_case "$arm"
  local replay="$TMP/$arm/zoom-zoo/replay"
  python3 experiments/zoo_apu_port_phase.py retain "$replay/ur-apu-port-phase.csv" "$OUT/$arm"
  test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
}
export UR_REF_APU_TRACE=1
capture_trace nominal
NATIVE="$CANDIDATE"
capture_trace word_bus
cmp "$TMP/nominal/zoom-zoo/replay/ur-ref-apu-phase.csv" "$TMP/word_bus/zoom-zoo/replay/ur-ref-apu-phase.csv"
python3 - "$TMP/word_bus/zoom-zoo/replay/ur-ref-apu-phase.csv" "$OUT/word_bus" <<'PY'
import csv,gzip,hashlib,json,sys
from pathlib import Path
p=Path(sys.argv[1]);out=Path(sys.argv[2]);raw=p.read_bytes()
lines=raw.decode("ascii").splitlines()
assert lines[0]=="frame,kind,port,value,cpu,spc,remainder,smp_clock"
assert lines[-1].startswith("# complete,")
rows=list(csv.DictReader(lines[:-1]))
assert len(rows)==int(lines[-1].split(",")[1])
assert [int(r["frame"]) for r in rows if r["kind"]=="B"]==list(range(740,1021))
assert all(740<=int(r["frame"])<=1020 and r["kind"] in ("B","R","W") and (int(r["port"])==-1 if r["kind"]=="B" else 0<=int(r["port"])<=3) and 0<=int(r["value"])<=255 for r in rows)
assert all(int(a["spc"])<=int(b["spc"]) for a,b in zip(rows,rows[1:]))
with gzip.open(out/"original-apu-phase.csv.gz","wb") as f: f.write(raw)
with gzip.open(out/"original-apu-phase.csv.gz","rb") as f: assert f.read()==raw
(out/"original-apu-phase-manifest.json").write_text(json.dumps({"rows":len(rows),"boundaries":281,"raw_sha256":hashlib.sha256(raw).hexdigest()},sort_keys=True)+"\n")
PY
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560

unset UR_QA_APU_PORT_TRACE UR_REF_APU_TRACE
# Same source, same runner, both binaries; preserve actual disk-reload payloads.
for arm in nominal word_bus; do
  replay="$TMP/$arm/zoom-zoo/replay"
  for raw in host-exit.sram.bin host-reloaded.sram.bin host-reloaded.wram.bin host-save-exit.txt; do
    cp "$replay/native/$raw" "$OUT/$arm/native/"
  done
  if test "$arm" = nominal; then NATIVE="$TMP/baseline"; else NATIVE="$CANDIDATE"; fi
  for course in dragster bowl; do
    mkdir -p "$OUT/$arm/$course"
    rc=0
    python3 tools/probe_original_event_complete.py --case "$course" --native-backend pinned-baldosa --work-dir "$TMP/$arm-$course" --json-out "$OUT/$arm/$course/report.json" --rom "$ROM" --native "$NATIVE" --snesref "$REF" --core "$CORE" > "$OUT/$arm/$course/paired.log" 2>&1 || rc=$?
    test "$rc" -eq 0 || test "$rc" -eq 1
    test -s "$OUT/$arm/$course/report.json"
    printf '%s\n' "$rc" > "$OUT/$arm/$course/producer-exit.txt"
    for side in ref native; do
      mkdir -p "$OUT/$arm/$course/$side"
      for tag in race-entered result-onset result-stable; do
        for ext in wram.bin sram.bin regs.json; do
          raw="$TMP/$arm-$course/$course/replay/$side/$tag.$ext"
          test ! -f "$raw" || cp "$raw" "$OUT/$arm/$course/$side/"
        done
      done
    done
  done
done
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
