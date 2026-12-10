#!/usr/bin/env python3
"""Experimental exact Snes9x NTSC SPC/master ratio, no course-specific tuning.
Retain the existing minimum-frame policy and reset semantics. Compare against
the production clock; no promotion without full cross-course qualification.
"""
from pathlib import Path
import sys
import subprocess

def once(s,a,b):
    if s.count(a)!=1: raise ValueError("unexpected pinned clock: "+a)
    return s.replace(a,b,1)

def patch(header, oracle):
    o=oracle.read_text()
    for x in ("APU_NUMERATOR_NTSC     = 15664;", "APU_DENOMINATOR_NTSC   = 328125;"):
        if o.count(x)!=1: raise ValueError("reference ratio drift")
    if subprocess.check_output(["git","hash-object",str(header)],text=True).strip()!="f00c233438db217c18779e0e0c2024d304aa4871":
        raise ValueError("native clock source drift")
    s=header.read_text()
    s=once(s,"typedef struct RtlApuFrameClock {", """/* Exact source-pinned rational; split quotient to avoid overflow. */
static inline uint64_t rtl_apu_ntsc_span(uint64_t origin, uint64_t delta) {
  const uint64_t num=15664ull, den=328125ull;
  return (delta / den) * num +
      (((origin % den) * num) % den + (delta % den) * num) / den;
}
typedef struct RtlApuFrameClock {""")
    s=once(s,"within * RTL_APU_CYCLES_PER_FRAME /\n                               RTL_MASTER_CYCLES_PER_FRAME",
           "rtl_apu_ntsc_span(clock->start_master, within)")
    s=once(s,"clock->start_guest + RTL_APU_CYCLES_PER_FRAME;",
           "clock->start_guest + rtl_apu_ntsc_span(clock->start_master, RTL_MASTER_CYCLES_PER_FRAME);")
    header.write_text(s)

if __name__=="__main__":
    patch(Path(sys.argv[1]),Path(sys.argv[2]))
