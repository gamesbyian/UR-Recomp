#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
git clone --quiet --no-checkout https://github.com/baldosa/snesrecomp.git "$TMP/native"
git -C "$TMP/native" checkout --quiet --detach 075fbe4c8e0d97b0013be541795c39cb644a9709
test "$(git -C "$TMP/native" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
PYTHONPATH="$PWD/tools" python3 - "$TMP" "$OUT" <<'PY'
import pathlib, sys, subprocess, hashlib, json
import baldosa_dsp_signed_mix_patch as p
import baldosa_dsp_streaming_patch as stream
tmp,out=map(pathlib.Path,sys.argv[1:])
native=tmp/"native/runner/src/snes"
ref=pathlib.Path("third_party/src/snes9x-libretro/apu/bapu/dsp/SPC_DSP.cpp").read_bytes().replace(b"\r\n",b"\n").decode()
assert p.git_blob(ref.encode())=="495f4a6dce5c30fbbfd44e22d597df9b6704e702"
raw=stream.read(native/"dsp.c")
patched=p.patch_kon_koff_poll(p.patch_kon_output(p.patch_endx(p.patch(raw))))
source,header,shadow,shadow_h=stream.patch_dsp(patched,*(stream.read(native/n) for n in ("dsp.h","dsp_shadow.c","dsp_shadow.h")))
# Direct GAIN is always rate 31. The reference decay->sustain comparison
# uses the GAIN register, not ADSR2, even when GAIN is direct.
anchor="  if(doingDirectGain) dsp->channel[ch].gain = dsp->channel[ch].gainValue;"
replacement="""  if(doingDirectGain) {
    dsp->channel[ch].gain = dsp->channel[ch].gainValue;
    if(dsp->channel[ch].adsrState == 1 &&
       (dsp->channel[ch].gain >> 8) == (dsp->channel[ch].gainValue >> 9))
      dsp->channel[ch].adsrState = 2;
  }"""
assert source.count(anchor)==2
candidate=source.replace(anchor,replacement)
env=ref.split("void SPC_DSP::run_envelope( voice_t* const v )",1)[1].split("//// BRR Decoding",1)[0].strip()
oracle=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
enum {env_attack,env_decay,env_sustain,env_release=4,adsr1=6,gain=7};
typedef struct {int env,hidden_env,env_mode;uint8_t regs[16];} voice_t;
static struct {int t_adsr0;} m;
#define VREG(r,n) ((r)[(n)])
static unsigned read_counter(int rate) {
  /* Direct/sustain rate 31 fires at every global counter phase.
   * Decay rate 16 is not due at the explicitly chosen phase 1. */
  assert(rate==31||rate==16);
  return rate==31?0:1;
}
static void run_envelope(voice_t*v)
'''+env+r'''
int main(void){
 int stages[]={0,1,2,4};
 for(int ch=0;ch<8;ch++)for(int si=0;si<4;si++)for(int reg=0;reg<128;reg++){
  voice_t v={0};v.env=v.hidden_env=1024;v.env_mode=stages[si];v.regs[gain]=reg;
  m.t_adsr0=0;run_envelope(&v);
  printf("%d %d %d %d %d\n",ch,si,reg,v.env,v.env_mode);
 }
 /* A two-tick direct GAIN -> ADSR transition with a rate-31 sustain.
  * Positive initial gain avoids vacuous equality at zero. */
 for(int ch=0;ch<8;ch++)for(int reg=1;reg<16;reg++){
  voice_t v={0};v.env=v.hidden_env=2047;v.env_mode=env_decay;
  v.regs[gain]=reg;m.t_adsr0=0;run_envelope(&v);
  assert(v.env_mode==env_sustain&&v.env==reg*16);
  v.regs[adsr1]=31;m.t_adsr0=0x80;run_envelope(&v);
  printf("%d %d %d %d\n",ch,reg,v.env,v.env_mode);
 }
}
'''
harness=r'''
#include <assert.h>
#include "dsp.c"
#include "dsp_shadow.c"
uint32_t snes_saveload_get_version(void){return 12;}
void audio_trace_on_reg_write(uint8_t a,uint8_t v){(void)a;(void)v;}
static uint8_t ram[65536];
static void init(Dsp *d,int ch,int state,int env){
 memset(d,0,sizeof(*d));d->apu_ram=ram;dsp_reset(d);d->reset=false;
 DspChannel*v=&d->channel[ch];v->gain=env;v->adsrState=state;
 v->brrByte=1;v->brrPos=0;v->useNoise=true;d->noiseSample=-16384;
 v->rateCounter=0;
}
int main(void){
 int stages[]={0,1,2,4};
 for(int ch=0;ch<8;ch++)for(int si=0;si<4;si++)for(int reg=0;reg<128;reg++){
  Dsp d;init(&d,ch,stages[si],1024);
  dsp_write(&d,ch*16+5,0);dsp_write(&d,ch*16+7,reg);
  dsp_cycleChannel(&d,ch);
  printf("%d %d %d %d %d\n",ch,si,reg,d.channel[ch].gain,d.channel[ch].adsrState);
 }
 for(int ch=0;ch<8;ch++)for(int reg=1;reg<16;reg++){
  Dsp d;init(&d,ch,1,2047);
  dsp_write(&d,ch*16+5,0);dsp_write(&d,ch*16+7,reg);
  dsp_cycleChannel(&d,ch);
  dsp_write(&d,ch*16+6,31);dsp_write(&d,ch*16+5,0x80);
  dsp_cycleChannel(&d,ch);
  printf("%d %d %d %d\n",ch,reg,d.channel[ch].gain,d.channel[ch].adsrState);
 }
}
'''
def run(name,code,dsp=None):
 root=tmp/name;root.mkdir()
 if dsp is not None:
  for n,s in (("dsp.c",dsp),("dsp.h",header),("dsp_shadow.c",shadow),("dsp_shadow.h",shadow_h)):
   (root/n).write_text(s)
 (root/"probe.c").write_text(code)
 exe=root/"probe"
 subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections","-I",str(native),str(root/"probe.c"),"-Wl,--gc-sections","-lm","-o",str(exe)],check=True)
 raw=subprocess.check_output([str(exe)],text=True)
 (out/(name+".txt")).write_text(raw)
 return [tuple(map(int,line.split())) for line in raw.splitlines()]
a=run("reference",oracle);b=run("baseline",harness,source);c=run("candidate",harness,candidate)
assert len(a)==len(b)==len(c)==4096+120
assert all(x[:-2]==y[:-2]==z[:-2] for x,y,z in zip(a,b,c))
stage=[i for i,(x,y) in enumerate(zip(a[:4096],b[:4096])) if x!=y]
switch=[i for i,(x,y) in enumerate(zip(a[4096:],b[4096:])) if x!=y]
report={"direct_rows":4096,"baseline_direct_mismatches":len(stage),"switch_rows":120,
        "baseline_switch_mismatches":len(switch),"candidate_mismatches":sum(x!=y for x,y in zip(a,c)),
        "first_direct":[a[stage[0]],b[stage[0]]] if stage else None,
        "first_switch":[a[4096+switch[0]],b[4096+switch[0]]] if switch else None,
        "source_sha256":{k:hashlib.sha256(v.encode()).hexdigest() for k,v in (("reference",ref),("baseline",source),("candidate",candidate),("harness",harness),("oracle",oracle))}}
(out/"summary.json").write_text(json.dumps(report,indent=2)+"\n");print(report)
assert len(stage)==128 and all(a[i][1]==1 and a[i][2]<16 and a[i][-2]==b[i][-2] for i in stage)
assert len(switch)==120 and all(a[4096+i][-2]==b[4096+i][-2]-1 for i in switch)
assert a==c
PY
