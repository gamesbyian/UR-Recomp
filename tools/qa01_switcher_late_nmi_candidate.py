#!/usr/bin/env python3
"""Experimental late NMITIMEN edge delivery on the exact pinned runtime.

This is not a production patch: the scheduler still samples at native block
boundaries; pending-edge snapshot persistence and nested handlers need separate
qualification. No frame counters or course-specific timing adjustments.
"""
import sys
from pathlib import Path
from qa01_switcher_terminal_trace import once

PREDICATE = """static inline bool ur_late_nmi_edge(bool driven, bool enabled,
                                    bool latch, bool new_enable) {
  return driven && !enabled && latch && new_enable;
}
"""
def regs(s):
    s=once(s,"void snes_writeReg(Snes* snes, uint16_t adr, uint8_t val) {\n",PREDICATE+"void snes_writeReg(Snes* snes, uint16_t adr, uint8_t val) {\n")
    s=once(s,"      snes->nmiEnabled = val & 0x80;",r"""      const bool late_edge = ur_late_nmi_edge(s_beam_clock_driven,
          snes->nmiEnabled, snes->rdnmiPending, (val & 0x80) != 0);
      if (snes_frame_counter >= 5695 && snes_frame_counter <= 5790)
        fprintf(stderr,"URSW4200 f=%d v=%u h=%u old=%u new=%02X latch=%u edge=%u\n",
          snes_frame_counter,(unsigned)snes->vPos,(unsigned)snes->hPos,
          (unsigned)snes->nmiEnabled,(unsigned)val,(unsigned)snes->rdnmiPending,(unsigned)late_edge);
      if (late_edge) snes->lateNmiPending = true;
      snes->nmiEnabled = val & 0x80;""")
    return once(s,"  snes->nmiEnabled = false;\n","  snes->nmiEnabled = false;\n  snes->lateNmiPending = false;\n")

def header(s):
    return once(s,"  bool rdnmiPending;\n","  bool rdnmiPending;\n  bool lateNmiPending; /* experimental CPU edge, separate from read-clear latch */\n")

def bridge(s):
    s=once(s,"        cpu->master_cycles >= s_lle_master_deadline;\n    if (reached)",
           "        (cpu->master_cycles >= s_lle_master_deadline ||\n         (g_snes && g_snes->lateNmiPending));\n    if (reached)")
    s=once(s,"        if (auto_quiescent && s_lle_master_deadline &&\n            cpu->master_cycles >= s_lle_master_deadline) {",
           "        if (auto_quiescent && s_lle_master_deadline &&\n            (cpu->master_cycles >= s_lle_master_deadline ||\n             (g_snes && g_snes->lateNmiPending))) {")
    return s

def scheduler(s):
    s=once(s,"  if (!booting && g_snes->nmiEnabled) {",
           "  if (!booting && (g_snes->nmiEnabled || g_snes->lateNmiPending)) {\n    g_snes->lateNmiPending = false;")
    s=once(s,"    if (!s_wai_halted && !irq_wanted()) {",
           "    if (!s_wai_halted && !irq_wanted() && !g_snes->lateNmiPending) {")
    s=once(s,"    if (irq_wanted()) {\n      s_wai_halted = false;",
           """    if (g_snes->lateNmiPending) {
      g_snes->lateNmiPending = false;
      g_snes->inNmi = true;
      s_wai_halted = false;
      run_interrupt(nmi_vector(), frame_end);
      g_snes->inNmi = false;
      continue;
    }
    if (irq_wanted()) {
      s_wai_halted = false;""")
    return s

def original(s):
    s=once(s,"            const int ur_rf058_h = ur_rf058_on ? (int)CPU.Cycles : 0;",
           """            const int ur_rf058_h = ur_rf058_on ? (int)CPU.Cycles : 0;
            const unsigned ur_nmitimen = ur_rf058_on ? Memory.FillRAM[0x4200] : 0;
            const unsigned ur_rdnmi = ur_rf058_on ? Memory.FillRAM[0x4210] : 0;""")
    return once(s,"                static unsigned ur_rf058_rows = 0u;",r"""                if (ur_nmitimen != Memory.FillRAM[0x4200])
                    fprintf(stderr,"URSWORIG4200 f=%u v=%u h=%d pc=%02X:%04X old=%02X new=%02X latch=%02X nextpc=%02X:%04X\n",
                      ur_rf058_frame,ur_rf058_v,ur_rf058_h,ur_rf058_bank,ur_rf058_pc,
                      ur_nmitimen,(unsigned)Memory.FillRAM[0x4200],ur_rdnmi,
                      (unsigned)Registers.PB,(unsigned)Registers.PCw);
                static unsigned ur_rf058_rows = 0u;""")

def main():
    root, orig = map(Path,sys.argv[1:])
    files=[(root/"snes/snes.c",regs),(root/"snes/snes.h",header),
           (root/"snes/interp_bridge.c",bridge),(root/"beam_frame_driver.c",scheduler),(orig,original)]
    # Validate every pinned marker before touching any file.
    staged=[(p,fn(p.read_text())) for p,fn in files]
    for p,s in staged: p.write_text(s)
    print("late NMI edge candidate installed at five pinned files")
if __name__=="__main__": main()
