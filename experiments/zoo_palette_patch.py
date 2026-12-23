#!/usr/bin/env python3
"""Disposable bounded palette producer/consumer trace; never changes guest state."""
from pathlib import Path
import sys

def once(s, old, new):
    if s.count(old)!=1:
        raise ValueError(f"expected unique pinned anchor {old[:100]!r}, got {s.count(old)}")
    return s.replace(old,new,1)

def change(path, edits):
    s=path.read_text()
    for old,new in edits: s=once(s,old,new)
    path.write_text(s)

ref=Path(sys.argv[1])
native=Path(sys.argv[2])/"runner/src/snes"
ref_func=r'''
void ur_zoo_palette_ref(uint16 addr, uint8 value, unsigned phase, unsigned index)
{
    const unsigned frame=(unsigned)ICPU.Frame;
    if (frame<6150 || frame>6205) return;
    if (addr==0x2122 && (index<104 || index>115)) return;
    const int channel=CPU.CurrentDMAorHDMAChannel;
    const SDMA *d=(CPU.InDMAorHDMA && channel>=0 && channel<8) ? &DMA[channel] : nullptr;
    fprintf(stderr,"UR_ZPAL_REF frame=%u v=%u cycles=%d pc=%06X port=%04X byte=%02X phase=%u index=%u next=%u flip=%u saved=%02X color=%04X forced=%u dma=%u hdma=%u channel=%d abank=%02X aaddr=%04X\n",
        frame,(unsigned)CPU.V_Counter,CPU.Cycles,(unsigned)Registers.PBPC,
        (unsigned)addr,(unsigned)value,phase,index,(unsigned)PPU.CGADD,
        (unsigned)PPU.CGFLIP,(unsigned)PPU.CGSavedByte,
        (unsigned)PPU.CGDATA[index],(unsigned)PPU.ForcedBlanking,
        (unsigned)CPU.InDMA,(unsigned)CPU.InHDMA,channel,
        d?(unsigned)d->ABank:0u,d?(unsigned)d->AAddress:0u);
}
'''
change(ref/"ppu.cpp",[
    ("void S9xSetPPU (uint8 Byte, uint16 Address)\n{",ref_func+"\nvoid S9xSetPPU (uint8 Byte, uint16 Address)\n{"),
    ("case 0x2121: // CGADD\n\t\t\t\tPPU.CGFLIP = 0;",
     "case 0x2121: // CGADD\n\t\t\t\tur_zoo_palette_ref(0x2121,Byte,0,PPU.CGADD);\n\t\t\t\tPPU.CGFLIP = 0;"),
    ("PPU.CGADD = Byte;\n\t\t\t\tbreak;",
     "PPU.CGADD = Byte;\n\t\t\t\tur_zoo_palette_ref(0x2121,Byte,1,PPU.CGADD);\n\t\t\t\tbreak;"),
])
change(ref/"ppu.h",[
    ("static inline void REGISTER_2122 (uint8 Byte)\n{",
     "void ur_zoo_palette_ref(uint16 addr, uint8 value, unsigned phase, unsigned index);\n"
     "static inline void REGISTER_2122 (uint8 Byte)\n{\n"
     "\tconst unsigned ur_index=PPU.CGADD;\n\tur_zoo_palette_ref(0x2122,Byte,0,ur_index);"),
    ("\tPPU.CGFLIP ^= 1;\n}", "\tPPU.CGFLIP ^= 1;\n\tur_zoo_palette_ref(0x2122,Byte,1,ur_index);\n}"),
])
# Native observer records actual data consumer before and after the switch case.
native_func=r'''
static void ur_zoo_palette_native(Ppu* ppu, uint8_t adr, uint8_t val, unsigned phase, unsigned index) {
  extern const char *g_last_recomp_func;
  if (snes_frame_counter<6150 || snes_frame_counter>6205) return;
  if (adr==0x22 && (index<104 || index>115)) return;
  uint32_t tag=0; int16_t line=-1;
  ppu_wlog_position(&tag,&line);
  fprintf(stderr,"UR_ZPAL_NATIVE frame=%d tag=%u line=%d h=%u v=%u func=%s port=%04X byte=%02X phase=%u index=%u next=%u flip=%u saved=%02X color=%04X forced=%u source=%u live=%u\n",
    snes_frame_counter,tag,(int)line,g_snes?(unsigned)g_snes->hPos:0u,
    g_snes?(unsigned)g_snes->vPos:0u,g_last_recomp_func?g_last_recomp_func:"?",
    0x2100u|adr,(unsigned)val,phase,index,(unsigned)ppu->cgramPointer,
    (unsigned)ppu->cgramSecondWrite,(unsigned)ppu->cgramBuffer,
    (unsigned)ppu->cgram[index],(unsigned)((ppu->inidisp>>7)&1),
    (unsigned)g_ppu_wlog_src,(unsigned)(ppu==raster_machine_ppu()));
}
'''
change(native/"ppu.c",[
    ("void ppu_write(Ppu* ppu, uint8_t adr, uint8_t val) {",
     native_func+"\nvoid ppu_write(Ppu* ppu, uint8_t adr, uint8_t val) {"),
    ("    case 0x21:\n      ppu->cgramPointer = val;",
     "    case 0x21:\n      ur_zoo_palette_native(ppu,adr,val,0,ppu->cgramPointer);\n      ppu->cgramPointer = val;"),
    ("      ppu->cgramSecondWrite = false;\n      break;\n    case 0x22:",
     "      ppu->cgramSecondWrite = false;\n      ur_zoo_palette_native(ppu,adr,val,1,ppu->cgramPointer);\n      break;\n    case 0x22: {\n      unsigned ur_index=ppu->cgramPointer;\n      ur_zoo_palette_native(ppu,adr,val,0,ur_index);"),
    ("      ppu->cgramSecondWrite = !ppu->cgramSecondWrite;\n      break;\n    case 0x23:",
     "      ppu->cgramSecondWrite = !ppu->cgramSecondWrite;\n      ur_zoo_palette_native(ppu,adr,val,1,ur_index);\n      break;\n    }\n    case 0x23:"),
])
change(native/"dma.c",[
    ("    debug_server_on_reg_write((uint16_t)(0x2100u + bAdr), val);\n    snes_writeBBus(dma->snes, bAdr, val);",
     r'''    if (bAdr==0x21 || bAdr==0x22) {
      extern int snes_frame_counter;
      if (snes_frame_counter>=6150 && snes_frame_counter<=6205) {
        fprintf(stderr,"UR_ZPAL_DMA frame=%d channel=%d src=%02X:%04X port=%04X byte=%02X source=%u\n",
          snes_frame_counter,channel,(unsigned)aBank,(unsigned)aAdr,0x2100u|bAdr,(unsigned)val,(unsigned)g_ppu_wlog_src);
      }
    }
    debug_server_on_reg_write((uint16_t)(0x2100u + bAdr), val);
    snes_writeBBus(dma->snes, bAdr, val);'''),
])
print("Bounded palette observation hooks applied to disposable sources.")
