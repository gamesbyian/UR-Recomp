"""Source-bound absolute LDA open-bus repair for two WaitVBlank sites.

The pinned original absolute READ decoder drives operand high byte 0x42;
HVBJOY drives bits 7,6,0. Same-binary original/native run 49176184081
verified the status-byte correction without new sampled mismatches.
Do not generalize to other instructions, widths, or registers.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile

HELPER = r'''
/* Two source-verified absolute LDA $4212 sites only. */
static uint8 ur_hvbjoy_absolute(CpuState *cpu, uint8 bank, uint16 addr) {
    unsigned io = (bank & 0x40) == 0 && addr == 0x4212;
    uint8 operand = (uint8)(addr >> 8);
    if (io) cpu->open_bus = operand;
    uint8 result = cpu_read8_paced(cpu, bank, addr);
    if (io) {
        result = (uint8)((result & 0xc1) | (operand & 0x3e));
        cpu->open_bus = result;
    }
    return result;
}
'''

def patch(source):
    start = "RecompReturn WaitVBlank_FastRom_M1X0(CpuState *cpu) {"
    if source.count(start) != 1 or "ur_hvbjoy_absolute" in source:
        raise ValueError("unexpected or already patched WaitVBlank source")
    i = source.index(start)
    j = source.index("\n}\n", i) + 3
    body = source[i:j]
    for n, pc in ((1, "FACD"), (2, "FAD6")):
        label = f"L_{pc}_M1X0:"
        trace = f"cpu_trace_block(cpu, 0x80{pc});"
        anchor = f"uint8 _v{n} = cpu_read8_paced(cpu, cpu->DB, (uint16)(0x4212));"
        flags = f"cpu->_flag_Z = (((_v{n} & 0xFF)) == 0) ? 1 : 0;"
        if any(body.count(x) != 1 for x in (label, trace, anchor, flags)):
            raise ValueError("generated absolute LDA site drift")
        if not body.index(label) < body.index(trace) < body.index(anchor) < body.index(flags):
            raise ValueError("generated instruction order drift")
        body = body.replace(anchor, f"uint8 _v{n} = ur_hvbjoy_absolute(cpu, cpu->DB, 0x4212);", 1)
    return source[:i] + HELPER + body + source[j:]

def qualify(source):
    fixed = patch(source)
    assert fixed.count(" = ur_hvbjoy_absolute(") == 2
    for bad in (source.replace("0x4212", "0x4213"), fixed,
                source.replace("cpu_trace_block(cpu, 0x80FACD);", "cpu_trace_block(cpu, 0x80FACE);")):
        try:
            patch(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("wrong source accepted")
    # Compile the exact helper inserted into the generated translation unit,
    # not a Python reimplementation. The mock checks one paced read, address,
    # bank, incoming bus and final latch; no changes to the interrupt machinery.
    c = r'''
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef struct { uint8 open_bus; unsigned calls, cycles; } CpuState;
static uint8 raw, observed, observed_bank;
static uint16 observed_addr;
static uint8 cpu_read8_paced(CpuState *cpu, uint8 bank, uint16 addr) {
    observed=cpu->open_bus; observed_bank=bank; observed_addr=addr;
    ++cpu->calls; cpu->cycles+=6;
    return cpu->open_bus=raw;
}
''' + HELPER + r'''
int main(void) {
    unsigned n=0, negatives=0;
    for(unsigned bank=0;bank<256;++bank)
      for(unsigned val=0;val<256;++val)
        for(unsigned which=0;which<2;++which) {
          uint16 addr=which?0x4213:0x4212;
          unsigned io=!(bank&0x40)&&!which;
          CpuState cpu={0xa5,0,17};
          raw=val;
          uint8 got=ur_hvbjoy_absolute(&cpu,bank,addr);
          uint8 expected=io?((val&0xc1)|2):val;
          assert(got==expected && cpu.open_bus==expected);
          assert(observed==(io?0x42:0xa5) && observed_bank==bank && observed_addr==addr);
          assert(cpu.calls==1 && cpu.cycles==23);
          if (io && !(val&0xc1)) { assert(got!=0); ++negatives; }
          ++n;
        }
    assert(negatives && n==131072);
    printf("HVBJOY exact helper: %u cases, %u old-zero negatives\\n",n,negatives);
}
'''
    with tempfile.TemporaryDirectory() as d:
        f=Path(d)/"oracle.c"; exe=Path(d)/"oracle"
        f.write_text(c)
        subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",str(f),"-o",str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
    return fixed

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("--qualify",action="store_true")
    args=p.parse_args()
    old=args.source.read_text()
    fixed=qualify(old) if args.qualify else patch(old)
    args.source.write_text(fixed)
