#!/usr/bin/env python3
"""Experimental NTSC ratio correction, not a claim of clock-domain parity.
Preserve existing WAI minimum in master clocks; carry exact fractional phase
across frames and rollback. Legacy/nonextended clock path is unchanged.
"""
import hashlib, subprocess, sys, tempfile
from pathlib import Path

PIN="f00c233438db217c18779e0e0c2024d304aa4871"
REF="3d0efb5aa92b4fce4c9f8e288cbd841a04d60ade"
def blob(s):
    b=s.encode()
    return hashlib.sha1(f"blob {len(b)}\0".encode()+b).hexdigest()
def once(s,a,b):
    if s.count(a)!=1: raise ValueError("source anchor drift: "+a)
    return s.replace(a,b,1)

CANDIDATE=r'''#pragma once
#include <stdint.h>

#define RTL_MASTER_CYCLES_PER_FRAME 357368ull
/* Legacy host path and nominal pacing scale remain unchanged. */
#define RTL_APU_CYCLES_PER_FRAME 17088ull
#define UR_APU_NUM 15664ull
#define UR_APU_DEN 328125ull
typedef struct RtlApuFrameClock {
  uint64_t start_master, start_guest, next_guest, last_duration;
  uint64_t start_remainder, next_remainder;
} RtlApuFrameClock;
static inline int ur_apu_clock_remainder_valid(const RtlApuFrameClock *c) {
  return c->start_remainder < UR_APU_DEN && c->next_remainder < UR_APU_DEN;
}
static inline void rtl_apu_clock_begin(RtlApuFrameClock *clock, uint64_t master) {
  clock->start_master = master;
  clock->start_guest = clock->next_guest;
  clock->start_remainder = clock->next_remainder;
}
static inline uint64_t ur_apu_elapsed(uint64_t within, uint64_t remainder,
                                      uint64_t *carry) {
  uint64_t small = (within % UR_APU_DEN) * UR_APU_NUM + remainder;
  *carry = small % UR_APU_DEN;
  return (within / UR_APU_DEN) * UR_APU_NUM + small / UR_APU_DEN;
}
static inline uint64_t rtl_apu_clock_now(const RtlApuFrameClock *clock,
                                        uint64_t master) {
  uint64_t within = master >= clock->start_master ? master-clock->start_master : 0;
  uint64_t unused;
  return clock->start_guest + ur_apu_elapsed(within, clock->start_remainder, &unused);
}
static inline uint64_t rtl_apu_clock_finish(RtlApuFrameClock *clock,
                                           uint64_t master) {
  uint64_t within = master >= clock->start_master ? master-clock->start_master : 0;
  if (within < RTL_MASTER_CYCLES_PER_FRAME) within = RTL_MASTER_CYCLES_PER_FRAME;
  uint64_t duration = ur_apu_elapsed(within, clock->start_remainder, &clock->next_remainder);
  clock->last_duration = duration;
  clock->next_guest = clock->start_guest + duration;
  return clock->next_guest;
}
'''
HARNESS=r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "apu_frame_clock.h"
int main(void) {
  RtlApuFrameClock c={0}, saved={0};
  uint64_t elapsed=0, master=777, result=0;
  unsigned failures=0;
  for(unsigned i=0;i<5440;i++) {
    uint64_t span=i%17==0?357368ull*3+71:(i%2?357364:357368);
    rtl_apu_clock_begin(&c,master);
    assert(rtl_apu_clock_now(&c,master-1)==c.start_guest);
    uint64_t mid=span/2;
    uint64_t expected=(elapsed+mid)*15664ull/328125ull;
    if(rtl_apu_clock_now(&c,master+mid)!=expected) failures++;
    if(i==500) memcpy(&saved,&c,sizeof c);
    result=rtl_apu_clock_finish(&c,master+span);
    if(i==500) {
      RtlApuFrameClock restored=saved;
      assert(rtl_apu_clock_finish(&restored,master+span)==result);
      assert(!memcmp(&restored,&c,sizeof c));
    }
    elapsed+=span<357368?357368:span;
    if(result!=elapsed*15664ull/328125ull) failures++;
    master+=span;
  }
  assert((CANDIDATE && !failures)||(!CANDIDATE && failures));
  printf("candidate=%d frames=5440 master=%llu SPC=%llu disagreements=%u\n",CANDIDATE,(unsigned long long)elapsed,(unsigned long long)result,failures);
#if CANDIDATE
  /* Actual candidate header: nonzero phase save/restore, divergent
   * speculation then retry, independent wide integer oracle. */
  for (unsigned i=1;i<=257;i++) {
    RtlApuFrameClock x={0}, before, clean, dirty;
    uint64_t total=0, now=100;
    for (unsigned j=0;j<9;j++) {
      uint64_t span=357368ull+((i*7919ull+j*1237ull)%100000);
      rtl_apu_clock_begin(&x,now);
      rtl_apu_clock_finish(&x,now+span);
      total+=span; now+=span;
    }
    assert(ur_apu_clock_remainder_valid(&x));
    assert(x.next_guest==(uint64_t)((__uint128_t)total*15664/328125));
    before=x;
    uint64_t span=357368ull+i*37;
    clean=before; rtl_apu_clock_begin(&clean,now);
    rtl_apu_clock_finish(&clean,now+span);
    dirty=before; rtl_apu_clock_begin(&dirty,now);
    rtl_apu_clock_finish(&dirty,now+span+8191);
    assert(dirty.next_guest!=clean.next_guest);
    dirty=before; rtl_apu_clock_begin(&dirty,now);
    rtl_apu_clock_finish(&dirty,now+span);
    assert(!memcmp(&clean,&dirty,sizeof clean));
    assert(clean.next_guest==(uint64_t)((__uint128_t)(total+span)*15664/328125));
    dirty=before; dirty.start_remainder=UR_APU_DEN;
    assert(!ur_apu_clock_remainder_valid(&dirty));
    dirty=before; dirty.next_remainder=UINT64_MAX;
    assert(!ur_apu_clock_remainder_valid(&dirty));
  }
  puts("257 phase-preserving rollback/retry and 514 invalid-remainder controls passed");
#endif
  memset(&c,0,sizeof c);
  rtl_apu_clock_begin(&c,1234);
  assert(rtl_apu_clock_now(&c,0)==0);
  result=rtl_apu_clock_finish(&c,1234);
  assert(result==(CANDIDATE?357368ull*15664/328125:17088ull));
}
'''
def test(source,candidate):
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)
        (p/"apu_frame_clock.h").write_text(source)
        (p/"test.c").write_text(HARNESS)
        subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",f"-DCANDIDATE={int(candidate)}",str(p/"test.c"),"-o",str(p/"test")],check=True)
        subprocess.run([str(p/"test")],check=True)
def read(p): return p.read_bytes().replace(b"\r\n",b"\n").decode()
def main():
    game=Path(sys.argv[1])
    ref=Path(sys.argv[2])
    header=game/"snesrecomp/runner/src/apu_frame_clock.h"
    original=read(header)
    if blob(original)!=PIN or blob(read(ref))!=REF:
        raise ValueError("exact source pin mismatch")
    for a in ("APU_NUMERATOR_NTSC     = 15664","APU_DENOMINATOR_NTSC   = 328125","spc::remainder = S9xAPUGetClockRemainder(CPU.Cycles);"):
        if read(ref).count(a)!=1: raise ValueError(a)
    test(original,False)
    test(CANDIDATE,True)
    if len(sys.argv)==4 and sys.argv[3]=="--apply":
        # Separate experiment snapshot ABI; never load a v2 title payload
        # with the expanded clock. Private rollback uses the expanded type.
        rtl=game/"snesrecomp/runner/src/common_rtl.c"
        title=game/"src/game_rtl.c"
        s=once(read(rtl),"return clock.start_guest<=clock.next_guest &&","return clock.start_remainder<UR_APU_DEN && clock.next_remainder<UR_APU_DEN &&\n          clock.start_guest<=clock.next_guest &&")
        s=once(s,"if (tail.magic != RTL_RB_CLOCK_MAGIC) return false;","if (tail.magic != RTL_RB_CLOCK_MAGIC || !ur_apu_clock_remainder_valid(&tail.clock)) return false;")
        t=once(read(title),"ur-usa-native-exec-v2","ur-usa-native-exec-v3-clock-experiment")
        header.write_text(CANDIDATE)
        rtl.write_text(s)
        title.write_text(t)
if __name__=="__main__": main()
