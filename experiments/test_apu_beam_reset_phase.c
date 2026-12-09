/* Compile after the experimental header transformation; no ROM required. */
#include <assert.h>
#include <stdint.h>
#include "apu_frame_clock.h"

static uint64_t scaled(uint64_t m) {
  return (m / RTL_MASTER_CYCLES_PER_FRAME) * RTL_APU_CYCLES_PER_FRAME
      + (m % RTL_MASTER_CYCLES_PER_FRAME) * RTL_APU_CYCLES_PER_FRAME
        / RTL_MASTER_CYCLES_PER_FRAME;
}
int main(void) {
  /* Old absolute phase gives a different result after an identical reset. */
  assert(scaled(1)-scaled(0)==0 && scaled(21)-scaled(20)==1);
  RtlApuFrameClock a={0}, b={0};
  for (uint64_t i=0;i<10000;i++) {
    uint64_t x=i*37, y=123456789+x;
    rtl_apu_clock_begin(&a,x); rtl_apu_clock_begin(&b,y);
    assert(rtl_apu_beam_clock_now(&a,x+37)==rtl_apu_beam_clock_now(&b,y+37));
    assert(rtl_apu_beam_clock_finish(&a,x+37)==rtl_apu_beam_clock_finish(&b,y+37));
    assert(a.next_fraction==b.next_fraction);
    assert(a.next_guest==scaled(x+37));
    assert(rtl_apu_beam_clock_now(&a,x+37)==a.next_guest);
  }
  a=(RtlApuFrameClock){0}; b=(RtlApuFrameClock){0};
  rtl_apu_clock_begin(&a,0); rtl_apu_clock_begin(&b,20);
  assert(rtl_apu_beam_clock_finish(&a,1)==0);
  assert(rtl_apu_beam_clock_finish(&b,21)==0);
  rtl_apu_clock_begin(&b,21);
  assert(rtl_apu_beam_clock_finish(&b,20)==0);
  assert(b.next_fraction==RTL_APU_CYCLES_PER_FRAME);
  a=(RtlApuFrameClock){0};
  rtl_apu_clock_begin(&a,0);
  assert(rtl_apu_clock_finish(&a,0)==RTL_APU_CYCLES_PER_FRAME);
  return 0;
}
