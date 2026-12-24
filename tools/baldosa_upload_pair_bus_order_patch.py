#!/usr/bin/env python3
"""Repair paced audio-upload block 82EF in both pinned bank aliases.
RF-017 leaves this I/O block lumped because the [dp],Y effective address
reads its pointer twice. Resolve once and charge static cycles in instruction
order: 13 fetch bytes, six data bus bytes, five internal cycles, 24 base CPU
cycles. Dynamic DP/branch penalties unchanged. Apply after RF-017 verification.
No global timing or frame shift. Fail closed on clone or operand drift.
"""
import argparse
import re
from pathlib import Path

def patch_upload_candidate(game):
    updates = []
    # The same ROM address has separately emitted slow/fast bank aliases.
    # The first candidate repaired 82 but the trace proved 02 is the hot alias.
    for filename, bank, expected in (("bank82_part00_v2.c", "82", 1),
                                     ("bank02_v2.c", "02", 11)):
        p=game/"src/gen"/filename
        src=p.read_text(encoding='utf-8')
        # The slow bank has eleven cloned blocks in distinct functions.
        # Require every known clone, and its adjacent fallthrough label.
        pattern=r"^  L_82EF_M1X0:\n(?:(?!^  L_)[\s\S])*?(?=^  L_82FC_M1X0:\n)"
        matches=list(re.finditer(pattern,src,re.M))
        if len(matches)!=expected or src.count("  L_82EF_M1X0:\n")!=expected:
            raise ValueError(f"{bank}: upload block clone census drift")
        for m in reversed(matches):
            block=patch_upload_block(m[0],bank)
            src=src[:m.start()]+block+src[m.end():]
        updates.append((p, src))
        print(f"{bank}:82EF: {expected} clone(s), 24 base CPU cycles each; 13 fetch bytes, 6 data bytes, 5 internal cycles; pointer read once; dynamic DP/branch unchanged")

    # Check both banks before writing either file.
    for path, source in updates:
        path.write_text(source, encoding='utf-8')

def patch_upload_block(block, bank):
    if block.count(f"cpu_trace_block(cpu, 0x{bank}82EF);")!=1:
        raise ValueError("upload bank alias identity drift")
    # Normalize only the three local SSA names for shared exact guards.
    names=list(dict.fromkeys(re.findall(r"\b_v\d+\b",block)))
    if len(names)!=3:
        raise ValueError("upload SSA identity drift")
    canonical=dict(zip(names,("_v21","_v22","_v23")))
    reverse={v:k for k,v in canonical.items()}
    block=re.sub(r"\b_v\d+\b",lambda m:canonical[m[0]],block)
    speed="((g_memsel && (cpu->PB & 0x80)) ? 6 : 8)"
    lump=f"    cpu->master_cycles += 13 * {speed} + 12;\n"
    def one(old,new):
        nonlocal block
        if block.count(old)!=1:
            raise ValueError("upload block anchor drift: "+old[:100])
        block=block.replace(old,new,1)
    if block.count("    cpu->cycles += 24;\n")!=1:
        raise ValueError("unexpected upload block base cycles")
    one(lump,"    cpu->master_cycles += 1 * "+speed+" + 12;\n")
    # XBA (3), LDA [dp],Y (6), STA abs (4), XBA (3),
    # STA abs (4), INY (2), BNE (2); total 24 before dynamic penalties.
    one("    if (cpu->D & 0xFF)", "    cpu->master_cycles += 2 * "+speed+";\n    if (cpu->D & 0xFF)")
    lines=block.splitlines(keepends=True)
    matches=[line for line in lines if line.startswith("    uint8 _v21 = cpu_read8_paced(")]
    if len(matches)!=1 or matches[0].count("cpu_read16_paced(")!=2 or matches[0].count("cpu_read8_paced(")!=3 or matches[0].count("0x0063")!=4:
        raise ValueError("expected duplicated pointer expression absent")
    one(matches[0], """    uint16 ur_upload_dp = (uint16)(cpu->D + 0x0063);
    uint16 ur_upload_lo = cpu_read16_paced(cpu, 0x00, ur_upload_dp);
    uint8 ur_upload_hi = cpu_read8_paced(cpu, 0x00, (uint16)(ur_upload_dp + 2));
    uint32 ur_upload_ea = (((uint32)ur_upload_hi << 16) | ur_upload_lo) + (uint32)cpu->Y;
    uint8 _v21 = cpu_read8_paced(cpu, (uint8)(ur_upload_ea >> 16), (uint16)ur_upload_ea);
""")
    one("    uint16 _v22 = cpu_read_a16(cpu);", "    cpu->master_cycles += 3 * "+speed+";\n    uint16 _v22 = cpu_read_a16(cpu);")
    one("    cpu_write8_paced(cpu, cpu->DB, (uint16)(0x2143), _v22);\n", "    cpu_write8_paced(cpu, cpu->DB, (uint16)(0x2143), _v22);\n    cpu->master_cycles += 1 * "+speed+" + 12;\n")
    one("    uint16 _v23 = cpu_read_a16(cpu);", "    cpu->master_cycles += 3 * "+speed+";\n    uint16 _v23 = cpu_read_a16(cpu);")
    one("    cpu_write8_paced(cpu, cpu->DB, (uint16)(0x2142), _v23);\n", "    cpu_write8_paced(cpu, cpu->DB, (uint16)(0x2142), _v23);\n    cpu->master_cycles += 1 * "+speed+" + 6;\n")
    one("    if (cpu->_flag_Z == 0)", "    cpu->master_cycles += 2 * "+speed+";\n    if (cpu->_flag_Z == 0)")
    if block.count("cpu_read16_paced(")!=1 or block.count("cpu_read8_paced(")!=2 or block.count("cpu_write8_paced(")!=2:
        raise ValueError("unexpected corrected upload data accesses")
    if block.count("cpu->master_cycles +=")!=9:
        raise ValueError("unexpected corrected static/dynamic clocks")
    return re.sub(r"\b_v\d+\b",lambda m:reverse[m[0]],block)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True)
    patch_upload_candidate(parser.parse_args().game)

if __name__ == "__main__":
    main()
