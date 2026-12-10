#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include "apu_frame_clock.h"

int main(void) {
  uint64_t r=0x1062u;
  for (unsigned i=0;i<100000;i++) {
    r=r*6364136223846793005ull+1;
    uint64_t a=r;
    r=r*6364136223846793005ull+1;
    uint64_t d=r;
    __uint128_t aa=a, dd=d;
    uint64_t exact=(uint64_t)(((aa+dd)*15664u)/328125u-(aa*15664u)/328125u);
    assert(rtl_apu_ntsc_span(a,d)==exact);
    uint64_t b=a%(UINT64_MAX-1000000ull), c=d%1000000ull;
    RtlApuFrameClock clock={0};
    rtl_apu_clock_begin(&clock,b);
    uint64_t elapsed=rtl_apu_ntsc_span(b,c);
    uint64_t minimum=rtl_apu_ntsc_span(b,RTL_MASTER_CYCLES_PER_FRAME);
    assert(rtl_apu_clock_now(&clock,b+c)==elapsed);
    assert(rtl_apu_clock_finish(&clock,b+c)==(elapsed>minimum?elapsed:minimum));
    assert(rtl_apu_clock_now(&clock,b-!!b)==0);
  }
  assert(rtl_apu_ntsc_span(0,357368)!=17088);
  printf("100000 rational and minimum-frame tests passed; nominal 17088 negative control rejected\n");
}
