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
p.write_text(s.replace(a,b))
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
python3 tools/baldosa_apu_rollback_clock_patch.py "$SRC"
python3 tools/baldosa_persistent_execution_state_patch.py --game "$TMP/baldosa"
python3 - "$SRC" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text()
a='void RtlSaveExecutionState(SaveLoadInfo *sli) {'
b=r'''void RtlSaveExecutionState(SaveLoadInfo *sli) {
  static int reported_layout;
  if (!reported_layout++) {
    fprintf(stderr,"GUARD_LAYOUT head=%zu tail=%zu valid=%zu queue=%zu stride=%zu port=%zu target=%zu last=%zu boolsize=%zu\n",
      offsetof(RtlRollbackResidue,apu_port)+offsetof(ApuPortSched,qHead),
      offsetof(RtlRollbackResidue,apu_port)+offsetof(ApuPortSched,qTail),
      offsetof(RtlRollbackResidue,apu_port)+offsetof(ApuPortSched,timeValid),
      offsetof(RtlRollbackResidue,apu_port)+offsetof(ApuPortSched,queue),
      sizeof(ApuPortWrite),offsetof(ApuPortWrite,port),offsetof(ApuPortWrite,target_cycle),
      offsetof(RtlRollbackResidue,apu_port)+offsetof(ApuPortSched,lastTarget),sizeof(bool));
  }'''
assert s.count(a)==1
p.write_text(s.replace(a,b))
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
  (cd "$TMP/$name"; env SDL_AUDIODRIVER=dummy SNESRECOMP_RUNAHEAD="${AHEAD:-0}" SNESRECOMP_DSPOUT="$OUT/$name/dsp.pcm" SNESRECOMP_FRAMEDUMP_PIXELS=0 SNESRECOMP_DUMP_DIR="$OUT/$name" UR_TIMELINE_MODE="$mode" UR_TIMELINE_DIR="$OUT/$name" UR_SAVE_FILE="$TMP/guarded.rtls" timeout 180s xvfb-run -a "$NATIVE" --no-launcher --config "$TMP/config.ini" --script "$script" "$@" "$ROM") > "$OUT/$name/host.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" > "$OUT/$name/exit.txt"
}
run ordinary ordinary "$TMP/long.script"
AHEAD=1 run ahead ahead "$TMP/long.script"
test -s "$TMP/guarded.rtls"
sha256sum "$TMP/guarded.rtls" > "$OUT/savestate.sha256"
run rewind rewind "$TMP/long.script"
run load load "$TMP/long.script"
# The actual host consumes successful --resume-state files. Preserve the
# source fixture for the malformed cases and explicitly verify consumption.
cp "$TMP/guarded.rtls" "$TMP/cold-resume.rtls"
run cold cold "$TMP/short.script" --resume-state "$TMP/cold-resume.rtls"
test ! -e "$TMP/cold-resume.rtls"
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
layout=dict((k,int(v)) for k,v in re.findall(r'(\w+)=(\d+)',re.search(r'GUARD_LAYOUT (.*)',(out/'ordinary/host.log').read_text())[1]))
assert set(layout)=={'head','tail','valid','queue','stride','port','target','last','boolsize'} and layout['boolsize']==1
(p/'legacy.rtls').write_bytes(payload[:guest])
(p/'truncated.rtls').write_bytes(data[:-1])
def guarded(payload,identity=data[16:48]):
    b=data[:8]+struct.pack('<Q',len(payload))+identity+payload
    return b+struct.pack('<I',zlib.crc32(b))
for name,off,val in [('beam-version',guest,2),('wai',guest+4,3),('residue-size',guest+5,0),('residue-magic',guest+9,0),('residue-version',guest+13,0)]:
    b=bytearray(payload); assert b[off]!=val; b[off]=val
    (p/(name+'.rtls')).write_bytes(guarded(b))
base=guest+9
def put(b,key,fmt,value):
    struct.pack_into(fmt,b,base+layout[key],value)
def queue_case():
    b=bytearray(payload)
    put(b,'head','<I',0); put(b,'tail','<I',2)
    put(b,'valid','B',1); put(b,'last','<Q',200)
    for i,t in enumerate([100,200]):
        pos=base+layout['queue']+layout['stride']*i
        struct.pack_into('<Q',b,pos+layout['target'],t)
        b[pos+layout['port']]=0
    return b
for name in ('queue-depth','queue-port','queue-order','queue-last','queue-bool'):
    b=queue_case()
    if name=='queue-depth': put(b,'tail','<I',1025)
    if name=='queue-port': b[base+layout['queue']+layout['port']]=4
    if name=='queue-order': struct.pack_into('<Q',b,base+layout['queue']+layout['target'],201)
    if name=='queue-last': put(b,'last','<Q',201)
    if name=='queue-bool': put(b,'valid','B',2)
    (p/(name+'.rtls')).write_bytes(guarded(b))
(p/'extra.rtls').write_bytes(guarded(payload+b'X'))
(p/'missing.rtls').write_bytes(guarded(payload[:guest]))
(p/'foreign.rtls').write_bytes(guarded(payload,b'foreign'+bytes(25)))
b=bytearray(data); b[100]^=1; (p/'crc.rtls').write_bytes(b)
PY
for bad in legacy truncated beam-version wai residue-size residue-magic residue-version extra missing foreign crc queue-depth queue-port queue-order queue-last queue-bool; do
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
    if name=='ahead': x['replay']=cmp(p/'ordinary/f720.wram.bin',d/'f720.wram.bin')
    if name=='cold': x['replay']=cmp(p/'ordinary/f660.wram.bin',d/'f060.wram.bin')
    if name.startswith('reject-'): x['continued']=cmp(p/'ordinary/f720.wram.bin',d/'f720.wram.bin')
    r[name]=x
(p/'guarded-comparison.json').write_text(json.dumps(r,indent=2))
assert all(x['exit']==x['brk']==x['late_exit']==x['pc_sp_mismatch']==0 and x['entries']==x['exits'] for x in r.values())
assert all(r[n]['commit'] and r[n]['restored']['differing']==r[n]['replay']['differing']==0 for n in ('rewind','load'))
assert r['ahead']['replay']['differing']==0
assert 'rollback load FAILED' not in (p/'ahead/host.log').read_text()
assert r['cold']['resume'] and r['cold']['replay']['differing']==0
assert len([n for n in r if n.startswith('reject-')])==16
assert all(x['reject_unchanged'] and x['continued']['differing']==0 for n,x in r.items() if n.startswith('reject-'))
PY
find "$OUT" -path "*/reject-*/dsp.pcm" -delete
sha256sum "$NATIVE" > "$OUT/binaries.sha256"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
