"""Observe returned stack values on both source-bound engines. No guest bus reads added."""
import sys
from pathlib import Path

def once(s,a,b):
    if s.count(a)!=1: raise ValueError("source anchor drift: "+a)
    return s.replace(a,b,1)

def original(s):
    hook=r'''
#include <stdio.h>
#include <stdlib.h>
#include "ppu.h"
static void ur_terminal_stack(unsigned address,unsigned width,unsigned value,unsigned write)
{
    static const char *env=getenv("UR_TERMINAL_STACK");
    if (!env || env[0]!='1' || CPU.InDMAorHDMA) return;
    unsigned f=IPPU.TotalEmulatedFrames, bank=(address>>16)&255, off=address&65535;
    if (f<6170 || f>6245 || off<0x1da || off>0x1f4 ||
        !(bank==0x7e || ((bank&0x40)==0 && off<0x2000))) return;
    static unsigned count=0, prev=0;
    if (f!=prev) { prev=f; count=0; }
    if (++count>40000) { if(count==40001) fprintf(stderr,"TERM_STACK_TRUNCATED\n"); return; }
    fprintf(stderr,"TERM_STACK f=%u op=%c off=%04X w=%u value=%04X S=%04X pc_hint=%02X%04X line=%u cycle=%d\n",
        f,write?'W':'R',off,width,value,(unsigned)Registers.S.W,
        (unsigned)Registers.PB,(unsigned)Registers.PCw,(unsigned)CPU.V_Counter,(int)CPU.Cycles);
}
'''
    a="inline uint8 S9xGetByte (uint32 Address)"
    s=once(s,a,hook+"\n"+a)
    for a,w,v,wr in (
        ("byte = *(GetAddress + (Address & 0xffff));",1,"byte",0),
        ("word = READ_WORD(GetAddress + (Address & 0xffff));",2,"word",0),
        ("*(SetAddress + (Address & 0xffff)) = Byte;",1,"Byte",1),
        ("WRITE_WORD(SetAddress + (Address & 0xffff), Word);",2,"Word",1)):
        s=once(s,a,a+f"\n\t\tur_terminal_stack(Address,{w},{v},{wr});")
    return s

def native(s):
    hook=r'''
static unsigned ur_terminal_depth;
static void ur_terminal_stack(CpuState *cpu,uint8 bank,uint16 addr,unsigned width,unsigned value,unsigned write)
{
    static const char *env;
    static int initialized;
    if(!initialized){env=getenv("UR_TERMINAL_STACK"); initialized=1;}
    if(!env || env[0]!='1') return;
    extern int snes_frame_counter;
    extern const char *g_last_recomp_func;
    extern uint32_t g_interp_wlog_pc24;
    int f=snes_frame_counter, off=cpu_wram_offset(bank,addr);
    if(f<6170 || f>6245 || off<0x1da || off>0x1f4) return;
    if(width==2 && cpu_wram_offset(bank,(uint16)(addr+1))!=off+1) return;
    static unsigned count=0; static int prev=-1;
    if(f!=prev){prev=f;count=0;}
    if(++count>40000){if(count==40001)fprintf(stderr,"TERM_STACK_TRUNCATED\n");return;}
    fprintf(stderr,"TERM_STACK f=%d op=%c off=%04X w=%u value=%04X S=%04X pc_hint=%06X tag=%s clocks=%llu\n",
       f,write?'W':'R',(unsigned)off,width,value,(unsigned)cpu->S,
       (unsigned)(g_interp_wlog_pc24&0xffffffu),g_last_recomp_func?g_last_recomp_func:"?",
       (unsigned long long)cpu->master_cycles);
}
'''
    for w,t in ((1,"uint8"),(2,"uint16")):
        n=w*8; a=f"{t} cpu_read{n}(CpuState *cpu, uint8 bank, uint16 addr) {{"
        impl=f"ur_terminal_read{n}_impl"
        wrapper=(hook if w==1 else "")+f'''
static {t} {impl}(CpuState *cpu,uint8 bank,uint16 addr);
{t} cpu_read{n}(CpuState *cpu,uint8 bank,uint16 addr) {{
    int outer=(ur_terminal_depth++==0);
    {t} value={impl}(cpu,bank,addr);
    --ur_terminal_depth;
    if(outer)ur_terminal_stack(cpu,bank,addr,{w},value,0);
    return value;
}}
static {t} {impl}(CpuState *cpu, uint8 bank, uint16 addr) {{
'''
        s=once(s,a,wrapper)
    for w,t in ((1,"uint8"),(2,"uint16")):
        n=w*8; a=f"void cpu_write{n}(CpuState *cpu, uint8 bank, uint16 addr, {t} v) {{"
        s=once(s,a,a+f"\n    ur_terminal_stack(cpu,bank,addr,{w},v,1);")
    return s

def main():
    o,ref,n=map(Path,sys.argv[1:])
    if o.read_bytes()!=ref.read_bytes(): raise ValueError("original source closure differs")
    a=original(o.read_text()); b=native(n.read_text())
    o.write_text(a); n.write_text(b)
if __name__=="__main__": main()
