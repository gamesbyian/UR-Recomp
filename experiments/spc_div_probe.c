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
