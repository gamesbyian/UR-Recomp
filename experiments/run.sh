#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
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
sha256sum tools/baldosa_dsp_streaming_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/dsp.c" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp.h" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp_shadow.c" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp_shadow.h" "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c" "$TMP/baldosa/snesrecomp/runner/src/snes/snes.c" "${TMP}/baldosa/src/game_rtl.c" "$TMP/baldosa/snesrecomp/runner/src/snes/apu.c" "$TMP/baldosa/snesrecomp/runner/src/snes/apu.h" > "$OUT/streaming-source.sha256"
python3 - "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text()
a='    NoteStateFrame();\n    g_audio_producer_active = false;'
b=r'''    NoteStateFrame();
    {
      const char *mode = getenv("UR_TIMELINE_MODE");
      const char *dir = getenv("UR_TIMELINE_DIR");
      if (mode && dir) {
        RtlWitnessTitleClock(frameCtr);
        if (witness_pcm_window) {
          unsigned count=FidelityPcmEnd();
          fprintf(stderr,"PCMW %u %u\n",frameCtr,count);
        }
        const char *tag = NULL;
        if (frameCtr == 1056) tag = "f1056";
        if (frameCtr == 1116) tag = "f1116";
        if (frameCtr == 1120) tag = "f1120";
        if (frameCtr == 1180) tag = "f1180";
        if (frameCtr == 60) tag = "f060";
        if (tag) {
          char path[2048];
          snprintf(path,sizeof(path),"%s/%s.wram.bin",dir,tag);
          FILE *f=fopen(path,"wb");
          if (!f || fwrite(g_ram,1,0x20000,f)!=0x20000 || fclose(f)) exit(91);
        }
        if (frameCtr == 1056 && !strcmp(mode,"ordinary") && getenv("UR_SAVE_FILE")) {
          if (g_ram[0x313]!=1) exit(105);
          fprintf(stderr,"ACTIVE_RACE_SAVE track=%u\n",g_ram[0xce]);
          if (!RtlSaveSnapshot(getenv("UR_SAVE_FILE"))) exit(92);
          fprintf(stderr,"TIMELINE_SAVE_OK guest_size=%zu\n",RtlSnapshotGuestSize(NULL));
        }
        if (frameCtr == 1120 && !strcmp(mode,"reject")) {
          const char *bad = getenv("UR_BAD_FILE");
          size_t n=RtlSaveSnapshotToMemory(NULL,0);
          void *a=malloc(n), *b=malloc(n);
          uint64_t gen=RtlStateGeneration();
          if (!bad || !a || !b || RtlSaveSnapshotToMemory(a,n)!=n) exit(101);
          if (RtlLoadSnapshot(bad)) exit(102);
          if (gen!=RtlStateGeneration() || RtlSaveSnapshotToMemory(b,n)!=n || memcmp(a,b,n)) exit(103);
          free(a); free(b);
          fprintf(stderr,"TIMELINE_REJECT_UNCHANGED\n");
        }
        static void *witness_memory;
        static size_t witness_memory_size;
        if (frameCtr == 1056 && !strcmp(mode,"memory")) {
          if (g_ram[0x313]!=1) exit(105);
          witness_memory_size=RtlSaveSnapshotToMemory(NULL,0);
          witness_memory=malloc(witness_memory_size);
          if (!witness_memory || !witness_memory_size || RtlSaveSnapshotToMemory(witness_memory,witness_memory_size)!=witness_memory_size) exit(106);
          fprintf(stderr,"TIMELINE_MEMORY_SAVE_OK\n");
        }
        if (frameCtr == 1120 && (!strcmp(mode,"rewind") || !strcmp(mode,"load") || !strcmp(mode,"memory"))) {
          uint64_t before=RtlStateGeneration();
          if (!strcmp(mode,"rewind")) {
            if (!snes_rewind_open()) exit(93);
            for (int i=0;i<10;i++) snes_rewind_step(-1);
            if (snes_rewind_selected_seconds() < 0.99f) exit(94);
            snes_rewind_commit();
          } else if (!strcmp(mode,"memory")) {
            fprintf(stderr,"MEMORY_LOAD_BEGIN\n");
            if (!RtlLoadSnapshotFromMemory(witness_memory,witness_memory_size)) exit(107);
            fprintf(stderr,"MEMORY_LOAD_END\n");
            free(witness_memory);
            witness_memory=NULL;
          } else if (!RtlLoadSnapshot(getenv("UR_SAVE_FILE"))) exit(95);
          if (strcmp(mode,"memory") && before==RtlStateGeneration()) exit(96);
          ResetAudioTimeline();
          g_state_generation=RtlStateGeneration();
          GameReset();
          char path[2048];
          snprintf(path,sizeof(path),"%s/restored.wram.bin",dir);
          FILE *f=fopen(path,"wb");
          if (!f || fwrite(g_ram,1,0x20000,f)!=0x20000 || fclose(f)) exit(97);
          fprintf(stderr,"TIMELINE_COMMIT_OK %s\n",mode);
        }
      }
    }
    g_audio_producer_active = false;'''
assert s.count(a)==1
assert s.count('    g_audio_producer_active = paced_realtime && g_audio_device != 0;')==1
s=s.replace('    g_audio_producer_active = paced_realtime && g_audio_device != 0;',
'''    extern void FidelityPcmBegin(const char *dir);
    extern unsigned FidelityPcmEnd(void);
    const char *witness_mode=getenv("UR_TIMELINE_MODE");
    const char *witness_dir=getenv("UR_TIMELINE_DIR");
    bool witness_pcm_window=witness_mode && witness_dir &&
        ((!strcmp(witness_mode,"ordinary") && frameCtr>=1056 && frameCtr<1116) ||
         ((!strcmp(witness_mode,"rewind") || !strcmp(witness_mode,"load") || !strcmp(witness_mode,"memory")) && frameCtr>=1120 && frameCtr<1180) ||
         (!strcmp(witness_mode,"cold") && frameCtr<60));
    if (witness_pcm_window) FidelityPcmBegin(witness_dir);
    g_audio_producer_active = paced_realtime && g_audio_device != 0;''')
p.write_text(s.replace(a,b))
PY
python3 - "$TMP/baldosa/snesrecomp/runner/src/snes/dsp.c" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text()
a='  audio_trace_on_sample((int16_t)totalL, (int16_t)totalR, dropped,'
assert s.count(a)==1
s=s.replace(a,'''  if (fidelity_pcm) {
    int16_t pair[2]={(int16_t)totalL,(int16_t)totalR};
    if (fwrite(pair,sizeof(pair),1,fidelity_pcm)!=1) exit(113);
    ++fidelity_pcm_count;
  }
'''+a)
a='void dsp_cycle(Dsp* dsp) {'
assert s.count(a)==1
s=s.replace(a,'''static FILE *fidelity_pcm;
static unsigned fidelity_pcm_count;
void FidelityPcmBegin(const char *dir) {
  char path[2048];
  int n=snprintf(path,sizeof(path),"%s/produced.pcm",dir);
  if (fidelity_pcm || n<0 || (size_t)n>=sizeof(path)) exit(111);
  fidelity_pcm=fopen(path,"ab");
  if (!fidelity_pcm) exit(112);
  fidelity_pcm_count=0;
}
unsigned FidelityPcmEnd(void) {
  if (!fidelity_pcm || fclose(fidelity_pcm)) exit(114);
  fidelity_pcm=NULL;
  return fidelity_pcm_count;
}
'''+a)
p.write_text('#include <stdio.h>\n#include <stdlib.h>\n'+s)
PY
python3 - "$TMP/baldosa/snesrecomp/runner/src/common_rtl.c" "$TMP/baldosa/snesrecomp/runner/src/common_rtl.h" <<'PY'
from pathlib import Path
import sys
c,h=map(Path,sys.argv[1:])
p=c.read_text(); q=h.read_text()
a='static RtlRollbackResidue s_loaded_execution;'
assert p.count(a)==1
p=p.replace(a,r'''void RtlWitnessTitleClock(unsigned frame) {
  fprintf(stderr,"CLOCKW %u %llu %llu %llu %llu\n",frame,
    (unsigned long long)g_apu_frame_clock.start_master,
    (unsigned long long)g_apu_frame_clock.start_guest,
    (unsigned long long)g_apu_frame_clock.next_guest,
    (unsigned long long)g_apu_frame_clock.last_duration);
}
'''+a)
a='void RtlApplyTitleClock(void);'
assert q.count(a)==1
h.write_text(q.replace(a,a+'\nvoid RtlWitnessTitleClock(unsigned frame);'))
a='static void rtl_reset_audio_delivery(void) {'
assert p.count(a)==1
p=p.replace(a,a+r'''
  fprintf(stderr,"DELIVERY_RESET\n");''')
c.write_text(p)
PY
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
python3 tools/baldosa_legacy_rgb565_patch.py "$TMP/baldosa/snesrecomp/runner/src/snes/ppu_legacy.c"
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
sha256sum "$NATIVE" > "$OUT/binary.sha256"
printf '[Sound]\nEnableAudio = 0\n' > "$TMP/config.ini"
python3 - "$TMP" <<'PY'
import sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path.cwd()/'tools'))
import probe_original_event_complete as p
d=Path(sys.argv[1])
subprocess.run([sys.executable,'tools/extract_smv_input.py',str(p.movie.ARCHIVE),'--input-out',str(d/'movie.input'),'--sram-out',str(d/'seed.srm'),'--sram-size','8192','--json-out',str(d/'movie-meta.json')],check=True)
(d/'long.script').write_text(p.stock_crawler_script(2)+'wait 180\nquit\n')
(d/'short.script').write_text('wait 60\nquit\n')
PY
cp "$TMP/long.script" "$OUT/route.script"
sha256sum "$TMP/seed.srm" > "$OUT/seed.sha256"
run() {
  local name="$1" mode="$2" script="$3"
  shift 3
  mkdir -p "$TMP/$name/saves" "$OUT/$name"
  cp "$TMP/seed.srm" "$TMP/$name/saves/save.srm"
  local rc=0
  (cd "$TMP/$name"; env SDL_AUDIODRIVER=dummy SNESRECOMP_RUNAHEAD=0 SNESRECOMP_FRAMEDUMP_PIXELS=0 SNESRECOMP_DUMP_DIR="$OUT/$name" UR_TIMELINE_MODE="$mode" UR_TIMELINE_DIR="$OUT/$name" UR_SAVE_FILE="$TMP/guarded.rtls" timeout 180s xvfb-run -a "$NATIVE" --no-launcher --config "$TMP/config.ini" --script "$script" "$@" "$ROM") > "$OUT/$name/host.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" > "$OUT/$name/exit.txt"
  test "$rc" = 0
}
run ordinary ordinary "$TMP/long.script"
test -s "$TMP/guarded.rtls"
sha256sum "$TMP/guarded.rtls" > "$OUT/savestate.sha256"
run load load "$TMP/long.script"
run rewind rewind "$TMP/long.script"
run memory memory "$TMP/long.script"
cp "$TMP/guarded.rtls" "$TMP/cold-resume.rtls"
run cold cold "$TMP/short.script" --resume-state "$TMP/cold-resume.rtls"
test ! -e "$TMP/cold-resume.rtls"
python3 - "$OUT" <<'PY'
from pathlib import Path
import sys,re,json,hashlib
p=Path(sys.argv[1])
def witness(name,lo,hi):
    d=p/name; log=(d/'host.log').read_text()
    assert int((d/'exit.txt').read_text())==0
    assert '[brk]' not in log
    clocks=[tuple(map(int,m.groups()[1:])) for m in re.finditer(r'^CLOCKW (\d+) (\d+) (\d+) (\d+) (\d+)$',log,re.M) if lo<=int(m[1])<=hi]
    frames=[(int(m[1]),int(m[2])) for m in re.finditer(r'^PCMW (\d+) (\d+)$',log,re.M)]
    assert [f for f,n in frames]==list(range(lo,hi+1)),(name,frames)
    counts=[n for f,n in frames]
    pcm=(d/'produced.pcm').read_bytes()
    assert len(clocks)==len(counts)==60 and len(pcm)==4*sum(counts)
    assert all(450<=n<=650 for n in counts) and any(pcm)
    return clocks,counts,pcm
def wram(name,file):
    raw=(p/name/file).read_bytes()
    assert len(raw)==131072
    return raw
assert 'ACTIVE_RACE_SAVE' in (p/'ordinary/host.log').read_text()
assert wram('ordinary','f1056.wram.bin')[0x313]==1
# Rewind at 1120 selects the actual six-frame ring sample at 1056.
# Attempt 1 proved this independently from the first resumed guest clock.
# Compare the same exact selected guest frame, not the nominal one-second offset.
ref=witness('ordinary',1057,1116)
report={}
for name,lo,hi in [('load',1121,1180),('rewind',1121,1180),('memory',1121,1180),('cold',1,60)]:
    c,n,pcm=witness(name,lo,hi)
    log=(p/name/'host.log').read_text()
    if name=='memory':
        assert 'TIMELINE_MEMORY_SAVE_OK' in log
        assert log.split('MEMORY_LOAD_BEGIN')[1].split('MEMORY_LOAD_END')[0].count('DELIVERY_RESET')==1,log
    if name=='cold':
        assert 'resume state loaded' in log
        final=wram(name,'f060.wram.bin')
        restored=None
    else:
        assert 'TIMELINE_COMMIT_OK '+name in log
        final=wram(name,'f1180.wram.bin')
        restored=sum(a!=b for a,b in zip(wram(name,'restored.wram.bin'),wram('ordinary','f1056.wram.bin')))
    report[name]={'restored_wram_differences':restored,'replayed_wram_differences':sum(a!=b for a,b in zip(final,wram('ordinary','f1116.wram.bin'))),'clock_equal':c==ref[0],'count_equal':n==ref[1],'pcm_equal':pcm==ref[2],'stereo_pairs':len(pcm)//4,'pcm_sha256':hashlib.sha256(pcm).hexdigest(),'reference_pcm_sha256':hashlib.sha256(ref[2]).hexdigest()}
(p/'restore-review.json').write_text(json.dumps(report,indent=2))
assert all(x['restored_wram_differences'] in (0,None) and x['replayed_wram_differences']==0 and x['clock_equal'] and x['count_equal'] and x['pcm_equal'] for x in report.values()),report
PY
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
