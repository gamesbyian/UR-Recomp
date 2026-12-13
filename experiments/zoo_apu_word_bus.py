#!/usr/bin/env python3
"""Experimental AOT APU word bus pacing; retain ordinary word access and
the existing auto-joy split. Original S9x port traces show sequential low,
high writes, while pinned WriteRegWord reverses them at a single timestamp.
This tests a distinct cause with the already measured rational clock arm.
Not a production patch or claim about all 65816 RMW instructions.
"""
import sys, subprocess, tempfile
from pathlib import Path

def once(s,a,b):
    if s.count(a)!=1: raise ValueError("APU word anchor drift: "+a)
    return s.replace(a,b,1)

def block(s, name):
    i=s.index(name+"(CpuState *cpu,")
    i=s.rfind("\n",0,i)+1
    j=s.index("\n}\n",i)+3
    return i,j,s[i:j]

def transform(s):
    i,j,r=block(s,"cpu_read16_paced")
    r=once(r,"int split_joy = is_hw_reg(bank, addr) && addr >= 0x4218 && addr <= 0x421e;",
        "int split_joy = is_hw_reg(bank, addr) && ((addr >= 0x4218 && addr <= 0x421e) || (addr >= 0x2140 && addr <= 0x217e));")
    s=s[:i]+r+s[j:]
    i,j,w=block(s,"cpu_write16_paced")
    w=once(w,"""    uint32_t _sp = cpu_region_speed(((uint32_t)bank << 16) | addr) +
        cpu_region_speed(((uint32_t)bank << 16) | (uint16_t)(addr + 1));
    cpu->master_cycles += _sp;""","""    uint32_t hi_speed = cpu_region_speed(((uint32_t)bank << 16) | (uint16_t)(addr + 1));
    uint32_t _sp = cpu_region_speed(((uint32_t)bank << 16) | addr) + hi_speed;
    int split_apu = is_hw_reg(bank, addr) && addr >= 0x2140 && addr <= 0x217e;
    cpu->master_cycles += split_apu ? _sp - hi_speed : _sp;""")
    w=once(w,"    cpu_write16(cpu, bank, addr, v);","""    if (split_apu) {
        if (g_snes && g_snes->cart)
            cart_note_cpu_bus(g_snes->cart, bank, addr);
        cpu->open_bus = (uint8)v;
        if (g_wlog_active) wlog_note(bank, addr, v, 2);
        if (g_wlog_addr_enabled) {
            if (g_wlog_addr_enabled < 0) wlog_addr_lazy();
            if (g_wlog_addr_enabled > 0) wlog_addr_note(bank, addr, v, 2);
        }
        cpu_pace_cycles_word(addr);
        cpu_hw_log(addr, 0, v);
        WriteReg(addr, (uint8)v);
        cpu->master_cycles += hi_speed;
        cpu->open_bus = (uint8)(v >> 8);
        WriteReg((uint16)(addr + 1), cpu->open_bus);
        return;
    }
    cpu_write16(cpu, bank, addr, v);""")
    return s[:i]+w+s[j:]

PRE=r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <assert.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef struct { uint64_t master_cycles; uint8 open_bus; } CpuState;
typedef struct { void *cart; } FakeSnes;
static FakeSnes *g_snes;
static int g_wlog_active, g_wlog_addr_enabled, snes_frame_counter;
static CpuState *cur;
static int n, touches, fallback, hw_logs;
static uint16 addrs[2];
static uint8 vals[2];
static uint64_t times[2];
static uint32_t cpu_region_speed(uint32_t a){return (a&1)?8:6;}
static int is_hw_reg(uint8 bank,uint16 a){return (bank&0x40)==0 && a>=0x2000 && a<0x6000;}
static void cart_note_cpu_bus(void *p,uint8 b,uint16 a){(void)p;(void)b;(void)a;}
static void cpu_pace_cycles_word(uint16 a){(void)a;++touches;}
static void cpu_hw_log(uint16 a,int r,uint16 v){(void)a;(void)r;(void)v;++hw_logs;}
static void wlog_note(uint8 b,uint16 a,uint16 v,int s){(void)b;(void)a;(void)v;(void)s;}
static void wlog_addr_lazy(void){}
static void wlog_addr_note(uint8 b,uint16 a,uint16 v,int s){wlog_note(b,a,v,s);}
static uint16 cpu_latch_read16(CpuState *c,uint16 v){c->open_bus=v>>8;return v;}
static void event(uint16 a,uint8 v){assert(n<2);addrs[n]=a;vals[n]=v;times[n++]=cur->master_cycles;}
static uint8 ReadRegOpenBus(uint16 a,uint8 v){event(a,v);return n==1?0x36:0xa4;}
static void WriteReg(uint16 a,uint8 v){assert(cur->open_bus==v);event(a,v);}
static uint16 cpu_read16(CpuState *c,uint8 b,uint16 a){(void)c;(void)b;(void)a;++fallback;return 0x5678;}
static void cpu_write16(CpuState *c,uint8 b,uint16 a,uint16 v){(void)c;(void)b;(void)a;(void)v;++fallback;}
"""
POST=r"""
static void reset(CpuState *c){cur=c;c->master_cycles=100;c->open_bus=0x11;n=touches=fallback=hw_logs=0;}
int main(void){
    CpuState c;
    for(unsigned bank=0;bank<256;++bank) {
      for(unsigned a=0x213f;a<=0x2180;++a){
        unsigned lo=(a&1)?8:6,hi=(a&1)?6:8;
        int split=is_hw_reg(bank,a)&&a>=0x2140&&a<=0x217e;
        reset(&c);
        uint16 v=cpu_read16_paced(&c,bank,a);
        assert(c.master_cycles==114);
        if(split){
          assert(v==0xa436&&c.open_bus==0xa4&&n==2&&touches==1&&hw_logs==1&&!fallback);
          assert(addrs[0]==a&&addrs[1]==a+1&&times[0]==100+lo&&times[1]==100+lo+hi);
          assert(vals[0]==0x11&&vals[1]==0x36);
        }else assert(fallback==1&&!n&&!touches&&v==0x5678);
        reset(&c);
        cpu_write16_paced(&c,bank,a,0x4f88);
        assert(c.master_cycles==114);
        if(split){
          assert(n==2&&touches==1&&hw_logs==1&&!fallback&&c.open_bus==0x4f);
          assert(addrs[0]==a&&addrs[1]==a+1&&times[0]==100+lo&&times[1]==100+lo+hi);
          assert(vals[0]==0x88&&vals[1]==0x4f);
        }else assert(fallback==1&&!n&&!touches);
      }
    }
    reset(&c);
    assert(cpu_read16_paced(&c,0,0x4218)==0xa436&&n==2&&times[0]==106&&times[1]==114);
    reset(&c);
    cpu_write16_paced(&c,0,0x4218,0x1234);
    assert(fallback==1&&!n&&c.master_cycles==114);
    puts("APU word bus: 33792 read/write cases and auto-joy preservation passed");
}
"""
def main():
    p=Path(sys.argv[1]);s=p.read_text();t=transform(s)
    for bad in (t,s.replace("    cpu_write16(cpu, bank, addr, v);","    cpu_write16(cpu, bank, addr, v ^ 1);")):
        try: transform(bad)
        except ValueError: pass
        else: raise AssertionError("source negative accepted")
    with tempfile.TemporaryDirectory() as tmp:
        q=Path(tmp)/"test.c"
        q.write_text(PRE+block(t,"cpu_read16_paced")[2]+block(t,"cpu_write16_paced")[2]+POST)
        subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",str(q),"-o",str(q.with_suffix(""))],check=True)
        subprocess.run([str(q.with_suffix(""))],check=True)
    p.write_text(t)
if __name__=="__main__": main()
