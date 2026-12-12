#!/usr/bin/env python3
"""Scoped architectural AOT RTI continuation experiment, never a shipping patch.

Pinned codegen discards PCL/PCH/PB, although scheduler entry pushes a real
address. Read those actual bytes (no additional P read), preserve existing
static clock accounting for this diagnostic, and publish the consumed PC only
for the outer native-mode beam interrupt with matching architectural stack.
AOT remains AOT, never a fetched opcode. No timing/nesting qualification.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zoo_cgram_origin import once, put

HELPER = r'''
static int ur_aot_active, ur_aot_seen;
static uint16_t ur_aot_sp;
static uint32_t ur_aot_saved, ur_aot_pc;
void ur_aot_begin(CpuState *cpu, uint32_t pc) {
    extern int snes_frame_counter;
    ur_aot_active = !cpu->emulation && snes_frame_counter >= 6172 &&
                    snes_frame_counter <= 6179;
    ur_aot_seen = 0;
    ur_aot_sp = cpu->S;
    ur_aot_saved = pc;
    ur_aot_pc = 0;
}
int ur_aot_consume(CpuState *cpu) {
    /* P was actually consumed by the unchanged paced generated instruction.
     * Do not guess from a raw WRAM snapshot or issue a second read of P.
     * Three omitted reads already contribute to the old static block total;
     * do not add clocks here. Region-speed correction is a separate question. */
    if (!ur_aot_active || ur_aot_seen || cpu->emulation ||
        cpu->S != (uint16_t)(ur_aot_sp - 3u)) return 0;
    const unsigned p = cpu->P;
    cpu->S = (uint16_t)(cpu->S + 1u);
    const unsigned lo = cpu_read8(cpu, 0, cpu->S);
    cpu->S = (uint16_t)(cpu->S + 1u);
    const unsigned hi = cpu_read8(cpu, 0, cpu->S);
    cpu->S = (uint16_t)(cpu->S + 1u);
    const unsigned pb = cpu_read8(cpu, 0, cpu->S);
    ur_aot_pc = (pb << 16) | (hi << 8) | lo;
    ur_aot_seen = 1;
    extern int snes_frame_counter;
    fprintf(stderr, "UR_AOT_PULL %d %04X %02X %02X %02X %02X %06X %06X\n",
            snes_frame_counter, (unsigned)cpu->S, p, lo, hi, pb,
            (unsigned)ur_aot_saved, (unsigned)ur_aot_pc);
    return 1;
}
int ur_aot_end(CpuState *cpu, uint32_t *pc) {
    const int valid = ur_aot_active && ur_aot_seen && !cpu->emulation &&
                      cpu->S == ur_aot_sp;
    if (ur_aot_active) {
        extern int snes_frame_counter;
        fprintf(stderr, "UR_AOT_END %d %d %d %04X %04X %06X %06X\n",
                snes_frame_counter, valid, ur_aot_seen, (unsigned)ur_aot_sp,
                (unsigned)cpu->S, (unsigned)ur_aot_saved, (unsigned)ur_aot_pc);
    }
    ur_aot_active = ur_aot_seen = 0;
    if (valid) *pc = ur_aot_pc;
    return valid;
}
'''
OLD = """      cpu->S = (uint16)(cpu->S + 2);  /* pull + discard PC */
      if (!cpu->emulation) cpu->S = (uint16)(cpu->S + 1);  /* native: pull + discard PB */"""
NEW = """      if (!ur_aot_consume(cpu)) {
        cpu->S = (uint16)(cpu->S + 2);  /* original host-C ABI */
        if (!cpu->emulation) cpu->S = (uint16)(cpu->S + 1);
      }"""

def patch_generated(text):
    n = text.count(OLD)
    if not n:
        return text, 0
    text = once(text, '#include "cpu_trace.h"\n',
                '#include "cpu_trace.h"\nextern int ur_aot_consume(CpuState*);\n')
    return text.replace(OLD, NEW), n

def patch(game):
    root = game / "snesrecomp/runner/src"
    count = 0
    for f in sorted((game / "src/gen").glob("bank*_v2.c")):
        after, n = patch_generated(f.read_text())
        if n:
            f.write_text(after)
            count += n
    assert count > 0, "no actual compiled RTI discard sites"
    # The exact observed terminal handler lives in this physical bank.
    assert "ur_aot_consume(cpu)" in (game/"src/gen/bank80_part06_v2.c").read_text()
    print("AOT RTI discard sites replaced:", count)
    def cpu(t):
        a = "void cpu_write8(CpuState *cpu, uint8 bank, uint16 addr, uint8 v) {\n"
        return once(t, a, HELPER + a)
    put(root / "cpu_state.c", cpu)
    def beam(t):
        a = "extern CpuState g_cpu;"
        t = once(t, a, a + """
extern void ur_aot_begin(CpuState*, uint32_t);
extern int ur_aot_end(CpuState*, uint32_t*);
""")
        a = "  cpu_push_interrupt_frame_at(&g_cpu, s_resume_pc);"
        t = once(t, a, "  ur_aot_begin(&g_cpu, s_resume_pc);\n" + a)
        a = "  cpu_push_interrupt_frame_at(&g_cpu, pc);"
        t = once(t, a, "  ur_aot_begin(&g_cpu, pc);\n" + a)
        a = "  interp_bridge_set_master_deadline(0);\n  update_resume_pc();"
        # Exactly ordinary and late interrupt paths. No main-loop changes.
        assert t.count(a) == 2, "unexpected interrupt completion anchors"
        return t.replace(a, """  interp_bridge_set_master_deadline(0);
  uint32_t consumed_pc;
  if (ur_aot_end(&g_cpu, &consumed_pc))
    interp_bridge_set_lle_resume_pc(consumed_pc);
  update_resume_pc();""")
    put(root / "beam_frame_driver.c", beam)

def selftest():
    text = '#include "cpu_trace.h"\n' + OLD
    got, n = patch_generated(text)
    assert n == 1 and OLD not in got and "ur_aot_consume(cpu)" in got
    assert patch_generated("not an RTI") == ("not an RTI", 0)
    assert patch_generated(got) == (got, 0)
    # Execute the actual C helper against a mock bus. No ROM or fabricated
    # gameplay evidence: these controls isolate the helper's byte/ownership logic.
    pre = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
typedef struct { uint16_t S; unsigned P, emulation; } CpuState;
int snes_frame_counter = 6174, reads;
static uint8_t ram[65536];
static uint8_t cpu_read8(CpuState *cpu, unsigned bank, uint16_t addr) {
    (void)cpu; assert(bank == 0); reads++; return ram[addr];
}
'''
    main = r'''
int main(void) {
    CpuState cpu = {0x1f9, 0xa5, 0}; uint32_t pc = 0xabcdef;
    ram[0x1f7]=0x3e; ram[0x1f8]=0x9a; ram[0x1f9]=0x80;
    assert(!ur_aot_consume(&cpu) && reads == 0);
    ur_aot_begin(&cpu, 0x809a3d);
    cpu.S=0x1f5;
    assert(!ur_aot_consume(&cpu) && reads == 0);
    cpu.S=0x1f6;
    assert(ur_aot_consume(&cpu) && reads==3 && cpu.S==0x1f9);
    assert(!ur_aot_consume(&cpu) && reads==3);
    assert(ur_aot_end(&cpu, &pc) && pc==0x809a3e);
    assert(!ur_aot_end(&cpu, &pc) && pc==0x809a3e);
    cpu.emulation=1; ur_aot_begin(&cpu, 0x809a3d); cpu.S=0x1f6;
    assert(!ur_aot_consume(&cpu) && !ur_aot_end(&cpu, &pc) && reads==3);
    cpu.emulation=0; cpu.S=0x1f9; snes_frame_counter=6171;
    ur_aot_begin(&cpu,0x809a3d); cpu.S=0x1f6;
    assert(!ur_aot_consume(&cpu) && !ur_aot_end(&cpu,&pc) && reads==3);
    snes_frame_counter=6174; cpu.S=0x1f9; ur_aot_begin(&cpu,0x809a3d);
    cpu.S=0x1f6; assert(ur_aot_consume(&cpu));
    cpu.S=0x1f8; pc=0xabcdef;
    assert(!ur_aot_end(&cpu,&pc) && pc==0xabcdef);
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as d:
        path = Path(d)/"test.c"; path.write_text(pre+HELPER+main)
        exe=Path(d)/"test"
        subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",str(path),"-o",str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
    print("compiled AOT RTI consumed-byte and ownership controls passed")

if __name__ == "__main__":
    if sys.argv[1]=="selftest": selftest()
    elif sys.argv[1]=="patch": patch(Path(sys.argv[2]))
    else: raise ValueError(sys.argv[1])
