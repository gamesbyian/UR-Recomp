#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
PULSE_PID=
trap 'if [ -n "$PULSE_PID" ]; then kill "$PULSE_PID" 2>/dev/null || true; wait "$PULSE_PID" 2>/dev/null || true; fi; rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
(
sudo apt-get -o Acquire::Retries=3 update
sudo apt-get install -y --no-install-recommends ninja-build pkg-config build-essential cmake libsdl2-dev libgl-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxi-dev libxss-dev libwayland-dev libxkbcommon-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libasound2-dev libpulse-dev pulseaudio pulseaudio-utils libudev-dev libdbus-1-dev xvfb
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
python3 tools/baldosa_qa_dense_scene_input_patch.py --host "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c"
python3 tools/baldosa_decode_symbol_cycle_patch.py "$TMP/baldosa/src/gen/bank01_part07_v2.c" > "$OUT/pointer-candidate.txt"
python3 tools/baldosa_hvbjoy_operand_patch.py "$TMP/baldosa/src/gen/bank80_part0f_v2.c" --qualify
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_apu_rollback_clock_patch.py "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c"
python3 tools/baldosa_persistent_execution_patch.py --game "$TMP/baldosa"
python3 tools/baldosa_joy_word_timing_patch.py "$TMP/baldosa/snesrecomp/runner/src/cpu_state.c"
# Qualify the pristine DSP blob before adding the RF095 observation hooks.
python3 tools/baldosa_dsp_signed_mix_patch.py --game "$TMP/baldosa" --reference third_party/src/snes9x-libretro --apply
python3 tools/baldosa_dsp_streaming_patch.py --game "$TMP/baldosa"
python3 -m unittest discover -s tests/unit -p test_baldosa_product_pause_spike.py
python3 tools/baldosa_guest_adapter_spike.py --game "$TMP/baldosa" --ur-root "$GITHUB_WORKSPACE"
python3 tools/baldosa_product_execution_spike.py --game "$TMP/baldosa" --ur-root "$GITHUB_WORKSPACE"
python3 tools/baldosa_product_pause_spike.py --game "$TMP/baldosa" --ur-root "$GITHUB_WORKSPACE"
# Complete downstream product linkage using the existing shipping staging order.
python3 tools/baldosa_modern_user_data_spike.py --game "$TMP/baldosa"
python3 tools/baldosa_modern_profile_activation_spike.py --game "$TMP/baldosa" --ur-root "$GITHUB_WORKSPACE"
python3 tools/baldosa_modern_options_spike.py --game "$TMP/baldosa"
python3 tools/baldosa_sdl_controller_lifecycle_spike.py --game "$TMP/baldosa" --ur-root "$GITHUB_WORKSPACE"
python3 tools/baldosa_sdl_display_lifecycle_spike.py --game "$TMP/baldosa" --ur-root "$GITHUB_WORKSPACE"
python3 tools/baldosa_session_end_spike.py --game "$TMP/baldosa"
sha256sum "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c" > "$OUT/product-host-before-instrumentation.sha256"
sha256sum tools/baldosa_dsp_streaming_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/dsp.c" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp.h" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp_shadow.c" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp_shadow.h" "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c" "$TMP/baldosa/snesrecomp/runner/src/snes/snes.c" "${TMP}/baldosa/src/game_rtl.c" "$TMP/baldosa/snesrecomp/runner/src/snes/apu.c" "$TMP/baldosa/snesrecomp/runner/src/snes/apu.h" > "$OUT/streaming-source.sha256"
python3 - "$TMP/baldosa/snesrecomp/runner/src/snes/spc.c" "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c" <<'PY'
from pathlib import Path
import sys
spc,host=map(Path,sys.argv[1:])
s=spc.read_text()
pinned="    case 0x9e: { // div imp\n      // TODO: proper division algorithm\n      uint16_t value = spc->a | (spc->y << 8);\n      int result = 0xffff;\n      int mod = spc->a;\n      if(spc->x != 0) {\n        result = value / spc->x;\n        mod = value % spc->x;\n      }\n      spc->v = result > 0xff;\n      spc->h = (spc->x & 0xf) <= (spc->y & 0xf);\n      spc->a = result;\n      spc->y = mod;\n      spc_setZN(spc, spc->a);\n      break;\n    }\n"
candidate="    case 0x9e: { // div imp\n      uint16_t dividend = spc->a | (spc->y << 8);\n      unsigned divisor = spc->x;\n      unsigned high = spc->y;\n      spc->v = high >= divisor;\n      spc->h = (high & 15) >= (divisor & 15);\n      if (high < 2 * divisor) {\n        spc->a = dividend / divisor;\n        spc->y = dividend % divisor;\n      } else {\n        unsigned adjusted = dividend - 512 * divisor;\n        spc->a = 255 - adjusted / (256 - divisor);\n        spc->y = divisor + adjusted % (256 - divisor);\n      }\n      spc_setZN(spc, spc->a);\n      break;\n    }\n"
assert s.count(pinned)==1
anchor='static void spc_doOpcode(Spc* spc, uint8_t opcode);'
assert s.count(anchor)==1
s=s.replace(anchor,r'''static unsigned long long div_total,div_affected;
void FidelityDivReport(unsigned frame) {
  fprintf(stderr,"DIVTOTAL %u %llu %llu\n",frame,div_total,div_affected);
}
'''+anchor)
body=r'''    case 0x9e: {
      unsigned a=spc->a,y=spc->y,x=spc->x;
      ++div_total;
      if ((x ? y>=2*x : y!=0) && ++div_affected<=16)
        fprintf(stderr,"DIVINPUT %llu %04x %u %u %u\n",div_total,(unsigned)(uint16_t)(spc->pc-1),a,y,x);
      if (getenv("UR_FIDELITY_DIV_CANDIDATE")) {
'''
s=s.replace(pinned,body+candidate.split('\n',1)[1].rsplit('    }',1)[0]+"      } else {\n"+pinned.split('\n',1)[1].rsplit('    }',1)[0]+"      }\n    }\n",1)
spc.write_text(s)
s=host.read_text()
anchor='    NoteStateFrame();\n    g_audio_producer_active = false;'
assert s.count(anchor)==1
s=s.replace(anchor,anchor+r'''
    if (frameCtr==1056 || frameCtr==1656 || frameCtr==1816) {
      extern void FidelityDivReport(unsigned);
      SDL_LockMutex(g_audio_mutex);
      FidelityDivReport(frameCtr);
      fprintf(stderr,"DIVFRAME %u %u %u %u\n",frameCtr,g_ram[0x313],g_ram[0xce],g_snes->apu->dsp->sampleWrite);
      SDL_UnlockMutex(g_audio_mutex);
      char path[2048];
      snprintf(path,sizeof(path),"%s/f%u.wram.bin",getenv("UR_TIMELINE_DIR"),frameCtr);
      FILE *f=fopen(path,"wb");
      if (!f || fwrite(g_ram,1,0x20000,f)!=0x20000 || fclose(f)) exit(91);
    }''',1)
host.write_text(s)
PY
sha256sum "$TMP/baldosa/snesrecomp/runner/src/snes/spc.c" > "$OUT/instrumented-spc.sha256"
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
sha256sum "$NATIVE" > "$OUT/binary.sha256"
python3 - "$TMP" <<'PY'
import sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path.cwd()/'tools'))
import probe_original_event_complete as p
d=Path(sys.argv[1])
subprocess.run([sys.executable,'tools/extract_smv_input.py',str(p.movie.ARCHIVE),'--input-out',str(d/'movie.input'),'--sram-out',str(d/'seed.srm'),'--sram-size','8192','--json-out',str(d/'movie-meta.json')],check=True)
(d/'long.script').write_text(p.stock_crawler_script(2)+'wait 800\nquit\n')
PY
cp "$TMP/long.script" "$OUT/route.script"
sha256sum "$TMP/seed.srm" > "$OUT/seed.sha256"
run() {
  local name="$1"
  mkdir -p "$TMP/$name/saves" "$OUT/$name"
  cp "$TMP/seed.srm" "$TMP/$name/saves/save.srm"
  printf '[General]\nDisableFrameDelay = 1\n[Sound]\nEnableAudio = 1\nAudioFreq = 48000\nAudioSamples = 512\n' > "$TMP/$name/config.ini"
  local rc=0
  (cd "$TMP/$name"; if [ "$name" = candidate ]; then export UR_FIDELITY_DIV_CANDIDATE=1; fi
    env SDL_AUDIODRIVER=dummy SNESRECOMP_RUNAHEAD=0 SNESRECOMP_FRAMEDUMP_PIXELS=0 SNESRECOMP_DUMP_DIR="$OUT/$name" UR_TIMELINE_DIR="$OUT/$name" timeout 240s xvfb-run -a "$NATIVE" --no-launcher --config "$TMP/$name/config.ini" --script "$TMP/long.script" "$ROM") > "$OUT/$name/host.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" > "$OUT/$name/exit.txt"
  test "$rc" = 0
}
run baseline
if grep -Eq '^DIVTOTAL 1816 [0-9]+ [1-9][0-9]*$' "$OUT/baseline/host.log"; then run candidate; fi
python3 - "$OUT" <<'PY'
import json,re,sys,hashlib
from pathlib import Path
out=Path(sys.argv[1]); report={}
for d in (out/'baseline',out/'candidate'):
    if not d.is_dir(): continue
    log=(d/'host.log').read_text()
    assert int((d/'exit.txt').read_text())==0 and '[brk]' not in log and 'rollback load FAILED' not in log
    totals=[tuple(map(int,m)) for m in re.findall(r'^DIVTOTAL (\d+) (\d+) (\d+)$',log,re.M)]
    frames=[tuple(map(int,m)) for m in re.findall(r'^DIVFRAME (\d+) (\d+) (\d+) (\d+)$',log,re.M)]
    assert [x[0] for x in totals]==[1056,1656,1816],totals
    assert [x[0] for x in frames]==[1056,1656,1816],frames
    assert all(x[1:3]==(1,1) for x in frames[:2]),frames
    assert all(0<=x[2]<=x[1] for x in totals)
    assert all(a[1]<=b[1] and a[2]<=b[2] for a,b in zip(totals,totals[1:]))
    examples=re.findall(r'^DIVINPUT (\d+) ([0-9a-f]+) (\d+) (\d+) (\d+)$',log,re.M)
    assert len(examples)==min(totals[-1][2],16)
    for _,pc,a,y,x in examples:
        a,y,x=map(int,(a,y,x))
        assert 0<=a<256 and 0<=y<256 and 0<=x<256 and (y>=2*x if x else y!=0)
    hashes=[]
    for f in (1056,1656,1816):
        raw=(d/f'f{f}.wram.bin').read_bytes();assert len(raw)==131072
        hashes.append(hashlib.sha256(raw).hexdigest())
    report[d.name]=dict(totals=totals,frames=frames,first_affected_inputs=examples,wram_sha256=hashes)
assert ('candidate' in report)==bool(report['baseline']['totals'][-1][2])
(out/'div-gameplay-review.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
PY
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
