#!/usr/bin/env python3
"""Non-invasive terminal mutation witness for the repaired Switcher runtime."""
import argparse
import os
import re
import sys
from pathlib import Path
import qa01_rf058_source_opcode_wram_transition_patch as orig
import baldosa_qa_native_writer_window_patch as writer
import qa01_rf044_stack_bus_witness as rf044

FIRST, LAST = 5695, 5790
TARGETS = (0x9f, 0xc6, 0xc8, 0xce, 0x313)
CAP = 100000

def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("missing or ambiguous pinned marker: " + old)
    return source.replace(old, new, 1)

def original(source):
    if "URSWTERM" in source:
        raise ValueError("terminal observer already installed")
    source = orig.patch(source)
    source = once(source, "ur_rf058_frame >= 4686u && ur_rf058_frame <= 4694u",
                  f"ur_rf058_frame >= {FIRST}u && ur_rf058_frame <= {LAST}u")
    source = once(source, "ur_rf058_addr[4]={0x0000u,0x0057u,0x006fu,0x0083u}",
                  "ur_rf058_addr[5]={0x009fu,0x00c6u,0x00c8u,0x00ceu,0x0313u}")
    source = once(source, "ur_rf058_before[4]={0,0,0,0}", "ur_rf058_before[5]={0,0,0,0,0}")
    if source.count("ur_rf058_i<4") != 2:
        raise ValueError("pinned original observer slot count drift")
    source = rf044.original_cpu(source)
    source = once(source, "(unsigned)ICPU.Frame>=1017u && (unsigned)ICPU.Frame<=1025u",
                  "(unsigned)ICPU.Frame>=5695u && (unsigned)ICPU.Frame<=5790u")
    source = once(source, "                S9xOpcode_NMI();", """                if(rf044_nmi)
                    fprintf(stderr,"URSWNMI f=%u v=%u h=%d pc=%06X\\n",
                        rf044_f0,(unsigned)CPU.V_Counter,(int)CPU.Cycles,rf044_p0);
                S9xOpcode_NMI();""")
    return source.replace("ur_rf058_i<4", "ur_rf058_i<5").replace("QA01RF058CPUHEART", "URSWTERMHEART").replace("QA01RF058OPWRAM", "URSWTERM")

def native(source):
    if "URSWTERM" in source:
        raise ValueError("terminal observer already installed")
    source = writer.patch(source)
    old = "    if (g_wlog_addr_n++ >= g_wlog_addr_cap) return;"
    condition = " || ".join(f"(addr <= 0x{t:x} && (unsigned)addr + width > 0x{t:x})" for t in TARGETS)
    source = once(source, old, "    /* URSWTERM: bound actual byte overlap before consuming capacity. */\n"
                  + "    if (!(" + condition + ")) return;\n" + old)
    return once(source, '    fprintf(g_wlog_addr_fp, "f%-6d %02X:%04X=%0*X w%d %s%s%s",',
                r"""    fprintf(stderr,"URSWTERMCLK f=%d master=%llu addr=%04X width=%d value=%04X func=%s\n",
                snes_frame_counter,(unsigned long long)g_cpu.master_cycles,
                (unsigned)addr,width,(unsigned)v,g_last_recomp_func ? g_last_recomp_func : "?");
    fprintf(g_wlog_addr_fp, "f%-6d %02X:%04X=%0*X w%d %s%s%s",""")

NOTE=r"""/* UR_SWITCHER_ENTRY_BEAM: no additional guest bus accesses. */
static void ur_switcher_note(const char *stage, uint32_t vector) {
  extern int snes_frame_counter;
  static unsigned seq;
  if (snes_frame_counter < 5695 || snes_frame_counter > 5790) return;
  if (++seq > 8192u) {
    if (seq == 8193u) fprintf(stderr,"URSWBEAM_TRUNCATED\n");
    return;
  }
  fprintf(stderr,"URSWBEAM seq=%u f=%d stage=%s resume=%06X vector=%06X master=%llu beam=%llu v=%u h=%u wai=%u nmi=%u dp=%02X%02X%02X%02X menu=%02X\n",
    seq,snes_frame_counter,stage,(unsigned)s_resume_pc,(unsigned)vector,
    (unsigned long long)g_cpu.master_cycles,(unsigned long long)g_snes->beamMasterLast,
    (unsigned)g_snes->vPos,(unsigned)g_snes->hPos,(unsigned)s_wai_halted,
    (unsigned)g_snes->inNmi,(unsigned)g_cpu.ram[0xc6],(unsigned)g_cpu.ram[0xc8],
    (unsigned)g_cpu.ram[0xce],(unsigned)g_cpu.ram[0x313],(unsigned)g_cpu.ram[0x9f]);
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


def validate_interrupts(original_log, native_log, writer_log):
    if "URSWBEAM_TRUNCATED" in native_log:
        raise ValueError("beam trace truncated")
    nmi = re.findall(r"^URSWNMI f=(\d+) v=(\d+) h=(-?\d+) pc=([0-9A-F]+)$", original_log, re.M)
    if not nmi or not all(FIRST <= int(f) <= LAST for f,_,_,_ in nmi):
        raise ValueError("missing original NMI evidence")
    rows = re.findall(r"^URSWBEAM seq=(\d+) f=(\d+) stage=(\w+)[^\n]*", native_log, re.M)
    if not rows or [int(n) for n,_,_ in rows] != list(range(1,len(rows)+1)):
        raise ValueError("native beam sequence gap")
    for f in range(FIRST,LAST+1):
        stages = [s for _,g,s in rows if int(g)==f]
        if stages.count("frame_begin") != 1 or stages.count("frame_end") != 1:
            raise ValueError("missing native frame boundary")
        if stages.count("interrupt_entry") != stages.count("interrupt_return"):
            raise ValueError("unpaired native interrupt")
    clocks = re.findall(r"^URSWTERMCLK f=(\d+) master=(\d+) addr=([0-9A-F]+) width=(\d+) value=([0-9A-F]+) func=(\S+)$",native_log,re.M)
    writes = re.findall(r"^f(\d+)\s+[0-9A-F]+:([0-9A-F]+)=([0-9A-F]+) w(\d+) (\S+)",writer_log,re.M)
    if not clocks or [(int(f),int(a,16),int(w),int(v,16),s) for f,_,a,w,v,s in clocks] != [(int(f),int(a,16),int(w),int(v,16),s) for f,a,v,w,s in writes]:
        raise ValueError("native writer clock key mismatch")
    if any(int(b[1]) < int(a[1]) for a,b in zip(clocks,clocks[1:])):
        raise ValueError("native clock reversal")
    print("ORIGINAL_NMI",len(nmi),"NATIVE_BEAM",len(rows),"NATIVE_CLOCK_WRITES",len(clocks))

def configure(env, output, *, case, script_name):
    for key in ("SNESRECOMP_WLOG_ADDR", "SNESRECOMP_WLOG_ADDR_CAP", "SNESRECOMP_WLOG_STATE", "SNESRECOMP_WLOG_ADDR_HALT"):
        env.pop(key, None)
    if case != "switcher" or script_name != "complete.script":
        return None
    path = output / "terminal-writers.log"
    env["SNESRECOMP_WLOG_ADDR"] = f"009e:0313:{path}"
    env["SNESRECOMP_WLOG_ADDR_CAP"] = str(CAP)
    env["UR_QA_ZOO_NATIVE_WRITE_FIRST"] = str(FIRST)
    env["UR_QA_ZOO_NATIVE_WRITE_LAST"] = str(LAST)
    return path

def validate(original_log, native_log):
    if "URSWTERM_TRUNCATED" in original_log:
        raise ValueError("original mutation cap exhausted")
    hearts = [int(f) for f in re.findall(r"^URSWTERMHEART frame=(\d+) ", original_log, re.M)]
    if hearts != list(range(FIRST, LAST + 1)):
        raise ValueError("original terminal frame coverage missing")
    rows = re.findall(r"^URSWTERM seq=(\d+) frame=(\d+) .* addr=7E:([0-9A-F]+) old=([0-9A-F]+) new=([0-9A-F]+)$", original_log, re.M)
    if not rows or [int(r[0]) for r in rows] != list(range(1,len(rows)+1)):
        raise ValueError("missing or nonconsecutive original mutation sequence")
    if any(not FIRST <= int(f) <= LAST or int(a,16) not in TARGETS or old == new for _,f,a,old,new in rows):
        raise ValueError("bad original mutation")
    lines = native_log.splitlines()
    if not 0 < len(lines) < CAP:
        raise ValueError("empty or capped native journal")
    hits = set()
    for line in lines:
        m = re.fullmatch(r"f(\d+)\s+([0-9A-Fa-f]+):([0-9A-Fa-f]+)=([0-9A-Fa-f]+) w(\d+) (.+)", line)
        if not m:
            raise ValueError("unrecognized native writer row: " + line)
        f,bank,a,v,w,src = m.groups()
        a,w = int(a,16),int(w)
        matched = {t for t in TARGETS if a <= t < a+w}
        if not matched or not FIRST <= int(f) <= LAST:
            raise ValueError("unscoped native writer row: " + line)
        hits.update(matched)
    if not {0x9f,0xce,0x313} <= hits or not {0x9f,0xce,0x313} <= {int(r[2],16) for r in rows}:
        raise ValueError("terminal transition targets not observed on both guests")
    print("ORIGINAL_MUTATIONS",len(rows),"NATIVE_WRITES",len(lines),"ORIGINAL_FRAME_COVERAGE",len(hearts))

if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "patch":
        a,b,c=map(Path,sys.argv[2:])
        a.write_text(original(a.read_text()))
        b.write_text(native(b.read_text()))
        c.write_text(beam(c.read_text()))
    elif mode == "replay":
        import probe_original_event_complete as p
        os.environ["UR_QA01_RF058_ORIG_BOWL_WRAM"]="1"
        os.environ["UR_QA01_RF044_STACK_BUS"]="1"
        p.configure_rf084_native_bus_wlog=configure
        raise SystemExit(p.main(sys.argv[2:]))
    elif mode == "validate":
        original_log, writer_log, native_log = (Path(x).read_text() for x in sys.argv[2:])
        validate(original_log, writer_log)
        validate_interrupts(original_log, native_log, writer_log)
    else:
        raise ValueError("unknown mode")
