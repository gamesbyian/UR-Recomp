#!/usr/bin/env python3
"""Experimental beam-only APU clock: do not count short-field CPU debt twice.

Keep the existing nominal master/SPC ratio. A beam-driven WAI already parks
the CPU at the real beam deadline. The legacy per-host-frame minimum is
necessary for non-beam hosts but overcharges the field following overshoot.
Use the difference of cumulative rational floors to avoid dropping remainder
at each host boundary. No new persistent state and no PCM changes.
"""
from pathlib import Path
import sys

def once(s, a, b):
    if s.count(a) != 1:
        raise ValueError("missing or ambiguous pinned APU marker: " + a)
    return s.replace(a, b, 1)

ADDITION = r"""
/* UR_EXPERIMENT_BEAM_APU_CLOCK: actual master time in beam mode. */
static inline uint64_t rtl_apu_beam_scaled(uint64_t master) {
  return (master / RTL_MASTER_CYCLES_PER_FRAME) * RTL_APU_CYCLES_PER_FRAME
      + (master % RTL_MASTER_CYCLES_PER_FRAME) * RTL_APU_CYCLES_PER_FRAME
        / RTL_MASTER_CYCLES_PER_FRAME;
}
static inline uint64_t rtl_apu_beam_clock_now(const RtlApuFrameClock *clock,
                                             uint64_t master) {
  if (master < clock->start_master) return clock->start_guest;
  return clock->start_guest + rtl_apu_beam_scaled(master)
         - rtl_apu_beam_scaled(clock->start_master);
}
static inline uint64_t rtl_apu_beam_clock_finish(RtlApuFrameClock *clock,
                                                uint64_t master) {
  uint64_t end = rtl_apu_beam_clock_now(clock, master);
  clock->last_duration = end - clock->start_guest;
  clock->next_guest = end;
  return end;
}
"""

def patch(header, rtl):
    marker = "  if (end < minimum) end = minimum;  /* WAI still advances a hardware frame. */"
    if header.count(marker) != 1 or "UR_EXPERIMENT_BEAM_APU_CLOCK" in header:
        raise ValueError("unexpected pinned frame clock")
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
