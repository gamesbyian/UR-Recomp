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
extern unsigned ur_input_pc, ur_input_opcode;
static uint8 ur_qa01_joy_return(uint16 address, uint8 value) {
    static unsigned seq = 0;
    unsigned f = (unsigned)ICPU.Frame;
    if (f >= 1017u && f <= 6450u) {
        if (seq < 100000u)
            fprintf(stderr, "QA01JOY seq=%u f=%u reg=%04X value=%02X v=%d h=%d pc=%06X opcode=%02X\n",
                    seq+1, f, (unsigned)address, (unsigned)value,
                    CPU.V_Counter, CPU.Cycles, ur_input_pc, ur_input_opcode);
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
extern unsigned ur_input_pc, ur_input_width;
static uint8_t ur_qa01_joy_return(Snes *snes, uint16_t address, uint8_t value) {
    static unsigned seq = 0;
    unsigned f = (unsigned)snes_frame_counter;
    if (f >= 1017u && f <= 6451u) {
        if (seq < 100000u)
            fprintf(stderr, "QA01JOY seq=%u f=%u reg=%04X value=%02X v=%d h=%d master=%llu beam=%llu pb=%02X pc=%06X width=%u\n",
                    seq+1, f, (unsigned)address, (unsigned)value,
                    (int)snes->vPos, (int)snes->hPos,
                    (unsigned long long)g_cpu.master_cycles, (unsigned long long)snes->beamMasterLast, (unsigned)g_cpu.PB, ur_input_pc, ur_input_width);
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

