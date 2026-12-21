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
# Current integrated production source. No speculative production edits.
env=ref.split("void SPC_DSP::run_envelope( voice_t* const v )",1)[1].split("//// BRR Decoding",1)[0].strip()
common=r'''
static const int levels[]={0,1,31,32,255,256,511,512,767,768,991,992,1023,1024,1056,1279,1280,1311,1535,1536,1568,1791,1792,1824,1983,1984,2015,2016,2047};
static void matrix(void){
 for(int ch=0;ch<8;ch++)for(int mode=0;mode<4;mode++)
 for(int sl=0;sl<8;sl++)for(int stage=0;stage<3;stage++)
 for(unsigned k=0;k<sizeof(levels)/sizeof(*levels);k++){
  init(ch,stage,levels[k]);
  step(0,sl*32+31,128+mode*32+31);
  printf("0 %d %d %d %d %d %d %d\n",ch,mode,sl,stage,levels[k],gain_out(),stage_out());
 }
}
static void targeted(void){
 for(int ch=0;ch<8;ch++){
  init(ch,1,1056);
  step(0,31,159);
  printf("1 %d 0 %d %d\n",ch,gain_out(),stage_out());
  init(ch,0,992);
  step(0x8f,31,0);
  printf("2 %d 0 %d %d\n",ch,gain_out(),stage_out());
  init(ch,1,1056);
  step(0,31,128);
  printf("3 %d 0 %d %d\n",ch,gain_out(),stage_out());
  init(ch,2,1520);
  step(0,31,224);
  printf("4 %d 0 %d %d\n",ch,gain_out(),stage_out());
  step(0,31,255);
  printf("4 %d 1 %d %d\n",ch,gain_out(),stage_out());
 }
}
int main(void){matrix();targeted();}
'''
oracle=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
enum {env_attack,env_decay,env_sustain,env_release=4,adsr1=6,gain=7};
typedef struct {int env,hidden_env,env_mode;uint8_t regs[16];} voice_t;
static struct {int t_adsr0;} m;
#define VREG(r,n) ((r)[(n)])
/* Only rate 0 (never) and rate 31 (always) are exercised.
 * No assumption about the global counter phase. */
static unsigned read_counter(int rate){assert(rate==0||rate==31);return rate==0;}
static void run_envelope(voice_t*v)
'''+env+r'''
static voice_t v;
static void init(int ch,int stage,int initial){
 (void)ch;memset(&v,0,sizeof(v));v.env=v.hidden_env=initial;v.env_mode=stage;
}
static void step(int a,int b,int g){
 m.t_adsr0=a;v.regs[adsr1]=b;v.regs[gain]=g;run_envelope(&v);
}
static int gain_out(void){return v.env;}
static int stage_out(void){return v.env_mode;}
'''+common
harness=r'''
#include <assert.h>
#include "dsp.c"
#include "dsp_shadow.c"
uint32_t snes_saveload_get_version(void){return 12;}
void audio_trace_on_reg_write(uint8_t a,uint8_t v){(void)a;(void)v;}
static uint8_t ram[65536];
static Dsp d;
static int channel;
static void init(int ch,int stage,int initial){
 channel=ch;memset(&d,0,sizeof(d));d.apu_ram=ram;dsp_reset(&d);d.reset=false;
 DspChannel*v=&d.channel[ch];v->gain=initial;v->adsrState=stage;
 v->brrByte=STREAMING;v->brrPos=0;v->useNoise=true;d.noiseSample=-16384;
 v->rateCounter=0;
}
static void step(int a,int b,int g){
 dsp_write(&d,channel*16+5,a);dsp_write(&d,channel*16+6,b);dsp_write(&d,channel*16+7,g);
 dsp_cycleChannel(&d,channel);
}
static int gain_out(void){return d.channel[channel].gain;}
static int stage_out(void){return d.channel[channel].adsrState;}
'''+common
def run(name,code,dsp=None,streaming=0):
 root=tmp/name;root.mkdir()
 if dsp is not None:
  for n,s in (("dsp.c",dsp),("dsp.h",header),("dsp_shadow.c",shadow),("dsp_shadow.h",shadow_h)):
   (root/n).write_text(s)
 (root/"probe.c").write_text(code)
 exe=root/"probe"
 subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections",f"-DSTREAMING={streaming}","-I",str(native),str(root/"probe.c"),"-Wl,--gc-sections","-lm","-o",str(exe)],check=True)
 raw=subprocess.check_output([str(exe)],text=True)
 (out/(name+".txt")).write_text(raw)
 return [tuple(map(int,line.split())) for line in raw.splitlines()]
a=run("reference",oracle)
b=run("native_stream",harness,source,1)
c=run("native_legacy",harness,source,0)
assert len(a)==len(b)==len(c)==8*4*8*3*29+40
assert all(x[:-2]==y[:-2]==z[:-2] for x,y,z in zip(a,b,c))
assert b==c, "separate consumer paths diverge"
target_a={ (x[0],x[1],x[2]):x[-2:] for x in a if x[0] }
target_b={ (x[0],x[1],x[2]):x[-2:] for x in b if x[0] }
# These are independent phase-insensitive counterexamples, not an acceptance oracle.
for ch in range(8):
 for case,tick,refwant,nativewant in [
  (1,0,(1024,2),(1024,1)), # wrong sustain source, firing
  (2,0,(2016,0),(2016,1)), # premature attack->decay
  (3,0,(1056,2),(1056,1)), # stage advances even when gain update never fires
  (4,0,(1520,2),(1520,2)), # tentative hidden env crosses bend, not visible yet
  (4,1,(1528,2),(1552,2))  # next firing uses hidden envelope rather than committed gain
 ]:
  assert target_a[case,ch,tick]==refwant,(case,ch,tick,target_a[case,ch,tick],refwant)
  assert target_b[case,ch,tick]==nativewant,(case,ch,tick,target_b[case,ch,tick],nativewant)
from collections import Counter
counts=Counter()
for x,y in zip(a,b):
 if x[0]==0:
  counts["matrix_rows"]+=1
  counts["gain_mismatches"]+=x[-2]!=y[-2]
  counts["stage_mismatches"]+=x[-1]!=y[-1]
  counts["any_mismatches"]+=x[-2:]!=y[-2:]
  if x[-2:]!=y[-2:]:counts["mode_"+str(x[2])+"_mismatches"]+=1
 else:
  counts["target_rows"]+=1
  counts["target_mismatches"]+=x[-2:]!=y[-2:]
report={"counts":dict(counts),"source_sha256":{k:hashlib.sha256(v.encode()).hexdigest() for k,v in (("reference",ref),("native",source),("harness",harness),("oracle",oracle))},"target_ch0":[[x,y] for x,y in zip(a,b) if x[0] and x[1]==0]}
(out/"summary.json").write_text(json.dumps(report,indent=2)+"\n");print(report)
PY
