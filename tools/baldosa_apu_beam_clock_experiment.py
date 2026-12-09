#!/usr/bin/env python3
"""Experimental beam-only APU clock: do not count short-field CPU debt twice.

Keep the existing nominal master/SPC ratio. A beam-driven WAI already parks
the CPU at the real beam deadline. The legacy per-host-frame minimum is
necessary for non-beam hosts but overcharges the field following overshoot.
Carry the fractional numerator across frames, independent of absolute CPU
master phase. The clock is process-local: rollback must capture both new
fields; persistent RTLS behavior is still unqualified.
"""
from pathlib import Path
import sys

def once(s, a, b):
    if s.count(a) != 1:
        raise ValueError("missing or ambiguous pinned APU marker: " + a)
    return s.replace(a, b, 1)

ADDITION = r"""
/* Experimental: retain elapsed fractional guest ticks, independent of the
 * absolute master counter. Reset zeroes the entire clock; a subsequent
 * begin copies the carried remainder, not a pre-reset CPU phase. */
static inline uint64_t rtl_apu_beam_ticks(const RtlApuFrameClock *clock,
                                           uint64_t master, uint64_t *remainder) {
  uint64_t within = master >= clock->start_master ? master - clock->start_master : 0;
  uint64_t numerator = (within % RTL_MASTER_CYCLES_PER_FRAME)
      * RTL_APU_CYCLES_PER_FRAME + clock->start_fraction;
  if (remainder) *remainder = numerator % RTL_MASTER_CYCLES_PER_FRAME;
  return (within / RTL_MASTER_CYCLES_PER_FRAME) * RTL_APU_CYCLES_PER_FRAME
      + numerator / RTL_MASTER_CYCLES_PER_FRAME;
}
static inline uint64_t rtl_apu_beam_clock_now(const RtlApuFrameClock *clock,
                                             uint64_t master) {
  return clock->start_guest + rtl_apu_beam_ticks(clock, master, 0);
}
static inline uint64_t rtl_apu_beam_clock_finish(RtlApuFrameClock *clock,
                                                uint64_t master) {
  clock->last_duration = rtl_apu_beam_ticks(clock, master, &clock->next_fraction);
  clock->next_guest = clock->start_guest + clock->last_duration;
  return clock->next_guest;
}
"""

def patch(header, rtl):
    marker = "  if (end < minimum) end = minimum;  /* WAI still advances a hardware frame. */"
    if header.count(marker) != 1 or "rtl_apu_beam_ticks" in header:
        raise ValueError("unexpected pinned frame clock")
    header = once(header,
        "  uint64_t start_master, start_guest, next_guest, last_duration;",
        "  uint64_t start_master, start_guest, next_guest, last_duration;\n  uint64_t start_fraction, next_fraction;")
    header = once(header,
        "  clock->start_guest = clock->next_guest;",
        "  clock->start_guest = clock->next_guest;\n  clock->start_fraction = clock->next_fraction;")
    rtl = once(rtl,
        "  if (g_extended_frame_timing)\n    return rtl_apu_clock_now(&g_apu_frame_clock, g_cpu.master_cycles);",
        "  if (g_extended_frame_timing)\n    return snes_beam_clock_driven()\n      ? rtl_apu_beam_clock_now(&g_apu_frame_clock, g_cpu.master_cycles)\n      : rtl_apu_clock_now(&g_apu_frame_clock, g_cpu.master_cycles);")
    rtl = once(rtl,
        "      ? rtl_apu_clock_finish(&g_apu_frame_clock, g_cpu.master_cycles)",
        "      ? (snes_beam_clock_driven()\n          ? rtl_apu_beam_clock_finish(&g_apu_frame_clock, g_cpu.master_cycles)\n          : rtl_apu_clock_finish(&g_apu_frame_clock, g_cpu.master_cycles))")
    return header + ADDITION, rtl

if __name__ == "__main__":
    root = Path(sys.argv[1])
    h, r = root/"apu_frame_clock.h", root/"common_rtl.c"
    hs, rs = patch(h.read_text(), r.read_text())
    h.write_text(hs)
    r.write_text(rs)
