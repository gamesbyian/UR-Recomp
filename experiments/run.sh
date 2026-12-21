#!/usr/bin/env bash
set -euo pipefail
OUT="$UR_EXPERIMENT_OUTPUT_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
git clone --quiet --no-checkout https://github.com/baldosa/snesrecomp.git "$TMP/native"
git -C "$TMP/native" checkout --quiet --detach 075fbe4c8e0d97b0013be541795c39cb644a9709
test "$(git -C "$TMP/native" rev-parse HEAD)" = 075fbe4c8e0d97b0013be541795c39cb644a9709
PYTHONPATH="$PWD/tools" python3 - "$TMP" "$OUT" <<'PY'
import pathlib,sys,subprocess,hashlib,json
import baldosa_dsp_signed_mix_patch as p
import baldosa_dsp_streaming_patch as stream
tmp,out=map(pathlib.Path,sys.argv[1:])
native=tmp/"native/runner/src/snes"
refdir=pathlib.Path("third_party/src/snes9x-libretro/apu/bapu/dsp").resolve()
ref=stream.read(refdir/"SPC_DSP.cpp")
assert p.git_blob(ref.encode())=="495f4a6dce5c30fbbfd44e22d597df9b6704e702"
raw=stream.read(native/"dsp.c")
assert p.git_blob(raw.encode())=="17304fd566d23d60ff69a2072eaed9f109f1a1a1"
source,header,shadow,shadow_h=stream.patch_dsp(p.patch_kon_koff_poll(p.patch_kon_output(p.patch_endx(p.patch(raw)))),*(stream.read(native/n) for n in ("dsp.h","dsp_shadow.c","dsp_shadow.h")))
# Grouped native V3 traversal corresponds to reference phase30..29.
# Retire the independent noise countdown; its slot holds the shared epoch.
hdr=p.once(header,"  uint16_t noiseCounter;","  uint16_t sharedRateCounter; // 30720: historical unknown")
s=p.once(source,"  dsp->noiseCounter = 0;\n  dsp->echoWrites","  dsp->sharedRateCounter = 0;\n  dsp->echoWrites")
s=p.once(s,"void dsp_cycle(Dsp* dsp) {",r"""
/* Existing native period table; hardware phase offsets per SNESdev
 * DSP envelopes. Rate zero never fires. */
static bool ur_rate_fires(const Dsp *dsp,unsigned index) {
  if(!index)return false;
  unsigned offset=index>=30?0:index%3==2?1040:index%3==0?536:0;
  return ((unsigned)dsp->sharedRateCounter+offset)%rateValues[index]==0;
}
void dsp_cycle(Dsp* dsp) {
  if(dsp->sharedRateCounter>=30720)dsp->sharedRateCounter=0;
  dsp->sharedRateCounter=dsp->sharedRateCounter?dsp->sharedRateCounter-1:30719;
  dsp_handleNoise(dsp);""")
s=p.once(s,"  dsp_handleNoise(dsp);\n  // Write into the output ring.","  // Write into the output ring.")
s=p.once(s,"""  bool fire=direct;
  if(!direct&&rate){
    if(++v->rateCounter>=rate){v->rateCounter=0;fire=true;}
  }""","""  unsigned index;
  if(v->useGain)index=direct?31:(reg&31);
  else if(v->adsrState==0)index=(dsp->ram[ch*16+5]&15)*2+1;
  else if(v->adsrState==1)index=((dsp->ram[ch*16+5]>>4)&7)*2+16;
  else index=reg&31;
  bool fire=ur_rate_fires(dsp,index);""")
a=s.index("static void dsp_handleNoise(Dsp* dsp) {")
b=s.index("\nuint8_t dsp_read",a)
s=s[:a]+r"""static void dsp_handleNoise(Dsp* dsp) {
  if(ur_rate_fires(dsp,dsp->ram[0x6c]&31)){
    unsigned n=(uint16_t)dsp->noiseSample&0x7fff;
    n=(n>>1)|(((n^(n>>1))&1)<<14);
    dsp->noiseSample=(int16_t)(n<<1)>>1;
  }
}
"""+s[b:]
s=p.once(s,"  if (snes_saveload_get_version() < 13) {","  if (snes_saveload_get_version() < 14) dsp->sharedRateCounter=30720;\n  if (snes_saveload_get_version() < 13) {")
s=p.once(s,"  const uint8_t *p=(const uint8_t*)data+offsetof(Dsp,channel)-offsetof(Dsp,ram);",r"""  if(version>=14){
    uint16_t epoch;
    memcpy(&epoch,(const uint8_t*)data+offsetof(Dsp,sharedRateCounter)-offsetof(Dsp,ram),sizeof(epoch));
    if(epoch>30720)return false;
  }
  const uint8_t *p=(const uint8_t*)data+offsetof(Dsp,channel)-offsetof(Dsp,ram);""")
assert "noiseCounter" not in s
common=r'''
static int gain_reg(int t,int ch){
 if(t%257==0)return 64;
 int rate=(t/1024+ch*5)%32;
 return ((t/257+ch)&1?128:192)|rate;
}
static int noise_reg(int t){return 32|((t/1024+11)%32);}
static int phase_for(int p){return p%2?12345:0;}
static int adsr0(int p,int ch){return 128|(((p+ch)%8)<<4)|p;}
static int adsr1(int t,int p,int ch){return (((ch+p)%8)<<5)|((t/128+ch*5+p)%32);}
static int stage(int ch){return ch%4==3?4:ch%4;}
static int level(int ch){return stage(ch)==0?1984:1800;}
'''
nh=r'''
#include <assert.h>
#include "dsp.c"
#include "dsp_shadow.c"
static uint32_t ver=VERSION;
uint32_t snes_saveload_get_version(void){return ver;}
void audio_trace_on_reg_write(uint8_t a,uint8_t v){(void)a;(void)v;}
void audio_trace_on_sample(int16_t l,int16_t r,int dropped,uint32_t fill){(void)l;(void)r;(void)dropped;(void)fill;}
static uint8_t ram[65536];
static Dsp d;
static void init(int phase){
 memset(&d,0,sizeof(d));memset(ram,0,sizeof(ram));d.apu_ram=ram;dsp_reset(&d);
 dsp_write(&d,0x6c,32);dsp_write(&d,0x3d,255);
 for(int ch=0;ch<8;ch++){
  DspChannel*v=&d.channel[ch];v->adsrState=2;v->brrByte=STREAMING;
  dsp_write(&d,ch*16+5,0);dsp_write(&d,ch*16+7,64);v->gain=1024;
 }
#if VERSION==14
 d.sharedRateCounter=phase;
#else
 (void)phase;
#endif
}
''' + common + r'''
#if VERSION==14
static unsigned char blob[33664],after[33664];
static int load_blob;
static void io(SaveLoadInfo*i,void*p,size_t n){
 (void)i;assert(n==sizeof(blob));if(load_blob)memcpy(p,blob,n);else memcpy(blob,p,n);
}
static void roundtrip(void){
 SaveLoadInfo sl={io,0};init(12345);
 for(int t=0;t<130;t++){dsp_write(&d,0x6c,noise_reg(t));for(int ch=0;ch<8;ch++)dsp_write(&d,ch*16+7,gain_reg(t,ch));dsp_cycle(&d);}
 load_blob=0;dsp_saveload(&d,&sl);assert(dsp_snapshot_preflight(blob,sizeof(blob),14));
 for(int t=0;t<64;t++)dsp_cycle(&d);
 memcpy(after,&d.ram,sizeof(after));
 load_blob=1;dsp_saveload(&d,&sl);
 for(int t=0;t<64;t++)dsp_cycle(&d);
 assert(!memcmp(after,&d.ram,sizeof(after)));
 size_t off=offsetof(Dsp,sharedRateCounter)-offsetof(Dsp,ram);
 for(unsigned x=0;x<65536;x+=257){
  uint16_t val=x;memcpy(blob+off,&val,2);
  assert(dsp_snapshot_preflight(blob,sizeof(blob),13));
  assert(dsp_snapshot_preflight(blob,sizeof(blob),14)==(x<=30720));
  ver=13;load_blob=1;dsp_saveload(&d,&sl);assert(d.sharedRateCounter==30720);
  ver=14;dsp_cycle(&d);assert(d.sharedRateCounter==30719);
 }
 fprintf(stderr,"raw DSP roundtrip and 256 historical epoch controls passed\n");
}
#endif
int main(void){
 for(int p=0;p<16;p++){
  init(phase_for(p));
  for(int ch=0;ch<8;ch++){
   dsp_write(&d,ch*16+5,adsr0(p,ch));
   dsp_write(&d,ch*16+6,adsr1(0,p,ch));
   d.channel[ch].adsrState=stage(ch);d.channel[ch].gain=level(ch);
   d.channel[ch].envelopeBend=level(ch)>=0x600;
  }
  for(int t=0;t<4096;t++){
   dsp_write(&d,0x6c,noise_reg(t));
   for(int ch=0;ch<8;ch++)dsp_write(&d,ch*16+6,adsr1(t,p,ch));
   dsp_cycle(&d);
   printf("%d %d %u",p,t,(uint16_t)d.noiseSample&0x7fff);
   for(int ch=0;ch<8;ch++)printf(" %u",d.channel[ch].gain);
   for(int ch=0;ch<8;ch++)printf(" %u",d.channel[ch].adsrState);
#if VERSION==14
   printf(" %u",d.sharedRateCounter);
#else
   printf(" -1");
#endif
   printf("\n");d.sampleRead=d.sampleWrite;
  }
 }
#if VERSION==14
 roundtrip();
#endif
}
'''
# Use full pinned reference, with only front-end settings/output stubs.
# No timing, envelope, noise or voice routines replaced.
rh=r'''
#include <cstdio>
#include <cstdlib>
#include <cstring>
struct Resampler { void push_sample(int,int){} };
static struct { int InterpolationMethod; bool SeparateEchoBuffer; bool MSU1; } Settings={2,false,false};
static void S9xMSU1Generate(int){}
#define private public
''' + ref.replace('#include "../../../snes9x.h"','') + r'''
#undef private
''' + common + r'''
static unsigned char ram[65536];
static Resampler sink;
static SPC_DSP d;
int main(){
 for(int p=0;p<16;p++){
  memset(ram,0,sizeof(ram));d.init(ram);d.set_output(&sink);
  unsigned char regs[128]={0};d.load(regs);d.write(0x6c,32);d.write(0x3d,255);
  d.m.phase=30;d.m.counter=phase_for(p);d.m.t_non=255;
  // V2 for voice0 precedes the grouped phase30..29 interval.
  // Preload the stable ADSR0 latch once; no per-cycle latch overrides.
  d.m.t_adsr0=adsr0(p,0);d.m.t_brr_header=0;
  for(int ch=0;ch<8;ch++){
   d.write(ch*16+5,adsr0(p,ch));d.write(ch*16+6,adsr1(0,p,ch));
   d.m.voices[ch].env_mode=(SPC_DSP::env_mode_t)(stage(ch)==4?0:stage(ch)+1);
   d.m.voices[ch].env=d.m.voices[ch].hidden_env=level(ch);
  }
  for(int t=0;t<4096;t++){
   d.write(0x6c,noise_reg(t));
   for(int ch=0;ch<8;ch++)d.write(ch*16+6,adsr1(t,p,ch));
   d.run(32);
   printf("%d %d %d",p,t,d.m.noise);
   for(int ch=0;ch<8;ch++)printf(" %d",d.m.voices[ch].env);
   for(int ch=0;ch<8;ch++)printf(" %d",d.m.voices[ch].env_mode==0?4:d.m.voices[ch].env_mode-1);
   printf(" %d\n",d.m.counter);
  }
 }
}
'''
def run(name,code,src=None,h=None,version=13,streaming=0):
 root=tmp/name;root.mkdir()
 if src is not None:
  for n,v in (("dsp.c",src),("dsp.h",h),("dsp_shadow.c",shadow),("dsp_shadow.h",shadow_h)):
   (root/n).write_text(v)
 f=root/("probe.c" if src is not None else "probe.cpp");f.write_text(code);exe=root/"probe"
 args=["cc","-std=c11",f"-DVERSION={version}",f"-DSTREAMING={streaming}","-I",str(native)] if src is not None else ["c++","-std=c++11","-D_DEBUG","-I",str(refdir)]
 # Full-cycle native probe reaches the real shadow mixer; link its pinned verifier.
 subprocess.run(args+["-O2","-ffunction-sections","-fdata-sections",str(f)]+([str(native/"audio_shadow.c")] if src is not None else [])+["-Wl,--gc-sections","-lm","-o",str(exe)],check=True)
 with (out/(name+".txt")).open("w") as f,(out/(name+".log")).open("w") as log:
  subprocess.run([str(exe)],stdout=f,stderr=log,check=True)
run("reference",rh)
for path in (0,1):
 run("baseline"+str(path),nh,source,header,13,path)
 run("candidate"+str(path),nh,s,hdr,14,path)
def rows(name):return [tuple(map(int,l.split())) for l in (out/(name+".txt")).read_text().splitlines()]
rr=rows("reference");assert len(rr)==65536
report={}
for path in (0,1):
 for kind in ("baseline","candidate"):
  name=kind+str(path);v=rows(name)
  assert len(v)==len(rr) and all(a[:2]==b[:2] for a,b in zip(rr,v))
  report[name]={"rows":len(v),"noise_mismatches":sum(a[2]!=b[2] for a,b in zip(rr,v)),"voice_mismatches":[sum(a[3+i]!=b[3+i] for a,b in zip(rr,v)) for i in range(8)],"stage_mismatches":[sum(a[11+i]!=b[11+i] for a,b in zip(rr,v)) for i in range(8)],"epoch_mismatches":sum(a[-1]!=b[-1] for a,b in zip(rr,v))}
report["source_sha256"]={k:hashlib.sha256(v.encode()).hexdigest() for k,v in (("candidate",s),("candidate_header",hdr),("baseline",source),("reference",ref),("native_harness",nh),("reference_harness",rh))}
report["scope"]="Seeded actual full DSP grouped phase30..29; stable per-scenario ADSR0, dynamic ADSR1, all 16 attack settings, eight decay settings and all sustain rates; compares gain, stage, noise and epoch. Initial voice0 ADSR0 latch explicitly preloaded, no per-cycle overrides; not subcycle register timing, PCM or host acceptance."
(out/"summary.json").write_text(json.dumps(report,indent=2)+"\n");print(json.dumps(report,indent=2))
for path in (0,1):
 assert report["baseline"+str(path)]["noise_mismatches"]>0
 c=report["candidate"+str(path)]
 assert c["noise_mismatches"]==c["epoch_mismatches"]==0 and not any(c["voice_mismatches"]) and not any(c["stage_mismatches"]),c
PY
