"""Temporary exact-source scoped entry write locator; no production changes."""
import argparse
from pathlib import Path

def once(s, a, b):
    if s.count(a) != 1:
        raise ValueError("missing or duplicate anchor: " + a)
    return s.replace(a,b,1)

def main():
    ap=argparse.ArgumentParser()
    for name in ("original","reference","native"):
        ap.add_argument("--"+name,type=Path,required=True)
    args=ap.parse_args()
    if args.original.read_bytes()!=args.reference.read_bytes():
        raise ValueError("original source differs from vendored closure")
    s=args.original.read_text()
    hook=r'''#include <stdio.h>
#include <stdlib.h>
#include "ppu.h"
static inline void ur_zoo_entry_write(uint32 address, unsigned value, unsigned width)
{
    static const bool enabled = getenv("UR_ZOO_ENTRY_WRITERS") != NULL;
    if (!enabled || IPPU.TotalEmulatedFrames < 798 || IPPU.TotalEmulatedFrames > 1021) return;
    unsigned bank=(address>>16)&255, off=address&65535;
    if (!(bank==0x7e || ((bank&0x40)==0 && off<0x2000))) return;
    if (!((off>=0x56 && off<=0x59)||(off>=0x9e && off<=0x9f)||
          (off>=0x312 && off<=0x313)||(off>=0xacf && off<=0xad0))) return;
    fprintf(stderr,"ZOO_ENTRY_WRITE f=%u v=%d h=%d addr=%06X value=%04X width=%u pc_after_fetch=%02X%04X\n",
        (unsigned)IPPU.TotalEmulatedFrames,CPU.V_Counter,CPU.Cycles,
        (unsigned)address,value,width,(unsigned)Registers.PB,(unsigned)Registers.PCw);
}
'''
    s=once(s,'inline void S9xSetByte (uint8 Byte, uint32 Address)\n{',hook+'\ninline void S9xSetByte (uint8 Byte, uint32 Address)\n{\n\tur_zoo_entry_write(Address,Byte,1);')
    s=once(s,'inline void S9xSetWord (uint16 Word, uint32 Address, enum s9xwrap_t w = WRAP_NONE, enum s9xwriteorder_t o = WRITE_01)\n{','inline void S9xSetWord (uint16 Word, uint32 Address, enum s9xwrap_t w = WRAP_NONE, enum s9xwriteorder_t o = WRITE_01)\n{\n\tur_zoo_entry_write(Address,Word,2);')
    args.original.write_text(s)
    n=args.native.read_text()
    a='    if (addr < g_wlog_addr_lo || addr > g_wlog_addr_hi) return;'
    n=once(n,a,a+'''
    if (!((addr>=0x56 && addr<=0x59)||(addr>=0x9e && addr<=0x9f)||
          (addr>=0x312 && addr<=0x313)||(addr>=0xacf && addr<=0xad0))) return;
    { extern int snes_frame_counter;
      if (snes_frame_counter < 798 || snes_frame_counter > 1021) return; }
''')
    args.native.write_text(n)
    print("Scoped original set-byte/word and native existing write recorder installed")
if __name__=="__main__":
    main()
