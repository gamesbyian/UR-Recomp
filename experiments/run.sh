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
# Candidate uses one byte of existing channel tail padding for the only
# observable predicate of tentative hidden envelope. 2 means unavailable
# from a historical save, not an assertion about its original value.
candidate_header=p.once(header,"  bool echoEnable;\n","  bool echoEnable;\n  uint8_t envelopeBend;\n")
candidate=p.once(source,"    dsp->channel[i].gain = 0;","    dsp->channel[i].gain = 0;\n    dsp->channel[i].envelopeBend = 0;")
candidate=p.once(candidate,"    v->gain=0;pitch=0;","    v->gain=0;v->envelopeBend=0;pitch=0;")
candidate=p.once(candidate,"static void dsp_handleGain(Dsp* dsp, int ch, bool liveGain);","static void dsp_handleGain(Dsp* dsp, int ch);")
for _ in range(2):
 start=candidate.index("  bool releasing = dsp->channel[ch].adsrState == 4;")
 end=candidate.index("\n  }",candidate.index("  if(doingDirectGain) {",start))+len("\n  }")
 candidate=candidate[:start]+"  dsp_handleGain(dsp,ch);"+candidate[end:]
start=candidate.index("static void dsp_handleGain(Dsp* dsp, int ch, bool liveGain) {")
end=candidate.index("\nint16_t dsp_getSample",start)
candidate=candidate[:start]+r'''
static void dsp_handleGain(Dsp* dsp,int ch) {
  DspChannel *v=&dsp->channel[ch];
  int next=v->gain;
  if(v->adsrState==4){
    v->gain=next<8?0:next-8;
    return;
  }
  int reg=dsp->ram[ch*16+(v->useGain?7:6)];
  uint16_t rate=0;
  bool direct=v->useGain&&v->directGain;
  if(v->useGain){
    rate=v->adsrRates[3];
    if(direct)next=v->gainValue;
    else switch(v->gainMode){
      case 0:next-=32;break;
      case 1:next-=(next+255)/256;break;
      case 2:next+=32;break;
      case 3:next+=((v->envelopeBend==2?v->gain>=0x600:v->envelopeBend==1)?8:32);break;
    }
  }else{
    int stage=v->adsrState>2?2:v->adsrState;
    rate=v->adsrRates[stage];
    if(stage==0)next+=rate==1?1024:32;
    else next-=(next+255)/256;
  }
  bool fire=direct;
  if(!direct&&rate){
    if(++v->rateCounter>=rate){v->rateCounter=0;fire=true;}
  }
  if(v->adsrState==1 && next>=0 && next/256==reg/32)v->adsrState=2;
  v->envelopeBend=(next<0||next>=0x600)?1:0;
  if(next<0||next>0x7ff){
    if(v->adsrState==0)v->adsrState=1;
    next=next<0?0:0x7ff;
  }
  if(fire)v->gain=next;
}
'''+candidate[end:]
candidate=p.once(candidate,"  if (snes_saveload_get_version() < 11) {","  if (snes_saveload_get_version() < 13) {\n    for(int ch=0;ch<8;++ch) dsp->channel[ch].envelopeBend=2;\n  }\n  if (snes_saveload_get_version() < 11) {")
candidate=p.once(candidate,"_Static_assert(sizeof(DspChannel)==86", "_Static_assert(offsetof(DspChannel,envelopeBend)==85,\"bend padding ABI\");\n_Static_assert(sizeof(DspChannel)==86")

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

static void sequence(void){
 for(int ch=0;ch<8;ch++)for(int stage=0;stage<3;stage++)
 for(unsigned k=0;k<sizeof(levels)/sizeof(*levels);k++)
 for(int a=0;a<10;a++)for(int b=0;b<10;b++){
  int reg1=a<8?128+(a/2)*32+(a%2)*31:(a==8?95:127);
  int reg2=b<8?128+(b/2)*32+(b%2)*31:(b==8?95:127);
  init(ch,stage,levels[k]);step(0,31,reg1);step(0,31,reg2);
  printf("5 %d %d %d %d %d %d %d\n",ch,stage,levels[k],a,b,gain_out(),stage_out());
 }
}

int main(void){matrix();targeted();sequence();}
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
static uint32_t version=13;
uint32_t snes_saveload_get_version(void){return version;}
void audio_trace_on_reg_write(uint8_t a,uint8_t v){(void)a;(void)v;}
static uint8_t ram[65536];
static Dsp d;
static int channel;
static void init(int ch,int stage,int initial){
 channel=ch;memset(&d,0,sizeof(d));d.apu_ram=ram;dsp_reset(&d);d.reset=false;
 DspChannel*v=&d.channel[ch];v->gain=initial;v->adsrState=stage;
 v->brrByte=STREAMING;v->brrPos=0;v->useNoise=true;d.noiseSample=-16384;
 v->rateCounter=0;v->envelopeBend=initial>=0x600;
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
  for n,s in (("dsp.c",dsp),("dsp.h",candidate_header),("dsp_shadow.c",shadow),("dsp_shadow.h",shadow_h)):
   (root/n).write_text(s)
 (root/"probe.c").write_text(code)
 exe=root/"probe"
 subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections",f"-DSTREAMING={streaming}","-I",str(native),str(root/"probe.c"),"-Wl,--gc-sections","-lm","-o",str(exe)],check=True)
 raw=subprocess.check_output([str(exe)],text=True)
 (out/(name+".txt")).write_text(raw)
 return [tuple(map(int,line.split())) for line in raw.splitlines()]
# Reference and candidate: independent rate-insensitive comparisons.
harness=harness.replace("int main(void){matrix();targeted();sequence();}",r'''
static unsigned char snapshot[sizeof(Dsp)-offsetof(Dsp,ram)];
static void save_raw(SaveLoadInfo *s,void *data,size_t size){(void)s;assert(size==sizeof(snapshot));memcpy(snapshot,data,size);}
static void load_raw(SaveLoadInfo *s,void *data,size_t size){(void)s;assert(size==sizeof(snapshot));memcpy(data,snapshot,size);}
static void continuity(void){
 SaveLoadInfo save={.func=save_raw},load={.func=load_raw};
 for(int ch=0;ch<8;ch++){
  init(ch,2,1520);step(0,31,224);
  assert(gain_out()==1520&&d.channel[ch].envelopeBend==1);
  dsp_saveload(&d,&save);step(0,31,255);assert(gain_out()==1528);
  dsp_saveload(&d,&load);step(0,31,255);assert(gain_out()==1528);
  size_t off=offsetof(Dsp,channel)-offsetof(Dsp,ram)+ch*sizeof(DspChannel)+offsetof(DspChannel,envelopeBend);
  for(unsigned poison=0;poison<256;poison++){
   snapshot[off]=poison;version=12;dsp_saveload(&d,&load);version=13;
   assert(d.channel[ch].envelopeBend==2);step(0,31,255);
   assert(gain_out()==1552&&d.channel[ch].envelopeBend==1);
  }
  init(ch,0,0);dsp_write(&d,ch*16+5,0);dsp_write(&d,ch*16+7,95);d.channel[ch].keyOn=true;
  d.evenCycle=true;dsp_cycleChannel(&d,ch);
  for(int i=0;i<5;i++)dsp_cycleChannel(&d,ch);
  assert(gain_out()==1520&&d.channel[ch].envelopeBend==0);
  step(0,31,224);assert(gain_out()==1520&&d.channel[ch].envelopeBend==1);
  dsp_saveload(&d,&save);step(0,31,255);assert(gain_out()==1528);
  dsp_saveload(&d,&load);step(0,31,255);assert(gain_out()==1528);
 }
}
int main(void){matrix();targeted();sequence();continuity();}''')
a=run("reference",oracle)
b=run("candidate_stream",harness,candidate,1)
c=run("candidate_legacy",harness,candidate,0)
assert len(a)==len(b)==len(c)==22312+69600
for label,rows in (("stream",b),("legacy",c)):
 assert all(x[:-2]==y[:-2] for x,y in zip(a,rows))
 bad=[(x,y) for x,y in zip(a,rows) if x!=y]
 assert not bad,(label,len(bad),bad[:20])
report={"rows_per_path":len(a),"mismatches":0,"raw_roundtrip_and_reachable_kon_voices_per_path":8,"historical_poison_controls_per_path":2048,"candidate_sha256":hashlib.sha256(candidate.encode()).hexdigest(),"candidate_header_sha256":hashlib.sha256(candidate_header.encode()).hexdigest(),"scope":"seeded matrix and two-tick program transitions; rate0/31 only; raw DSP save/load, not host"}
(out/"summary.json").write_text(json.dumps(report,indent=2)+"\n");print(report)
PY
