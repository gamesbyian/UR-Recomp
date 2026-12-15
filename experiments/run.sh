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
python3 experiments/zoo_raw_dac_patch.py selftest >> "$OUT/unit.log"
python3 experiments/zoo_raw_dac_capture.py selftest >> "$OUT/unit.log"
python3 -m py_compile experiments/zoo_kon_chronology_patch.py experiments/zoo_raw_dac_capture.py
bash -n experiments/run.sh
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
python3 tools/baldosa_hvbjoy_operand_patch.py "$TMP/baldosa/src/gen/bank80_part0f_v2.c" --qualify
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
# Qualify the pristine DSP blob before adding the RF095 observation hooks.
python3 tools/baldosa_dsp_signed_mix_patch.py --game "$TMP/baldosa" --reference third_party/src/snes9x-libretro --apply
# Isolate the missing ENDX clear on an actually accepted key-on. The signed-mix
# patch above already verified the pristine native blob and reference source.
DSP_DIR="$TMP/baldosa/snesrecomp/runner/src/snes"
cat > "$TMP/endx-control.c" <<'C_ENDX'
#include <assert.h>
#include "dsp.c"
void audio_trace_on_reg_write(uint8_t a, uint8_t v) {(void)a;(void)v;}
int main(void) {
    static uint8_t ram[65536];
    Dsp d={0}; d.apu_ram=ram; dsp_reset(&d); d.reset=false;
    assert(dsp_read(&d,0x7c)==255);
    dsp_write(&d,0x4c,0x18);
    dsp_cycleChannel(&d,3); dsp_cycleChannel(&d,4);
    assert(dsp_read(&d,0x7c)==255); /* no poll */
    d.evenCycle=true;
    dsp_write(&d,0x5c,0x10);
    dsp_cycleChannel(&d,3); dsp_cycleChannel(&d,4);
    assert(dsp_read(&d,0x7c)==(CANDIDATE?0xf7:0xff));
    assert(!d.channel[3].keyOn && d.channel[4].keyOn);
    dsp_write(&d,0x5c,0);
    dsp_cycleChannel(&d,4);
    assert(dsp_read(&d,0x7c)==(CANDIDATE?0xe7:0xff));
    assert(!d.channel[4].keyOn);
    d.channel[3].previousFlags=3;
    dsp_decodeBrr(&d,3);
    assert(dsp_read(&d,0x7c)==(CANDIDATE?0xef:0xff));
    dsp_cycleChannel(&d,3);
    assert(dsp_read(&d,0x7c)==(CANDIDATE?0xef:0xff));
    dsp_write(&d,0x7c,0xff); assert(dsp_read(&d,0x7c)==0);
    dsp_reset(&d); assert(dsp_read(&d,0x7c)==255);
    printf("candidate=%d actual DSP ENDX accepted KON, KOF priority, deferred poll, BRR completion, explicit write and reset passed\n",CANDIDATE);
}
C_ENDX
cc -std=c11 -O2 -ffunction-sections -fdata-sections -I "$DSP_DIR" -DCANDIDATE=0 "$TMP/endx-control.c" -Wl,--gc-sections -o "$TMP/endx-baseline"
"$TMP/endx-baseline" > "$OUT/endx-controls.log"
python3 - "$DSP_DIR/dsp.c" <<'PY_ENDX'
from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text()
old="      dsp->channel[ch].keyOn = false;\n      // restart current sample"
new="      dsp->channel[ch].keyOn = false;\n      dsp->ram[0x7c] &= (uint8_t)~(1u << ch); // accepted KON clears only this ENDX bit\n      // restart current sample"
if s.count(old)!=1 or new in s:
    raise ValueError("native accepted KON anchor drift")
p.write_text(s.replace(old,new,1))
PY_ENDX
cc -std=c11 -O2 -ffunction-sections -fdata-sections -I "$DSP_DIR" -DCANDIDATE=1 "$TMP/endx-control.c" -Wl,--gc-sections -o "$TMP/endx-candidate"
"$TMP/endx-candidate" >> "$OUT/endx-controls.log"
# Diagnostic only: distinguish stale interpolation * new gain on the accepted
# KON tick from the separate five-sample initialization and SPC command phase.
# Reference V3c produces output with pre-KON env, then accepts KON. This narrow
# intervention leaves subsequent envelope/BRR scheduling and RF016 unchanged.
cat > "$TMP/kon-output-control.c" <<'C_KON'
#include <assert.h>
#include "dsp.c"
void audio_trace_on_reg_write(uint8_t a, uint8_t v) {(void)a;(void)v;}
static void test_voice(int prior, int accept, int koff) {
    static uint8_t ram[65536];
    Dsp d={0}; d.apu_ram=ram; dsp_reset(&d); d.reset=false;
    int ch=3;
    d.channel[ch].gain=prior;
    d.channel[ch].useGain=true;
    d.channel[ch].directGain=true;
    d.channel[ch].gainValue=2032;
    for(int i=0;i<19;i++) d.channel[ch].decodeBuffer[i]=4096;
    int sample=dsp_getSample(&d,ch,0,0);
    assert(sample>0);
    d.evenCycle=true;
    if(accept) dsp_write(&d,0x4c,8);
    if(koff) dsp_write(&d,0x5c,8);
    dsp_cycleChannel(&d,ch);
    int expected_gain=koff?(prior>=8?prior-8:0):2032;
    assert(d.channel[ch].gain==expected_gain);
    int output_gain=(CANDIDATE && accept && !koff)?prior:expected_gain;
    assert(d.channel[ch].sampleOut==((sample*output_gain)>>11));
    assert(d.channel[ch].keyOn==(accept && koff));
    if(accept && !koff) {
      assert(d.ram[0x7c]==0xf7);
      for(int i=0;i<19;i++) assert(d.channel[ch].decodeBuffer[i]==0);
      dsp_cycleChannel(&d,ch);
      assert(d.channel[ch].sampleOut==0);
    }
}
int main(void) {
    test_voice(0,1,0); test_voice(1024,1,0);
    test_voice(0,0,0); test_voice(1024,0,0);
    test_voice(1024,1,1);
    printf("candidate=%d accepted KON old/new envelope output controls passed\n", CANDIDATE);
}
C_KON
cc -std=c11 -O2 -ffunction-sections -fdata-sections -I "$DSP_DIR" -DCANDIDATE=0 "$TMP/kon-output-control.c" -Wl,--gc-sections -o "$TMP/kon-output-baseline"
"$TMP/kon-output-baseline" > "$OUT/kon-output-controls.log"
python3 - "$DSP_DIR/dsp.c" <<'PY_KON'
from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text()
def once(a,b):
    global s
    assert s.count(a)==1, a
    s=s.replace(a,b,1)
once("  // Key-on/off is LATCHED and polled every other sample, KOF taking",
     "  int acceptedKonPriorGain = -1;\n  // Key-on/off is LATCHED and polled every other sample, KOF taking")
once("      dsp->channel[ch].keyOn = false;\n      dsp->ram[0x7c]",
     "      acceptedKonPriorGain = dsp->channel[ch].gain;\n      dsp->channel[ch].keyOn = false;\n      dsp->ram[0x7c]")
once("  sample = (sample * dsp->channel[ch].gain) >> 11;",
     "  sample = (sample * (acceptedKonPriorGain >= 0 && !dsp->reset ? acceptedKonPriorGain : dsp->channel[ch].gain)) >> 11;")
p.write_text(s)
PY_KON
cc -std=c11 -O2 -ffunction-sections -fdata-sections -I "$DSP_DIR" -DCANDIDATE=1 "$TMP/kon-output-control.c" -Wl,--gc-sections -o "$TMP/kon-output-candidate"
"$TMP/kon-output-candidate" >> "$OUT/kon-output-controls.log"

python3 tools/baldosa_spc_reference_rate_patch.py --game "$TMP/baldosa"
python3 - "$TMP/baldosa" <<'PY'
from pathlib import Path
import sys
root=Path(sys.argv[1]); c=root/'snesrecomp/runner/src/common_rtl.c'; game=root/'src/game_rtl.c'
def once(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b,1)
g=once(game.read_text(),'"ur-usa-native-exec-v2"','"ur-usa-native-exec-v3"')
p=once(c.read_text(),'      return clock.start_guest<=clock.next_guest &&',r'''      /* RF016 serialized phase is derived from the master timeline.
       * Reject inconsistent fields and arithmetic overflow before mutation. */
      return clock.start_timeline <= clock.next_timeline &&
          clock.next_timeline <= UINT64_MAX/2 &&
          clock.last_master_duration == clock.next_timeline-clock.start_timeline &&
          clock.start_guest == rtl_apu_cycles_of_master(clock.start_timeline) &&
          clock.next_guest == rtl_apu_cycles_of_master(clock.next_timeline) &&
          clock.start_guest<=clock.next_guest &&''')
c.write_text(p);game.write_text(g)
PY
# The same original/native 64-frame capture is a new causal A/B, not a replay
# of the already accepted ENDX-only baseline. RF016 rate and v3 guard only.
python3 experiments/zoo_pcm_capture.py --root "$TMP/baldosa" --side native
python3 experiments/zoo_raw_dac_patch.py --core .tools/src/snes9x-libretro > "$OUT/original-dac-patch.txt"
python3 experiments/zoo_kon_chronology_patch.py --native "$TMP/baldosa" > "$OUT/native-kon-patch.txt"
python3 experiments/zoo_kon_chronology_patch.py --core .tools/src/snes9x-libretro > "$OUT/original-kon-patch.txt"
# sdsp.cpp includes SPC_DSP.cpp; the pinned Makefile does not track that
# include. Invalidate the exact stale object after the verified patch.
DSP_OBJ=.tools/src/snes9x-libretro/apu/bapu/dsp/sdsp.o
SMP_OBJ=.tools/src/snes9x-libretro/apu/bapu/smp/smp.o
APU_OBJ=.tools/src/snes9x-libretro/apu/apu.o
CPU_OBJ=.tools/src/snes9x-libretro/cpuexec.o
test -f "$DSP_OBJ"
test -f "$SMP_OBJ"
test -f "$APU_OBJ"
test -f "$CPU_OBJ"
rm -- "$DSP_OBJ" "$SMP_OBJ" "$APU_OBJ" "$CPU_OBJ"
make -C .tools/src/snes9x-libretro/libretro -j2 | tee "$OUT/reference-rebuild.log"
test -s "$DSP_OBJ"
test -s "$SMP_OBJ"
test -s "$APU_OBJ"
test -s "$CPU_OBJ"
nm -C "$CPU_OBJ" | grep -F 'U SNES::ur_ch_cpu_path(int, int, int, int)' > "$OUT/reference-cpu-path-symbol.txt"
nm -C "$DSP_OBJ" | grep -F 'T SNES::ur_ch_cpu_path(int, int, int, int)' >> "$OUT/reference-cpu-path-symbol.txt"
grep -F -- '-o../apu/apu.o ../apu/apu.cpp' "$OUT/reference-rebuild.log"
nm -C "$APU_OBJ" | grep -F 'U SNES::ur_ch_port(int, int, int, int, int, int)' > "$OUT/reference-port-apu-symbol.txt"
nm -C "$SMP_OBJ" | grep -F 'U SNES::ur_ch_port(int, int, int, int, int, int)' > "$OUT/reference-port-smp-symbol.txt"
nm -C "$DSP_OBJ" | grep -F 'T SNES::ur_ch_port(int, int, int, int, int, int)' > "$OUT/reference-port-dsp-symbol.txt"
grep -F -- '-o../apu/bapu/smp/smp.o ../apu/bapu/smp/smp.cpp' "$OUT/reference-rebuild.log"
nm -C "$SMP_OBJ" | grep -F 'U SNES::ur_ch_ref_write(unsigned int, unsigned int)' > "$OUT/reference-kon-smp-symbol.txt"
nm -C "$DSP_OBJ" | grep -F 'T SNES::ur_ch_ref_write(unsigned int, unsigned int)' > "$OUT/reference-kon-dsp-symbol.txt"
grep -F -- '-o../apu/bapu/dsp/sdsp.o ../apu/bapu/dsp/sdsp.cpp' "$OUT/reference-rebuild.log"
nm -C "$DSP_OBJ" | grep -F 'ur_dac_original_boundary()' > "$OUT/reference-dac-symbol.txt"
grep -E ' [Tt] SNES::ur_dac_original_boundary\(\)$' "$OUT/reference-dac-symbol.txt"
if grep -E ' [Tt] ur_dac_original_boundary\(\)$' "$OUT/reference-dac-symbol.txt"; then exit 1; fi
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF -DSNESRECOMP_ENABLE_TRACE=ON
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
grep -Fx 'SNESRECOMP_ENABLE_TRACE:BOOL=ON' "$TMP/baldosa/build/CMakeCache.txt" > "$OUT/native-trace-build.txt"
CORE="$GITHUB_WORKSPACE/.tools/src/snes9x-libretro/libretro/snes9x_libretro.so"
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
REF="$TMP/snesref/snesref"
sha256sum "$CORE" "$NATIVE" "$REF" > "$OUT/binaries.sha256"
python3 experiments/zoo_raw_dac_capture.py --work "$TMP/av" --out "$OUT" --rom "$ROM" --native "$NATIVE" --core "$CORE" --snesref "$REF" > "$OUT/dac.log" 2>&1
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
