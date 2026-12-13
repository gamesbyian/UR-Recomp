"""Isolate the missing absolute operand bus contribution at two verified WaitVBlank sites.
Experimental only: do not generalize to other opcodes or IO reads."""
import sys
from pathlib import Path

def once(s,a,b):
    if s.count(a)!=1: raise ValueError("source anchor drift: "+a)
    return s.replace(a,b,1)

def patch_native(s):
    start="RecompReturn WaitVBlank_FastRom_M1X0(CpuState *cpu) {"
    if s.count(start)!=1: raise ValueError("ambiguous WaitVBlank")
    i=s.index(start)
    j=s.index("\n}\n",i)+3
    body=s[i:j]
    for v,pc in ((1,"80FACD"),(2,"80FAD6")):
        anchor=f"uint8 _v{v} = cpu_read8_paced(cpu, cpu->DB, (uint16)(0x4212));"
        body=once(body,anchor,f"uint8 _v{v} = ur_hvbjoy_absolute(cpu, cpu->DB, 0x4212, 0x{pc}u);")
    helper=r'''
/* The original absolute addressing decoder loads the high operand byte into
 * OpenBus before a READ. HVBJOY drives only bits 7,6,0. AOT elides fetches;
 * treat only these source-verified absolute LDA sites, not all IO reads. */
static uint8 ur_hvbjoy_absolute(CpuState *cpu, uint8 bank, uint16 addr, unsigned site) {
    static int initialized, treatment;
    if (!initialized) {
        const char *e=getenv("UR_HVBJOY_OPERAND");
        treatment=e && e[0]=='1'; initialized=1;
    }
    unsigned io=(bank & 0x40)==0 && addr==0x4212;
    uint8 operand=(uint8)(addr>>8);
    uint8 before=cpu->open_bus;
    if (treatment && io) cpu->open_bus=operand;
    uint8 driven=cpu_read8_paced(cpu,bank,addr);
    uint8 result=driven;
    if (treatment && io) {
        result=(uint8)((driven & 0xc1) | (operand & 0x3e));
        cpu->open_bus=result;
    }
    extern int snes_frame_counter;
    if (snes_frame_counter>=6170 && snes_frame_counter<=6245)
        fprintf(stderr,"HVBJOY_NATIVE f=%d site=%06X bank=%02X before=%02X operand=%02X raw=%02X value=%02X treatment=%d io=%u\n",
                snes_frame_counter,site,bank,before,operand,driven,result,treatment,io);
    return result;
}
'''
    return s[:i]+helper+body+s[j:]

def patch_original(s):
    a="return (REGISTER_4212() | (OpenBus & 0x3e));"
    b=r'''{
                uint8 driven=REGISTER_4212(), bus=OpenBus;
                uint8 value=driven | (bus & 0x3e);
                unsigned f=IPPU.TotalEmulatedFrames;
                if (f>=6170 && f<=6245)
                    fprintf(stderr,"HVBJOY_ORIGINAL f=%u pc_hint=%02X%04X bus=%02X raw=%02X value=%02X line=%u cycle=%d\n",
                            f,(unsigned)Registers.PB,(unsigned)Registers.PCw,(unsigned)bus,(unsigned)driven,(unsigned)value,(unsigned)CPU.V_Counter,(int)CPU.Cycles);
                return value;
            }'''
    return once(s,a,b)

def selftest():
    fixture="RecompReturn WaitVBlank_FastRom_M1X0(CpuState *cpu) {\nuint8 _v1 = cpu_read8_paced(cpu, cpu->DB, (uint16)(0x4212));\nuint8 _v2 = cpu_read8_paced(cpu, cpu->DB, (uint16)(0x4212));\n}\n"
    assert patch_native(fixture).count(" = ur_hvbjoy_absolute(")==2
    for bad in (fixture.replace("0x4212","0x4213"),fixture+fixture):
        try: patch_native(bad)
        except ValueError: pass
        else: raise AssertionError("source drift accepted")
    for raw in range(256):
        for operand in range(256):
            result=(raw & 0xc1)|(operand & 0x3e)
            assert result & 0xc1 == raw & 0xc1
            assert result & 0x3e == operand & 0x3e
    print("HVBJOY two exact anchors; 65536 driven/undriven-bit controls; two transform negatives")

if __name__=="__main__":
    selftest()
    if sys.argv[1:]!=["selftest"]:
        n,o,pr=map(Path,sys.argv[1:])
        if o.read_bytes()!=pr.read_bytes(): raise ValueError("original PPU source closure differs")
        nn=patch_native(n.read_text()); oo=patch_original(o.read_text())
        n.write_text(nn); o.write_text(oo)
