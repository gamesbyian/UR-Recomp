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
import hashlib,json,os,subprocess,sys,tempfile
from pathlib import Path
sys.path.insert(0,"tools")
import baldosa_dsp_signed_mix_patch as p
native=Path(sys.argv[1]).resolve()
out=Path(sys.argv[2])
ref=Path("third_party/src/snes9x-libretro/apu/bapu/dsp/SPC_DSP.cpp").read_bytes().replace(b"\r\n",b"\n").decode()
assert p.git_blob(ref.encode())=="495f4a6dce5c30fbbfd44e22d597df9b6704e702"
src=(native/"dsp.c").read_bytes().replace(b"\r\n",b"\n").decode()
patched=p.patch_kon_koff_poll(p.patch_kon_output(p.patch_endx(p.patch(src))))
def body(start,end):
 return ref.split(start,1)[1].split(end,1)[0].strip()
env=body("void SPC_DSP::run_envelope( voice_t* const v )","//// BRR Decoding")
brr=body("inline void SPC_DSP::decode_brr( voice_t* v )","//// Misc")
v3=body("inline VOICE_CLOCK( V3c )","inline void SPC_DSP::voice_output")
v4=body("inline VOICE_CLOCK( V4 )","inline VOICE_CLOCK( V5 )")
oracle=r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
enum {env_attack,env_decay,env_sustain,env_release=4};
enum {adsr1=6,gain=7,flg=0,brr_buf_size=12,brr_block_size=9};
typedef struct {
 int vbit,kon_delay,brr_addr,brr_offset,buf_pos,env,hidden_env,interp_pos,env_mode;
 uint8_t t_envx_out,regs[16];
 int buf[brr_buf_size*2];
} voice_t;
static struct {
 int t_pmon,t_pitch,t_output,t_brr_next_addr,t_brr_header,t_brr_byte,kon_check,t_non,noise;
 int every_other_sample,t_koff,kon,t_adsr0,t_looped;
 uint8_t ram[65536],reg[1];
} m;
static int take_spc_snapshot;
static void (*spc_snapshot_callback)(void);
static int decodes;
#define REG(r) (m.reg[(r)])
#define VREG(r,n) ((r)[(n)])
#define CLAMP16(s) ((s)=(s)<-32768?-32768:((s)>32767?32767:(s)))
/* The selected direct-GAIN rate is always 31. Noise overrides interpolation,
 * so its return value is irrelevant. No Gaussian or clock-phase claim. */
static int read_counter(int rate){assert(rate==31);return 0;}
static int interpolate(voice_t*v){assert(m.t_non & v->vbit);return 0;}
static void voice_output(voice_t*v,int ch){(void)v;(void)ch;}
static void run_envelope(voice_t*v)
'''+env+r'''
static void source_decode(voice_t*v)
'''+brr+r'''
static void decode_brr(voice_t*v){++decodes;source_decode(v);}
static void voice3(voice_t*v)
'''+v3+r'''
static void voice4(voice_t*v)
'''+v4+r'''
int main(void){
 for(int ch=0;ch<8;ch++) for(int pi=0;pi<3;pi++) for(int kind=0;kind<3;kind++){
  int pitch=(int[]){0,0x1000,0x3fff}[pi], prior=(int[]){0,1024,2032}[kind], kon=kind!=2;
  voice_t v={0}; memset(&m,0,sizeof(m)); decodes=0;
  v.vbit=1<<ch;v.env=v.hidden_env=prior;v.env_mode=env_sustain;v.regs[gain]=127;
  v.brr_addr=0x3000;v.brr_offset=1;
  m.noise=-0x4000;m.t_non=v.vbit;m.t_brr_next_addr=0x2000;
  for(int a=0x2000;a<0x2009;a++)m.ram[a]=a==0x2000?0x70:0x11;
  for(int t=0;t<8;t++){
   m.every_other_sample=!(t&1);m.kon=t==0&&kon?v.vbit:0;m.t_pitch=pitch;
   m.t_brr_header=m.ram[v.brr_addr];
   m.t_brr_byte=m.ram[(v.brr_addr+v.brr_offset)&0xffff];
   voice3(&v);voice4(&v);
   printf("%d %d %d %d %d %d %d %d %d %d %d\n",ch,pitch,prior,kon,t,m.t_output/2,v.env,v.interp_pos,v.brr_addr,v.brr_offset,decodes);
  }
 }
}
'''
harness=r'''
#include <assert.h>
#include "dsp.c"
void audio_trace_on_reg_write(uint8_t a,uint8_t v){(void)a;(void)v;}
int main(void){
 static uint8_t ram[65536];
 for(int ch=0;ch<8;ch++) for(int pi=0;pi<3;pi++) for(int kind=0;kind<3;kind++){
  int pitch=(int[]){0,0x1000,0x3fff}[pi],prior=(int[]){0,1024,2032}[kind],kon=kind!=2;
  Dsp d={0};memset(ram,0,sizeof(ram));d.apu_ram=ram;dsp_reset(&d);d.reset=false;
  d.channel[ch].gain=prior;d.channel[ch].adsrState=2;
  d.channel[ch].useGain=true;d.channel[ch].directGain=true;d.channel[ch].gainValue=2032;
  d.channel[ch].useNoise=true;d.noiseSample=-0x4000;d.channel[ch].pitch=pitch;
  d.channel[ch].decodeOffset=0x3000;ram[0]=0;ram[1]=0x20;ram[2]=0;ram[3]=0x20;
  for(int a=0x2000;a<0x2009;a++)ram[a]=a==0x2000?0x70:0x11;
  for(int t=0;t<8;t++){
   d.evenCycle=!(t&1);
   if(t==0&&kon)dsp_write(&d,0x4c,1<<ch);
   dsp_cycleChannel(&d,ch);
   assert(!d.channel[ch].keyOn);
   printf("%d %d %d %d %d %d %d %d %d\n",ch,pitch,prior,kon,t,d.channel[ch].sampleOut,d.channel[ch].gain,d.channel[ch].pitchCounter,d.channel[ch].decodeOffset);
  }
 }
}
'''
def run(name,h,source=None):
 with tempfile.TemporaryDirectory() as t:
  root=Path(t)
  if source is not None:(root/"dsp.c").write_text(source)
  (root/"test.c").write_text(h)
  exe=root/"test"
  subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections","-I",str(native),str(root/"test.c"),"-Wl,--gc-sections","-o",str(exe)],check=True)
  result=subprocess.check_output([str(exe)],text=True)
  (out/(name+".txt")).write_text(result)
  return [tuple(map(int,l.split())) for l in result.splitlines()]
# Follow-up: test an incremental, layout-preserving counterfactual against
# exact reference Gaussian and four-sample decoding. Not a production patch.
header=(native/"dsp.h").read_text()
candidate_header=p.once(header,"  bool pitchModulation;\n","  bool pitchModulation;\n  uint8_t konDelay; // former padding\n")
candidate_header=p.once(candidate_header,"  uint8_t srcn;\n","  uint8_t srcn;\n  uint8_t brrByte; // 0 = legacy block representation; 1,3,5,7 = stream\n")
candidate_header=p.once(candidate_header,"  uint8_t previousFlags; // from last sample\n","  uint8_t previousFlags; // from last sample\n  uint8_t brrPos; // physical 12-sample ring position\n")
candidate=p.once(patched,"    dsp->channel[i].pitchModulation = false;",
"    dsp->channel[i].pitchModulation = false;\n    dsp->channel[i].konDelay = dsp->channel[i].brrByte = dsp->channel[i].brrPos = 0;")
# Reuse native gain stage implementation, not reference code in candidate.
start=patched.index("  bool releasing = dsp->channel[ch].adsrState == 4;")
end=patched.index("  // set outputs",start)
gain=patched[start:end]
stream=r'''
/* Experimental streaming representation: first 12 samples are the physical
 * ring; first seven are mirrored into slots 12..18 for native interpolation.
 * Old states use the untouched block path until the next accepted KON. */
static void ur_stream_decode(Dsp *dsp,int ch,uint8_t header) {
  DspChannel *v=&dsp->channel[ch];
  int shift=header>>4, filter=(header>>2)&3;
  for(int i=0;i<4;i++) {
    unsigned b=dsp->apu_ram[(uint16_t)(v->decodeOffset+v->brrByte+i/2)];
    int s=(i&1)?(b&15):(b>>4);
    if(s>=8)s-=16;
    if(shift<=12)s=(s*(1<<shift))>>1;
    else s &= ~0x7ff;
    int pos=(v->brrPos+i)%12;
    int old=v->decodeBuffer[(pos+11)%12], older=v->decodeBuffer[(pos+10)%12];
    switch(filter) {
      case 1:s+=old+(-old>>4);break;
      case 2:s+=2*old+((3*-old)>>5)-older+(older>>4);break;
      case 3:s+=2*old+((13*-old)>>6)-older+((3*older)>>4);break;
    }
    s=s<-32768?-32768:s>32767?32767:s;
    s=(int16_t)((s&0x7fff)<<1)>>1;
    v->decodeBuffer[pos]=s;
    if(pos<7)v->decodeBuffer[pos+12]=s;
  }
  v->brrPos=(v->brrPos+4)%12;
  v->brrByte+=2;
  if(v->brrByte==9){
    v->decodeOffset+=9;
    if(header&1){
      uint16_t pointer=dsp->dirPage+4*v->srcn+2;
      v->decodeOffset=dsp->apu_ram[pointer]|(dsp->apu_ram[(uint16_t)(pointer+1)]<<8);
      dsp->ram[0x7c]|=1<<ch;
    }
    v->brrByte=1;
  }
}
static void ur_stream_cycle(Dsp *dsp,int ch) {
  DspChannel *v=&dsp->channel[ch];
  int pitch=v->pitch;
  if(ch>0&&v->pitchModulation)
    pitch+=((dsp->channel[ch-1].sampleOut>>4)*pitch)>>10;
  uint8_t header=v->brrByte?dsp->apu_ram[v->decodeOffset]:0;
  if(v->konDelay){
    if(v->konDelay==5){
      uint16_t pointer=dsp->dirPage+4*v->srcn;
      v->decodeOffset=dsp->apu_ram[pointer]|(dsp->apu_ram[(uint16_t)(pointer+1)]<<8);
      if(!v->brrByte)memset(v->decodeBuffer,0,sizeof(v->decodeBuffer));
      v->brrByte=1;v->brrPos=0;header=0;
    }
    v->gain=0;pitch=0;
    v->pitchCounter=(--v->konDelay&3)?0x4000:0;
  }
  int index=(v->pitchCounter>>12)+(v->brrByte?v->brrPos:0);
  int16_t sample=v->useNoise?dsp->noiseSample:dsp_getSample(dsp,ch,index,(v->pitchCounter>>4)&255);
  sample=(sample*v->gain)>>11;
  dsp->ram[(ch<<4)|8]=v->gain>>4;
  if(dsp->reset||(header&3)==1){v->adsrState=4;v->gain=0;}
  bool accepted=dsp->evenCycle&&v->keyOn;
  if(dsp->evenCycle&&v->keyOff)v->adsrState=4;
  if(accepted){v->keyOn=false;v->konDelay=5;v->adsrState=0;}
  if(!v->konDelay){
''' + gain + r'''
  }
  if(v->brrByte&&v->pitchCounter>=0x4000)ur_stream_decode(dsp,ch,header);
  if(v->brrByte){
    int next=(v->pitchCounter&0x3fff)+pitch;
    v->pitchCounter=next>0x7fff?0x7fff:next;
  }
  if(accepted)dsp->ram[0x7c]&=(uint8_t)~(1u<<ch);
  dsp->ram[(ch<<4)|9]=sample>>7;
  v->sampleOut=sample;
}
'''
candidate=p.once(candidate,"static void dsp_cycleChannel(Dsp* dsp, int ch) {\n",stream+"\nstatic void dsp_cycleChannel(Dsp* dsp, int ch) {\n  if(dsp->channel[ch].brrByte || dsp->channel[ch].konDelay || (dsp->evenCycle && dsp->channel[ch].keyOn)) { ur_stream_cycle(dsp,ch); return; }\n")

# Versioned padding migration: real old DSP writes a synthetic legacy blob;
# the candidate reads it with the real version getter and actual DSP callback.
snes=(native/"snes.c").read_text()
common=(native.parent/"common_rtl.c").read_text()
version=snes[snes.index("static uint32_t s_saveload_version = 10;"):snes.index("void snes_saveload(Snes *snes")]
version=p.once(version,"s_saveload_version = 10;","s_saveload_version = 11;")
version=p.once(version,"version ? version : 10;","version ? version : 11;")
assert "#define RTL_SAV_VERSION 10u" in common
assert common.count("snes_saveload_set_version(hdr[1]);")==2
assert common.count("snes_saveload_set_version(RTL_SAV_VERSION);")==3
candidate=p.once(candidate,"void dsp_saveload(Dsp *dsp, SaveLoadInfo *sli) {\n  sli->func(sli, &dsp->ram, sizeof(Dsp) - offsetof(Dsp, ram));\n}",
"""extern uint32_t snes_saveload_get_version(void);
void dsp_saveload(Dsp *dsp, SaveLoadInfo *sli) {
  sli->func(sli, &dsp->ram, sizeof(Dsp) - offsetof(Dsp, ram));
  if (snes_saveload_get_version() < 11) {
    for (int ch=0; ch<8; ++ch) {
      dsp->channel[ch].konDelay=0;
      dsp->channel[ch].brrByte=0;
      dsp->channel[ch].brrPos=0;
    }
  }
}""")
# Adapt the real shadow consumers and retain incremental BRR forensics.
shadow=(native/"dsp_shadow.c").read_text()
shadow_h=(native/"dsp_shadow.h").read_text()
assert p.git_blob(shadow.encode())=="8830db085ce115dcbd842ec0535110e4992273f7"
shadow_h=p.once(shadow_h,"  int enabled;","  int enabled;\n  float stream_voice[8]; // transient pre-envelope-update dry voice")
decl=r'''
void dsp_shadow_capture_voice(DspShadow* sh, Dsp* dsp, int ch,
                              int sampleNum, int offset, int sample);
void dsp_shadow_verify_brr_range(const uint8_t* aram, uint16_t blockStart,
    uint8_t header, int first, int count, int oldSeed, int olderSeed,
    const int16_t* canonOut);
'''
shadow_h=p.once(shadow_h,"void dsp_shadow_free(DspShadow* sh);","void dsp_shadow_free(DspShadow* sh);\n"+decl)
shadow=p.once(shadow,"    float s;\n    if (c->useNoise)", """    if (c->brrByte || c->konDelay) {
      float voice = sh->stream_voice[ch];
      dryL += voice * ((float)c->volumeL / 64.0f);
      dryR += voice * ((float)c->volumeR / 64.0f);
      continue;
    }
    float s;
    if (c->useNoise)""")
shadow=p.once(shadow,"    if (c->useNoise || c->gain == 0) continue;",
    "    if (c->brrByte || c->konDelay || c->useNoise || c->gain == 0) continue;")
capture=r'''
/* Streaming V3 emits before envelope and V4 decode/advance. Capture the
 * actual interpolation window while it exists; no serialized shadow state. */
void dsp_shadow_capture_voice(DspShadow* sh, Dsp* dsp, int ch,
                              int sampleNum, int offset, int sample) {
  DspChannel* c=&dsp->channel[ch];
  float s=(float)dsp->noiseSample;
  if (!c->useNoise) {
    const int16_t* buf=&c->decodeBuffer[sampleNum];
    s=cubic((float)buf[1],(float)buf[2],(float)buf[3],(float)buf[3],
            (float)offset/256.0f)*0.5f;
#if SNESRECOMP_DSP_FORENSICS
    if (c->gain)
      audio_trace_on_faithful_div((double)(sample-ref_gauss(c->decodeBuffer,sampleNum,offset))/32768.0);
#else
    (void)sample;
#endif
  }
  sh->stream_voice[ch]=s*((float)c->gain/2048.0f);
}
'''
shadow=p.once(shadow,"// Faithful BRR reference",capture+"\n// Faithful BRR reference")
# Reuse the independent existing full-scale decoder, retaining block offsets
# and passing the header actually read by the streaming engine.
sig="""void dsp_shadow_verify_brr(const uint8_t* aram, uint16_t blockStart,
                           int oldSeed, int olderSeed, const int16_t* canonOut16) {"""
new_sig="""void dsp_shadow_verify_brr_range(const uint8_t* aram, uint16_t blockStart,
    uint8_t header, int first, int count, int oldSeed, int olderSeed,
    const int16_t* canonOut) {"""
assert shadow.count(sig)==2
shadow=shadow.replace(sig,new_sig)
shadow=p.once(shadow,"  int header = aram[blockStart];\n","")
shadow=p.once(shadow,"  for (int i = 0; i < 16; i++) {","  for (int i = first; i < first+count; i++) {")
shadow=p.once(shadow,"(int)canonOut16[i] * 2","(int)canonOut[i-first] * 2")
shadow=p.once(shadow,"  (void)aram; (void)blockStart; (void)oldSeed; (void)olderSeed; (void)canonOut16;",
  "  (void)aram; (void)blockStart; (void)header; (void)first; (void)count;\n  (void)oldSeed; (void)olderSeed; (void)canonOut;")
shadow=p.once(shadow,"// Faithful echo-FIR reference",sig+r'''
  dsp_shadow_verify_brr_range(aram,blockStart,aram[blockStart],0,16,
                             oldSeed,olderSeed,canonOut16);
}
// Faithful echo-FIR reference''')
candidate=p.once(candidate,"  int shift=header>>4, filter=(header>>2)&3;",
"""#if SNESRECOMP_DSP_FORENSICS
  int oldSeed=v->decodeBuffer[(v->brrPos+11)%12];
  int olderSeed=v->decodeBuffer[(v->brrPos+10)%12];
#endif
  int shift=header>>4, filter=(header>>2)&3;""")
candidate=p.once(candidate,"  v->brrPos=(v->brrPos+4)%12;",
"""#if SNESRECOMP_DSP_FORENSICS
  dsp_shadow_verify_brr_range(dsp->apu_ram,v->decodeOffset,header,
      2*(v->brrByte-1),4,oldSeed,olderSeed,&v->decodeBuffer[v->brrPos]);
#endif
  v->brrPos=(v->brrPos+4)%12;""")
candidate=p.once(candidate,"  sample=(sample*v->gain)>>11;",
"""  if(dsp->shadow)
    dsp_shadow_capture_voice((DspShadow*)dsp->shadow,dsp,ch,index,
                             (v->pitchCounter>>4)&255,sample);
  sample=(sample*v->gain)>>11;""")
h=r'''
#include <assert.h>
#include <math.h>
#include "dsp.c"
#include "dsp_shadow.c"
static unsigned comparisons, gaussian;
static int first_expected, group_calls;
void audio_trace_on_reg_write(uint8_t a,uint8_t v){(void)a;(void)v;}
void audio_trace_on_brr_compare(uint16_t block,uint8_t header,uint8_t index,
 int canon,int ref,int old,int older){
 (void)block;(void)header;(void)old;(void)older;
 assert(canon==ref);
 assert(index==first_expected+group_calls);
 group_calls++;comparisons++;
}
void audio_trace_on_faithful_div(double d){assert(isfinite(d));gaussian++;}
void audio_trace_on_shadow_div(double l,double r){(void)l;(void)r;}
void audio_trace_on_echo_div(double d){(void)d;}
static void shadow_expect(DspShadow* sh,Dsp*d,float expected) {
 float l,r;shadow_render_dry(sh,d,&l,&r);
 assert(fabsf(l-expected)<0.001f && fabsf(r-expected)<0.001f);
}
int main(void){
 static uint8_t ram[65536];
 Dsp d={0};DspShadow sh={0};d.apu_ram=ram;d.shadow=&sh;sh.vf.gain=1;
 for(int ch=0;ch<8;ch++) for(int noise=0;noise<2;noise++){
  dsp_reset(&d);d.reset=false;d.evenCycle=true;d.noiseSample=4096;
  d.masterVolumeL=d.masterVolumeR=127;
  DspChannel*v=&d.channel[ch];v->gain=1024;v->adsrState=2;
  v->volumeL=v->volumeR=64;v->useGain=true;v->directGain=true;
  v->gainValue=2032;v->useNoise=noise;
  for(int i=0;i<19;i++)v->decodeBuffer[i]=4096;
  ram[0]=0;ram[1]=0x20;ram[2]=0;ram[3]=0x20;
  for(int i=0;i<99;i++)ram[0x2000+i]=i%9==0?0x78:(uint8_t)(i*13);
  dsp_write(&d,0x4c,1<<ch);dsp_cycleChannel(&d,ch);
  shadow_expect(&sh,&d,(noise?2048.f:1024.f)*127.f/128.f);
  for(int t=1;t<=5;t++){
   first_expected=2*(v->brrByte-1);group_calls=0;
   d.evenCycle=!(t&1);dsp_cycleChannel(&d,ch);
   assert(v->sampleOut==0);shadow_expect(&sh,&d,0);
  }
  assert(v->konDelay==0&&v->gain==2032);
  /* Distinct ring positions must use the pre-advance interpolation window. */
  v->useNoise=false;v->pitch=0x1000;v->pitchCounter=0x3000;
  v->brrPos=8;v->brrByte=7;
  for(int i=0;i<12;i++)v->decodeBuffer[i]=i*100;
  for(int i=0;i<7;i++)v->decodeBuffer[i+12]=v->decodeBuffer[i];
  float want=(float)v->decodeBuffer[13]*0.5f*2032.f/2048.f*127.f/128.f;
  dsp_cycleChannel(&d,ch);
  assert(v->pitchCounter==0x4000);
  shadow_expect(&sh,&d,want);
 }
 unsigned start=comparisons;
 for(int shift=0;shift<16;shift++)for(int filter=0;filter<4;filter++)
 for(int pos=0;pos<12;pos+=4)for(int byte=1;byte<9;byte+=2)
 for(int wrap=0;wrap<2;wrap++){
  dsp_reset(&d);DspChannel*v=&d.channel[0];
  v->decodeOffset=wrap?65534:0x3000;v->brrPos=pos;v->brrByte=byte;
  uint8_t header=(shift<<4)|(filter<<2);
  /* Header RAM differs deliberately: verify the latched header passed in. */
  ram[v->decodeOffset]=header^0x10;
  ram[(uint16_t)(v->decodeOffset+byte)]=0x8f;
  ram[(uint16_t)(v->decodeOffset+byte+1)]=0x71;
  for(int i=0;i<12;i++)v->decodeBuffer[i]=(i&1)?-16000+i:14000-i;
  for(int i=0;i<7;i++)v->decodeBuffer[i+12]=v->decodeBuffer[i];
  first_expected=2*(byte-1);group_calls=0;
  ur_stream_decode(&d,0,header);
#if SNESRECOMP_DSP_FORENSICS
  assert(group_calls==4);
#else
  assert(group_calls==0);
#endif
 }
#if SNESRECOMP_DSP_FORENSICS
 assert(comparisons-start==6144 && gaussian==24);
#else
 assert(comparisons==0 && gaussian==0);
#endif
 printf("trace=%d: 16 eight-voice noise/BRR onset captures, 80 silent dry ticks, 16 pre-advance ring captures, 1536 four-sample groups, %u group comparisons, %u Gaussian observations\n",SNESRECOMP_DSP_FORENSICS,comparisons-start,gaussian);
}
'''
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp)
 for name,src in (("dsp.c",candidate),("dsp.h",candidate_header),("dsp_shadow.c",shadow),("dsp_shadow.h",shadow_h),("test.c",h)):
  (root/name).write_text(src)
 lines=[]
 for trace in (0,1):
  exe=root/f"test{trace}"
  subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections",f"-DSNESRECOMP_TRACE={trace}","-I",str(native),str(root/"test.c"),"-Wl,--gc-sections","-lm","-o",str(exe)],check=True)
  lines.append(subprocess.check_output([str(exe)],text=True).strip())
  print(lines[-1])
 report={"source_sha":os.environ["UR_EXPERIMENT_SOURCE_SHA"],"controls":lines,"candidate_sha256":hashlib.sha256(candidate.encode()).hexdigest(),"shadow_sha256":hashlib.sha256(shadow.encode()).hexdigest(),"scope":"Actual candidate and actual shadow render/BRR trace path, trace on/off, bounded synthetic voice tests. No full verifier, PCM, save host or Windows qualification."}
 (out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
PY
