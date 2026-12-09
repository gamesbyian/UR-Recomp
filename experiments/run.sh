#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
ROM="$GITHUB_WORKSPACE/reference/roms/retail/Uniracers_USA.sfc"
python3 tools/verify_rom.py "$ROM" > "$OUT/rom-identity.txt"
python3 tests/unit/test_baldosa_beam_execution_state_patch.py > "$OUT/unit.log" 2>&1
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
python3 tools/baldosa_apu_rollback_clock_patch.py "$SRC"
# Test-only host hook exercises production rewind commit and file load, not rollback.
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
        if (frameCtr == 600) tag = "f600";
        if (frameCtr == 660) tag = "f660";
        if (frameCtr == 720) tag = "f720";
        if (frameCtr == 60) tag = "f060";
        if (tag) {
          char path[2048];
          snprintf(path,sizeof(path),"%s/%s.wram.bin",dir,tag);
          FILE *f=fopen(path,"wb");
          if (!f || fwrite(g_ram,1,0x20000,f)!=0x20000 || fclose(f)) exit(91);
        }
        if (frameCtr == 600 && !strcmp(mode,"ordinary") && getenv("UR_SAVE_FILE")) {
          if (!RtlSaveSnapshot(getenv("UR_SAVE_FILE"))) exit(92);
          fprintf(stderr,"TIMELINE_SAVE_OK guest_size=%zu\n",RtlSnapshotGuestSize(NULL));
        }
        if (frameCtr == 660 && !strcmp(mode,"reject")) {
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
        if (frameCtr == 660 && (!strcmp(mode,"rewind") || !strcmp(mode,"load"))) {
          uint64_t before=RtlStateGeneration();
          if (!strcmp(mode,"rewind")) {
            if (!snes_rewind_open()) exit(93);
            for (int i=0;i<10;i++) snes_rewind_step(-1);
            if (snes_rewind_selected_seconds() < 0.99f) exit(94);
            snes_rewind_commit();
          } else if (!RtlLoadSnapshot(getenv("UR_SAVE_FILE"))) exit(95);
          if (before==RtlStateGeneration()) exit(96);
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
        ((!strcmp(witness_mode,"ordinary") && frameCtr>=600 && frameCtr<660) ||
         ((!strcmp(witness_mode,"rewind") || !strcmp(witness_mode,"load")) && frameCtr>=660 && frameCtr<720) ||
         (!strcmp(witness_mode,"cold") && frameCtr<60));
    if (witness_pcm_window) FidelityPcmBegin(witness_dir);
    g_audio_producer_active = paced_realtime && g_audio_device != 0;''')
p.write_text(s.replace(a,b))
PY
# Test-only tap at the actual DSP producer, before the output ring can drop
# samples. Audio stays disabled so no asynchronous host consumer runs.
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
cmake -S "$TMP/baldosa" -B "$TMP/baldosa/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DSNESRECOMP_SDL_BACKEND=SDL2 -DSNESRECOMP_SDL3_FETCH=OFF -DRECOMP_UI_SDL3=OFF
python3 tools/baldosa_beam_execution_state_patch.py --game "$TMP/baldosa"
python3 - "$TMP/baldosa/snesrecomp/runner/src/beam_frame_driver.c" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text()
a='  cpu_push_interrupt_frame_at(&g_cpu, s_resume_pc);'
b='''  fprintf(stderr,"IRQW enter nmi=%d irq=%d pc=%06x vector=%06x sp=%04x cpu=%llu deadline=%llu\\n",
          g_snes->inNmi,g_snes->inIrq,(unsigned)s_resume_pc,(unsigned)vector,(unsigned)g_cpu.S,
          (unsigned long long)g_cpu.master_cycles,(unsigned long long)deadline);
  cpu_push_interrupt_frame_at(&g_cpu, s_resume_pc);'''
assert s.count(a)==1
s=s.replace('#include <stddef.h>', '#include <stddef.h>\n#include <stdio.h>').replace(a,b)
a='  update_resume_pc();\n}'
b='''  update_resume_pc();
  fprintf(stderr,"IRQW exit pc=%06x sp=%04x cpu=%llu\\n",(unsigned)s_resume_pc,
          (unsigned)g_cpu.S,(unsigned long long)g_cpu.master_cycles);
}'''
assert s.count(a)==1
p.write_text(s.replace(a,b))
PY
# Versioned title guard; use existing framework preflight before mutating guest.
python3 - "$TMP/baldosa" <<'PY'
from pathlib import Path
import sys
root=Path(sys.argv[1]); c=root/'snesrecomp/runner/src/common_rtl.c'; h=root/'snesrecomp/runner/src/common_rtl.h'; game=root/'src/game_rtl.c'
def once(s,a,b):
    if s.count(a)!=1: raise ValueError(a)
    return s.replace(a,b,1)
p=c.read_text()
p=once(p,'static RtlRollbackResidue s_loaded_execution;',r'''/* Title-specific persistent clock; shared RTLS and rollback APIs stay unchanged. */
static RtlApuFrameClock s_title_clock;
void RtlSaveTitleClock(SaveLoadInfo *sli) {
  RtlApuFrameClock c=g_apu_frame_clock;
  sli->func(sli,&c,sizeof(c));
}
void RtlLoadTitleClock(SaveLoadInfo *sli) {
  sli->func(sli,&s_title_clock,sizeof(s_title_clock));
}
void RtlApplyTitleClock(void) {
  /* Experiment-only negative control, deliberately omit restoration. */
  if (!getenv("UR_CLOCK_NEGATIVE")) g_apu_frame_clock=s_title_clock;
}
void RtlWitnessTitleClock(unsigned frame) {
  fprintf(stderr,"CLOCKW %u %llu %llu %llu %llu\n",frame,
    (unsigned long long)g_apu_frame_clock.start_master,
    (unsigned long long)g_apu_frame_clock.start_guest,
    (unsigned long long)g_apu_frame_clock.next_guest,
    (unsigned long long)g_apu_frame_clock.last_duration);
}
/* Title preflight for matching v6 execution payload. UR has no CX4. */
bool RtlExecutionStatePreflightNoCx4(const void *data, size_t size) {
  if (!data || !g_snes || !g_snes->cart || g_snes->cart->cx4 ||
      size != sizeof(uint32) + sizeof(RtlRollbackResidue) + sizeof(RtlApuFrameClock)) return false;
  uint32 n;
  RtlRollbackResidue r;
  memcpy(&n,data,sizeof(n));
  memcpy(&r,(const uint8 *)data+sizeof(n),sizeof(r));
  if (n!=sizeof(r) || r.magic!=RTL_RB_RESIDUE_MAGIC ||
      r.version!=RTL_RB_RESIDUE_VERSION || r.cpu.ram!=NULL ||
      r.apu_frame_time_valid>1 || r.memsel>1 || r.interp_apu_driving>1)
    return false;
  const CpuState *cpu=&r.cpu;
  if (cpu->m_flag>1 || cpu->x_flag>1 || cpu->emulation>1 ||
      cpu->_flag_N>1 || cpu->_flag_V>1 || cpu->_flag_Z>1 ||
      cpu->_flag_C>1 || cpu->_flag_I>1 || cpu->_flag_D>1 ||
      (cpu->host_return_valid!=0 && cpu->host_return_valid!=2 &&
       cpu->host_return_valid!=3)) return false;
  const ApuPortSched *q=&r.apu_port;
  const unsigned char *repr=(const unsigned char *)&q->timeValid;
  _Static_assert(sizeof(bool)==1, "guard requires one-byte bool");
  if (*repr>1) return false;
  uint32 count=q->qTail-q->qHead;
  if (count>APU_PORT_QUEUE_LEN || (count && !q->timeValid)) return false;
  if (q->timeValid && (q->guestAnchor>q->lastGuest ||
                       q->targetAnchor>q->lastTarget)) return false;
  uint64_t last=0;
  for (uint32 i=0;i<count;i++) {
    const ApuPortWrite *w=&q->queue[(q->qHead+i)&(APU_PORT_QUEUE_LEN-1)];
    if (w->port>3 || (i && w->target_cycle<last)) return false;
    last=w->target_cycle;
  }
  if (count && last!=q->lastTarget) return false;
  RtlApuFrameClock clock;
  memcpy(&clock,(const uint8 *)data+sizeof(n)+sizeof(r),sizeof(clock));
  return clock.start_guest<=clock.next_guest &&
      clock.last_duration==clock.next_guest-clock.start_guest &&
      clock.next_guest<=UINT64_MAX/2;
}
static RtlRollbackResidue s_loaded_execution;''')
p=once(p,'  r.cpu.ram = NULL; /* Never persist a process address. */',r'''  r.cpu.ram = NULL; /* Never persist a process address. */
  static bool reported=false;
  if (!reported) {
    reported=true;
    fprintf(stderr,"GUARD_LAYOUT head=%zu tail=%zu valid=%zu last=%zu queue=%zu stride=%zu target=%zu port=%zu cpu_m=%zu cpu_hrv=%zu\\n",
      offsetof(RtlRollbackResidue,apu_port)+offsetof(ApuPortSched,qHead),
      offsetof(RtlRollbackResidue,apu_port)+offsetof(ApuPortSched,qTail),
      offsetof(RtlRollbackResidue,apu_port)+offsetof(ApuPortSched,timeValid),
      offsetof(RtlRollbackResidue,apu_port)+offsetof(ApuPortSched,lastTarget),
      offsetof(RtlRollbackResidue,apu_port)+offsetof(ApuPortSched,queue),
      sizeof(ApuPortWrite),offsetof(ApuPortWrite,target_cycle),offsetof(ApuPortWrite,port),
      offsetof(RtlRollbackResidue,cpu)+offsetof(CpuState,m_flag),
      offsetof(RtlRollbackResidue,cpu)+offsetof(CpuState,host_return_valid));
  }''')
q=once(h.read_text(),'bool RtlLoadExecutionState(struct SaveLoadInfo *sli);','bool RtlLoadExecutionState(struct SaveLoadInfo *sli);\nbool RtlExecutionStatePreflightNoCx4(const void *data, size_t size);\nvoid RtlSaveTitleClock(struct SaveLoadInfo *sli);\nvoid RtlLoadTitleClock(struct SaveLoadInfo *sli);\nvoid RtlApplyTitleClock(void);\nvoid RtlWitnessTitleClock(unsigned frame);')
g=once(game.read_text(),'#include "beam_frame_driver.h"','#include "beam_frame_driver.h"\n#include "common_rtl.h"\n#include "snes/saveload.h"\n#include "cpu_state.h"\n#include <string.h>')
g=once(g,'const RtlGameInfo kGameInfo = {',r'''/* Guard identity distinguishes this exact native execution ABI from legacy
 * RTLS, which lacks the information required to resume safely. */
static const char *GameSnapshotIdentity(void) { return "ur-usa-native-exec-v2"; }
static bool GameSnapshotPreflight(const void *data, size_t size) {
    uint32_t version, stored_version;
    size_t guest=RtlSnapshotGuestSize(&version);
    if (!data || guest<8 || guest>size || size-guest<5) return false;
    const uint8_t *p=data;
    memcpy(&stored_version,p+4,sizeof stored_version);
    if (stored_version!=version) return false;
    const uint8_t *b=p+guest;
    uint32_t pc=(uint32_t)b[1] | ((uint32_t)b[2]<<8) | ((uint32_t)b[3]<<16);
    if (b[0]!=1 || b[4]>1 || (!pc && b[4]) ||
        (pc && !cpu_pc24_resumable(pc))) return false;
    return RtlExecutionStatePreflightNoCx4(b+5,size-guest-5);
}
static void GameSavePosition(SaveLoadInfo *sli) {
    uint8_t bytes[5];
    if (snes_beam_frame_driver_exec_save(bytes,sizeof bytes)!=sizeof bytes) {
        RtlStateStreamFail(sli); return;
    }
    sli->func(sli,bytes,sizeof bytes);
    RtlSaveExecutionState(sli);
    RtlSaveTitleClock(sli);
}
static void GameLoadPosition(SaveLoadInfo *sli,uint32_t version) {
    (void)version;
    uint8_t bytes[5]={0};
    sli->func(sli,bytes,sizeof bytes);
    if (!snes_beam_frame_driver_exec_load(bytes,sizeof bytes) ||
        !RtlLoadExecutionState(sli)) { RtlStateStreamFail(sli); return; }
    RtlLoadTitleClock(sli);
}
static void GamePositionLoaded(uint32_t version) {
    (void)version;
    RtlApplyExecutionState();
    RtlApplyTitleClock();
}
const RtlGameInfo kGameInfo = {''')
g=once(g,'    .session_reset = &GameSessionReset,','''    .session_reset = &GameSessionReset,
    .snapshot_guard_identity = &GameSnapshotIdentity,
    .snapshot_preflight = &GameSnapshotPreflight,
    .state_save_extra = &GameSavePosition,
    .state_load_extra = &GameLoadPosition,
    .on_state_loaded = &GamePositionLoaded,''')
for path,contents in ((c,p),(h,q),(game,g)): path.write_text(contents)
PY
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
) > "$OUT/build.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
printf '[Sound]\nEnableAudio = 0\n' > "$TMP/config.ini"
printf 'wait 720\nquit\n' > "$TMP/long.script"
printf 'wait 60\nquit\n' > "$TMP/short.script"
run() {
  local name="$1" mode="$2" script="$3"
  shift 3
  mkdir -p "$TMP/$name" "$OUT/$name"
  local rc=0
  (cd "$TMP/$name"; env SDL_AUDIODRIVER=dummy SNESRECOMP_RUNAHEAD="${UR_TEST_RUNAHEAD:-0}" SNESRECOMP_FRAMEDUMP_PIXELS=0 SNESRECOMP_DUMP_DIR="$OUT/$name" UR_TIMELINE_MODE="$mode" UR_TIMELINE_DIR="$OUT/$name" UR_SAVE_FILE="$TMP/guarded.rtls" timeout 180s xvfb-run -a "$NATIVE" --no-launcher --config "$TMP/config.ini" --script "$script" "$@" "$ROM") > "$OUT/$name/host.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" > "$OUT/$name/exit.txt"
}
run ordinary ordinary "$TMP/long.script"
test -s "$TMP/guarded.rtls"
sha256sum "$TMP/guarded.rtls" > "$OUT/savestate.sha256"
UR_TEST_RUNAHEAD=1 run runahead runahead "$TMP/long.script"
run rewind rewind "$TMP/long.script"
run load load "$TMP/long.script"
UR_CLOCK_NEGATIVE=1 run load-negative load "$TMP/long.script"
# The actual host consumes successful --resume-state files. Preserve the
# source fixture for the malformed cases and explicitly verify consumption.
cp "$TMP/guarded.rtls" "$TMP/cold-resume.rtls"
run cold cold "$TMP/short.script" --resume-state "$TMP/cold-resume.rtls"
test ! -e "$TMP/cold-resume.rtls"
cp "$TMP/guarded.rtls" "$TMP/cold-negative.rtls"
UR_CLOCK_NEGATIVE=1 run cold-negative cold "$TMP/short.script" --resume-state "$TMP/cold-negative.rtls"
test -s "$TMP/guarded.rtls"
# Construct negatives without retaining or distributing any savestate.
python3 - "$TMP" "$OUT" <<'PY'
from pathlib import Path
import sys,re,struct,zlib
p=Path(sys.argv[1]); out=Path(sys.argv[2]); data=(p/'guarded.rtls').read_bytes()
assert data[:8]==b'RSGUARD\x01'
assert zlib.crc32(data[:-4])==struct.unpack('<I',data[-4:])[0]
guest=int(re.search(r'TIMELINE_SAVE_OK guest_size=(\d+)',(out/'ordinary/host.log').read_text())[1])
assert guest>8 and guest+5<len(data)-52
payload=data[48:-4]
(p/'legacy.rtls').write_bytes(payload[:guest])
(p/'truncated.rtls').write_bytes(data[:-1])
def guarded(payload,identity=data[16:48]):
    b=data[:8]+struct.pack('<Q',len(payload))+identity+payload
    return b+struct.pack('<I',zlib.crc32(b))
for name,off,val in [('beam-version',guest,2),('wai',guest+4,3),('residue-size',guest+5,0),('residue-magic',guest+9,0),('residue-version',guest+13,0)]:
    b=bytearray(payload); assert b[off]!=val; b[off]=val
    (p/(name+'.rtls')).write_bytes(guarded(b))
layout={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',re.search(r'GUARD_LAYOUT (.*)',(out/'ordinary/host.log').read_text())[1])}
base=guest+9
def field(b,k,fmt,value):
    struct.pack_into(fmt,b,base+layout[k],value)
def event(b,i,target,port):
    pos=base+layout['queue']+i*layout['stride']
    struct.pack_into('<Q',b,pos+layout['target'],target)
    b[pos+layout['port']]=port
def write(name,b):
    (p/(name+'.rtls')).write_bytes(guarded(b))
b=bytearray(payload);field(b,'valid','<B',2);write('queue-bool',b)
b=bytearray(payload);field(b,'head','<I',0xfffffffe);field(b,'tail','<I',1023);write('queue-overfull',b)
b=bytearray(payload);field(b,'head','<I',0);field(b,'tail','<I',1);field(b,'valid','<B',1);field(b,'last','<Q',2**50);event(b,0,2**50,4);write('queue-port',b)
b=bytearray(payload);field(b,'head','<I',0);field(b,'tail','<I',2);field(b,'valid','<B',1);field(b,'last','<Q',2**50);event(b,0,2**50+1,0);event(b,1,2**50,1);write('queue-order',b)
(p/'extra.rtls').write_bytes(guarded(payload+b'X'))
(p/'missing.rtls').write_bytes(guarded(payload[:guest]))
(p/'foreign.rtls').write_bytes(guarded(payload,b'foreign'+bytes(25)))
b=bytearray(data); b[100]^=1; (p/'crc.rtls').write_bytes(b)
b=bytearray(payload);struct.pack_into('<Q',b,len(b)-24,2**63);write('clock-order',b)
b=bytearray(payload);struct.pack_into('<Q',b,len(b)-8,2**63);write('clock-duration',b)
for name,pc,wai in [('pc-mmio',0x002100,0),('pc-vector',0x80ffe0,0),('pc-zero-wai',0,1)]:
    b=bytearray(payload);b[guest+1:guest+4]=pc.to_bytes(3,'little');b[guest+4]=wai;write(name,b)
b=bytearray(payload);field(b,'cpu_m','<B',2);write('cpu-mirror',b)
b=bytearray(payload);field(b,'cpu_hrv','<B',1);write('cpu-return',b)
PY
for bad in clock-order clock-duration; do
  UR_BAD_FILE="$TMP/$bad.rtls" run "reject-$bad" reject "$TMP/long.script"
done
for bad in queue-bool queue-overfull pc-mmio pc-vector pc-zero-wai cpu-mirror cpu-return legacy; do
  UR_BAD_FILE="$TMP/$bad.rtls" run "reject-$bad" reject "$TMP/long.script"
done
python3 - "$OUT" <<'PY'
from pathlib import Path
import sys,json,hashlib,re
p=Path(sys.argv[1]); r={}
def cmp(a,b):
    x,y=a.read_bytes(),b.read_bytes()
    assert len(x)==len(y)==131072
    return {'differing':sum(i!=j for i,j in zip(x,y)),'sha256':[hashlib.sha256(z).hexdigest() for z in (x,y)]}
for d in sorted(p.iterdir()):
    if not d.is_dir():continue
    log=(d/'host.log').read_text(); name=d.name
    entries=[dict(y.split('=') for y in x.split()[2:]) for x in log.splitlines() if x.startswith('IRQW enter ')]
    exits=[dict(y.split('=') for y in x.split()[2:]) for x in log.splitlines() if x.startswith('IRQW exit ')]
    x={'exit':int((d/'exit.txt').read_text()),'brk':log.count('[brk]'),'commit':'TIMELINE_COMMIT_OK' in log,'resume':'resume state loaded' in log,'reject_unchanged':'TIMELINE_REJECT_UNCHANGED' in log,'entries':len(entries),'exits':len(exits),'nmi':sum(e['nmi']=='1' for e in entries),'irq':sum(e['nmi']=='0' for e in entries),'late_exit':sum(int(b['cpu'])>int(a['deadline']) for a,b in zip(entries,exits)),'pc_sp_mismatch':sum((a['pc'],a['sp'])!=(b['pc'],b['sp']) for a,b in zip(entries,exits))}
    if name in ('rewind','load'):
        x['restored']=cmp(p/'ordinary/f600.wram.bin',d/'restored.wram.bin')
        x['replay']=cmp(p/'ordinary/f660.wram.bin',d/'f720.wram.bin')
    if name=='cold': x['replay']=cmp(p/'ordinary/f660.wram.bin',d/'f060.wram.bin')
    if name.startswith('reject-'): x['continued']=cmp(p/'ordinary/f720.wram.bin',d/'f720.wram.bin')
    if name=='runahead': x['frames']=[cmp(p/'ordinary'/f,d/f) for f in ('f060.wram.bin','f600.wram.bin','f660.wram.bin','f720.wram.bin')]
    r[name]=x
(p/'guarded-comparison.json').write_text(json.dumps(r,indent=2))
assert all(x['exit']==x['brk']==x['late_exit']==x['pc_sp_mismatch']==0 and x['entries']==x['exits'] for x in r.values())
assert all(r[n]['commit'] and r[n]['restored']['differing']==r[n]['replay']['differing']==0 for n in ('rewind','load'))
assert r['cold']['resume'] and r['cold']['replay']['differing']==0
assert len([n for n in r if n.startswith('reject-')])==10
assert all(x['differing']==0 for x in r['runahead']['frames'])
assert all(x['reject_unchanged'] and x['continued']['differing']==0 for n,x in r.items() if n.startswith('reject-'))
PY
python3 - "$OUT" <<'PY'
from pathlib import Path
import sys,re,json,hashlib
p=Path(sys.argv[1])
def witness(name,lo,hi):
    d=p/name;log=(d/'host.log').read_text()
    clocks=[tuple(map(int,m.groups()[1:])) for m in re.finditer(r'^CLOCKW (\d+) (\d+) (\d+) (\d+) (\d+)$',log,re.M) if lo<=int(m[1])<=hi]
    frames=[(int(m[1]),int(m[2])) for m in re.finditer(r'^PCMW (\d+) (\d+)$',log,re.M)]
    assert [f for f,n in frames]==list(range(lo,hi+1)), (name,frames)
    counts=[n for f,n in frames]
    pcm=(d/'produced.pcm').read_bytes()
    assert len(clocks)==len(counts)==60 and len(pcm)==4*sum(counts), (name,len(clocks),len(counts),len(pcm),counts)
    if not name.endswith('-negative'):
        assert all(450<=n<=650 for n in counts) and any(pcm), (name,counts)
    return clocks,counts,pcm
ref=witness('ordinary',601,660)
report={}
for name,lo,hi in [('load',661,720),('rewind',661,720),('cold',1,60),('load-negative',661,720),('cold-negative',1,60)]:
    c,n,pcm=witness(name,lo,hi)
    report[name]={'nonzero_samples':sum(pcm[i:i+2]!=b'\x00\x00' for i in range(0,len(pcm),2)),'clock_equal':c==ref[0],'count_equal':n==ref[1],'pcm_equal':pcm==ref[2],'bytes':len(pcm),'sha256':hashlib.sha256(pcm).hexdigest(),'reference_sha256':hashlib.sha256(ref[2]).hexdigest(),'first_clock':c[0],'reference_first_clock':ref[0][0]}
(p/'clock-pcm-comparison.json').write_text(json.dumps(report,indent=2))
assert any(ref[2]), 'silent reference cannot establish audible continuity'
assert all(report[n]['clock_equal'] and report[n]['count_equal'] and report[n]['pcm_equal'] for n in ('load','rewind','cold'))
assert all(not report[n]['clock_equal'] and not report[n]['pcm_equal'] for n in ('load-negative','cold-negative'))
PY
sha256sum "$NATIVE" > "$OUT/binaries.sha256"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
