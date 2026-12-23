"""Actual pinned APU timer wrap, legacy phase migration, raw preflight and SPC DIV."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import baldosa_dsp_streaming_patch as streaming

native=Path(sys.argv[1]).resolve()
candidate, header=streaming.patch_apu(*(streaming.read(native/name) for name in ("apu.c","apu.h")))
probe=r'''
#include "apu.h"
#include <assert.h>
#include <stdio.h>
#include <stddef.h>
#include <stdint.h>
uint64_t g_apu_timer0_total_ticks;
static uint32_t version=12;
uint32_t snes_saveload_get_version(void) {return version;}
int spc_runOpcode(Spc *s) {(void)s;return 1;}
void spc_reset(Spc *s) {(void)s;}
void dsp_reset(Dsp *d) {(void)d;}
void dsp_cycle(Dsp *d) {(void)d;}
uint8_t dsp_read(Dsp *d,uint8_t a) {(void)d;(void)a;return 0;}
void dsp_write(Dsp *d,uint8_t a,uint8_t v) {(void)d;(void)a;(void)v;}
void dsp_saveload(Dsp *d,SaveLoadInfo *s) {(void)d;(void)s;}
void spc_saveload(Spc *d,SaveLoadInfo *s) {(void)d;(void)s;}
void audio_trace_on_cpu_port_apply(uint8_t p,uint8_t v) {(void)p;(void)v;}
void audio_trace_on_spc_port_read(uint8_t p,uint8_t v) {(void)p;(void)v;}
void audio_trace_on_spc_port_write(uint8_t p,uint8_t v) {(void)p;(void)v;}
typedef struct {
  SaveLoadInfo base;
  unsigned char bytes[offsetof(Apu,pad)+6-offsetof(Apu,ram)];
  int read;
  size_t count;
} Stream;
static void transfer(SaveLoadInfo *s,void *data,size_t n) {
  Stream *f=(Stream *)s;
  assert(n==sizeof(f->bytes)&&f->count==0);
  if(f->read)memcpy(data,f->bytes,n);else memcpy(f->bytes,data,n);
  f->count=n;
}
static void stream(Apu *a,Stream *s,int load,unsigned v) {
  s->base.func=transfer;s->read=load;s->count=0;version=v;
  apu_saveload(a,&s->base);
  assert(s->count==sizeof(s->bytes));version=12;
}
static unsigned period(unsigned i) {return i==2?16:128;}
static uint64_t hash=UINT64_C(14695981039346656037);
static void feed(unsigned x) {hash=(hash^x)*UINT64_C(1099511628211);}
static void snapshot(Apu *a) {
  Stream s={0};Apu copy={0};
  stream(a,&s,0,12);stream(&copy,&s,1,12);
#ifdef UR_TIMER_CANDIDATE
  assert(apu_timer_snapshot_preflight(s.bytes,sizeof(s.bytes)));
#endif
  assert(!memcmp(copy.timer,a->timer,sizeof(a->timer)));
  assert(copy.cycles==a->cycles&&copy.cpuCyclesLeft==a->cpuCyclesLeft);
}
int main(int argc,char **argv) {
  int candidate=argc==2&&!strcmp(argv[1],"candidate");
  Apu a={0};Spc s={0};a.spc=&s;apu_reset(&a);
  a.timer[2].enabled=true;a.timer[2].target=1;
  apu_cycle(&a);
  assert(a.timer[2].counter==(candidate?0:1));
  if(candidate) {
    for(unsigned i=1;i<16;i++)apu_cycle(&a);
    assert(a.timer[2].counter==1);
  }
  const unsigned targets[]={0,1,20,230};
  unsigned checks=0,loads=0;
  for(unsigned v=10;v<=11;v++)for(unsigned k=0;k<4;k++)for(unsigned phase=0;phase<128;phase++)
  for(unsigned mask=0;mask<8;mask++) {
    Apu old={0};Stream f={0};
    old.cpuCyclesLeft=1;old.cycles=phase+256;
    for(unsigned i=0;i<3;i++) {
      old.timer[i].cycles=phase%period(i);
      old.timer[i].enabled=(mask>>i)&1;
      old.timer[i].target=targets[k];
      old.timer[i].divider=(phase*3+i*7)&255;
      old.timer[i].counter=(phase+i)&15;
    }
    stream(&old,&f,0,12);
#ifdef UR_TIMER_CANDIDATE
    assert(apu_timer_snapshot_preflight(f.bytes,sizeof(f.bytes)));
    assert(!apu_timer_snapshot_preflight(f.bytes,sizeof(f.bytes)-1));
    assert(!apu_timer_snapshot_preflight(NULL,sizeof(f.bytes)));
    for(unsigned i=0;i<3;i++){
      size_t off=offsetof(Apu,timer)-offsetof(Apu,ram)+i*sizeof(Timer)+offsetof(Timer,cycles);
      unsigned char before=f.bytes[off];
      for(unsigned bad=period(i);bad<256;bad++){
        f.bytes[off]=bad;
        assert(!apu_timer_snapshot_preflight(f.bytes,sizeof(f.bytes)));
      }
      f.bytes[off]=before;
    }
#endif
    memset(&a,0,sizeof(a));a.spc=&s;
    stream(&a,&f,1,v);loads++;
    for(unsigned i=0;i<3;i++) {
      assert(a.timer[i].divider==old.timer[i].divider);
      assert(a.timer[i].counter==old.timer[i].counter);
      assert(a.timer[i].cycles==(old.timer[i].cycles+(candidate?1:0))%period(i));
    }
    for(unsigned c=0;c<521;c++) {
      if(c==23)apu_cpuWrite(&a,0xf1,mask^5);
      if(c==61)apu_cpuWrite(&a,0xf1,mask);
      if(c==137)apu_cpuWrite(&a,0xfa+(phase%3),targets[(k+1)%4]);
      if(c==211)apu_cpuWrite(&a,0xf1,7);
      if(c==381)apu_cpuWrite(&a,0xf1,0);
      apu_cycle(&a);
      for(unsigned i=0;i<3;i++) {
        feed((a.timer[i].cycles+period(i)-(candidate?1:0))%period(i));
        feed(a.timer[i].divider);feed(a.timer[i].counter);
        feed(a.timer[i].target);feed(a.timer[i].enabled);
        if(c%31==0)feed(apu_cpuRead(&a,0xfd+i));
        checks++;
      }
      if(c==19||c==255||c==520)snapshot(&a);
    }
  }
  printf("legacy_loads=%u dynamic_timer_checks=%u state_roundtrips=%u normalized_state_hash=%016llx\n",loads,checks,3*loads,(unsigned long long)hash);
  return 0;
}
'''
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    shutil.copytree(native.parent, root/"candidate")
    fixed=root/"candidate/snes"
    (fixed/"apu.c").write_text(candidate,encoding="utf-8")
    (fixed/"apu.h").write_text(header,encoding="utf-8")
    (root/"probe.c").write_text(probe,encoding="utf-8")
    results=[]
    for side,source in (("baseline",native),("candidate",fixed)):
        executable=root/(side+"-probe")
        flags=["-DUR_TIMER_CANDIDATE"] if side=="candidate" else []
        subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections",
                        *flags,"-I",str(source),"-I",str(source.parent),
                        str(root/"probe.c"),str(source/"apu.c"),
                        "-Wl,--gc-sections","-o",str(executable)],check=True)
        results.append(subprocess.check_output([str(executable),side],text=True).strip())
    assert results[0]==results[1],results
    assert "legacy_loads=8192 dynamic_timer_checks=12804096 state_roundtrips=24576 " in results[0]
    print(results[1])
    print("Timer phase preflight: invalid countdowns, null and short raw buffers rejected.")
    print("Candidate APU SHA256:",hashlib.sha256(candidate.encode()).hexdigest())

# The exact canonical DIV transform, rather than a separately copied candidate.
# Compare the actual compiled opcode with the pinned reference opcode body.
div_source=streaming.read(native/"spc.c")
div_fixed=streaming.patch_spc(div_source)
div_ref=streaming.read(Path("third_party/src/snes9x-libretro/apu/bapu/smp/core/oppseudo_misc.cpp"))
assert streaming.git_blob(div_ref.encode())=="53ec1f302ff662d5ce1fced79f374a9594cb8139"
div_start=div_ref.index("case 0x9e: {")
div_end=div_ref.index("\n}",div_start)+2
div_block=div_ref[div_start:div_end]
assert "op_io(11)" in div_block
div_probe=r'''
#include "apu.h"
#include "spc.h"
#include <inttypes.h>
#include <assert.h>

/* Isolate actual opcode execution with a flat RAM bus. DIV has no data
 * accesses; the only read must be the opcode fetch. No timing or host claim. */
static unsigned reads, writes;
uint8_t apu_cpuRead(Apu *apu, uint16_t adr) {
  ++reads;
  return apu->ram[adr];
}
void apu_cpuWrite(Apu *apu, uint16_t adr, uint8_t v) {
  ++writes;
  apu->ram[adr] = v;
}
static void op_io(unsigned n) { assert(n == 11); }
typedef struct {
  uint8_t x;
  union { struct { uint8_t a, y; } B; uint16_t ya; };
  struct { bool v,h,n,z; } p;
} Ref;
static Ref reference(uint8_t a, uint8_t y, uint8_t x) {
  Ref regs = {0};
  uint16_t ya;
  regs.B.a=a; regs.B.y=y; regs.x=x;
  assert(regs.ya == (uint16_t)(a | (y << 8)));
  switch (0x9e) {
#include "reference.inc"
  }
  return regs;
}
static uint64_t fold(uint64_t h, uint8_t b) {
  return (h ^ b) * UINT64_C(1099511628211);
}
int main(int argc, char **argv) {
  assert(argc == 2);
  bool candidate = strcmp(argv[1],"candidate")==0;
  assert(candidate || strcmp(argv[1],"baseline")==0);
  Apu apu = {0}; Spc spc = {0};
  spc.apu=&apu; apu.spc=&spc; apu.ram[0x200]=0x9e;
  uint64_t total=0, different=0, az=0, yz=0, flags=0, normal=0, overflow=0, zero=0;
  uint64_t nativehash=UINT64_C(14695981039346656037), refhash=nativehash;
  unsigned examples=0;
  for(unsigned x=0;x<256;x++) for(unsigned y=0;y<256;y++) for(unsigned a=0;a<256;a++) {
    spc.a=a; spc.y=y; spc.x=x; spc.pc=0x200; spc.sp=0x9b;
    spc.c=true; spc.i=true; spc.p=true; spc.b=true;
    spc.n=false; spc.z=true; spc.v=false; spc.h=false;
    reads=writes=0;
    int cycles=spc_runOpcode(&spc);
    assert(cycles==12 && spc.pc==0x201 && reads==1 && writes==0);
    assert(spc.x==x && spc.sp==0x9b && spc.c && spc.i && spc.p && spc.b && !spc.stopped);
    Ref ref=reference(a,y,x);
    unsigned nf=spc.n*8+spc.z*4+spc.v*2+spc.h;
    unsigned rf=ref.p.n*8+ref.p.z*4+ref.p.v*2+ref.p.h;
    nativehash=fold(fold(fold(nativehash,spc.a),spc.y),nf);
    refhash=fold(fold(fold(refhash,ref.B.a),ref.B.y),rf);
    total++;
    if(spc.a!=ref.B.a || spc.y!=ref.B.y || nf!=rf) {
      different++;
      az+=spc.a!=ref.B.a; yz+=spc.y!=ref.B.y; flags+=nf!=rf;
      if(!x) zero++; else if(y>=2*x) overflow++; else normal++;
      if(examples++<12 || (a==0 && (y==2*x || y==255) && (x==1 || x==127 || x==128)))
        printf("x=%u y=%u a=%u native=%u,%u,%u reference=%u,%u,%u\n",x,y,a,spc.a,spc.y,nf,ref.B.a,ref.B.y,rf);
    }
  }
  printf("total=%" PRIu64 " mismatches=%" PRIu64 " a=%" PRIu64 " y=%" PRIu64 " flags=%" PRIu64 " zero_divisor=%" PRIu64 " overflow_path=%" PRIu64 " normal_path=%" PRIu64 "\n",total,different,az,yz,flags,zero,overflow,normal);
  printf("native_hash=%016" PRIx64 " reference_hash=%016" PRIx64 "\n",nativehash,refhash);
  assert(total==UINT64_C(16777216));
  if(candidate) assert(different==0 && nativehash==refhash);
  else assert(different>0 && zero>0 && overflow>0 && normal==0);
  return 0;
}

'''
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    (root/"candidate.c").write_text(div_fixed,encoding="utf-8")
    (root/"reference.inc").write_text(div_block+"\n",encoding="utf-8")
    (root/"probe.c").write_text(div_probe,encoding="utf-8")
    executable=root/"div-probe"
    subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections",
                    "-I",str(native),"-I",str(root),str(root/"probe.c"),
                    str(root/"candidate.c"),"-Wl,--gc-sections","-o",str(executable)],check=True)
    result=subprocess.check_output([str(executable),"candidate"],text=True)
    assert "total=16777216 mismatches=0 a=0 y=0 flags=0" in result
    assert "native_hash=37c2822b39239a81 reference_hash=37c2822b39239a81" in result
    print(result.strip())

# Actual opcode bus-order regression. The shim models ordinary RAM and the
# native F2/F3 address/data pair; it does not model sub-instruction timing.
word_probe=r'''
#include "apu.h"
#include "spc.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static unsigned count;
static struct { unsigned write, address, value; } trace[6];
static bool mmio;
static uint8_t select, dsp[128];
static void event(unsigned write, unsigned address, unsigned value) {
  assert(count < 6);
  trace[count].write=write; trace[count].address=address;
  trace[count++].value=value;
}
uint8_t apu_cpuRead(Apu *a, uint16_t adr) {
  uint8_t v=a->ram[adr];
  if(mmio && adr==0xf2) v=select;
  if(mmio && adr==0xf3) v=dsp[select&127];
  event(0,adr,v);
  return v;
}
void apu_cpuWrite(Apu *a, uint16_t adr, uint8_t v) {
  event(1,adr,v);
  a->ram[adr]=v;
  if(mmio && adr==0xf2) select=v;
  if(mmio && adr==0xf3 && select<128) dsp[select]=v;
}
static unsigned failures, cases;
static void check(Apu *a, Spc *s, unsigned op, unsigned page,
                  unsigned dp, unsigned lo, unsigned hi, bool mapped) {
  unsigned low=(page<<8)|dp, high=(page<<8)|((dp+1)&255);
  int delta=op==0x1a?-1:1;
  int adjusted=(int)lo+delta;
  unsigned newlow=(uint8_t)adjusted;
  // F2's write selects the register read by F3.
  unsigned expectedhigh=mapped?dsp[newlow&127]:hi;
  uint16_t result=(uint16_t)((expectedhigh<<8)+adjusted);
  mmio=mapped; select=lo;
  a->ram[0x200]=op; a->ram[0x201]=dp;
  a->ram[low]=lo; a->ram[high]=hi;
  s->pc=0x200;s->p=page;s->a=0x42;s->x=0x73;s->y=0x96;s->sp=0xb1;
  s->c=s->v=s->h=s->i=s->b=true;
  s->n=false;s->z=true;count=0;
  assert(spc_runOpcode(s)==6);
  assert(count==6 && s->pc==0x202 && s->p==page && !s->stopped);
  assert(s->a==0x42 && s->x==0x73 && s->y==0x96 && s->sp==0xb1);
  assert(s->c && s->v && s->h && s->i && s->b);
  assert(trace[0].address==0x200 && !trace[0].write && trace[0].value==op);
  assert(trace[1].address==0x201 && !trace[1].write && trace[1].value==dp);
  assert(trace[2].address==low && !trace[2].write && trace[2].value==lo);
  bool good=trace[3].write && trace[3].address==low && trace[3].value==newlow
    && !trace[4].write && trace[4].address==high && trace[4].value==expectedhigh
    && trace[5].write && trace[5].address==high && trace[5].value==(result>>8)
    && s->z==(result==0) && s->n==!!(result&0x8000)
    && a->ram[low]==newlow && a->ram[high]==(result>>8);
  if(mapped && newlow<128) good=good && dsp[newlow]==(result>>8);
  if(!good) failures++;
  cases++;
}
int main(int argc, char **argv) {
  assert(argc==2);
  Apu a={0};Spc s={0};s.apu=&a;a.spc=&s;
  const unsigned boundary[]={0,1,127,128,254,255};
  for(unsigned op=0x1a;op<=0x3a;op+=0x20) {
    for(unsigned page=0;page<2;page++) {
      // All words, including page wrap, carry/borrow and flags.
      for(unsigned word=0;word<65536;word++)
        check(&a,&s,op,page,255,word&255,word>>8,false);
      // Every direct-page address with boundary operands.
      for(unsigned dp=0;dp<256;dp++)
        for(unsigned l=0;l<6;l++) for(unsigned h=0;h<6;h++)
          check(&a,&s,op,page,dp,boundary[l],boundary[h],false);
    }
    // Adjacent DSP address/data register reads depend on the low write.
    for(unsigned lo=0;lo<256;lo++) {
      for(unsigned i=0;i<128;i++) dsp[i]=(uint8_t)(i*3+7);
      check(&a,&s,op,0,0xf2,lo,dsp[lo&127],true);
    }
  }
  printf("word_rmw_cases=%u bus_or_state_mismatches=%u\n",cases,failures);
  assert(cases==299520);
  if(!strcmp(argv[1],"candidate")) assert(failures==0);
  else {assert(!strcmp(argv[1],"baseline"));assert(failures==cases);}
  return 0;
}
'''
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    (root/"probe.c").write_text(word_probe,encoding="utf-8")
    for side, source in (("baseline",div_source),("candidate",div_fixed)):
        (root/"spc.c").write_text(source,encoding="utf-8")
        executable=root/(side+"-word-probe")
        subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections",
                        "-I",str(native),str(root/"probe.c"),str(root/"spc.c"),
                        "-Wl,--gc-sections","-o",str(executable)],check=True)
        print(side,subprocess.check_output([str(executable),side],text=True).strip())

# ADDW uses two reference ADCs with initial carry clear. Their high-byte
# half carry is precisely the word result's bit-12 carry, not bit-12 carry
# after an extra increment. Exercise actual compiled baseline and shipping
# opcode across all YA values, both initial C states and DP page wraps.
addw_alg=streaming.read(Path("third_party/src/snes9x-libretro/apu/bapu/smp/algorithms.cpp"))
addw_ops=streaming.read(Path("third_party/src/snes9x-libretro/apu/bapu/smp/core/oppseudo_read.cpp"))
assert streaming.git_blob(addw_alg.encode())=="a55369fbaba4e7bc8e6bf8ad7d49ab86caf5bc19"
assert streaming.git_blob(addw_ops.encode())=="330ac6b17fa31423f8144aaebf720703d3c1aa4b"
addw_probe=r'''
#include "apu.h"
#include "spc.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static unsigned reads;
static unsigned addresses[4];
uint8_t apu_cpuRead(Apu *a,uint16_t adr) {
  assert(reads<4);addresses[reads++]=adr;return a->ram[adr];
}
void apu_cpuWrite(Apu *a,uint16_t adr,uint8_t val) {
  (void)a;(void)adr;(void)val;assert(0);
}
int main(int argc,char **argv) {
  assert(argc==2);
  bool candidate=!strcmp(argv[1],"candidate");
  assert(candidate||!strcmp(argv[1],"baseline"));
  Apu a={0};Spc s={0};s.apu=&a;a.spc=&s;
  unsigned cases=0,mismatches=0,expected_negative=0;
  a.ram[0x200]=0x7a;a.ram[0x201]=0xff;
  for(unsigned x=0;x<65536;x++) {
    unsigned complement=x^0xffff;
    unsigned operands[]={complement,(uint16_t)(complement-1),
      (uint16_t)(complement+1),0,0x8000,0xffff};
    for(unsigned j=0;j<6;j++) for(unsigned page=0;page<2;page++)
      for(unsigned carry=0;carry<2;carry++) {
        unsigned y=operands[j],low=(page<<8)|255,high=page<<8;
        a.ram[low]=y;a.ram[high]=y>>8;
        s.pc=0x200;s.p=page;s.a=x;s.y=x>>8;s.c=carry;
        s.x=0x42;s.sp=0x73;s.i=s.b=true;
        s.h=s.v=s.n=s.z=false;reads=0;
        assert(spc_runOpcode(&s)==5);
        assert(reads==4&&addresses[0]==0x200&&addresses[1]==0x201
            &&addresses[2]==low&&addresses[3]==high);
        assert(s.pc==0x202&&s.p==page&&s.x==0x42&&s.sp==0x73
            &&s.i&&s.b&&!s.stopped);
        // Independent two-byte ADC model, initial carry always zero.
        unsigned lo=(x&255)+(y&255);
        unsigned hi=(x>>8)+(y>>8)+(lo>>8);
        unsigned word=((hi&255)<<8)|(lo&255);
        bool h=!!(((x>>8)^(y>>8)^hi)&16);
        bool v=!!(~((x>>8)^(y>>8))&((x>>8)^hi)&128);
        assert(s.a==(word&255)&&s.y==(word>>8)&&s.c==(hi>255)
            &&s.v==v&&s.n==!!(word&0x8000)&&s.z==(word==0));
        bool edge=((x&4095)+(y&4095))==4095;
        expected_negative+=edge;
        mismatches+=s.h!=h;
        assert((s.h!=h)==(!candidate&&edge));
        cases++;
      }
  }
  assert(cases==1572864&&expected_negative>0);
  assert(mismatches==(candidate?0:expected_negative));
  printf("addw_cases=%u half_carry_mismatches=%u baseline_edge_cases=%u\n",
         cases,mismatches,expected_negative);
  return 0;
}
'''
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    (root/"probe.c").write_text(addw_probe,encoding="utf-8")
    for side, source in (("baseline",div_source),("candidate",div_fixed)):
        (root/"spc.c").write_text(source,encoding="utf-8")
        executable=root/(side+"-addw-probe")
        subprocess.run(["cc","-std=c11","-O2","-ffunction-sections","-fdata-sections",
                        "-I",str(native),str(root/"probe.c"),str(root/"spc.c"),
                        "-Wl,--gc-sections","-o",str(executable)],check=True)
        print(side,subprocess.check_output([str(executable),side],text=True).strip())
