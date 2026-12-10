"""Opt-in read-only trace of actual controller register return values."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

STAMP = "UR_QA01_JOY_RETURN"
def once(text, marker, replacement):
    if text.count(marker) != 1:
        raise ValueError("pinned joy-read marker drift: " + marker)
    return text.replace(marker, replacement, 1)

ORIG_ANCHOR = "uint8 S9xGetCPU (uint16 Address)\n{"
ORIG_MANUAL = "return (S9xReadJOYSERn(Address));"
ORIG_AUTO = "\t\t\t\treturn (Memory.FillRAM[Address]);"
NATIVE_ANCHOR = "uint8_t snes_readReg(Snes* snes, uint16_t adr) {"
NATIVE_MANUAL = "return joypad_read_port(snes, adr - 0x4016);"
NATIVE_AUTO = "return joypad_auto_read_reg_addr(snes, adr);"

def patch_original(s):
    if STAMP in s:
        raise ValueError("already instrumented")
    helper = r'''
/* UR_QA01_JOY_RETURN: actual returned value, never another guest read. */
static uint8 ur_qa01_joy_return(uint16 address, uint8 value) {
    static unsigned seq = 0;
    unsigned f = (unsigned)ICPU.Frame;
    if (f >= 1017u && f <= 6450u) {
        if (seq < 100000u)
            fprintf(stderr, "QA01JOY seq=%u f=%u reg=%04X value=%02X v=%d h=%d\n",
                    seq+1, f, (unsigned)address, (unsigned)value,
                    CPU.V_Counter, CPU.Cycles);
        else if (seq == 100000u)
            fprintf(stderr, "QA01JOY_TRUNCATED\n");
        ++seq;
    }
    return value;
}
'''
    s = once(s, ORIG_ANCHOR, helper + ORIG_ANCHOR)
    s = once(s, ORIG_MANUAL, "return ur_qa01_joy_return(Address, S9xReadJOYSERn(Address));")
    # Only the JOY4H switch group, not arithmetic results or enhancement chips.
    start = s.index("case 0x4218: // JOY1L", s.index(ORIG_ANCHOR))
    stop = s.index("\n\t\t\tdefault:", start)
    return s[:start] + once(s[start:stop], ORIG_AUTO,
        "\t\t\t\treturn ur_qa01_joy_return(Address, Memory.FillRAM[Address]);") + s[stop:]

def patch_native(s):
    if STAMP in s:
        raise ValueError("already instrumented")
    helper = r'''
/* UR_QA01_JOY_RETURN: shared AOT/interpreter register return. */
static uint8_t ur_qa01_joy_return(Snes *snes, uint16_t address, uint8_t value) {
    static unsigned seq = 0;
    unsigned f = (unsigned)snes_frame_counter;
    if (f >= 1017u && f <= 6451u) {
        if (seq < 100000u)
            fprintf(stderr, "QA01JOY seq=%u f=%u reg=%04X value=%02X v=%d h=%d master=%llu beam=%llu pb=%02X\n",
                    seq+1, f, (unsigned)address, (unsigned)value,
                    (int)snes->vPos, (int)snes->hPos,
                    (unsigned long long)g_cpu.master_cycles, (unsigned long long)snes->beamMasterLast, (unsigned)g_cpu.PB);
        else if (seq == 100000u)
            fprintf(stderr, "QA01JOY_TRUNCATED\n");
        ++seq;
    }
    return value;
}
'''
    s = once(s, NATIVE_ANCHOR, helper + NATIVE_ANCHOR)
    s = once(s, NATIVE_MANUAL, "return ur_qa01_joy_return(snes, adr, joypad_read_port(snes, adr - 0x4016));")
    return once(s, NATIVE_AUTO, "return ur_qa01_joy_return(snes, adr, joypad_auto_read_reg_addr(snes, adr));")

ROW = re.compile(r"QA01JOY seq=(\d+) f=(\d+) reg=([0-9A-F]{4}) value=([0-9A-F]{2}) v=(-?\d+) h=(-?\d+)(?: master=(\d+) beam=(\d+) pb=([0-9A-F]{2}))?")
def parse(log):
    if "QA01JOY_TRUNCATED" in log:
        raise ValueError("truncated real register trace")
    rows = []
    for line in log.splitlines():
        if "QA01JOY seq=" not in line:
            continue
        hit = ROW.fullmatch(line[line.index("QA01JOY seq="):])
        if not hit:
            raise ValueError("invalid real register row")
        seq,f,reg,val,v,h,master,beam,pb = hit.groups()
        seq,f,reg,val = int(seq),int(f),int(reg,16),int(val,16)
        if seq != len(rows)+1 or not 1017 <= f <= 6451 or reg not in (0x4016,0x4017,*range(0x4218,0x4220)):
            raise ValueError("invalid register sequence or bounds")
        if rows and f < rows[-1][0]:
            raise ValueError("regressing frame clock")
        rows.append((f,reg,val,int(v),int(h),int(master) if master is not None else None,int(beam) if beam is not None else None,pb))
    if not rows:
        raise ValueError("no actual register returns")
    return rows

def report(o,n):
    a,b = parse(o),parse(n)
    keys = lambda r: [(f,reg,val) for f,reg,val,*_ in r]
    aa,bb = keys(a),keys(b)
    first = next((i for i,(x,y) in enumerate(zip(aa,bb)) if x!=y), min(len(aa),len(bb)))
    phase = phase_report(a,b)
    return {"phase":phase,"original_rows":len(a),"native_rows":len(b),
            "original_register_counts":dict(Counter(f"{r:04X}" for _,r,*_ in a)),
            "native_register_counts":dict(Counter(f"{r:04X}" for _,r,*_ in b)),
            "original_first_last_frame":[a[0][0],a[-1][0]],"native_first_last_frame":[b[0][0],b[-1][0]],
            "equal_prefix_same_label":first,
            "first_original_after_prefix":aa[first] if first<len(aa) else None,
            "first_native_after_prefix":bb[first] if first<len(bb) else None,
            "identical_same_label_register_sequence":aa==bb,
            "same_instruction_phase_proven":False,"accepted_USA_events":0}


def phase_report(a,b):
    # Pair only actual ordered register returns. Frame labels and beam
    # anchors are distinct clock domains; do not relabel or assert PC equality.
    if any(r[5] is not None for r in a) or any(r[5] is None for r in b):
        return {"clock_fields_complete":False,"same_instruction_phase_proven":False}
    from itertools import groupby
    def groups(rows):
        return [(f,list(g)) for f,g in groupby(rows,key=lambda r:r[0])]
    ag,bg=groups(a),groups(b)
    payload=lambda g:[(r[1],r[2]) for r in g]
    aligned=len(ag)==len(bg) and all(payload(x)==payload(y) for (_,x),(_,y) in zip(ag,bg))
    offsets=Counter(str(fb-fa) for (fa,_),(fb,_) in zip(ag,bg))
    # H is reference master cycles within a scanline. Native beam may lag
    # the CPU clock: retain both; do not assume 1364 clocks across frames.
    intervals=Counter()
    beam_lag=Counter()
    boundaries={}
    for (fa,x),(fb,y) in zip(ag,bg):
        for r in y: beam_lag[str(r[5]-r[6])]+=1
        if payload(x)!=payload(y): continue
        if all(r[3]==x[0][3] for r in x):
            for i in range(1,len(x)):
                intervals[str((x[i][4]-x[i-1][4],y[i][5]-y[i-1][5]))]+=1
        if fa in (1020,1021,6049,6050,6055,6056,6179,6180,6181,6446,6447,6448):
            boundaries[str(fa)]={"original":x,"native":y}
    return {"clock_fields_complete":True,"ordered_frame_group_payloads_equal":aligned,
            "original_groups":len(ag),"native_groups":len(bg),"frame_label_offsets":dict(offsets),
            "within_reference_scanline_interval_pairs":dict(intervals),
            "native_master_minus_beam_anchor":dict(beam_lag),"semantic_boundary_samples":boundaries,
            "same_instruction_phase_proven":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["patch","report"])
    p.add_argument("paths",nargs=2,type=Path)
    a=p.parse_args()
    x,y=a.paths
    if a.mode=="patch":
        aa,bb=patch_original(x.read_text()),patch_native(y.read_text())
        x.write_text(aa); y.write_text(bb)
    else:
        print(json.dumps(report(x.read_text(),y.read_text()),indent=2))


# Experiment only: move existing accumulated refresh charge to the AOT
# auto-joy byte boundary, without changing its phase/rate or interpreter.
def patch_access(s):
    anchor = "uint8_t cpu_read8_paced(CpuState *cpu, uint8_t bank, uint16_t addr) {"
    helper = r'''
#include "common_cpu_infra.h"
static void ur_refresh_before_joy(CpuState *cpu, uint8_t bank, uint16_t addr) {
    extern int snes_frame_counter;
    if (cpu != &g_cpu || !is_hw_reg(bank, addr) || addr < 0x4218 || addr > 0x421f)
        return;
    static int treatment = -1;
    if (treatment < 0) treatment = getenv("UR_REFRESH_AT_JOY") != NULL;
    uint64_t phase = 0, watermark = 0, before = cpu->master_cycles;
    snes_refresh_state_get(&phase, &watermark);
    if (treatment) snes_refresh_charge();
    if (snes_frame_counter >= 1017 && snes_frame_counter <= 6451) {
        static unsigned seq = 0;
        if (seq < 100000u)
            fprintf(stderr, "URREFRESH seq=%u f=%d reg=%04X phase=%llu mark=%llu before=%llu after=%llu\n",
                ++seq, snes_frame_counter, (unsigned)addr,
                (unsigned long long)phase, (unsigned long long)watermark,
                (unsigned long long)before, (unsigned long long)cpu->master_cycles);
        else if (seq++ == 100000u)
            fprintf(stderr, "URREFRESH_TRUNCATED\n");
    }
}
'''
    s = once(s, anchor, helper + anchor)
    i = s.index(anchor)
    j = s.index("uint16_t cpu_read16_paced(", i)
    block = s[i:j]
    s = s[:i] + once(block, "    return cpu_read8(cpu, bank, addr);",
        "    ur_refresh_before_joy(cpu, bank, addr);\n    return cpu_read8(cpu, bank, addr);") + s[j:]
    # Shipping #3421 has already split auto-joy words; do not reimplement it.
    for old, new in (
        ("        uint8 lo = ReadRegOpenBus(addr, cpu->open_bus);",
         "        ur_refresh_before_joy(cpu, bank, addr);\n        uint8 lo = ReadRegOpenBus(addr, cpu->open_bus);"),
        ("        uint8 hi = ReadRegOpenBus((uint16)(addr + 1), cpu->open_bus);",
         "        ur_refresh_before_joy(cpu, bank, (uint16)(addr + 1));\n        uint8 hi = ReadRegOpenBus((uint16)(addr + 1), cpu->open_bus);")
    ):
        i = s.index("uint16_t cpu_read16_paced(")
        j = s.index("void cpu_write8_paced(", i)
        s = s[:i] + once(s[i:j], old, new) + s[j:]
    return s


if __name__=="__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "access":
        p = Path(sys.argv[2])
        p.write_text(patch_access(p.read_text()))
    else:
        main()

