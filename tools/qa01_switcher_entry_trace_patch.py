#!/usr/bin/env python3
"""Read-only Switcher entry observers on disposable pinned original/native sources."""
import argparse
from pathlib import Path
import qa01_rf058_source_opcode_wram_transition_patch as rf058
import qa01_rf044_stack_bus_witness as rf044
import baldosa_qa_native_writer_window_patch as writer

def once(s, old, new):
    if s.count(old) != 1:
        raise ValueError("missing or ambiguous pinned source: "+old[:80])
    return s.replace(old,new,1)

def original(s):
    # Retain exact existing opcode dispatch and actual NMI entry hooks.
    s=rf058.patch(s)
    s=once(s,"ur_rf058_frame >= 4686u && ur_rf058_frame <= 4694u",
             "ur_rf058_frame >= 1073u && ur_rf058_frame <= 1083u")
    s=rf044.original_cpu(s)
    return once(s,"(unsigned)ICPU.Frame>=1017u && (unsigned)ICPU.Frame<=1025u",
                  "(unsigned)ICPU.Frame>=1073u && (unsigned)ICPU.Frame<=1083u")

NOTE=r"""/* UR_SWITCHER_ENTRY_BEAM: no additional guest bus accesses. */
static void ur_switcher_note(const char *stage, uint32_t vector) {
  extern int snes_frame_counter;
  static unsigned seq;
  if (snes_frame_counter < 871 || snes_frame_counter > 1083) return;
  if (++seq > 8192u) {
    if (seq == 8193u) fprintf(stderr,"URSWBEAM_TRUNCATED\n");
    return;
  }
  fprintf(stderr,"URSWBEAM seq=%u f=%d stage=%s resume=%06X vector=%06X master=%llu beam=%llu v=%u h=%u wai=%u nmi=%u dp=%02X%02X%02X%02X menu=%02X\n",
    seq,snes_frame_counter,stage,(unsigned)s_resume_pc,(unsigned)vector,
    (unsigned long long)g_cpu.master_cycles,(unsigned long long)g_snes->beamMasterLast,
    (unsigned)g_snes->vPos,(unsigned)g_snes->hPos,(unsigned)s_wai_halted,
    (unsigned)g_snes->inNmi,(unsigned)g_cpu.ram[0],(unsigned)g_cpu.ram[0x57],
    (unsigned)g_cpu.ram[0x6f],(unsigned)g_cpu.ram[0x83],(unsigned)g_cpu.ram[0x9f]);
}
"""
def beam(s):
    s=once(s,"#include <stdint.h>\n","#include <stdint.h>\n#include <stdio.h>\n")
    s=once(s,"static void run_interrupt(uint32_t vector, uint64_t deadline) {",
           NOTE+"static void run_interrupt(uint32_t vector, uint64_t deadline) {\n  ur_switcher_note(\"interrupt_entry\",vector);")
    s=once(s,"  update_resume_pc();\n}","  update_resume_pc();\n  ur_switcher_note(\"interrupt_return\",vector);\n}")
    s=once(s,"  const bool booting = s_resume_pc == 0;","  ur_switcher_note(\"frame_begin\",0);\n  const bool booting = s_resume_pc == 0;")
    s=once(s,"      if (interp_bridge_lle_took_wai())\n        s_wai_halted = true;",
           "      if (interp_bridge_lle_took_wai())\n        s_wai_halted = true;\n      ur_switcher_note(\"slice_return\",0);")
    return once(s,"}\n\nvoid snes_beam_frame_driver_draw_ppu_frame(void) {",
                "  ur_switcher_note(\"frame_end\",0);\n}\n\nvoid snes_beam_frame_driver_draw_ppu_frame(void) {")

def targeted_writer(s):
    s = writer.patch(s)
    s = once(s, "    if (g_wlog_addr_n++ >= g_wlog_addr_cap) return;",
                """    /* UR_SWITCHER_TARGET_BYTES: filter before capacity, including
     * little-endian word writes starting one byte before a target. */
    if (!((addr <= 0x9f && (unsigned)addr + width > 0x9f) ||
          (addr <= 0x83 && (unsigned)addr + width > 0x83) ||
          (addr <= 0x6f && (unsigned)addr + width > 0x6f))) return;
    if (g_wlog_addr_n++ >= g_wlog_addr_cap) return;""")
    return once(s, '    fprintf(g_wlog_addr_fp, "f%-6d %02X:%04X=%0*X w%d %s%s%s",',
                r"""    /* UR_SWITCHER_DECOMP_CLOCK: direct host CPU clock observation. */
    if (addr <= 0x9f && (unsigned)addr + width > 0x9f) {
        fprintf(stderr, "URSWDECOMPCLK f=%d master=%llu addr=%04X width=%d value=%04X func=%s\n",
                snes_frame_counter, (unsigned long long)g_cpu.master_cycles,
                (unsigned)addr, width, (unsigned)v,
                g_last_recomp_func ? g_last_recomp_func : "?");
    }
    fprintf(g_wlog_addr_fp, "f%-6d %02X:%04X=%0*X w%d %s%s%s",""")

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--original",type=Path,required=True)
    a.add_argument("--native",type=Path,required=True)
    args=a.parse_args()
    paths=[(args.original/"cpuexec.cpp",original),
           (args.native/"runner/src/beam_frame_driver.c",beam),
           (args.native/"runner/src/cpu_state.c",targeted_writer)]
    for path,fn in paths:
        path.write_text(fn(path.read_text()))
if __name__=="__main__":
    main()
