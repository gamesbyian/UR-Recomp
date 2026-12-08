"""Candidate repair for duplicated paced pointer reads in DecodeSymbol.
Scope: the seven pinned M0X0 emissions at BA2A, BA2C and BA35.
No opcode, deadline, refresh or frame adjustments. Internal cycles derived from instruction ledgers.
"""
import argparse
import hashlib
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


# Exact M0X0 instruction ledgers from the pinned generated blocks.
# BA2A: INY x4, TXA, AND [dp],Y, CMP [dp],Y, BNE (not taken).
# BA2C: same except only two INY. BA35: TYA, ADC #imm16, TAY,
# LDA [dp],Y, PHA, XBA, AND #imm16, JSR.
# Each long-indirect 16-bit operand has five bus bytes (3 pointer, 2 data).
# BA35 also has four stack writes. Internal cycles are the remainder
# of the existing instruction cycle total after fetch and actual bus bytes.
# Do not alter guest cycle totals or D.l / taken-branch penalties.
LEDGERS = {
    "BA2A": (26, 11, 10, 0, 1),
    "BA2C": (22, 9, 10, 0, 1),
    "BA35": (30, 15, 9, 18, 3),
}

def repair_internal_budget(source):
    counts = Counter()
    function = ""
    label = ""
    result = []
    for line in source.splitlines(keepends=True):
        m = re.match(r"RecompReturn (\w+)\(CpuState \*cpu\)", line)
        if m:
            function, label = m[1], ""
        m = re.match(r"  L_([0-9A-F]{4})_M0X0:", line)
        if m:
            label = m[1]
        if function in TARGETS and label in LEDGERS and "cpu->master_cycles += " in line and "g_memsel" in line:
            total, fetch, bus, old, _ = LEDGERS[label]
            expected = f"    cpu->master_cycles += {fetch} * ((g_memsel && (cpu->PB & 0x80)) ? 6 : 8) + {old};\n"
            if line != expected or not result or result[-1] != f"    cpu->cycles += {total};\n":
                raise ValueError("pinned block cycle ledger drift: " + function + "/" + label)
            if total < fetch + bus:
                raise ValueError("invalid bus budget")
            line = expected.replace(f"+ {old};", f"+ {6 * (total-fetch-bus)};")
            counts[label] += 1
        result.append(line)
    if counts != {label: ledger[-1] for label, ledger in LEDGERS.items()}:
        raise ValueError("pinned block count drift: " + str(counts))
    return "".join(result)

PINNED_BLOB = "a145566cbad27063f67fa6ec5008c497c0f4a97e"

def apply_pinned(raw):
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\x00" + raw).hexdigest()
    if blob != PINNED_BLOB:
        raise ValueError("unrecognized pinned generated source blob: " + blob)
    return repair_internal_budget(transform(raw.decode("utf-8"))).encode("utf-8")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("generated", type=Path)
    a = p.parse_args()
    a.generated.write_bytes(apply_pinned(a.generated.read_bytes()))
    print("Repaired seven duplicated paced pointer expressions and five exact internal-cycle budgets (candidate).")

if __name__ == "__main__":
    main()
