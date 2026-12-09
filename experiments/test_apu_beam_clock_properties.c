#include <assert.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include "apu_frame_clock.h"
static uint64_t rng=0x1b4c8279;
static uint64_t step(void){rng^=rng<<13; rng^=rng>>7; rng^=rng<<17;return rng;}
static uint64_t exact(uint64_t elapsed){return (uint64_t)(((__uint128_t)elapsed*RTL_APU_CYCLES_PER_FRAME)/RTL_MASTER_CYCLES_PER_FRAME);}
int main(void){
 uint64_t total=0; RtlApuFrameClock a={0}, b={0};
 const uint64_t origin=UINT64_C(1000000000000);
 for(unsigned i=0;i<100000;i++){
  uint64_t d=step()%1500000; uint64_t mid=d/2;
  rtl_apu_clock_begin(&a,total);rtl_apu_clock_begin(&b,origin+total);
  assert(rtl_apu_beam_clock_now(&a,total+mid)==exact(total+mid));
  assert(rtl_apu_beam_clock_now(&b,origin+total+mid)==exact(total+mid));
  RtlApuFrameClock snapshot=b;
  uint64_t end=rtl_apu_beam_clock_finish(&a,total+d);
  assert(rtl_apu_beam_clock_finish(&b,origin+total+d)==end);
  assert(end==exact(total+d));
  assert(a.next_fraction==b.next_fraction);
  assert(a.next_fraction==((__uint128_t)(total+d)*RTL_APU_CYCLES_PER_FRAME)%RTL_MASTER_CYCLES_PER_FRAME);
  b=snapshot;assert(rtl_apu_beam_clock_finish(&b,origin+total+d)==end);
  total+=d;
 }
 RtlApuFrameClock legacy={0}, beam={0};
 rtl_apu_clock_begin(&legacy,0);rtl_apu_clock_begin(&beam,0);
 assert(rtl_apu_clock_finish(&legacy,RTL_MASTER_CYCLES_PER_FRAME+100)==rtl_apu_beam_clock_finish(&beam,RTL_MASTER_CYCLES_PER_FRAME+100));
 rtl_apu_clock_begin(&legacy,RTL_MASTER_CYCLES_PER_FRAME+100);rtl_apu_clock_begin(&beam,RTL_MASTER_CYCLES_PER_FRAME+100);
 assert(rtl_apu_clock_finish(&legacy,2*RTL_MASTER_CYCLES_PER_FRAME)>rtl_apu_beam_clock_finish(&beam,2*RTL_MASTER_CYCLES_PER_FRAME));
 assert(beam.next_guest==2*RTL_APU_CYCLES_PER_FRAME);
 printf("PASS: 100000 randomized slices, midpoint clocks, two reset origins, snapshot replay and legacy overshoot negative control; elapsed=%" PRIu64 "\n",total);
}
