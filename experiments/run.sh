#!/usr/bin/env bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git init -q "$work/snesrecomp"
git -C "$work/snesrecomp" remote add origin https://github.com/baldosa/snesrecomp.git
git -C "$work/snesrecomp" fetch --depth=1 origin 075fbe4c8e0d97b0013be541795c39cb644a9709
git -C "$work/snesrecomp" checkout -q --detach FETCH_HEAD
test "$(git -C "$work/snesrecomp" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
python3 - "$work/snesrecomp/runner/src/snes" "$UR_EXPERIMENT_OUTPUT_DIR" <<'PY'
import hashlib, json, os, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, "tools")
import baldosa_dsp_signed_mix_patch as p
native=Path(sys.argv[1]).resolve()
out=Path(sys.argv[2])
ref=Path("third_party/src/snes9x-libretro/apu/bapu/dsp/SPC_DSP.cpp").read_bytes().replace(b"\r\n",b"\n").decode()
assert p.git_blob(ref.encode())=="495f4a6dce5c30fbbfd44e22d597df9b6704e702"
src=(native/"dsp.c").read_bytes().replace(b"\r\n",b"\n").decode()
old=p.patch_kon_output(p.patch_endx(p.patch(src)))
new=p.once(old,"} else if(dsp->channel[ch].keyOn) {","}\n    if(dsp->channel[ch].keyOn) {")
v3c=ref.split("inline VOICE_CLOCK( V3c )",1)[1].split("inline void SPC_DSP::voice_output",1)[0]
poll=v3c[v3c.index("if ( m.every_other_sample )"):v3c.index("// Run envelope for next sample")].strip()
assert poll.count("v->kon_delay = 5;")==1 and poll.count("v->env_mode = env_release;")==1
oracle=r'''
#include <stdio.h>
enum {env_release=4,env_attack=0,env_sustain=2};
struct {int every_other_sample,t_koff,kon;} m;
struct voice {int vbit,kon_delay,env_mode;};
static void source_poll(struct voice *v) {
'''+poll+r'''
}
int main(void) {
 for(int ch=0;ch<8;ch++) for(int poll=0;poll<2;poll++)
 for(int kon=0;kon<2;kon++) for(int koff=0;koff<2;koff++) {
  struct voice v={1<<ch,0,env_sustain};
  m.every_other_sample=poll; m.kon=kon?v.vbit:0; m.t_koff=koff?v.vbit:0;
  source_poll(&v);
  printf("%d %d %d %d %d %d\n",ch,poll,kon,koff,v.kon_delay==5,v.env_mode);
 }
}
'''
harness=r'''
#include <assert.h>
#include "dsp.c"
void audio_trace_on_reg_write(uint8_t a,uint8_t v){(void)a;(void)v;}
int main(void) {
 static uint8_t ram[65536];
 for(int ch=0;ch<8;ch++) for(int poll=0;poll<2;poll++)
 for(int kon=0;kon<2;kon++) for(int koff=0;koff<2;koff++) {
  Dsp d={0}; memset(ram,0,sizeof(ram)); d.apu_ram=ram; dsp_reset(&d); d.reset=false;
  d.channel[ch].adsrState=2; d.channel[ch].gain=1024;
  d.channel[ch].useGain=true; d.channel[ch].directGain=true; d.channel[ch].gainValue=2032;
  for(int i=0;i<19;i++) d.channel[ch].decodeBuffer[i]=4096;
  int bit=1<<ch, sample=dsp_getSample(&d,ch,0,0);
  assert(sample>0);
  dsp_write(&d,0x4c,kon?bit:0); dsp_write(&d,0x5c,koff?bit:0);
  d.evenCycle=poll; dsp_cycleChannel(&d,ch);
  int accepted=kon&&!d.channel[ch].keyOn;
  assert(d.ram[0x7c]==(accepted?(255^bit):255));
  assert(d.channel[ch].keyOff==koff);
  for(int i=0;i<19;i++) assert(d.channel[ch].decodeBuffer[i]==(accepted?0:4096));
  if(accepted) assert(d.channel[ch].sampleOut==((sample*1024)>>11));
  printf("%d %d %d %d %d %d\n",ch,poll,kon,koff,accepted,d.channel[ch].adsrState);
  if(poll && kon && koff) {
   d.evenCycle=false; dsp_cycleChannel(&d,ch);
   d.evenCycle=true; dsp_cycleChannel(&d,ch);
   assert(d.channel[ch].adsrState==4);
   dsp_write(&d,0x5c,0); dsp_cycleChannel(&d,ch);
   assert(!d.channel[ch].keyOn);
   assert(d.channel[ch].adsrState==(CANDIDATE?4:0));
  }
 }
}
'''
def run(name,h,source=None,candidate=False):
 with tempfile.TemporaryDirectory() as t:
  root=Path(t)
  if source is not None:(root/"dsp.c").write_text(source)
  (root/"test.c").write_text(h)
  exe=root/"test"
  subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections","-I",str(native),"-DCANDIDATE="+str(int(candidate)),str(root/"test.c"),"-Wl,--gc-sections","-o",str(exe)],check=True)
  result=subprocess.check_output([str(exe)],text=True)
  (out/(name+".txt")).write_text(result)
  return [tuple(map(int,l.split())) for l in result.splitlines()]
expected=run("reference_poll",oracle)
baseline=run("native_baseline",harness,old)
candidate=run("native_candidate",harness,new,True)
assert len(expected)==len(baseline)==len(candidate)==64
negative=[(a,b) for a,b in zip(expected,baseline) if a!=b]
residual=[(a,b) for a,b in zip(expected,candidate) if a!=b]
report={"source_sha":os.environ["UR_EXPERIMENT_SOURCE_SHA"],"reference_blob":p.git_blob(ref.encode()),"native_blob":p.git_blob(src.encode()),"baseline_sha256":hashlib.sha256(old.encode()).hexdigest(),"candidate_sha256":hashlib.sha256(new.encode()).hexdigest(),"controls":len(expected),"baseline_mismatches":negative,"candidate_mismatches":residual,"scope":"compiled exact reference polling block and complete native DSP translation unit; no full reference execution, BRR delay, PCM, gameplay or hardware claim"}
(out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
print(json.dumps(report,indent=2))
assert len(negative)==8 and all(a[1:4]==(1,1,1) for a,b in negative)
assert not residual
PY
