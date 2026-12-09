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
          fprintf(stderr,"TIMELINE_SAVE_OK\n");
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
cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
cp "$TMP/baldosa/build/UniracersSNESRecomp" "$TMP/baldosa/build/UniracersSNESRecomp-control"
GAME="$TMP/baldosa/src/game_rtl.c"
cp "$GAME" "$TMP/game.beam"
for extension in pc full; do
  python3 - "$TMP/game.beam" "$GAME" "$extension" <<'PY'
from pathlib import Path
import sys
base,out,mode=sys.argv[1:]
s=Path(base).read_text()
s=s.replace('#include "beam_frame_driver.h"', '#include "beam_frame_driver.h"\n#include "common_rtl.h"\n#include "snes/saveload.h"')
# Experimental game extension, not a production format commitment.
extra=r'''
static void GameSavePosition(SaveLoadInfo *sli) {
    uint8_t bytes[5];
    if (snes_beam_frame_driver_exec_save(bytes,sizeof bytes)!=sizeof bytes) {
        RtlStateStreamFail(sli); return;
    }
    sli->func(sli,bytes,sizeof bytes);
    FULL_SAVE
}
static void GameLoadPosition(SaveLoadInfo *sli,uint32_t version) {
    (void)version;
    uint8_t bytes[5]={0};
    sli->func(sli,bytes,sizeof bytes);
    if (!snes_beam_frame_driver_exec_load(bytes,sizeof bytes)) {
        RtlStateStreamFail(sli); return;
    }
    FULL_LOAD
}
static void GamePositionLoaded(uint32_t version) {
    (void)version;
    FULL_APPLY
}
'''
extra=extra.replace('FULL_SAVE','RtlSaveExecutionState(sli);' if mode=='full' else '')
extra=extra.replace('FULL_LOAD','if (!RtlLoadExecutionState(sli)) RtlStateStreamFail(sli);' if mode=='full' else '')
extra=extra.replace('FULL_APPLY','RtlApplyExecutionState();' if mode=='full' else '')
a='const RtlGameInfo kGameInfo = {'
assert s.count(a)==1
s=s.replace(a,extra+'\n'+a)
a='    .session_reset = &GameSessionReset,'
assert s.count(a)==1
s=s.replace(a,a+'\n    .state_save_extra = &GameSavePosition,\n    .state_load_extra = &GameLoadPosition,\n    .on_state_loaded = &GamePositionLoaded,')
Path(out).write_text(s)
PY
  diff -u "$TMP/game.beam" "$GAME" > "$OUT/persistent-$extension.patch" || test "$?" -eq 1
  cmake --build "$TMP/baldosa/build" --target UniracersSNESRecomp -j3
  cp "$TMP/baldosa/build/UniracersSNESRecomp" "$TMP/baldosa/build/UniracersSNESRecomp-$extension"
done
) > "$OUT/build.log" 2>&1
NATIVE="$TMP/baldosa/build/UniracersSNESRecomp"
CONTROL="$TMP/baldosa/build/UniracersSNESRecomp-control"
BEAM="$TMP/baldosa/build/UniracersSNESRecomp-pc"
printf '[Sound]\nEnableAudio = 0\n' > "$TMP/config.ini"
printf 'wait 720\nquit\n' > "$TMP/long.script"
printf 'wait 60\nquit\n' > "$TMP/short.script"
printf 'wait 600\nreset\nwait 180\ndump reset180\nquit\n' > "$TMP/reset.script"
printf 'wait 180\ndump reset180\nquit\n' > "$TMP/fresh.script"
run() {
  local name="$1" bin="$2" mode="$3" script="$4"
  shift 4
  mkdir -p "$TMP/$name" "$OUT/$name"
  local rc=0
  (cd "$TMP/$name"; env SDL_AUDIODRIVER=dummy SNESRECOMP_RUNAHEAD=0 SNESRECOMP_FRAMEDUMP_PIXELS=0 SNESRECOMP_DUMP_DIR="$OUT/$name" UR_TIMELINE_MODE="$mode" UR_TIMELINE_DIR="$OUT/$name" UR_SAVE_FILE="$TMP/$side.rtls" timeout 180s xvfb-run -a "$bin" --no-launcher --config "$TMP/config.ini" --script "$script" "$@" "$ROM") > "$OUT/$name/host.log" 2>&1 || rc=$?
  printf '%s\n' "$rc" > "$OUT/$name/exit.txt"
}
for side in control beam combined; do
  bin="$CONTROL"; if [ "$side" = beam ]; then bin="$BEAM"; elif [ "$side" = combined ]; then bin="$NATIVE"; fi
  run "$side-ordinary" "$bin" ordinary "$TMP/long.script"
  test -s "$TMP/$side.rtls"
  sha256sum "$TMP/$side.rtls" >> "$OUT/savestate.sha256"
  run "$side-rewind" "$bin" rewind "$TMP/long.script"
  run "$side-load" "$bin" load "$TMP/long.script"
  cp "$TMP/$side.rtls" "$TMP/$side.resume"
  run "$side-cold" "$bin" cold "$TMP/short.script" --resume-state "$TMP/$side.resume"
  if [ "$side" = control ]; then
    run "$side-reset" "$bin" reset "$TMP/reset.script"
    run "$side-fresh" "$bin" fresh "$TMP/fresh.script"
  fi
done
python3 - "$OUT" <<'PY'
from pathlib import Path
import json,sys,hashlib
p=Path(sys.argv[1]); report={}
def cmp(a,b):
    if not a.exists() or not b.exists(): return {'missing':[str(x.relative_to(p)) for x in (a,b) if not x.exists()]}
    x,y=a.read_bytes(),b.read_bytes()
    assert len(x)==len(y)==131072
    return dict(differing=sum(i!=j for i,j in zip(x,y)),sha256=[hashlib.sha256(z).hexdigest() for z in (x,y)])
for side in ('control','beam','combined'):
    base=p/(side+'-ordinary')
    row={}
    for mode in ('rewind','load','cold','ordinary')+ (('reset','fresh') if side=='control' else ()):
        d=p/(side+'-'+mode); log=(d/'host.log').read_text()
        row[mode]={'exit':int((d/'exit.txt').read_text()),'brk_count':log.count('[brk]'),'commit':'TIMELINE_COMMIT_OK' in log,'resume':'resume state loaded' in log}
        if mode in ('rewind','load'):
            row[mode]['restored']=cmp(base/'f600.wram.bin',d/'restored.wram.bin')
            row[mode]['replay']=cmp(base/'f660.wram.bin',d/'f720.wram.bin')
        if mode=='cold': row[mode]['replay']=cmp(base/'f660.wram.bin',d/'f060.wram.bin')
    if side=='control':
        row['reset_vs_fresh']=cmp(p/(side+'-reset')/'reset180.wram.bin',p/(side+'-fresh')/'reset180.wram.bin')
    report[side]=row
for side in report:
    for mode in ('ordinary','rewind','load','cold'):
        log=(p/(side+'-'+mode)/'host.log').read_text().splitlines()
        entries=[x for x in log if x.startswith('IRQW enter ')]
        exits=[x for x in log if x.startswith('IRQW exit ')]
        def fields(x): return dict(y.split('=') for y in x.split()[2:])
        es=[fields(x) for x in entries]
        report[side][mode]['interrupts']={'entries':len(entries),'exits':len(exits),
           'nmi':sum(x['nmi']=='1' for x in es),'irq':sum(x['nmi']=='0' for x in es),
           'after_deadline':sum(int(x['cpu'])>=int(x['deadline']) for x in es)}
(p/'timeline-comparison.json').write_text(json.dumps(report,indent=2))
# This is a causal experiment, not a claim of qualification. Retain negatives.
assert all(report[s]['ordinary']['exit']==0 for s in report)
assert all(report[s]['rewind']['commit'] and report[s]['load']['commit'] and report[s]['cold']['resume'] for s in report)
PY
sha256sum "$NATIVE" "$CONTROL" "$BEAM" > "$OUT/binaries.sha256"
test "$(du -sb "$OUT" | cut -f1)" -lt 62914560
