#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
bash -n experiments/run.sh
python3 -m py_compile experiments/huff_cross_course.py
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 experiments/huff_cross_course.py selftest > "$OUT/pixel-unit.log"
python3 tests/unit/test_baldosa_decode_symbol_cycle_patch.py > "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_probe_original_event_complete.py >> "$OUT/unit.log" 2>&1
python3 -m unittest discover -s tests/unit -p test_qa01_rf095_event_pcm.py >> "$OUT/unit.log" 2>&1
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev xvfb
git clone --no-checkout https://github.com/gamesbyian/uniracers-recomp.git "$TMP/baldosa"
git -C "$TMP/baldosa" checkout --detach 10b864b9d14a7b7416dd909eb7b054c88faef101
git -C "$TMP/baldosa" submodule update --init --recursive
test "$(git -C "$TMP/baldosa" rev-parse HEAD)" = 10b864b9d14a7b7416dd909eb7b054c88faef101
test "$(git -C "$TMP/baldosa/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 tools/bootstrap_toolchain.py --offline --tool snes9x-libretro --jobs 2
python3 tests/unit/test_baldosa_legacy_rgb565_source.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c" "$GITHUB_WORKSPACE/third_party/src/snes9x-libretro" > "$OUT/source-oracle.log" 2>&1
cmake -S "$TMP/baldosa/snesrecomp/tools/snesref" -B "$TMP/snesref" -DCMAKE_BUILD_TYPE=Release
cmake --build "$TMP/snesref" -j2
python3 tools/baldosa_dram_refresh_beam_rate_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa"
(cd "$TMP/baldosa" && bash tools/regen.sh --cfg-roots --rom "$ROM")
python3 tools/baldosa_io_access_clock_order_patch.py --game "$TMP/baldosa" --verify-gen | tee "$OUT/rf017-generated-source.txt"
grep -Fx 'verified 89 generated files: 15484 in-order charge statements, every block total unchanged' "$OUT/rf017-generated-source.txt"
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
cp "$TMP/baldosa/src/gen/bank01_part07_v2.c" "$TMP/bank01-pristine.c"
python3 experiments/huff_baseline_decode.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-baseline.txt"
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
# Stack witness: pure observation of actual CPU bus accesses, no guest read.
python3 - "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text()
def once(a,b):
    global s
    if s.count(a)!=1: raise ValueError("stack trace source anchor drift: "+a)
    s=s.replace(a,b,1)
anchor="uint8 cpu_read8(CpuState *cpu, uint8 bank, uint16 addr) {"
hook=r'''
static void ur_huff_stack_access(CpuState *cpu, uint8 bank, uint16 addr,
                                 unsigned width, unsigned write, unsigned value) {
    extern int snes_frame_counter;
    extern const char *g_last_recomp_func;
    extern uint32_t g_interp_wlog_pc24;
    int f=snes_frame_counter;
    if (f<6174 || f>6241) return;
    int off=cpu_wram_offset(bank,addr);
    if (off<0x1da || off>0x1f4) return;
    if (width==2 && cpu_wram_offset(bank,(uint16)(addr+1))!=off+1) return;
    unsigned before=cpu->ram[off];
    if (width==2) before|=(unsigned)cpu->ram[off+1]<<8;
    static unsigned count=0;
    static int previous_frame=-1;
    if (f!=previous_frame) { previous_frame=f; count=0; }
    if (++count>30000) {
        if (count==30001) fprintf(stderr,"HUFF_STACK_TRACE_TRUNCATED\n");
        return;
    }
    fprintf(stderr,"HUFF_STACK f=%d op=%c off=%04X w=%u before=%04X value=%04X S=%04X ipc=%06X tag=%s clocks=%llu\n",
            f,write?'W':'R',(unsigned)off,width,before,write?value:before,
            (unsigned)cpu->S,(unsigned)(g_interp_wlog_pc24&0xffffffu),
            g_last_recomp_func?g_last_recomp_func:"?",
            (unsigned long long)cpu->master_cycles);
}
'''
once(anchor,hook+"\n"+anchor+"\n    ur_huff_stack_access(cpu,bank,addr,1,0,0);")
for a,call in [
    ("uint16 cpu_read16(CpuState *cpu, uint8 bank, uint16 addr) {","ur_huff_stack_access(cpu,bank,addr,2,0,0);"),
    ("void cpu_write8(CpuState *cpu, uint8 bank, uint16 addr, uint8 v) {","ur_huff_stack_access(cpu,bank,addr,1,1,v);"),
    ("void cpu_write16(CpuState *cpu, uint8 bank, uint16 addr, uint16 v) {","ur_huff_stack_access(cpu,bank,addr,2,1,v);")]:
    once(a,a+"\n    "+call)
p.write_text(s)
print("Installed scoped CPU stack read/write observer; no guest bus reads")
PY
make -C .tools/src/snes9x-libretro/libretro -j2
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
cp "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c" "$TMP/legacy-raw.c"
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
python3 tools/baldosa_dsp_signed_mix_patch.py --game "$TMP/baldosa" --reference third_party/src/snes9x-libretro --apply
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
cp "$TMP/baldosa/build/UniracersSNESRecomp" "$TMP/baldosa/build/UniracersSNESRecomp.baseline"
cp "$TMP/baldosa/src/gen/bank01_part07_v2.c" "$TMP/bank01-baseline.c"
cp "$TMP/bank01-pristine.c" "$TMP/baldosa/src/gen/bank01_part07_v2.c"
python3 experiments/huff_candidate_decode.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
python3 experiments/huff_bus_oracle.py "$TMP/bank01-baseline.c" "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/huff-bus-oracle.txt"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"
sha256sum "$NATIVE.baseline" "$NATIVE" > "$OUT/native-binaries.sha256"

status=0
python3 experiments/huff_cross_course.py --work "$TMP/layers" --out "$OUT/layers" --rom "$ROM" --native "$NATIVE.baseline" --candidate "$NATIVE" --core "$CORE" --snesref "$REF" > "$OUT/layer-execution.log" 2>&1 || status=$?
# Preserve strict gate status, but losslessly retain complete per-course traces.
python3 - "$OUT" <<'PY'
import gzip, hashlib, json, sys
from pathlib import Path
root=Path(sys.argv[1])
manifest={}
for path in sorted(root.glob("layers/*/*/native.log")):
    raw=path.read_bytes()
    if b"HUFF_STACK_TRACE_TRUNCATED" in raw:
        print("TRACE INCOMPLETE",path)
    packed=path.with_suffix(".log.gz")
    packed.write_bytes(gzip.compress(raw,compresslevel=6,mtime=0))
    assert gzip.decompress(packed.read_bytes()) == raw
    manifest[str(path.relative_to(root))]={"raw_sha256":hashlib.sha256(raw).hexdigest(),"raw_bytes":len(raw),"trace_rows":raw.count(b"HUFF_STACK f="),"truncated":b"HUFF_STACK_TRACE_TRUNCATED" in raw}
    path.unlink()
(root/"trace-retention.json").write_text(json.dumps(manifest,indent=2))
if len(manifest)!=2 or any(x["truncated"] or not x["trace_rows"] for x in manifest.values()):
    raise SystemExit("missing or incomplete scoped trace")
PY
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
exit "$status"
