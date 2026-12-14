"""Disposable original/native physical SRAM-offset trace. Never changes guest bytes or clocks."""
import argparse,hashlib
from pathlib import Path

def once(s,a,b):
    if s.count(a)!=1: raise ValueError("source anchor drift: "+a[:160])
    return s.replace(a,b,1)

def blob(s):
    b=s.encode()
    return hashlib.sha1(f"blob {len(b)}\0".encode()+b).hexdigest()

def original_getset(s):
    if blob(s)!="ec55ea91306418353782d073089de96f32bb6282": raise ValueError("original getset pin")
    s=once(s,"extern uint8\tOpenBus;","extern uint8\tOpenBus;\nextern void ur_sram_original_note(char, uint32, unsigned, unsigned);")
    def section(start,end,old,new):
        nonlocal s
        i=s.index(start); j=s.index(end,i)
        t=s[i:j]; a=t.index("case CMemory::MAP_LOROM_SRAM:"); b=t.index("case CMemory::MAP_LOROM_SRAM_B:",a)
        t=t[:a]+once(t[a:b],old,new)+t[b:]
        s=s[:i]+t+s[j:]
    section("inline uint8 S9xGetByte","inline uint16 S9xGetWord","\t\t\taddCyclesInMemoryAccess;","\t\t\tur_sram_original_note('R', Address, 1, byte);\n\t\t\taddCyclesInMemoryAccess;")
    section("inline uint16 S9xGetWord","inline void S9xSetByte","\t\t\taddCyclesInMemoryAccess_x2;","\t\t\tur_sram_original_note('R', Address, 2, word);\n\t\t\taddCyclesInMemoryAccess_x2;")
    section("inline void S9xSetByte","inline void S9xSetWord","\t\t\t\tCPU.SRAMModified = TRUE;","\t\t\t\tur_sram_original_note('W', Address, 1, Byte);\n\t\t\t\tCPU.SRAMModified = TRUE;")
    # The next LoROM SRAM case is in the PC/base-pointer routine; isolate the actual setter.
    i=s.index("inline void S9xSetWord"); a=s.index("case CMemory::MAP_LOROM_SRAM:",i); b=s.index("case CMemory::MAP_LOROM_SRAM_B:",a)
    s=s[:a]+once(s[a:b],"\t\t\t\tCPU.SRAMModified = TRUE;","\t\t\t\tur_sram_original_note('W', Address, 2, Word);\n\t\t\t\tCPU.SRAMModified = TRUE;")+s[b:]
    return s

ORIGINAL=r'''
/* Log the byte actually transferred, not a second read of the guest. */
static unsigned ur_sram_pc, ur_sram_op, ur_sram_in_op;
void ur_sram_original_note(char op, uint32 address, unsigned width, unsigned value) {
    static const char *path = getenv("UR_ZOO_SRAM_TRACE_PATH");
    static FILE *f;
    static unsigned seq;
    if (!path || !*path) return;
    for (unsigned k=0;k<width;++k) {
        unsigned a=address+k;
        unsigned off=(((a&0xff0000u)>>1)|(a&0x7fffu)) & Memory.SRAMMask;
        if (off!=0x10b1u) continue;
        if (!f && !(f=fopen(path,"w"))) abort();
        if (++seq>16384u) abort();
        fprintf(f,"%u %c %06X %u %02X %u %06X %02X %u %u %d %u\n",
            seq,op,a,width,(value>>(8*k))&255u,(unsigned)ICPU.Frame,
            ur_sram_pc,ur_sram_op,ur_sram_in_op,(unsigned)CPU.V_Counter,
            (int)CPU.Cycles,(unsigned)CPU.InDMAorHDMA);
        fflush(f);
    }
}
'''
def original_exec(s):
    if "ur_sram_in_op" in s: raise ValueError("already staged")
    anchor="static inline void S9xReschedule (void);\n"
    fetch="\t\t\tRegisters.PCw++;\n\t\t\t(*Opcodes[Op].S9xOpcode)();"
    s=once(s,anchor,anchor+ORIGINAL)
    return once(s,fetch,"\t\t\tur_sram_pc=Registers.PBPC; ur_sram_op=Op; ur_sram_in_op=1;\n"+fetch+"\n\t\t\tur_sram_in_op=0;")

NATIVE=r'''
/* The last executed source marker is context, not proof of an AOT bus caller
 * if an asynchronous host helper accesses SRAM. Record the actual accessor. */
static unsigned ur_sram_pc, ur_sram_tier;
void ur_zoo_sram_mark(uint32_t pc, unsigned tier) {
    ur_sram_pc=pc; ur_sram_tier=tier;
}
static void ur_sram_native_note(CpuState *cpu, char op, unsigned bank,
                                unsigned addr, int off, unsigned width, unsigned value) {
    if (off!=0x10b1) return;
    static int initialized;
    static const char *path;
    static FILE *f;
    static unsigned seq;
    if (!initialized) { path=getenv("UR_ZOO_SRAM_TRACE_PATH"); initialized=1; }
    if (!path || !*path) return;
    if (!f && !(f=fopen(path,"w"))) abort();
    if (++seq>16384u) abort();
    extern int snes_frame_counter;
    fprintf(f,"%u %c %06X %u %02X %d %06X %u %llu\n",
        seq,op,(bank<<16)|addr,width,value&255u,snes_frame_counter,
        ur_sram_pc,ur_sram_tier,(unsigned long long)cpu->master_cycles);
    fflush(f);
}
'''
def native_bus(s):
    if "ur_sram_native_note" in s: raise ValueError("already staged")
    s=once(s,"static int cpu_sram_offset(uint8 bank, uint16 addr) {",NATIVE+"\nstatic int cpu_sram_offset(uint8 bank, uint16 addr) {")
    s=once(s,"if (sram >= 0) return cpu_latch_read8(cpu, g_sram[sram]);","if (sram >= 0) { uint8 v=g_sram[sram]; ur_sram_native_note(cpu,'R',bank,addr,sram,1,v); return cpu_latch_read8(cpu,v); }")
    s=once(s,"uint8 lo = g_sram[sram_lo];","uint8 lo = g_sram[sram_lo];\n        ur_sram_native_note(cpu,'R',bank,addr,sram_lo,2,lo);")
    s=once(s,"? g_sram[sram_hi]\n            : cpu_read8(cpu, bank, (uint16)(addr + 1));","? g_sram[sram_hi]\n            : cpu_read8(cpu, bank, (uint16)(addr + 1));\n        if (sram_hi >= 0) ur_sram_native_note(cpu,'R',bank,(uint16)(addr+1),sram_hi,2,hi);")
    s=once(s,"if (sram >= 0) { g_sram[sram] = v; return; }","if (sram >= 0) { g_sram[sram] = v; ur_sram_native_note(cpu,'W',bank,addr,sram,1,v); return; }")
    s=once(s,"g_sram[sram_lo] = (uint8)(v & 0xFF);","g_sram[sram_lo] = (uint8)(v & 0xFF);\n        ur_sram_native_note(cpu,'W',bank,addr,sram_lo,2,v);")
    s=once(s,"if (sram_hi >= 0) g_sram[sram_hi] = (uint8)(v >> 8);","if (sram_hi >= 0) { g_sram[sram_hi] = (uint8)(v >> 8); ur_sram_native_note(cpu,'W',bank,(uint16)(addr+1),sram_hi,2,v>>8); }")
    return s

def emitter(s):
    if "ur_zoo_sram_mark" in s: raise ValueError("already staged")
    decl="    src.append(f'  extern const char *g_last_recomp_func;')\n"
    s=once(s,decl,decl+'    src.append("  extern void ur_zoo_sram_mark(uint32_t, unsigned);")\n')
    a='            # Axis-2 step C dynamics: charge runtime-only modifiers (D.l != 0,\n'
    return once(s,a,'            lines.append(f"  ur_zoo_sram_mark(0x{di_insn.addr & 0xFFFFFF:06X}u, 1u);")\n'+a)

def bridge(s):
    if "ur_zoo_sram_mark" in s: raise ValueError("already staged")
    a="extern Snes *g_snes;\n"
    s=once(s,a,a+"extern void ur_zoo_sram_mark(uint32_t, unsigned);\n")
    a="        const uint8_t  op = bridge_bus_read(cpu, pc_before);\n"
    return once(s,a,a+"        ur_zoo_sram_mark(pc_before, 2u);\n")

def apply(path,fn):
    s=path.read_text()
    t=fn(s)
    assert t!=s
    try: fn(t)
    except ValueError: pass
    else: raise AssertionError("duplicate patch accepted")
    path.write_text(t)
    print(path.name,blob(s),blob(t))

def main():
    p=argparse.ArgumentParser();p.add_argument("stage",choices=("original","emitter","bus"));p.add_argument("root",type=Path);a=p.parse_args()
    if a.stage=="original":
        apply(a.root/"getset.h",original_getset)
        apply(a.root/"cpuexec.cpp",original_exec)
    elif a.stage=="emitter":
        apply(a.root/"snesrecomp/recompiler/v2/emit_function.py",emitter)
    else:
        apply(a.root/"snesrecomp/runner/src/cpu_state.c",native_bus)
        apply(a.root/"snesrecomp/runner/src/snes/interp_bridge.c",bridge)
if __name__=="__main__": main()
