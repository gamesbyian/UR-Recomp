#!/usr/bin/env python3
"""Diagnostic-only actual consumed operand witness; no guest extra read or retiming."""
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import subprocess

PCS = (0x8282F0,)
PINS = {
    "cpuexec.cpp": "ae00a5f3ad1e3c0edc97f5a65356b86459e8c4e0",
    "cpumacro.h": "e2bf7a3724f0ef73a369e47697108c17682b408a",
    "codegen.py": "e9e2b0f816f40d79d816f7189980f6f40d123c46",
}
FETCH = "\t\t\tRegisters.PCw++;\n\t\t\t(*Opcodes[Op].S9xOpcode)();"
HEADER = "static inline void S9xReschedule (void);\n"
ORIGINAL = r'''
#include <stdlib.h>
#include <stdio.h>
unsigned ur_sound_pc;
static unsigned ur_sound_f, ur_sound_v, ur_sound_h, ur_sound_opcode;
static bool ur_sound_enabled;
static bool ur_sound_checked;
static unsigned ur_sound_count, ur_sound_other, ur_sound_dispatches;
static void ur_sound_begin(unsigned opcode) {
    if (!ur_sound_checked) {
        const char *opt = getenv("UR_QA01_SOUND_CONSUMED");
        ur_sound_enabled = opt && opt[0]=='1' && !opt[1];
        ur_sound_checked = true;
        if (ur_sound_enabled) fprintf(stderr,"UR_SOUND_ORIGINAL_ACTIVE full_replay=1\n");
    }
    if (!ur_sound_enabled) return;
    const unsigned frame = (unsigned)ICPU.Frame;
    const unsigned pc = ((unsigned)Registers.PB << 16) | Registers.PCw;
    /* LoROM fast/slow mirror: preserve actual fetched PB, never relabel it. */
    if (pc!=0x8282f0u && pc!=0x0282f0u) return;
    if (++ur_sound_dispatches<=64) fprintf(stderr,"UR_SOUND_ORIGINAL_DISPATCH seq=%u pc=%06X opcode=%02X frame=%u v=%u h=%d\n",ur_sound_dispatches,pc,opcode,frame,(unsigned)CPU.V_Counter,(int)CPU.Cycles);
    ur_sound_pc=pc; ur_sound_opcode=opcode;
    ur_sound_f=frame; ur_sound_v=(unsigned)CPU.V_Counter; ur_sound_h=(unsigned)CPU.Cycles;
}
void ur_sound_operand(unsigned addr,unsigned value,unsigned width) {
    if (!ur_sound_pc) return;
    /* Retain every target return; only non-target samples are bounded. */
    if (addr!=0x11c774u && ++ur_sound_other>128) return;
    if (++ur_sound_count>32768) {
        if (ur_sound_count==32769) fprintf(stderr,"UR_SOUND_ORIGINAL_TRUNCATED\n");
        return;
    }
    fprintf(stderr,"UR_SOUND_ORIGINAL seq=%u pc=%06X opcode=%02X frame=%u v=%u h=%u postframe=%u postv=%u posth=%d addr=%06X width=%u value=%04X A=%04X Y=%04X D=%04X dp=%02X%02X%02X\n",
        ur_sound_count,ur_sound_pc,ur_sound_opcode,ur_sound_f,ur_sound_v,ur_sound_h,
        (unsigned)ICPU.Frame,(unsigned)CPU.V_Counter,(int)CPU.Cycles,addr,width,value,
        (unsigned)Registers.A.W,(unsigned)Registers.Y.W,(unsigned)Registers.D.W,
        (unsigned)Memory.RAM[0x65],(unsigned)Memory.RAM[0x64],(unsigned)Memory.RAM[0x63]);
}
'''
NATIVE = r'''
/* UR_SOUND_CONSUMED: same original read, actual returned value, decoded AOT PC.
 * No extra guest bus read. Frame and master count are native-local only. */
#include <stdio.h>
#include <stdlib.h>
static void ur_sound_native(CpuState *cpu,unsigned bank,unsigned addr,unsigned pc,
                            unsigned width,unsigned value,unsigned long long before) {
    extern int snes_frame_counter;
    static int enabled=-1;
    static unsigned count, other;
    if(enabled<0) { const char *v=getenv("UR_QA01_SOUND_CONSUMED"); enabled=v&&v[0]=='1'&&!v[1]; if(enabled) fprintf(stderr,"UR_SOUND_NATIVE_ACTIVE first_decoded_site=%06X full_replay=1\n",pc); }
    const int frame=snes_frame_counter;
    if(!enabled) return;
    const unsigned full=(bank<<16)|addr;
    if(full!=0x11c774u && ++other>128) return;
    if(++count>32768) {
        if(count==32769) fprintf(stderr,"UR_SOUND_NATIVE_TRUNCATED\n");
        return;
    }
    fprintf(stderr,"UR_SOUND_NATIVE seq=%u pc=%06X frame=%d master_before=%llu master_after=%llu addr=%06X width=%u value=%04X A=%04X Y=%04X D=%04X dp=%02X%02X%02X\n",
        count,pc,frame,before,(unsigned long long)cpu->master_cycles,full,width,value,
        (unsigned)cpu->A,(unsigned)cpu->Y,(unsigned)cpu->D,
        (unsigned)cpu->ram[0x65],(unsigned)cpu->ram[0x64],(unsigned)cpu->ram[0x63]);
}
uint8 ur_sound_read8(CpuState *cpu,uint8 bank,uint16 addr,unsigned pc) {
    const unsigned long long before=cpu->master_cycles;
    const uint8 value=cpu_read8(cpu,bank,addr);
    ur_sound_native(cpu,bank,addr,pc,8,value,before);
    return value;
}
uint16 ur_sound_read16(CpuState *cpu,uint8 bank,uint16 addr,unsigned pc) {
    const unsigned long long before=cpu->master_cycles;
    const uint16 value=cpu_read16(cpu,bank,addr);
    ur_sound_native(cpu,bank,addr,pc,16,value,before);
    return value;
}
'''
GEN = '''        lines = [ln for ln in h(op) if ln]
        if _CURRENT_SOURCE_PC24 == 0x8282F0 and isinstance(op, Read):
            fn = widths.read_fn(op.width)
            if fn not in ("cpu_read8", "cpu_read16") or len(lines) != 1:
                raise ValueError("unexpected selected Read emission")
            line = lines[0]
            if line.count(" = " + fn + "(cpu, ") != 1 or not line.endswith(");"):
                raise ValueError("selected Read expression drift")
            # Leave actual helper spelling intact until after bus pacing and
            # static clock accounting. A comment cannot consume a guest cycle.
            return [line + f" /* UR_SOUND_SITE:{_CURRENT_SOURCE_PC24:06X} */"]
        return lines'''
SITE = re.compile(r" /\* UR_SOUND_SITE:([0-9A-F]{6}) \*/$")
READ = re.compile(r" = (cpu_read(8|16)(_paced)?)\(cpu, ")

def transform_generated(source):
    counts={f"{pc:06X}":0 for pc in PCS}
    clean=[]; wrapped=[]
    for line in source.splitlines(keepends=True):
        plain=line.rstrip("\n")
        m=SITE.search(plain)
        if not m:
            if "UR_SOUND_SITE:" in line:
                raise ValueError("malformed source marker")
            clean.append(line); wrapped.append(line); continue
        pc=m.group(1)
        if pc not in counts:
            raise ValueError("unexpected source PC "+pc)
        bare=plain[:m.start()]
        matches=list(READ.finditer(bare))
        if len(matches)!=1 or not bare.endswith(");"):
            raise ValueError("selected emitted read drift")
        helper=matches[0].group(1)
        width=matches[0].group(2)
        wrapper=helper.replace("cpu_read","ur_sound_read")
        typ="uint"+width
        indent=bare[:len(bare)-len(bare.lstrip())]
        decl=f"{indent}extern {typ} {wrapper}(CpuState *, uint8, uint16, unsigned);\n"
        actual=bare.replace(" = "+helper+"(cpu, ", " = "+wrapper+"(cpu, ",1)
        actual=actual[:-2]+f", 0x{pc}u);"
        clean.append(bare+"\n")
        wrapped.extend([decl,actual+"\n"])
        counts[pc]+=1
    return "".join(clean),"".join(wrapped),counts

def verify_and_wrap(root):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
    from baldosa_io_access_clock_order_patch import verify_generated
    files=sorted((root/"src/gen").glob("bank*_v2.c"))
    counts={f"{pc:06X}":0 for pc in PCS}
    total=0; staged=[]
    for f in files:
        original=subprocess.run(["git","-C",str(root),"show","HEAD:"+f.relative_to(root).as_posix()],
                                check=True,capture_output=True,text=True).stdout
        clean,wrapped,sites=transform_generated(f.read_text())
        total+=verify_generated(original,clean)
        for pc,n in sites.items():counts[pc]+=n
        staged.append((f,wrapped))
    if len(files)!=89 or total!=15484:
        raise ValueError(f"RF017 generated source drift: {len(files)} files, {total} charges")
    print(f"verified {len(files)} generated files: {total} in-order charge statements, every block total unchanged",flush=True)
    print(json.dumps({"generated_read_sites":counts,"executed":False}),flush=True)
    if not counts["8282F0"]:
        raise ValueError("missing generated decoded target read: "+str(counts))
    for f,wrapped in staged:f.write_text(wrapped)

def once(src, old, new):
    if src.count(old) != 1:
        raise ValueError("pinned anchor drift: " + old[:80])
    return src.replace(old,new,1)

def read_pin(path):
    raw=path.read_bytes()
    digest=hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()
    if digest != PINS[path.name]:
        raise ValueError("source blob drift: "+str(path))
    return raw.decode()

def patch_exec(s):
    if "ur_sound_begin" in s:
        raise ValueError("already staged")
    for anchor in ("Op = CPU.PCBase[Registers.PCw];","Op = S9xGetByte(Registers.PBPC);"):
        if s.count(anchor)!=1:
            raise ValueError("original fetch path drift")
    return once(once(s,HEADER,HEADER+ORIGINAL),FETCH,
        "\t\t\tur_sound_begin(Op);\n"+FETCH+"\n\t\t\tur_sound_pc=0;")

def patch_macro(s):
    s=once(s,"#define _CPUMACRO_H_\n","#define _CPUMACRO_H_\nextern unsigned ur_sound_pc;\nvoid ur_sound_operand(unsigned,unsigned,unsigned);\n")
    # Preserve original macro operand helper and exact one address evaluation.
    for width,func in ((8,"OpenBus = S9xGetByte(ADDR(READ))"),(16,"S9xGetWord(ADDR(READ), WRAP)")):
        old=f"uint{width}\tval = {func};"
        new=f"uint32 ur_addr = ADDR(READ); \\\n\tuint{width}\tval = {func.replace('ADDR(READ)','ur_addr')}; \\\n\tif (ur_sound_pc) ur_sound_operand(ur_addr,val,{width});"
        if s.count(old)!=2:
            raise ValueError("original rOP macro drift")
        s=s.replace(old,new)
    return s

def patch_gen(s):
    if "ur_sound_read" in s:
        raise ValueError("already staged")
    return once(s,"        return [ln for ln in h(op) if ln]",GEN)

def stage_original(root):
    e=root/"cpuexec.cpp"; m=root/"cpumacro.h"
    a,b=patch_exec(read_pin(e)),patch_macro(read_pin(m))
    e.write_text(a);m.write_text(b)

def stage_generator(root):
    g=root/"snesrecomp/recompiler/v2/codegen.py"
    g.write_text(patch_gen(read_pin(g)))

def stage_native(root):
    c=root/"snesrecomp/runner/src/cpu_state.c"
    s=c.read_text()
    if "ur_sound_read8" in s or s.count("uint8 cpu_read8(CpuState *cpu, uint8 bank, uint16 addr) {")!=1 or s.count("uint16 cpu_read16(CpuState *cpu, uint8 bank, uint16 addr) {")!=1:
        raise ValueError("native actual read helpers drift")
    # Validate decoded source markers are present in actual generated code.
    counts={f"{pc:06X}":0 for pc in PCS}
    for f in sorted((root/"src/gen").glob("bank*_v2.c")):
        for line in f.read_text().splitlines():
            match=re.search(r" = ur_sound_read(?:8|16)(?:_paced)?\(cpu, .*0x([0-9A-F]{6})u\);$",line.strip())
            if match:
                counts[match[1]]+=1
    if not counts["8282F0"]:
        raise ValueError("missing generated decoded target read: "+str(counts))
    paced=NATIVE[NATIVE.index("uint8 ur_sound_read8("):].replace("ur_sound_read8(","ur_sound_read8_paced(").replace("ur_sound_read16(","ur_sound_read16_paced(").replace("value=cpu_read8(","value=cpu_read8_paced(").replace("value=cpu_read16(","value=cpu_read16_paced(")
    c.write_text(s+"\n"+NATIVE+"\n"+paced)
    print(json.dumps({"generated_read_sites":counts,"executed":False}))

def review(root):
    result={}
    for side,name in (("ORIGINAL","reference.log"),("NATIVE","native.log")):
        s=(root/name).read_text(errors="replace")
        if "UR_SOUND_"+side+"_TRUNCATED" in s:
            raise ValueError("operand trace truncated")
        rows=[]
        for l in s.splitlines():
            if l.startswith("UR_SOUND_"+side+" "):
                rows.append(dict(x.split("=",1) for x in l.split()[1:]))
        seq=[int(r["seq"]) for r in rows]
        if seq!=list(range(1,len(rows)+1)):
            raise ValueError("missing or duplicate operand records")
        allowed_pc = {"8282F0", "0282F0"} if side == "ORIGINAL" else {"8282F0"}
        targets=[r for r in rows if r["pc"] in allowed_pc and r["addr"]=="11C774"]
        if not targets:
            observed = [(r.get("pc"),r.get("addr"),r.get("frame")) for r in rows[:16]]
            dispatches = sum(l.startswith("UR_SOUND_ORIGINAL_DISPATCH ") for l in s.splitlines())
            raise ValueError(f"missing executed physical 11C774 operand: {side}, records={len(rows)}, activation={'UR_SOUND_'+side+'_ACTIVE' in s}, original_dispatch_samples={dispatches}, observed={observed}")
        for r in targets:
            width=int(r["width"]); value=int(r["value"],16)
            if width not in (8,16) or not 0<=value<(1<<width):
                raise ValueError("invalid consumed operand width/value: "+side)
            if side=="NATIVE" and int(r["master_after"])<int(r["master_before"]):
                raise ValueError("native clock regressed")
        result[side]={"records":len(rows),"physical_11C774":targets,"first_actual_consumption":targets[0]}
    result.update({"absolute_clock_equivalence":False,"native_pc_kind":"executed decoded AOT operand, not hardware opcode fetch","poll_02809A":"not tested: independent non-AOT target","course_credit":0})
    print(json.dumps(result,indent=2))

def selftest():
    s=HEADER+"Op = CPU.PCBase[Registers.PCw];\nOp = S9xGetByte(Registers.PBPC);\n"+FETCH
    a=patch_exec(s)
    assert a.count("(*Opcodes[Op].S9xOpcode)();")==1
    assert "frame>=1017" not in a and "frame>=1017" not in NATIVE
    assert "pc!=0x0282f0u" in a
    assert "addr!=0x11c774u && ++ur_sound_other>128" in a
    assert "full!=0x11c774u && ++other>128" in NATIVE
    assert "ur_sound_begin(Op);\n"+FETCH+"\n\t\t\tur_sound_pc=0;" in a
    m="#define _CPUMACRO_H_\n"+("uint8\tval = OpenBus = S9xGetByte(ADDR(READ)); \\\n"+"uint16\tval = S9xGetWord(ADDR(READ), WRAP); \\\n")*2
    out=patch_macro(m)
    assert out.count("ADDR(READ)")==4 and out.count("ur_sound_operand(ur_addr,val,")==4
    assert out.count("S9xGetByte(ur_addr)")==2 and out.count("S9xGetWord(ur_addr, WRAP)")==2
    g="        return [ln for ln in h(op) if ln]"
    assert "UR_SOUND_SITE:" in patch_gen(g)
    row="    val = cpu_read8_paced(cpu, bank, addr); /* UR_SOUND_SITE:8282F0 */\n"
    clean,wrapped,sites=transform_generated(row)
    assert clean=="    val = cpu_read8_paced(cpu, bank, addr);\n"
    assert "val = ur_sound_read8_paced(cpu, bank, addr, 0x8282F0u);" in wrapped
    assert sites["8282F0"]==1 and sum(sites.values())==1
    for bad in (row.replace("8282F0","FFFFFF"),row.replace("cpu_read8_paced","cpu_write8_paced"),row.replace(" */","")):
        try:transform_generated(bad)
        except ValueError:pass
        else:raise AssertionError("marker drift accepted")
    for fn,val in ((patch_exec,s.replace(FETCH,"")), (patch_macro,m+m), (patch_gen,g+g)):
        try:fn(val)
        except ValueError:pass
        else:raise AssertionError("drift accepted")
    assert NATIVE.count("value=cpu_read8(cpu,bank,addr);")==1
    assert NATIVE.count("value=cpu_read16(cpu,bank,addr);")==1
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        common=" seq=1 pc=8282F0 addr=11C774 width=8 value=0034"
        (root/"reference.log").write_text("UR_SOUND_ORIGINAL"+common+"\n")
        native="UR_SOUND_NATIVE"+common+" master_before=10 master_after=18\n"
        (root/"native.log").write_text(native)
        review(root)
        (root/"reference.log").write_text("UR_SOUND_ORIGINAL"+common.replace("8282F0","0282F0")+"\n")
        review(root)
        for bad in (native.replace("11C774","11C775"), native.replace("0034","0134"), native.replace("master_after=18","master_after=9"),native+native):
            (root/"native.log").write_text(bad)
            try:review(root)
            except ValueError:pass
            else:raise AssertionError("invalid actual operand evidence accepted")
    print("operand staging positive and negative structural controls passed")

if __name__=="__main__":
    op=sys.argv[1]
    if op=="selftest":selftest()
    elif op=="original":stage_original(Path(sys.argv[2]))
    elif op=="generator":stage_generator(Path(sys.argv[2]))
    elif op=="verify-wrap":verify_and_wrap(Path(sys.argv[2]))
    elif op=="native":stage_native(Path(sys.argv[2]))
    elif op=="review":review(Path(sys.argv[2]))
    else:raise ValueError("unknown operation")
