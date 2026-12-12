"""Bounded diagnostic only: trace actual mapped SRAM reads and writes, never extra guest bus reads."""
import sys
from pathlib import Path

def once(s,old,new):
    if s.count(old)!=1: raise ValueError("source anchor missing or ambiguous: "+old[:160])
    return s.replace(old,new,1)

def ref_patch(s):
    if "ur_sram_ref" in s: raise ValueError("SRAM diagnostic already installed: ur_sram_ref")
    helper = r'''
#include <stdio.h>
static inline void ur_sram_ref(char op,uint32 address,unsigned value,unsigned width,unsigned old) {
    unsigned off=(((address & 0xff0000)>>1)|(address & 0x7fff)) & Memory.SRAMMask;
    if (IPPU.TotalEmulatedFrames>=6300 && IPPU.TotalEmulatedFrames<=6390 && off>=0x700 && off<=0x840)
        fprintf(stderr,"URSRAM ref %c %u %u %u %06x %x %x %u %06x %x\n",op,(unsigned)IPPU.TotalEmulatedFrames,(unsigned)CPU.V_Counter,(unsigned)CPU.Cycles,(unsigned)address,off,value,width,(unsigned)(ICPU.ShiftedPB | Registers.PCw),old);
}
'''
    s=once(s,"inline uint8 S9xGetByte (uint32 Address)",helper+"\ninline uint8 S9xGetByte (uint32 Address)")
    byte_read="\t\t\tbyte = *(Memory.SRAM + ((((Address & 0xff0000) >> 1) | (Address & 0x7fff)) & Memory.SRAMMask));"
    s=once(s,byte_read,byte_read+"\n\t\t\tur_sram_ref('R',Address,byte,1,0);")
    key="\t\t\t\t  ((*(Memory.SRAM + (((((Address + 1) & 0xff0000) >> 1) | ((Address + 1) & 0x7fff)) & Memory.SRAMMask))) << 8);"
    # Match exact tail, retaining returned word rather than re-reading the guest bus.
    end="((*(Memory.SRAM + (((((Address + 1) & 0xff0000) >> 1) | ((Address + 1) & 0x7fff)) & Memory.SRAMMask))) << 8);"
    s=once(s,end,end+"\n\t\t\tur_sram_ref('R',Address,word,2,0);")
    write="\t\t\t\t*(Memory.SRAM + ((((Address & 0xff0000) >> 1) | (Address & 0x7fff)) & Memory.SRAMMask)) = Byte;"
    s=once(s,write,"\t\t\t\tur_sram_ref('W',Address,Byte,1,*(Memory.SRAM + ((((Address & 0xff0000) >> 1) | (Address & 0x7fff)) & Memory.SRAMMask)));\n"+write)
    word="\t\t\t\tif (Memory.SRAMMask >= MEMMAP_MASK)\n\t\t\t\t\tWRITE_WORD(Memory.SRAM + ((((Address & 0xff0000) >> 1) | (Address & 0x7fff)) & Memory.SRAMMask), Word);"
    s=once(s,word,"\t\t\t\tur_sram_ref('W',Address,Word,2,Memory.SRAM[((((Address & 0xff0000)>>1)|(Address & 0x7fff)) & Memory.SRAMMask)] | (Memory.SRAM[((((((Address+1) & 0xff0000)>>1)|((Address+1) & 0x7fff)) & Memory.SRAMMask))] << 8));\n"+word)
    return s

def native_patch(s):
    if "ur_sram_native" in s: raise ValueError("SRAM diagnostic already installed: ur_sram_native")
    helper=r'''
extern int snes_frame_counter;
static void ur_sram_native(char op,uint8 bank,uint16 addr,int off,unsigned val,unsigned old) {
    if (snes_frame_counter>=6300 && snes_frame_counter<=6390 && off>=0x700 && off<=0x840)
        fprintf(stderr,"URSRAM native %c %d %u %u %06x %x %x 1 %06x %x\n",op,snes_frame_counter,(unsigned)g_snes->vPos,(unsigned)g_snes->hPos,((unsigned)bank<<16)|addr,(unsigned)off,val,(unsigned)g_interp816_cur_pc,old);
}
'''
    s=once(s,"CpuState g_cpu;", "CpuState g_cpu;\n"+helper)
    s=once(s,"if (sram >= 0) return cpu_latch_read8(cpu, g_sram[sram]);","if (sram >= 0) { uint8 value=g_sram[sram]; ur_sram_native('R',bank,addr,sram,value,0); return cpu_latch_read8(cpu,value); }")
    s=once(s,"uint8 lo = g_sram[sram_lo];","uint8 lo = g_sram[sram_lo];\n        ur_sram_native('R',bank,addr,sram_lo,lo,0);")
    s=once(s,"? g_sram[sram_hi]\n            : cpu_read8(cpu, bank, (uint16)(addr + 1));","? g_sram[sram_hi]\n            : cpu_read8(cpu, bank, (uint16)(addr + 1));\n        if (sram_hi >= 0) ur_sram_native('R',bank,(uint16)(addr+1),sram_hi,hi,0);")
    s=once(s,"if (sram >= 0) { g_sram[sram] = v; return; }","if (sram >= 0) { ur_sram_native('W',bank,addr,sram,v,g_sram[sram]); g_sram[sram] = v; return; }")
    s=once(s,"g_sram[sram_lo] = (uint8)(v & 0xFF);","ur_sram_native('W',bank,addr,sram_lo,(uint8)v,g_sram[sram_lo]);\n        g_sram[sram_lo] = (uint8)(v & 0xFF);")
    s=once(s,"if (sram_hi >= 0) g_sram[sram_hi] = (uint8)(v >> 8);","if (sram_hi >= 0) { ur_sram_native('W',bank,(uint16)(addr+1),sram_hi,(uint8)(v>>8),g_sram[sram_hi]); g_sram[sram_hi] = (uint8)(v >> 8); }")
    return s

def cart_patch(s):
    if "ur_sram_cart" in s: raise ValueError("SRAM diagnostic already installed: ur_sram_cart")
    helper=r'''
extern int snes_frame_counter;
static void ur_sram_cart(Cart* cart,char op,uint8_t bank,uint16_t addr,unsigned off,unsigned val,unsigned old) {
    if (snes_frame_counter>=6300 && snes_frame_counter<=6390 && off>=0x700 && off<=0x840)
        fprintf(stderr,"URSRAM cart %c %d %u %u %06x %x %x 1 %06x %x\n",op,snes_frame_counter,(unsigned)cart->snes->vPos,(unsigned)cart->snes->hPos,((unsigned)bank<<16)|addr,off,val,(unsigned)g_interp816_cur_pc,old);
}
'''
    anchor="static uint8_t cart_readLorom(Cart* cart, uint8_t bank, uint16_t adr) {"
    s=once(s,anchor,helper+"\n"+anchor)
    s=once(s,"return cart->ram[(((bank & 0xf) << 15) | adr) & (cart->ramSize - 1)];","unsigned off=(((bank & 0xf)<<15)|adr)&(cart->ramSize-1);\n    uint8_t val=cart->ram[off]; ur_sram_cart(cart,'R',bank,adr,off,val,0); return val;")
    s=once(s,"cart->ram[(((bank & 0xf) << 15) | adr) & (cart->ramSize - 1)] = val;","unsigned off=(((bank & 0xf)<<15)|adr)&(cart->ramSize-1);\n    ur_sram_cart(cart,'W',bank,adr,off,val,cart->ram[off]); cart->ram[off]=val;")
    return s

if __name__=="__main__":
    # All source changes are on temporary, source-pinned builds, not production.
    paths=[Path(x) for x in sys.argv[1:]]
    assert len(paths)==3
    for path,patch in zip(paths,(ref_patch,native_patch,cart_patch)):
        old=path.read_text()
        try: patch("")
        except ValueError: pass
        else: raise AssertionError("patch accepted missing source")
        new=patch(old)
        assert new!=old
        try: patch(new)
        except ValueError: pass
        else: raise AssertionError("patch accepted a second application")
        path.write_text(new)
        print("instrumented",path.name)
