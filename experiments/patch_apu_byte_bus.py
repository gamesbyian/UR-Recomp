#!/usr/bin/env python3
"""Experimental AOT APU word read bus ordering, pinned Snes9x byte oracle.
No changes to writes, legacy bootstrap clock, interpreter or other registers.
"""
from pathlib import Path
import subprocess
import sys

def once(s,a,b):
    if s.count(a)!=1:
        raise ValueError("pinned source marker drift: "+a)
    return s.replace(a,b,1)

ENTRY="uint16_t cpu_read16_paced(CpuState *cpu, uint8_t bank, uint16_t addr) {"
BODY=r"""
    /* S9xGetWord(MAP_PPU) samples each byte before charging its bus clocks.
       Preserve the old one-touch estimator and final total master charge.
       Scope to live AOT APU reads wholly inside the port register window. */
    if (cpu == &g_cpu && rtl_apu_frame_timeline_active() &&
        rtl_apu_extended_frame_timing() && is_hw_reg(bank, addr) &&
        addr >= 0x2140 && addr < 0x217f) {
        if (g_snes && g_snes->cart)
            cart_note_cpu_bus(g_snes->cart, bank, addr);
        cpu_pace_cycles_word(addr);
        cpu_hw_log(addr, 1, 0);
        uint8 lo = ReadRegOpenBus(addr, cpu->open_bus);
        cpu->open_bus = lo;
        cpu->master_cycles += cpu_region_speed(((uint32_t)bank << 16) | addr);
        uint8 hi = ReadRegOpenBus((uint16)(addr + 1), cpu->open_bus);
        cpu->master_cycles += cpu_region_speed(((uint32_t)bank << 16) | (uint16)(addr + 1));
        return cpu_latch_read16(cpu, (uint16)lo | ((uint16)hi << 8));
    }
"""
def reference(p):
    s=p.read_text()
    s=once(s,'#include "snes9x.h"','#include "snes9x.h"\n#include "cpuexec.h"\n#include <cstdio>')
    s=once(s,'return (S9xAPUReadPort(Address & 3));',r'''{
        uint8 value = S9xAPUReadPort(Address & 3);
        static unsigned rows = 0;
        if ((unsigned)ICPU.Frame >= 6054u && (unsigned)ICPU.Frame <= 6075u) {
            if (++rows <= 100000u)
                fprintf(stderr,"URBUS_ORIG R f=%u v=%u h=%d reg=%04X value=%02X\n",
                    (unsigned)ICPU.Frame,(unsigned)CPU.V_Counter,(int)CPU.Cycles,
                    (unsigned)Address,(unsigned)value);
            else if (rows == 100001u) fprintf(stderr,"URBUS_TRUNCATED\n");
        }
        return value;
    }''')
    s=once(s,'S9xAPUWritePort(Address & 3, Byte);',r'''{
        static unsigned rows = 0;
        if ((unsigned)ICPU.Frame >= 6054u && (unsigned)ICPU.Frame <= 6075u) {
            if (++rows <= 100000u)
                fprintf(stderr,"URBUS_ORIG W f=%u v=%u h=%d reg=%04X value=%02X\n",
                    (unsigned)ICPU.Frame,(unsigned)CPU.V_Counter,(int)CPU.Cycles,
                    (unsigned)Address,(unsigned)Byte);
            else if (rows == 100001u) fprintf(stderr,"URBUS_TRUNCATED\n");
        }
        S9xAPUWritePort(Address & 3, Byte);
    }''')
    p.write_text(s)

def candidate(p,oracle,harness):
    o=oracle.read_text()
    expected="word  = S9xGetPPU(Address & 0xffff);\n\t\t\taddCyclesInMemoryAccess;\n\t\t\tword |= S9xGetPPU((Address + 1) & 0xffff) << 8;\n\t\t\taddCyclesInMemoryAccess;"
    if o.count(expected)!=1:
        raise ValueError("reference MAP_PPU byte ordering drift")
    s=p.read_text()
    s=once(s,ENTRY,ENTRY+BODY)
    p.write_text(s)
    harness.write_text(r'''
#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#include <stdio.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32_t_alias;
typedef struct { uint64_t master_cycles; uint8 open_bus; } CpuState;
static CpuState g_cpu;
static struct { void *cart; } *g_snes;
static unsigned reads, touches, logs;
static bool timeline, extended;
static uint64_t origin, transition;
static bool rtl_apu_frame_timeline_active(void) { return timeline; }
static bool rtl_apu_extended_frame_timing(void) { return extended; }
static bool is_hw_reg(uint8 b,uint16 a) { return (b<0x40 || (b>=0x80 && b<0xc0)) && a>=0x2000 && a<0x6000; }
static void cart_note_cpu_bus(void *c,uint8 b,uint16 a) {(void)c;(void)b;(void)a;}
static void cpu_pace_cycles_word(uint16 a) {(void)a;++touches;}
static void cpu_hw_log(uint16 a,int r,int v) {(void)a;(void)r;(void)v;++logs;}
static uint32_t cpu_region_speed(uint32_t a) {(void)a;return 6;}
static uint8 ReadRegOpenBus(uint16 a,uint8 bus) {
    assert(reads<2);
    assert(g_cpu.master_cycles==origin+6*reads);
    if(reads) assert(bus==0xaa);
    ++reads;
    return (a&1) ? (g_cpu.master_cycles>=transition ? 0xbb : 0xff) : 0xaa;
}
static uint16 cpu_latch_read16(CpuState *c,uint16 v) {c->open_bus=(uint8)(v>>8);return v;}
'''+ENTRY+BODY+r'''
    return 0x1234;
}
int main(void) {
    for(unsigned n=0;n<100000;n++) {
        origin=(uint64_t)n*19;
        transition=origin+n%13;
        g_cpu=(CpuState){origin,0};
        reads=touches=logs=0;timeline=extended=true;
        uint16 got=cpu_read16_paced(&g_cpu,0x80,0x2140);
        assert(got==(transition<=origin+6 ? 0xbbaa : 0xffaa));
        assert(reads==2 && touches==1 && logs==1 && g_cpu.master_cycles==origin+12);
        assert(g_cpu.open_bus==(uint8)(got>>8));
    }
    reads=touches=logs=0;
    assert(cpu_read16_paced(&g_cpu,0x40,0x2140)==0x1234);
    assert(cpu_read16_paced(&g_cpu,0x80,0x217f)==0x1234);
    assert(cpu_read16_paced(&g_cpu,0x80,0x213f)==0x1234);
    timeline=false;
    assert(cpu_read16_paced(&g_cpu,0x80,0x2140)==0x1234);
    timeline=true; extended=false;
    assert(cpu_read16_paced(&g_cpu,0x80,0x2140)==0x1234);
    assert(reads==0 && touches==0 && logs==0);
    puts("100000 exact byte ordering/charge/return controls; 5 non-target guards");
}
''')

if __name__=="__main__":
    if sys.argv[1]=="reference":
        reference(Path(sys.argv[2]))
    elif sys.argv[1]=="candidate":
        candidate(*map(Path,sys.argv[2:]))
    else:
        raise ValueError("unknown mode")
