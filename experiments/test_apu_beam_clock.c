/* Compiled against the actual pinned frame-clock header after treatment. */
#include <assert.h>
#include <stdint.h>
#include "apu_frame_clock.h"

int main(void) {
    const uint64_t field = RTL_MASTER_CYCLES_PER_FRAME;
    const uint64_t spc = RTL_APU_CYCLES_PER_FRAME;
    RtlApuFrameClock beam = {0}, legacy = {0};
    const uint64_t origin = 123456789;
    rtl_apu_clock_begin(&beam, origin);
    rtl_apu_clock_begin(&legacy, origin);
    uint64_t first = origin + field + 1000;
    uint64_t second = origin + 2 * field;
    assert(rtl_apu_beam_clock_now(&beam, first) ==
           rtl_apu_beam_clock_finish(&beam, first));
    rtl_apu_clock_finish(&legacy, first);
    rtl_apu_clock_begin(&beam, first);
    rtl_apu_clock_begin(&legacy, first);
    assert(rtl_apu_beam_clock_finish(&beam, second) == 2 * spc);
    assert(rtl_apu_clock_finish(&legacy, second) > 2 * spc);
    /* Full parked WAI field remains real elapsed time, with no extra tax. */
    rtl_apu_clock_begin(&beam, second);
    assert(rtl_apu_beam_clock_finish(&beam, second + field) == 3 * spc);
    /* Non-beam hosts still receive the legacy minimum. */
    legacy = (RtlApuFrameClock){0};
    rtl_apu_clock_begin(&legacy, origin);
    assert(rtl_apu_clock_finish(&legacy, origin) == spc);
    /* Small consecutive slices retain the fractional carry. */
    beam = (RtlApuFrameClock){0};
    for (unsigned i = 0; i < 1000; ++i) {
        uint64_t m = origin + i * 37;
        rtl_apu_clock_begin(&beam, m);
        rtl_apu_beam_clock_finish(&beam, m + 37);
    }
    assert(beam.next_guest == rtl_apu_beam_scaled(origin + 37000)
                              - rtl_apu_beam_scaled(origin));
    /* Reset/master rewind: never subtract an unsigned backward delta. */
    beam = (RtlApuFrameClock){0};
    rtl_apu_clock_begin(&beam, origin);
    assert(rtl_apu_beam_clock_now(&beam, 0) == 0);
    assert(rtl_apu_beam_clock_finish(&beam, 0) == 0);
    return 0;
}
