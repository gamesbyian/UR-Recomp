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
assert p.git_blob(raw.encode())=="17304fd566d23d60ff69a2072eaed9f109f1a1a1"
env=ref.split("void SPC_DSP::run_envelope( voice_t* const v )",1)[1].split("//// BRR Decoding",1)[0].strip()
counters=ref.split("//// Counters",1)[1].split("//// Envelope",1)[0].replace("SPC_DSP::","").replace("inline void","static void").replace("inline unsigned","static unsigned")
common=r'''
static const int periods[]={0,2048,1536,1280,1024,768,640,512,384,320,256,192,160,128,96,80,64,48,40,32,24,20,16,12,10,8,6,5,4,3,2,1};
int main(void){
 for(int ch=0;ch<7;ch+=3)for(int rate=0;rate<32;rate++)for(int phase=0;phase<2;phase++){
  int period=periods[rate],delay=period>1?period/2:3;
  int duration=period>1?delay+4*period:12;
  int n=0,both=0,only_a=0,only_b=0,a_count=0,b_count=0;
  init(ch,phase?12345:0);
  set_rate(ch,rate);set_rate(ch+1,-1);
  for(int t=0;t<duration;t++){
   if(t==delay)set_rate(ch+1,rate);
   int a0=level(ch),b0=level(ch+1);
   tick(ch);
   int a=level(ch)!=a0,b=level(ch+1)!=b0;
   if(t>=delay){
    n++;both+=a&&b;only_a+=a&&!b;only_b+=b&&!a;a_count+=a;b_count+=b;
    if(a||b)printf("event %d %d %d %d %d %d\n",ch,rate,phase,t,a,b);
   }
  }
  printf("summary %d %d %d %d %d %d %d %d %d\n",ch,rate,phase,n,both,only_a,only_b,a_count,b_count);
 }
}
'''
oracle=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
enum {env_attack,env_decay,env_sustain,env_release=4,adsr1=6,gain=7};
typedef struct {int env,hidden_env,env_mode;uint8_t regs[16];} voice_t;
static struct {int t_adsr0,counter;} m;
#define VREG(r,n) ((r)[(n)])
'''+counters+r'''
static void run_envelope(voice_t*v)
'''+env+r'''
static voice_t voices[8];
static void init(int ch,int phase){
 memset(voices,0,sizeof(voices));init_counter();m.counter=phase;
 for(int i=ch;i<=ch+1;i++){voices[i].env=voices[i].hidden_env=1024;voices[i].env_mode=env_sustain;}
}
static void set_rate(int ch,int r){voices[ch].regs[gain]=r<0?64:192+r;}
static int level(int ch){return voices[ch].env;}
static void tick(int ch){
 /* Reference voice 0 V3c follows misc_30; voices 1..7 V3c precede
  * the next misc_30. Observe the shared counter epoch, not PCM frame. */
 run_counters();run_envelope(&voices[ch]);run_envelope(&voices[ch+1]);
}
'''+common
harness=r'''
#include <assert.h>
#include "dsp.c"
#include "dsp_shadow.c"
uint32_t snes_saveload_get_version(void){return 13;}
void audio_trace_on_reg_write(uint8_t a,uint8_t v){(void)a;(void)v;}
static uint8_t ram[65536];
static Dsp d;
static void init(int ch,int phase){
 (void)phase;memset(&d,0,sizeof(d));d.apu_ram=ram;dsp_reset(&d);d.reset=false;
 for(int i=ch;i<=ch+1;i++){
  DspChannel*v=&d.channel[i];v->adsrState=2;
  v->brrByte=STREAMING;v->brrPos=0;v->useNoise=true;
  dsp_write(&d,i*16+5,0);dsp_write(&d,i*16+7,64);
  dsp_cycleChannel(&d,i);
  assert(v->gain==1024&&v->rateCounter==0);
 }
}
static void set_rate(int ch,int r){dsp_write(&d,ch*16+7,r<0?64:192+r);}
static int level(int ch){return d.channel[ch].gain;}
static void tick(int ch){dsp_cycleChannel(&d,ch);dsp_cycleChannel(&d,ch+1);}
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
 return raw,[tuple(map(int,l.split()[1:])) for l in raw.splitlines() if l.startswith("summary ")]
ar,a=run("reference",oracle)
br,b=run("native_stream",harness,source,1)
cr,c=run("native_legacy",harness,source,0)
assert len(a)==len(b)==len(c)==3*32*2
assert br==cr
assert all(x[:4]==y[:4] for x,y in zip(a,b))
for x,y in zip(a,b):
 ch,rate,phase,n,both,only_a,only_b,ac,bc=x
 assert only_a==only_b==0,(x,y)
 if 0<rate<31:
  assert (both,ac,bc)==(4,4,4),x
  assert y[4:]==(0,4,4,4,4),y
 elif rate==0:
  assert x==y and x[4:]==(0,0,0,0,0),(x,y)
 else:
  assert x==y and x[4:]==(n,0,0,n,n),(x,y)
report={"scenarios":len(a),"nontrivial_rate_scenarios":sum(0<x[1]<31 for x in a),"reference_noncoincident_events":sum(x[5]+x[6] for x in a),"native_noncoincident_events_per_path":sum(x[5]+x[6] for x in b),"reference_coincident_events":sum(x[4] for x in a),"native_coincident_events_per_path":sum(x[4] for x in b),"source_sha256":{k:hashlib.sha256(v.encode()).hexdigest() for k,v in (("reference",ref),("native",source),("harness",harness),("oracle",oracle))},"scope":"Seeded sustain voices, actual register writes and channel ticks, compiled pinned reference counter/envelope functions. Shared counter epoch, not absolute DAC timing, full host or gameplay."}
(out/"summary.json").write_text(json.dumps(report,indent=2)+"\n");print(report)
PY
