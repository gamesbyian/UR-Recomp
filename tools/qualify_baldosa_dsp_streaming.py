"""Bounded source V3c/V4 and native streaming regression (direct GAIN)."""
import hashlib,json,os,subprocess,sys,tempfile
from pathlib import Path
import baldosa_dsp_signed_mix_patch as p
import baldosa_dsp_streaming_patch as streaming
native=Path(sys.argv[1]).resolve()
out=Path(sys.argv[2])
out.mkdir(parents=True,exist_ok=True)
ref=Path("third_party/src/snes9x-libretro/apu/bapu/dsp/SPC_DSP.cpp").read_bytes().replace(b"\r\n",b"\n").decode()
assert p.git_blob(ref.encode())=="495f4a6dce5c30fbbfd44e22d597df9b6704e702"
src=(native/"dsp.c").read_bytes().replace(b"\r\n",b"\n").decode()
# The preceding signed-mix oracle already applied its production patch.
patched=src
candidate,candidate_header,shadow,shadow_header=streaming.patch_dsp(
    patched,*(streaming.read(native/name) for name in ("dsp.h","dsp_shadow.c","dsp_shadow.h")))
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
#include "dsp_shadow.c"
uint32_t snes_saveload_get_version(void){return 14;}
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
# Exact Gaussian branch, using the native table (already byte-pinned equal).
gauss=patched[patched.index("const uint16_t gaussValues[512] = {"):].split("};",1)[0]+"};"
gbody=ref.split("case 2: // Original gaussian filter",1)[1].split("break;",1)[0].split("{",1)[1]
gbody=gbody.replace("short const*","uint16_t const*").replace("gauss +","gaussValues +").replace("gauss       +","gaussValues       +")
ginterp=gauss+"\nstatic int interpolate(voice_t*v){int out; int const* in=&v->buf[(v->interp_pos>>12)+v->buf_pos];"+gbody+"\nreturn out;\n}"
# Use deterministic nonconstant signed BRR data, all four filters, optionally
# modify one not-yet-consumed pair at tick 3. Static register path only.
oracle2=oracle.replace("static int interpolate(voice_t*v){assert(m.t_non & v->vbit);return 0;}",ginterp)
oracle2=oracle2.replace("for(int kind=0;kind<3;kind++)","for(int kind=0;kind<8;kind++)")
oracle2=oracle2.replace("prior=(int[]){0,1024,2032}[kind], kon=kind!=2","prior=0, kon=1")
oracle2=oracle2.replace("m.t_non=v.vbit;","m.t_non=0;")
oracle2=oracle2.replace("for(int a=0x2000;a<0x2009;a++)m.ram[a]=a==0x2000?0x70:0x11;","for(int a=0x2000;a<0x2063;a++)m.ram[a]=(a-0x2000)%9==0?(0x70|((kind&3)<<2)):(uint8_t)(a*37+19);")
oracle2=oracle2.replace("for(int t=0;t<8;t++){","for(int t=0;t<24;t++){\n   if(t==3&&(kind&4))m.ram[0x2005]=0x8e;")
oracle2=oracle2.replace('printf("%d %d %d %d %d %d %d %d %d %d %d\\n",ch,pitch,prior,kon,t,m.t_output/2,v.env,v.interp_pos,v.brr_addr,v.brr_offset,decodes);','printf("%d %d %d %d %d %d %d %d %d %d %d %d\\n",ch,pitch,kind,kon,t,m.t_output/2,v.env,v.interp_pos,v.brr_addr,v.brr_offset,v.buf_pos,v.t_envx_out);')
harness2=harness.replace("for(int kind=0;kind<3;kind++)","for(int kind=0;kind<8;kind++)")
harness2=harness2.replace("prior=(int[]){0,1024,2032}[kind],kon=kind!=2","prior=0,kon=1")
harness2=harness2.replace("d.channel[ch].useNoise=true;","d.channel[ch].useNoise=false;")
harness2=harness2.replace("for(int a=0x2000;a<0x2009;a++)ram[a]=a==0x2000?0x70:0x11;","for(int a=0x2000;a<0x2063;a++)ram[a]=(a-0x2000)%9==0?(0x70|((kind&3)<<2)):(uint8_t)(a*37+19);")
harness2=harness2.replace("for(int t=0;t<8;t++){","for(int t=0;t<24;t++){\n   if(t==3&&(kind&4))ram[0x2005]=0x8e;")
harness2=harness2.replace('printf("%d %d %d %d %d %d %d %d %d\\n",ch,pitch,prior,kon,t,d.channel[ch].sampleOut,d.channel[ch].gain,d.channel[ch].pitchCounter,d.channel[ch].decodeOffset);','printf("%d %d %d %d %d %d %d %d %d %d %d %d\\n",ch,pitch,kind,kon,t,d.channel[ch].sampleOut,d.channel[ch].gain,d.channel[ch].pitchCounter,d.channel[ch].decodeOffset,d.channel[ch].brrByte,d.channel[ch].brrPos,d.ram[(ch<<4)|8]);')
# Build baseline/candidate layouts and candidate save/load mid-delay via the
# actual dsp_saveload callback, not a parallel serialization model.
layout=r'''
#include <stddef.h>
#include "dsp.h"
int main(void){
 printf("%zu %zu %zu %zu %zu %zu %zu %zu %zu %zu %zu %zu\n",
 sizeof(Dsp),sizeof(DspChannel),offsetof(Dsp,ram),offsetof(Dsp,channel),
 offsetof(Dsp,dirPage),offsetof(Dsp,sampleBuffer),offsetof(Dsp,sampleRead),
 offsetof(DspChannel,decodeBuffer),offsetof(DspChannel,decodeOffset),
 offsetof(DspChannel,adsrRates),offsetof(DspChannel,gain),offsetof(DspChannel,sampleOut));
}
'''
def run2(name,h,source=None,hd=None):
 with tempfile.TemporaryDirectory() as t:
  root=Path(t)
  if source is not None:
   (root/"dsp.c").write_text(source)
   (root/"dsp_shadow.c").write_text(shadow)
   (root/"dsp_shadow.h").write_text(shadow_header)
  if hd is not None:(root/"dsp.h").write_text(hd)
  (root/"test.c").write_text(h)
  exe=root/"test"
  subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections","-I",str(native),str(root/"test.c"),"-Wl,--gc-sections","-lm","-o",str(exe)],check=True)
  result=subprocess.check_output([str(exe)],text=True)
  (out/(name+".txt")).write_text(result)
  return [tuple(map(int,l.split())) for l in result.splitlines()]
old_layout=run2("old_layout",layout)
new_layout=run2("new_layout",layout,hd=candidate_header)
assert old_layout==new_layout
# Test actual same-format save/load at tick 2 for every candidate case.
harness2=harness2.replace("int main(void){",r'''
static unsigned char snapshot[sizeof(Dsp)];
static size_t snap_len;
static void save(SaveLoadInfo*s,void*data,size_t n){(void)s;memcpy(snapshot,data,n);snap_len=n;}
static void load(SaveLoadInfo*s,void*data,size_t n){(void)s;assert(n==snap_len);memcpy(data,snapshot,n);}
int main(void){
''')
harness2=harness2.replace("assert(!d.channel[ch].keyOn);",r'''
   assert(!d.channel[ch].keyOn);
   if(t==2){
    SaveLoadInfo writer={.func=save},reader={.func=load};
    Dsp resumed={0};resumed.apu_ram=ram;
    dsp_saveload(&d,&writer);dsp_saveload(&resumed,&reader);
    assert(resumed.channel[ch].konDelay==d.channel[ch].konDelay);
    assert(resumed.channel[ch].brrByte==d.channel[ch].brrByte);
    assert(resumed.channel[ch].brrPos==d.channel[ch].brrPos);
    assert(!memcmp(&d.ram,&resumed.ram,snap_len));
    d=resumed;
   }
''')

# Static onset and late-RAM-mutation matrix, then dynamic controls.
static_a=run2("reference_static",oracle2)
static_b=run2("candidate_static",harness2,candidate,candidate_header)
assert len(static_a)==len(static_b)==4608
assert all(x[:5]==y[:5] and (x[4]==0 or x[5:]==y[5:]) for x,y in zip(static_a,static_b))
print("4416 post-KON static comparisons agree")
oracle3=oracle2.replace("kind<8","kind<28").replace("t<24","t<40")
harness3=harness2.replace("kind<8","kind<28").replace("t<24","t<40")
oracle3=oracle3.replace("if(t==3&&(kind&4))m.ram[0x2005]=0x8e;","")
harness3=harness3.replace("if(t==3&&(kind&4))ram[0x2005]=0x8e;","")
# Seven cases, each at four filters: KOFF during delay; KOFF after onset;
# retrigger during delay; retrigger active voice; soft reset; loop; end-only.
oracle3=oracle3.replace("for(int t=0;t<40;t++){",r'''
  int scenario=kind>>2,endx=255;
  if(scenario>=5)m.ram[0x2000]|=scenario==5?3:1;
  for(int t=0;t<40;t++){
''')
harness3=harness3.replace("for(int t=0;t<40;t++){",r'''
  int scenario=kind>>2;
  ram[2]=0x09;ram[3]=0x20;
  if(scenario>=5)ram[0x2000]|=scenario==5?3:1;
  for(int t=0;t<40;t++){
''')
oracle3=oracle3.replace("m.kon=t==0&&kon?v.vbit:0;m.t_pitch=pitch;",
r'''m.kon=(t==0||(scenario==2&&t==4)||(scenario==3&&t==12))?v.vbit:0;
   m.t_koff=((scenario==0&&t>=2&&t<6)||(scenario==1&&t>=10&&t<16))?v.vbit:0;
   m.reg[flg]=(scenario==4&&t==10)?0x80:0;
   m.t_brr_next_addr=v.kon_delay?0x2000:0x2009;
   m.t_pitch=pitch;''')
harness3=harness3.replace("if(t==0&&kon)dsp_write(&d,0x4c,1<<ch);",
r'''if(t==0||(scenario==2&&t==4)||(scenario==3&&t==12))dsp_write(&d,0x4c,1<<ch);
   dsp_write(&d,0x5c,((scenario==0&&t>=2&&t<6)||(scenario==1&&t>=10&&t<16))?1<<ch:0);
   d.reset=(scenario==4&&t==10);''')
oracle3=oracle3.replace("voice3(&v);voice4(&v);","voice3(&v);voice4(&v);\n   endx|=m.t_looped;if(v.kon_delay==5)endx&=~v.vbit;")
oracle3=oracle3.replace("v.buf_pos,v.t_envx_out);","v.buf_pos,v.t_envx_out,v.kon_delay,endx);")
harness3=harness3.replace("d.channel[ch].brrPos,d.ram[(ch<<4)|8]);","d.channel[ch].brrPos,d.ram[(ch<<4)|8],d.channel[ch].konDelay,d.ram[0x7c]);")
oldfmt=r'printf("%d %d %d %d %d %d %d %d %d %d %d %d\n",'
newfmt=r'printf("%d %d %d %d %d %d %d %d %d %d %d %d %d %d\n",'
assert oldfmt in oracle3 and oldfmt in harness3
oracle3=oracle3.replace(oldfmt,newfmt)
harness3=harness3.replace(oldfmt,newfmt)
a=run2("reference_dynamic",oracle3)
b=run2("candidate_dynamic",harness3,candidate,candidate_header)
assert len(a)==len(b)==26880
assert all(len(x)==len(y)==14 and x[:5]==y[:5] for x,y in zip(a,b))
summary={}
for scenario in range(7):
 pairs=[(x,y) for x,y in zip(a,b) if x[2]//4==scenario and x[4]>0]
 differences=[(x,y) for x,y in pairs if x[5:]!=y[5:]]
 summary[scenario]={"rows":len(pairs),"output_mismatches":sum(x[5]!=y[5] for x,y in pairs),"state_mismatches":len(differences),"first_differences":differences[:3]}
report={"source_sha":os.environ.get("GITHUB_SHA","local"),"reference_blob":p.git_blob(ref.encode()),"native_blob":p.git_blob(src.encode()),"candidate_sha256":hashlib.sha256(candidate.encode()).hexdigest(),"rows":len(a),"scenarios":summary,"scope":"Source V3c/V4/BRR/Gaussian with V2 pointer selection and V5 ENDX accumulation modeled at voice tick boundary; direct GAIN; no exact register-write timing, modulation, global counter, shadow or save migration qualification."}
(out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
print(json.dumps(report,indent=2))
assert all(v["output_mismatches"]==v["state_mismatches"]==0 for v in summary.values())

# Direct GAIN decay-stage oracle, including subsequent ADSR switching.
direct_oracle=r'''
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
direct_harness=r'''
#include <assert.h>
#include "dsp.c"
#include "dsp_shadow.c"
uint32_t snes_saveload_get_version(void){return 14;}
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

direct_ref=run2("direct_reference",direct_oracle)
direct_stream=run2("direct_streaming",direct_harness,candidate,candidate_header)
direct_legacy=run2("direct_legacy",direct_harness.replace("v->brrByte=1;","v->brrByte=0;"),candidate,candidate_header)
assert len(direct_ref)==4216
assert direct_ref==direct_stream==direct_legacy
print("4216 direct GAIN/ADSR rows agree for each streaming and legacy path")

# Reach the decay stage through actual KON and fast attack, not a seeded stage.
# Check the first following ADSR sustain step and a raw DSP roundtrip.
reachable=direct_harness.split("int main(void){",1)[0]+r'''
static unsigned char snapshot[sizeof(Dsp)];
static size_t snap_len;
static void save(SaveLoadInfo*s,void*data,size_t n){(void)s;memcpy(snapshot,data,n);snap_len=n;}
static void load(SaveLoadInfo*s,void*data,size_t n){(void)s;assert(n==snap_len);memcpy(data,snapshot,n);}
int main(void){
 for(int ch=0;ch<8;ch++)for(int reg=1;reg<16;reg++){
  Dsp d={0};memset(ram,0,sizeof(ram));d.apu_ram=ram;dsp_reset(&d);
  dsp_write(&d,0x6c,0);dsp_write(&d,0x3d,1<<ch);
  ram[1]=0x20;ram[3]=0x20;
  dsp_write(&d,ch*16+6,31);dsp_write(&d,ch*16+5,0x8f);
  dsp_write(&d,0x4c,1<<ch);
  int t;
  for(t=0;t<16&&d.channel[ch].adsrState!=1;t++){
   d.evenCycle=!(t&1);dsp_cycleChannel(&d,ch);
  }
  assert(t<16&&d.channel[ch].brrByte&&d.channel[ch].gain==2047);
  dsp_write(&d,ch*16+5,0);dsp_write(&d,ch*16+7,reg);
  d.evenCycle=!(t++&1);dsp_cycleChannel(&d,ch);
  assert(d.channel[ch].gain==reg*16&&d.channel[ch].adsrState==2);
  SaveLoadInfo writer={.func=save},reader={.func=load};
  Dsp resumed={0};resumed.apu_ram=ram;
  dsp_saveload(&d,&writer);dsp_saveload(&resumed,&reader);
  assert(!memcmp(&d.ram,&resumed.ram,snap_len));
  dsp_write(&resumed,ch*16+6,31);dsp_write(&resumed,ch*16+5,0x80);
  resumed.evenCycle=!(t&1);dsp_cycleChannel(&resumed,ch);
  assert(resumed.channel[ch].gain==reg*16-1&&resumed.channel[ch].adsrState==2);
  printf("%d %d %d %d\n",ch,reg,resumed.channel[ch].gain,resumed.channel[ch].adsrState);
 }
}
'''
assert len(run2("direct_reachable",reachable,candidate,candidate_header))==120
print("120 actual KON -> decay -> direct GAIN -> save/load -> ADSR transitions passed")

# Programmed GAIN and attack/stage/bend transitions (50818078877).
envelope_common=r'''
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
envelope_oracle=r'''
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
'''+envelope_common
envelope_harness=r'''
#include <assert.h>
#include "dsp.c"
#include "dsp_shadow.c"
static uint32_t version=14;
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
'''+envelope_common
envelope_harness=envelope_harness.replace("int main(void){matrix();targeted();sequence();}",r'''
static unsigned char snapshot[sizeof(Dsp)-offsetof(Dsp,ram)];
static void save_raw(SaveLoadInfo *s,void *data,size_t size){(void)s;assert(size==sizeof(snapshot));memcpy(snapshot,data,size);}
static void load_raw(SaveLoadInfo *s,void *data,size_t size){(void)s;assert(size==sizeof(snapshot));memcpy(data,snapshot,size);}
static void continuity(void){
 SaveLoadInfo save={.func=save_raw},load={.func=load_raw};
 assert(!dsp_snapshot_preflight(NULL,sizeof(snapshot),13));
 assert(!dsp_snapshot_preflight(snapshot,sizeof(snapshot)-1,13));
 for(int ch=0;ch<8;ch++){
  init(ch,2,1520);step(0,31,224);
  assert(gain_out()==1520&&d.channel[ch].envelopeBend==1);
  dsp_saveload(&d,&save);step(0,31,255);assert(gain_out()==1528);
  dsp_saveload(&d,&load);step(0,31,255);assert(gain_out()==1528);
  size_t off=offsetof(Dsp,channel)-offsetof(Dsp,ram)+ch*sizeof(DspChannel)+offsetof(DspChannel,envelopeBend);
  for(unsigned poison=0;poison<256;poison++){
   snapshot[off]=poison;
   assert(dsp_snapshot_preflight(snapshot,sizeof(snapshot),12));
   assert(dsp_snapshot_preflight(snapshot,sizeof(snapshot),13)==(poison<=2));
   version=12;dsp_saveload(&d,&load);version=14;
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
envelope_ref=run2("envelope_reference",envelope_oracle)
for path,mode in (("stream",1),("legacy",0)):
    rows=run2("envelope_"+path,envelope_harness.replace("STREAMING",str(mode)),candidate,candidate_header)
    assert len(rows)==91912 and rows==envelope_ref
    print(f"91912 envelope rows, 8 reachable voice roundtrips and 2048 historical padding/preflight controls passed: {path}")

# Full grouped DSP phase30..29, exact pinned reference, verified in
# experiments 50876281801 and 50886466259. Seeded envelope/noise state,
# not absolute CPU/SPC phase, subcycle register timing or PCM acceptance.
refdir=Path("third_party/src/snes9x-libretro/apu/bapu/dsp").resolve()
def run_full(name,code,src=None,h=None,version=13,streaming=0):
 root=Path(tmp)/name;root.mkdir()
 if src is not None:
  for n,v in (("dsp.c",src),("dsp.h",h),("dsp_shadow.c",shadow),("dsp_shadow.h",shadow_header)):
   (root/n).write_text(v)
 f=root/("probe.c" if src is not None else "probe.cpp");f.write_text(code);exe=root/"probe"
 args=["cc","-std=c11",f"-DVERSION={version}",f"-DSTREAMING={streaming}","-I",str(native)] if src is not None else ["c++","-std=c++11","-D_DEBUG","-I",str(refdir)]
 # Full-cycle native probe reaches the real shadow mixer; link its pinned verifier.
 subprocess.run(args+["-O2","-ffunction-sections","-fdata-sections",str(f)]+([str(native/"audio_shadow.c")] if src is not None else [])+["-Wl,--gc-sections","-lm","-o",str(exe)],check=True)
 with (out/(name+".txt")).open("w") as f,(out/(name+".log")).open("w") as log:
  subprocess.run([str(exe)],stdout=f,stderr=log,check=True)

def compare_full(label,nh,rh):
 with tempfile.TemporaryDirectory() as tmp_dir:
  global tmp
  tmp=tmp_dir
  run_full(label+"_reference",rh)
  rr=(out/(label+"_reference.txt")).read_bytes()
  assert len(rr.splitlines())==65536
  for mode in (0,1):
   name=label+"_candidate"+str(mode)
   run_full(name,nh,candidate,candidate_header,14,mode)
   assert (out/(name+".txt")).read_bytes()==rr
   print(f"65536 grouped DSP {label} comparisons, raw roundtrip and 256 historical epoch controls passed: {mode}")

common=r'''
static int gain_reg(int t,int ch){
 if(t%257==0)return 64;
 int rate=(t/1024+ch*5)%32;
 return ((t/257+ch)&1?128:192)|rate;
}
static int noise_reg(int t){return 32|((t/1024+11)%32);}
static int phase_for(int p){return p?12345:0;}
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
 for(int p=0;p<2;p++){
  init(phase_for(p));
  for(int t=0;t<32768;t++){
   dsp_write(&d,0x6c,noise_reg(t));
   for(int ch=0;ch<8;ch++)dsp_write(&d,ch*16+7,gain_reg(t,ch));
   dsp_cycle(&d);
   printf("%d %d %u",p,t,(uint16_t)d.noiseSample&0x7fff);
   for(int ch=0;ch<8;ch++)printf(" %u",d.channel[ch].gain);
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
 for(int p=0;p<2;p++){
  memset(ram,0,sizeof(ram));d.init(ram);d.set_output(&sink);
  unsigned char regs[128]={0};d.load(regs);d.write(0x6c,32);d.write(0x3d,255);
  d.m.phase=30;d.m.counter=phase_for(p);d.m.t_non=255;
  d.m.t_adsr0=0;d.m.t_brr_header=0;
  for(int ch=0;ch<8;ch++){
   d.write(ch*16+5,0);d.write(ch*16+7,64);
   d.m.voices[ch].env_mode=SPC_DSP::env_sustain;
   d.m.voices[ch].env=d.m.voices[ch].hidden_env=1024;
  }
  for(int t=0;t<32768;t++){
   d.write(0x6c,noise_reg(t));
   for(int ch=0;ch<8;ch++)d.write(ch*16+7,gain_reg(t,ch));
   d.run(32);
   printf("%d %d %d",p,t,d.m.noise);
   for(int ch=0;ch<8;ch++)printf(" %d",d.m.voices[ch].env);
   printf(" %d\n",d.m.counter);
  }
 }
}
'''

compare_full("gain_noise",nh,rh)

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

compare_full("adsr_noise",nh,rh)
