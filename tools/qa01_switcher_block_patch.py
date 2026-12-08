#!/usr/bin/env python3
"""Read-only bounded block-entry clock journal for exact-source Switcher."""
import argparse
import re
from pathlib import Path
from qa01_switcher_entry_trace_patch import once

PCS = (0xB95A, 0xB960, 0xB96F, 0xB97A, 0xB98C, 0xBA16,
       0xBA26, 0xBA35, 0xBA44, 0xBA4D, 0xBA54, 0xBA59, 0xBA7A)
LIMIT = 4096

def original(s):
    marker = "            const unsigned ur_early_a = Registers.A.W, ur_early_x = Registers.X.W;"
    condition = " || ".join("((ur_early_pc & 0xffffu) == 0x%04xu)" % pc for pc in PCS)
    note = r'''
            if (ur_early_watch && (ur_early_pc >> 16) == 0x81u &&
                (CONDITION)) {
                static unsigned rows;
                if (rows < LIMITu)
                    fprintf(stderr, "URSWBLOCKORIG seq=%u f=%u v=%u h=%d pc=%04X a=%04X x=%04X y=%04X\n",
                        ++rows, ur_early_f, (unsigned)CPU.V_Counter, (int)CPU.Cycles,
                        ur_early_pc & 0xffffu, (unsigned)Registers.A.W,
                        (unsigned)Registers.X.W, (unsigned)Registers.Y.W);
            }
'''.replace("CONDITION", condition).replace("LIMIT", str(LIMIT))
    return once(s, marker, note + marker)

def generated(s):
    # Instrument the pinned generated labels themselves; no new guest reads
    # and no adjustment of any charged cycles. Capture before the watchdog,
    # so duplicate deadline entries can be detected during matching.
    if "URSWBLOCKNATIVE" in s:
        raise ValueError("already instrumented")
    calls = re.compile(r"cpu_trace_block\(cpu, 0x01([0-9A-F]{4})\);")
    seen = set()
    def replace(m):
        pc = int(m[1], 16)
        if pc not in PCS:
            return m[0]
        seen.add(pc)
        return "ur_sw_block_entry(cpu, 0x%04xu);\n    " % pc + m[0]
    s = calls.sub(replace, s)
    if seen != set(PCS):
        raise ValueError("missing generated block labels: "+str(set(PCS)-seen))
    helper = r'''
static void ur_sw_block_entry(CpuState *cpu, unsigned pc) {
    extern int snes_frame_counter;
    static unsigned rows;
    if (cpu->PB != 0x81u || snes_frame_counter < 872 ||
        snes_frame_counter > 976 || rows >= LIMITu) return;
    fprintf(stderr, "URSWBLOCKNATIVE seq=%u f=%d master=%llu pc=%04X a=%04X x=%04X y=%04X memsel=%u\n",
        ++rows, snes_frame_counter, (unsigned long long)cpu->master_cycles,
        pc, (unsigned)cpu->A, (unsigned)cpu->X, (unsigned)cpu->Y, (unsigned)g_memsel);
}
'''.replace("LIMIT",str(LIMIT))
    return once(s, '#include "funcs.h"', '#include "funcs.h"\n'+helper)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--original", type=Path, required=True)
    p.add_argument("--generated", type=Path, required=True)
    a=p.parse_args()
    # Validate both transforms before changing either file.
    orig=original(a.original.read_text())
    gen=generated(a.generated.read_text())
    a.original.write_text(orig)
    a.generated.write_text(gen)

if __name__ == "__main__":
    main()
