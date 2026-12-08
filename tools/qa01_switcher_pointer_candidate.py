"""Candidate repair for duplicated paced pointer reads in DecodeSymbol.
Scope: the seven pinned M0X0 emissions at BA2A, BA2C and BA35.
No opcode, deadline, refresh or frame adjustments.
"""
import argparse
import re
from pathlib import Path
from collections import Counter

PAIR = "(uint8)((((((uint32)cpu_read8_paced(cpu, 0x00, (uint16)((uint16)(cpu->D + 0x0088) + 2)) << 16) | (uint32)cpu_read16_paced(cpu, 0x00, (uint16)(cpu->D + 0x0088))) + (uint32)cpu->Y)) >> 16), (uint16)(((((uint32)cpu_read8_paced(cpu, 0x00, (uint16)((uint16)(cpu->D + 0x0088) + 2)) << 16) | (uint32)cpu_read16_paced(cpu, 0x00, (uint16)(cpu->D + 0x0088))) + (uint32)cpu->Y))"
# The emitted parentheses are exact and deliberately checked before edits.
TARGETS = {"Decomp_DecodeSymbol_BA2A_M0X0": 3,
           "Decomp_DecodeSymbol_BA2C_M0X0": 3,
           "Decomp_DecodeSymbol_BA35_M0X0": 1}

def transform(source):
    counts = Counter()
    function = ""
    result = []
    for line in source.splitlines(keepends=True):
        match = re.match(r"RecompReturn (\w+)\(CpuState \*cpu\)", line)
        if match:
            function = match[1]
        if function in TARGETS and PAIR in line:
            m = re.fullmatch(r"(\s*)uint16 (_v\d+) = cpu_read16_paced\(cpu, " + re.escape(PAIR) + r"\);\s*", line)
            if not m:
                raise ValueError("unexpected paced operand form")
            indent, var = m.groups()
            addr = "_ur_ptr" + var
            result += [
                indent + "uint32 " + addr + " = cpu_read16_paced(cpu, 0x00, (uint16)(cpu->D + 0x0088));\n",
                indent + addr + " |= (uint32)cpu_read8_paced(cpu, 0x00, (uint16)((uint16)(cpu->D + 0x0088) + 2)) << 16;\n",
                indent + addr + " += (uint32)cpu->Y;\n",
                line.replace(PAIR, "(uint8)(" + addr + " >> 16), (uint16)" + addr),
            ]
            counts[function] += 1
        else:
            result.append(line)
    if counts != TARGETS:
        raise ValueError("pinned duplicate operand count drift: " + str(counts))
    return "".join(result)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("generated", type=Path)
    a = p.parse_args()
    a.generated.write_text(transform(a.generated.read_text()))
    print("Repaired seven duplicated paced pointer expressions (candidate).")

if __name__ == "__main__":
    main()
