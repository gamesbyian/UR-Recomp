"""Bounded exact generated BB10 pointer repair; never retime a frame.
The M0X0 LDA [dp],Y and BNE block costs nine base cycles: four fetch
bytes and five data-bus bytes (three pointer, two operand). No fixed
internal cycle remains. The duplicated pointer adds three paced reads.
The existing D.l and taken-branch penalties stay untouched.
"""
import argparse
from collections import Counter
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from baldosa_decode_symbol_cycle_patch import PAIR

TARGETS={x:1 for x in ("Decomp_BuildHuffTable_M0X0","Decomp_BuildHuffTable_BAED_M0X0","Decomp_BuildHuffTable_BAF4_M0X0","Decomp_BuildHuffTable_BB09_M0X0","Decomp_BuildHuffTable_BB10_M0X0")}
CYCLE='    cpu->cycles += 9;'
CHARGE='    cpu->master_cycles += 4 * ((g_memsel && (cpu->PB & 0x80)) ? 6 : 8) + 0;'
def transform(s):
    counts=Counter()
    function=label=""
    block=[]
    output=[]
    for line in s.splitlines(keepends=True):
        m=re.match(r"RecompReturn (\w+)\(CpuState \*cpu\)",line)
        if m: function,label=m[1],""
        m=re.match(r"  L_(\w+):",line)
        if m: label=m[1]; block=[]
        if function in TARGETS and label=="BB10_M0X0" and PAIR in line:
            m=re.fullmatch(r"(\s*)uint16 (_v\d+) = cpu_read16_paced\(cpu, "+re.escape(PAIR)+r"\);\s*",line)
            if not m or CYCLE not in block or CHARGE not in block:
                raise ValueError("unexpected BB10 instruction ledger "+function)
            indent,var=m.groups()
            addr="_ur_huff_ptr"+var
            output.extend((indent+"uint32 "+addr+" = cpu_read16_paced(cpu, 0x00, (uint16)(cpu->D + 0x0088));\n",
                indent+addr+" |= (uint32)cpu_read8_paced(cpu, 0x00, (uint16)((uint16)(cpu->D + 0x0088) + 2)) << 16;\n",
                indent+addr+" += (uint32)cpu->Y;\n",
                line.replace(PAIR,"(uint8)("+addr+" >> 16), (uint16)"+addr)))
            counts[function]+=1
        else: output.append(line)
        block.append(line.strip("\n"))
    if counts!=TARGETS:
        raise ValueError("BB10 pinned emission count drift "+str(counts))
    return "".join(output)

def selftest():
    sample="".join("RecompReturn "+fn+"(CpuState *cpu) {\n  L_BB10_M0X0:\n"+CYCLE+"\n"+CHARGE+"\n    uint16 _v1 = cpu_read16_paced(cpu, "+PAIR+");\n}\n" for fn in TARGETS)
    result=transform(sample)
    assert result.count("uint32 _ur_huff_ptr_v1 =")==5
    assert result.count(CYCLE)==5 and result.count(CHARGE)==5
    assert PAIR not in result
    for invalid in (sample.replace(CYCLE,"    cpu->cycles += 10;",1),sample.replace(PAIR,"missing",1),result):
        try: transform(invalid)
        except ValueError: pass
        else: raise AssertionError("negative accepted")

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("generated",nargs="?",type=Path)
    ap.add_argument("--selftest",action="store_true")
    a=ap.parse_args()
    selftest()
    if a.generated:
        a.generated.write_text(transform(a.generated.read_text()))
        print("Five BB10 long-indirect Y operands now read three pointer bytes once; unchanged base and conditional cycles.")
