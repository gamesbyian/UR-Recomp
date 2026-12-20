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
writer=r'''
#include <assert.h>
#include "dsp.c"
void audio_trace_on_reg_write(uint8_t a,uint8_t v){(void)a;(void)v;}
static FILE *f;
static void save(SaveLoadInfo*s,void*data,size_t n){(void)s;assert(fwrite(data,1,n,f)==n);}
int main(int argc,char**argv){
 assert(argc==2);
 static uint8_t ram[65536];
 Dsp d={0};d.apu_ram=ram;dsp_reset(&d);d.reset=false;
 for(int ch=0;ch<8;++ch){
  DspChannel*v=&d.channel[ch];
  v->pitch=0x1000+ch*17;v->pitchCounter=ch*0x1000;
  v->decodeOffset=0x2000;v->gain=1000;v->adsrState=2;
  v->useGain=true;v->directGain=true;v->gainValue=2032;
  for(int i=0;i<19;++i)v->decodeBuffer[i]=100+ch*41+i*23;
  /* Actual former padding, not fields in the old build. */
  unsigned char*b=(unsigned char*)v;
  b[offsetof(DspChannel,pitchModulation)+sizeof(v->pitchModulation)]=5;
  b[offsetof(DspChannel,srcn)+sizeof(v->srcn)]=255;
  b[offsetof(DspChannel,previousFlags)+sizeof(v->previousFlags)]=255;
 }
 f=fopen(argv[1],"wb");assert(f);
 SaveLoadInfo s={.func=save};dsp_saveload(&d,&s);assert(!fclose(f));
 puts("old DSP wrote 8 active voices with deliberately nonzero former padding");
}
'''
reader=r'''
#include <assert.h>
#include "dsp.c"
void audio_trace_on_reg_write(uint8_t a,uint8_t v){(void)a;(void)v;}
''' + version + r'''
static unsigned char snapshot[sizeof(Dsp)];
static size_t len;
static void save(SaveLoadInfo*s,void*data,size_t n){(void)s;assert(n<=sizeof snapshot);memcpy(snapshot,data,n);len=n;}
static void load(SaveLoadInfo*s,void*data,size_t n){(void)s;assert(n==len);memcpy(data,snapshot,n);}
int main(int argc,char**argv){
 assert(argc==2);
 static uint8_t ram[65536];
 Dsp d={0};d.apu_ram=ram;
 FILE*f=fopen(argv[1],"rb");assert(f);len=fread(snapshot,1,sizeof snapshot,f);assert(feof(f));assert(!fclose(f));
 assert(len==sizeof(Dsp)-offsetof(Dsp,ram));
 unsigned char clean[sizeof snapshot];memcpy(clean,snapshot,len);
 for(int ch=0;ch<8;ch++){
  size_t base=offsetof(Dsp,channel)-offsetof(Dsp,ram)+ch*sizeof(DspChannel);
  assert(snapshot[base+offsetof(DspChannel,konDelay)]==5);
  assert(snapshot[base+offsetof(DspChannel,brrByte)]==255);
  assert(snapshot[base+offsetof(DspChannel,brrPos)]==255);
  clean[base+offsetof(DspChannel,konDelay)]=0;
  clean[base+offsetof(DspChannel,brrByte)]=0;
  clean[base+offsetof(DspChannel,brrPos)]=0;
 }
 SaveLoadInfo rd={.func=load},wr={.func=save};
 assert(snes_saveload_get_version()==11);
 for(unsigned v=6;v<=10;v++){
  snes_saveload_set_version(v);dsp_saveload(&d,&rd);
  assert(!memcmp(&d.ram,clean,len));
 }
 /* Compare migrated legacy path with the exact same bytes and clean padding. */
 Dsp control={0};control.apu_ram=ram;memcpy(&control.ram,clean,len);
 for(int t=0;t<32;t++){
  d.evenCycle=control.evenCycle=!(t&1);
  for(int ch=0;ch<8;ch++){dsp_cycleChannel(&d,ch);dsp_cycleChannel(&control,ch);}
  assert(!memcmp(&d.ram,&control.ram,len));
 }
 /* New version: roundtrip actual post-KON stream in mid-delay; preserve every
  * byte, then compare continued voice execution with the unpaused control. */
 snes_saveload_set_version(11);
 ram[0]=0;ram[1]=0x20;ram[2]=0;ram[3]=0x20;
 for(int i=0;i<99;i++)ram[0x2000+i]=i%9==0?0x78:(uint8_t)(i*13);
 d.evenCycle=true;dsp_write(&d,0x4c,255);
 for(int ch=0;ch<8;ch++)dsp_cycleChannel(&d,ch);
 d.evenCycle=false;for(int ch=0;ch<8;ch++)dsp_cycleChannel(&d,ch);
 d.evenCycle=true;for(int ch=0;ch<8;ch++)dsp_cycleChannel(&d,ch);
 assert(d.channel[0].konDelay==3 && d.channel[0].brrByte==3);
 dsp_saveload(&d,&wr);
 Dsp resumed={0};resumed.apu_ram=ram;dsp_saveload(&resumed,&rd);
 assert(!memcmp(&d.ram,&resumed.ram,len));
 for(int t=0;t<64;t++){
  d.evenCycle=resumed.evenCycle=!(t&1);
  for(int ch=0;ch<8;ch++){dsp_cycleChannel(&d,ch);dsp_cycleChannel(&resumed,ch);}
  assert(!memcmp(&d.ram,&resumed.ram,len));
 }
 puts("5 historical version tags: 24 padding bytes cleaned and all other bytes preserved; 256 legacy voice ticks and 512 v11 resumed voice ticks agree");
}
'''
def compile_case(root,name,h,source,header):
 folder=root/name;folder.mkdir()
 (folder/"dsp.c").write_text(source)
 (folder/"dsp.h").write_text(header)
 (folder/"test.c").write_text(h)
 exe=folder/"test"
 subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections","-I",str(native),str(folder/"test.c"),"-Wl,--gc-sections","-o",str(exe)],check=True)
 return exe
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp)
 a=compile_case(root,"legacy",writer,patched,header)
 b=compile_case(root,"new",reader,candidate,candidate_header)
 blob=root/"legacy.bin"
 lines=subprocess.check_output([str(a),str(blob)],text=True)+subprocess.check_output([str(b),str(blob)],text=True)
 print(lines,end="")
 report={"source_sha":os.environ["UR_EXPERIMENT_SOURCE_SHA"],"legacy_blob_sha256":hashlib.sha256(blob.read_bytes()).hexdigest(),"legacy_blob_size":blob.stat().st_size,"candidate_sha256":hashlib.sha256(candidate.encode()).hexdigest(),"controls":lines.splitlines(),"scope":"Actual DSP old and new raw callbacks, version getter/setter extracted from pinned snes.c with proposed v11 bump. Not whole RTLS file, host preflight, rollback, shadow, or native Windows qualification."}
 (out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
 print(json.dumps(report,indent=2))
PY
