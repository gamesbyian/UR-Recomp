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
python3 - "$TMP/baldosa/snesrecomp/runner/src/desktop/host_main.c" "$TMP/baldosa/snesrecomp/runner/src/snes/dsp.c" "$TMP/baldosa/snesrecomp/runner/src/snes_runahead.c" <<'PY'
from pathlib import Path
import sys
host,dsp,ra=map(Path,sys.argv[1:])
def rep(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b)
s=host.read_text()
s=rep(s,'    g_audio_producer_active = paced_realtime && g_audio_device != 0;',r'''    extern void FidelityPcmBegin(const char *dir);
    extern void FidelityPcmEnd(unsigned frame);
    extern unsigned FidelityDrain(Dsp *dsp);
    const char *witness_dir=getenv("UR_TIMELINE_DIR");
    bool witness_pcm_window=witness_dir && frameCtr>=1056 && frameCtr<1116;
    if (witness_pcm_window) FidelityPcmBegin(witness_dir);
    g_audio_producer_active = paced_realtime && g_audio_device != 0;''')
s=rep(s,'    NoteStateFrame();\n    g_audio_producer_active = false;',r'''    NoteStateFrame();
    if (witness_dir) {
      extern void FidelityHostRead(void);
      if (frameCtr<1052) {
        RtlApuLock();
        FidelityDrain(g_snes->apu->dsp);
        RtlApuUnlock();
      }
      if (frameCtr==1056) {
        RtlSetAudioOutputRate(48000);
        g_audio_channels=2;
        g_frames_per_block=(534*48000+32040/2)/32040;
        g_audiobuffer=calloc(g_frames_per_block*4,1);
        if (!g_audiobuffer) exit(119);
        g_audiobuffer_cur=g_audiobuffer_end=g_audiobuffer;
      }
      if (witness_pcm_window) {
        if (!getenv("UR_RING_INTERLEAVE")) FidelityHostRead();
        fprintf(stderr,"POSTREAD %u\n",frameCtr);
        RtlWitnessTitleClock(frameCtr);
        FidelityPcmEnd(frameCtr);
      }
      if (frameCtr==1056 || frameCtr==1116) {
        char path[2048];
        snprintf(path,sizeof(path),"%s/f%u.wram.bin",witness_dir,frameCtr);
        FILE *f=fopen(path,"wb");
        if (!f || fwrite(g_ram,1,0x20000,f)!=0x20000 || fclose(f)) exit(91);
        if (g_ram[0x313]!=1) exit(105);
        fprintf(stderr,"ACTIVE_RACE_ANCHOR %u track=%u\n",frameCtr,g_ram[0xce]);
      }
    }
    g_audio_producer_active = false;''')
s=rep(s,'}\n\n#if SNESRECOMP_SDL3\nstatic void SDLCALL AudioStreamCallback(',r'''}

/* Deterministically schedule the real host mixer without opening a physical device. */
void FidelityHostRead(void) {
  const char *dir=getenv("UR_TIMELINE_DIR");
  uint8_t pcm[800*4];
  uint32_t start=g_snes->apu->dsp->sampleRead;
  uint32_t queued=dsp_available(g_snes->apu->dsp);
  if (getenv("UR_SPLIT_CALLBACK")) {
    FillAudioBuffer(pcm,257*4);
    FillAudioBuffer(pcm+257*4,543*4);
  } else {
    FillAudioBuffer(pcm,sizeof(pcm));
  }
  uint32_t end=g_snes->apu->dsp->sampleRead;
  char path[2048];
  snprintf(path,sizeof(path),"%s/host-output.pcm",dir);
  FILE *f=fopen(path,"ab");
  if (!f || fwrite(pcm,sizeof(pcm),1,f)!=1 || fclose(f)) exit(119);
  fprintf(stderr,"HOSTREAD %u %u %u %u\n",start,end,queued,dsp_available(g_snes->apu->dsp));
}
#if SNESRECOMP_SDL3
static void SDLCALL AudioStreamCallback(''')
host.write_text(s)
s=dsp.read_text()
s=rep(s,'void dsp_cycle(Dsp* dsp) {',r'''extern bool RtlSpeculativeFrame(void);
static FILE *fidelity_real,*fidelity_spec,*fidelity_consumer;
static unsigned fidelity_rc,fidelity_sc,fidelity_rd,fidelity_sd;
static FILE *FidelityOpen(const char *dir,const char *name) {
  char path[2048];
  int n=snprintf(path,sizeof(path),"%s/%s",dir,name);
  if (n<0 || (size_t)n>=sizeof(path)) exit(111);
  FILE *f=fopen(path,"ab");
  if (!f) exit(112);
  return f;
}
void FidelityPcmBegin(const char *dir) {
  if (fidelity_real || fidelity_spec || fidelity_consumer) exit(111);
  fidelity_real=FidelityOpen(dir,"authoritative.pcm");
  fidelity_spec=FidelityOpen(dir,"speculative.pcm");
  fidelity_consumer=FidelityOpen(dir,"consumed.pcm");
  fidelity_rc=fidelity_sc=fidelity_rd=fidelity_sd=0;
}
int FidelityWindow(void) { return fidelity_real!=NULL; }
unsigned FidelityDrain(Dsp *dsp) {
  int16_t pairs[DSP_SAMPLE_RING*2];
  unsigned n=dsp_getSamples(dsp,pairs,DSP_SAMPLE_RING);
  if (fidelity_consumer && n && fwrite(pairs,4,n,fidelity_consumer)!=n) exit(113);
  return n;
}
void FidelityPcmEnd(unsigned frame) {
  if (!fidelity_real || !fidelity_spec || !fidelity_consumer) exit(114);
  if (fclose(fidelity_real) || fclose(fidelity_spec) || fclose(fidelity_consumer)) exit(114);
  fidelity_real=fidelity_spec=fidelity_consumer=NULL;
  fprintf(stderr,"PCMW %u %u %u %u %u\n",frame,fidelity_rc,fidelity_sc,fidelity_rd,fidelity_sd);
}
void dsp_cycle(Dsp* dsp) {''')
s=rep(s,'  if (!suppress)\n    audio_trace_on_sample((int16_t)totalL, (int16_t)totalR, dropped,',r'''  if (fidelity_real) {
    int16_t pair[2]={(int16_t)totalL,(int16_t)totalR};
    bool spec=RtlSpeculativeFrame();
    if (fwrite(pair,4,1,spec?fidelity_spec:fidelity_real)!=1) exit(113);
    if (spec) { ++fidelity_sc; fidelity_sd+=!!dropped; }
    else { ++fidelity_rc; fidelity_rd+=!!dropped; }
  }
  if (!suppress)
    audio_trace_on_sample((int16_t)totalL, (int16_t)totalR, dropped,''')
dsp.write_text('#include <stdio.h>\n#include <stdlib.h>\n'+s)
s=ra.read_text()
s=rep(s,'#include "snes/snes.h"','#include "snes/snes.h"\n#include "snes/apu.h"')
s=rep(s,'    RtlSetSpeculativeFrame(false);',r'''    /* Controlled legal native ring-consumer scheduling point before rewind. */
    extern int FidelityWindow(void);
    extern unsigned FidelityDrain(Dsp *dsp);
    if (FidelityWindow()) {
        uint32_t end=RtlAudioProducerCursor();
        unsigned n=0;
        if (getenv("UR_TEST_INTERLEAVE")) {
            RtlApuLock();
            n=FidelityDrain(g_snes->apu->dsp);
            RtlApuUnlock();
        }
        fprintf(stderr,"RUNAW %d %u %u %u\n",s_frames,audio_cursor,end,n);
    }
    RtlSetSpeculativeFrame(false);''')
ra.write_text(s)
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
a='    ok = rtl_load_snapshot_from_memory(data, guest, true);'
assert p.count(a)==1
p=p.replace(a,r'''    extern int FidelityWindow(void);
    extern void FidelityHostRead(void);
    const char *phase=getenv("UR_RING_INTERLEAVE");
    if (FidelityWindow() && phase && strcmp(phase,"before")==0) {
      FidelityHostRead();
    }
    ok = rtl_load_snapshot_from_memory(data, guest, true);
    if (FidelityWindow() && phase && strcmp(phase,"after")==0) {
      FidelityHostRead();
    }''')
a='static void rtl_reset_audio_delivery(void) {'
assert p.count(a)==1
p=p.replace(a,a+r'''
  extern int FidelityWindow(void);
  if (FidelityWindow()) fprintf(stderr,"DELIVERY_RESET\n");''')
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
  local name="$1" depth="$2"
  shift 2
  mkdir -p "$TMP/$name/saves" "$OUT/$name"
  cp "$TMP/seed.srm" "$TMP/$name/saves/save.srm"
  local rc=0
  (cd "$TMP/$name"; env SDL_AUDIODRIVER=dummy SNESRECOMP_RUNAHEAD="$depth" SNESRECOMP_FRAMEDUMP_PIXELS=0 SNESRECOMP_DUMP_DIR="$OUT/$name" UR_TIMELINE_DIR="$OUT/$name" "$@" timeout 240s xvfb-run -a "$NATIVE" --no-launcher --config "$TMP/config.ini" --script "$TMP/long.script" "$ROM") > "$OUT/$name/host.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" > "$OUT/$name/exit.txt"
  test "$rc" = 0
}
run ordinary 0
run runahead 1
run split 1 UR_SPLIT_CALLBACK=1
run before 1 UR_RING_INTERLEAVE=before
run after 1 UR_RING_INTERLEAVE=after
python3 - "$OUT" <<'PY'
from pathlib import Path
import sys,re,json,hashlib
p=Path(sys.argv[1])
def witness(name):
    d=p/name; log=(d/'host.log').read_text()
    assert int((d/'exit.txt').read_text())==0 and '[brk]' not in log and 'rollback load FAILED' not in log
    assert 'DELIVERY_RESET' not in log
    assert 'ACTIVE_RACE_ANCHOR 1056 track=1' in log and 'ACTIVE_RACE_ANCHOR 1116 track=1' in log
    rows=lambda pat:[tuple(map(int,m.groups())) for m in re.finditer(pat,log,re.M)]
    frames=rows(r'^PCMW (\d+) (\d+) (\d+) (\d+) (\d+)$')
    assert [x[0] for x in frames]==list(range(1057,1117))
    clocks=rows(r'^CLOCKW (\d+) (\d+) (\d+) (\d+) (\d+)$')
    reads=rows(r'^HOSTREAD (\d+) (\d+) (\d+) (\d+)$')
    spec=rows(r'^RUNAW (\d+) (\d+) (\d+) (\d+)$')
    assert len(clocks)==len(reads)==60,(name,len(clocks),len(reads))
    auth=(d/'authoritative.pcm').read_bytes()
    future=(d/'speculative.pcm').read_bytes()
    delivered=(d/'host-output.pcm').read_bytes()
    assert len(auth)==4*sum(x[1] for x in frames) and any(auth)
    assert len(future)==4*sum(x[2] for x in frames)
    assert len(delivered)==60*800*4 and any(delivered)
    assert all(450<=x[1]<=650 and not x[3] and not x[4] for x in frames)
    if name=='ordinary': assert not spec and not future
    else:
        assert len(spec)==60 and all(x[0]==1 and x[1]==x[2] and x[3]==0 for x in spec)
        assert any(future)
    wrams=[(d/f'f{f}.wram.bin').read_bytes() for f in (1056,1116)]
    assert all(len(w)==131072 for w in wrams)
    retired=sum((b-a)%2**32 for a,b,_,_ in reads)
    assert 29000<=retired<=33000,(name,retired)
    return dict(frames=frames,clocks=clocks,reads=reads,spec=spec,auth=auth,future=future,delivered=delivered,wrams=wrams,retired=retired)
ref=witness('ordinary')
report={}
for name in ('ordinary','runahead','split','before','after'):
    w=ref if name=='ordinary' else witness(name)
    report[name]=dict(authoritative_pairs=len(w['auth'])//4,speculative_pairs=len(w['future'])//4,
      delivered_pairs=len(w['delivered'])//4,native_retired=w['retired'],speculative_calls=len(w['spec']),
      authoritative_equal=w['auth']==ref['auth'],delivered_equal=w['delivered']==ref['delivered'],
      read_schedule_equal=w['reads']==ref['reads'],clock_equal=w['clocks']==ref['clocks'],wram_equal=w['wrams']==ref['wrams'],
      hashes={k:hashlib.sha256(w[k]).hexdigest() for k in ('auth','future','delivered')})
(p/'host-delivery-review.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
assert hashlib.sha256(ref['auth']).hexdigest()=="cb11a0976f0cbc14d763cf2d1da3f0707455da09f90ce5f90afaa5d7d2c929a5"
for name in ('runahead','split','before','after'):
    w=witness(name)
    assert len(w['future'])==67524
    assert hashlib.sha256(w['future']).hexdigest()=="3262be2468bd0f5a8e5844144d5fac6722b353f100bcbb5b5c7dad7b7e248d61"
    assert w['auth']==ref['auth'] and w['clocks']==ref['clocks'] and w['wrams']==ref['wrams'],name
    assert w['delivered']==ref['delivered'] and w['reads']==ref['reads'],name
print("HOST_DELIVERY: exact mixer output across identical native production, callback partitions and rollback edges")
PY
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
