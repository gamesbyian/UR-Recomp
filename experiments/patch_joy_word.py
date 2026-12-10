"""Candidate: pace the two bytes of AOT auto-joy words separately.
Do not change the interpreter, APU, total charge, or diagnostic touch count.
"""
import sys
from pathlib import Path

def patch(s):
    start = "uint16_t cpu_read16_paced(CpuState *cpu, uint8_t bank, uint16_t addr) {"
    end = "\nvoid cpu_write8_paced("
    if s.count(start)!=1:
        raise ValueError("word accessor marker drift")
    i=s.index(start); j=s.index(end,i)
    block=s[i:j]
    old="""    uint32_t _sp = cpu_region_speed(((uint32_t)bank << 16) | addr) +
        cpu_region_speed(((uint32_t)bank << 16) | (uint16_t)(addr + 1));
    cpu->master_cycles += _sp;"""
    new="""    uint32_t hi_speed = cpu_region_speed(((uint32_t)bank << 16) | (uint16_t)(addr + 1));
    uint32_t _sp = cpu_region_speed(((uint32_t)bank << 16) | addr) + hi_speed;
    int split_joy = is_hw_reg(bank, addr) && addr >= 0x4218 && addr <= 0x421e;
    cpu->master_cycles += split_joy ? _sp - hi_speed : _sp;"""
    ret="    return cpu_read16(cpu, bank, addr);"
    split="""    /* UR experimental auto-joy word timing; preserve the existing single
     * touch credit and low-byte open bus before the high-byte read. */
    if (split_joy) {
        if (g_snes && g_snes->cart)
            cart_note_cpu_bus(g_snes->cart, bank, addr);
        cpu_pace_cycles_word(addr);
        cpu_hw_log(addr, 1, 0);
        uint8 lo = ReadRegOpenBus(addr, cpu->open_bus);
        cpu->open_bus = lo;
        cpu->master_cycles += hi_speed;
        uint8 hi = ReadRegOpenBus((uint16)(addr + 1), cpu->open_bus);
        return cpu_latch_read16(cpu, (uint16)lo | ((uint16)hi << 8));
    }
"""
    if block.count(old)!=1 or block.count(ret)!=1:
        raise ValueError("pinned word clock/access drift")
    block=block.replace(old,new).replace(ret,split+ret)
    return s[:i]+block+s[j:],block

TEST = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
typedef struct { uint64_t master_cycles; uint8 open_bus; } CpuState;
static CpuState state;
int snes_frame_counter;
static struct { void *cart; } snes;
static typeof(snes) *g_snes = &snes;
static unsigned cart_calls,touches,logs,reads,words;
static uint64_t ticks[2];
static uint8 buses[2];
static int is_hw_reg(uint8 bank,uint16 addr) { return (bank&0x7f)<0x40 && addr>=0x2000 && addr<0x6000; }
static int g_memsel;
static uint32_t cpu_region_speed(uint32_t adr) {
    uint8_t bank = (uint8_t)(adr >> 16);
    uint16_t a = (uint16_t)adr;
    if (bank >= 0x40 && bank <= 0x7f) return 8;
    if (bank >= 0xc0) return g_memsel ? 6 : 8;
    if (a >= 0x8000) {
        if (bank <= 0x3f) return 8;
        return g_memsel ? 6 : 8;
    }
    if (a < 0x2000) return 8;
    if (a < 0x4000) return 6;
    if (a < 0x4200) return 12;
    if (a < 0x6000) return 6;
    return 8;
}
static void cart_note_cpu_bus(void *cart,uint8 b,uint16 a) { (void)cart;(void)b;(void)a;cart_calls++; }
static void cpu_pace_cycles_word(uint16 a) { (void)a;touches++; }
static void cpu_hw_log(uint16 a,int r,int v) { (void)a;(void)r;(void)v;logs++; }
static uint8 ReadRegOpenBus(uint16 a,uint8 bus) { assert(reads<2);ticks[reads]=state.master_cycles;buses[reads++]=bus;return (uint8)a; }
static uint16 cpu_latch_read16(CpuState *cpu,uint16 v) { cpu->open_bus=v>>8;return v; }
static uint16 cpu_read16(CpuState *cpu,uint8 bank,uint16 a) { (void)cpu;(void)bank;(void)a;words++;return 0xcafe; }
'''
MAIN=r'''
int main(void) {
  unsigned pos=0,neg=0;
  snes.cart=&snes;
  for(g_memsel=0;g_memsel<=1;g_memsel++) for(unsigned b=0;b<256;b++) for(unsigned a=0x2140;a<=0x4220;a++) {
    state.master_cycles=100; state.open_bus=0xd7;
    cart_calls=touches=logs=reads=words=0;
    unsigned v=cpu_read16_paced(&state,b,a);
    unsigned speed=cpu_region_speed((b<<16)|a);
    unsigned high_speed=cpu_region_speed((b<<16)|(uint16)(a+1));
    assert(state.master_cycles==100+speed+high_speed);
    if ((b&0x7f)<0x40 && a>=0x4218 && a<=0x421e) {
      assert(reads==2 && words==0 && touches==1 && logs==1 && cart_calls==1);
      assert(ticks[0]==100+speed && ticks[1]==100+speed+high_speed);
      assert(buses[0]==0xd7 && buses[1]==(uint8)a);
      assert(v==(((unsigned)(uint8)(a+1)<<8) | (unsigned)(uint8)a) && state.open_bus==(uint8)(a+1));
      pos++;
    } else { assert(words==1 && reads==0 && touches==0 && logs==0 && cart_calls==0 && v==0xcafe);neg++; }
  }
  printf("auto-joy byte order positive=%u unchanged route negative=%u\n",pos,neg);
}
'''
if __name__=="__main__":
    p=Path(sys.argv[1]); s,block=patch(p.read_text())
    Path(sys.argv[2]).write_text(TEST+block+MAIN)
    p.write_text(s)
