#!/usr/bin/env python3
"""Actual joy-register returns with executed reference PC and decoded AOT caller.
This diagnostic never performs an additional guest read or changes guest cycles.
Zero context is explicitly unbound, never counted as an instruction match.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from collections import Counter
from itertools import groupby
from input_returns import patch_original, patch_native, once

FETCH = "\t\t\tRegisters.PCw++;\n\t\t\t(*Opcodes[Op].S9xOpcode)();"
HEADER = "static inline void S9xReschedule (void);\n"
GEN_OLD = "        return [ln for ln in h(op) if ln]"
GEN_NEW = '''        lines = [ln for ln in h(op) if ln]
        if isinstance(_CURRENT_SOURCE_PC24, int) and (_CURRENT_SOURCE_PC24 >> 16) in (0x00, 0x80) and isinstance(op, Read):
            if len(lines) == 1 and any(" = " + f + "(cpu, " in lines[0] for f in ("cpu_read8", "cpu_read16")) and lines[0].endswith(");"):
                return [lines[0] + f" /* UR_INPUT_SITE:{_CURRENT_SOURCE_PC24:06X} */"]
        return lines'''
SITE = re.compile(r" /\* UR_INPUT_SITE:([0-9A-F]{6}) \*/$")
READ = re.compile(r" = (cpu_read(8|16)(_paced)?)\(cpu, ")

def pinned(path, sha):
    b=path.read_bytes()
    actual=hashlib.sha1(f"blob {len(b)}\0".encode()+b).hexdigest()
    if actual!=sha:
        raise ValueError("source blob drift: "+str(path))
    return b.decode()

def patch_exec(s):
    for anchor in ("Op = CPU.PCBase[Registers.PCw];", "Op = S9xGetByte(Registers.PBPC);"):
        if s.count(anchor)!=1:
            raise ValueError("reference fetch path drift")
    s=once(s,HEADER,HEADER+"unsigned ur_input_pc, ur_input_opcode;\n")
    return once(s,FETCH,
        "\t\t\tur_input_pc=((unsigned)Registers.PB<<16)|Registers.PCw;\n"
        "\t\t\tur_input_opcode=Op;\n"+FETCH+"\n\t\t\tur_input_pc=ur_input_opcode=0;")

def transform(s):
    clean=[]; wrapped=[]; counts=Counter()
    for line in s.splitlines(keepends=True):
        bare=line.rstrip("\n")
        m=SITE.search(bare)
        if not m:
            if "UR_INPUT_SITE:" in line: raise ValueError("malformed marker")
            clean.append(line); wrapped.append(line); continue
        pc=m.group(1)
        if pc[:2] not in ("00","80"): raise ValueError("outside selected banks")
        bare=bare[:m.start()]
        matches=list(READ.finditer(bare))
        if len(matches)!=1 or not bare.endswith(");"): raise ValueError("selected helper drift")
        helper,width=matches[0].group(1,2)
        wrapper=helper.replace("cpu_read","ur_input_read")
        indent=bare[:len(bare)-len(bare.lstrip())]
        decl=f"{indent}extern uint{width} {wrapper}(CpuState *, uint8, uint16, unsigned);\n"
        actual=bare.replace(" = "+helper+"(cpu, "," = "+wrapper+"(cpu, ",1)[:-2]+f", 0x{pc}u);"
        clean.append(bare+"\n"); wrapped.extend([decl,actual+"\n"]); counts[pc]+=1
    return "".join(clean),"".join(wrapped),counts

def stage_reference(root):
    e=root/"cpuexec.cpp"; p=root/"ppu.cpp"
    a=patch_exec(pinned(e,"ae00a5f3ad1e3c0edc97f5a65356b86459e8c4e0"))
    b=patch_original(p.read_text())
    e.write_text(a); p.write_text(b)

def stage_generator(root):
    p=root/"snesrecomp/recompiler/v2/codegen.py"
    p.write_text(once(pinned(p,"e9e2b0f816f40d79d816f7189980f6f40d123c46"),GEN_OLD,GEN_NEW))

def stage_generated(root):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
    from baldosa_io_access_clock_order_patch import verify_generated
    files=sorted((root/"src/gen").glob("bank*_v2.c"))
    counts=Counter(); total=0; staged=[]
    for f in files:
        baseline=subprocess.run(["git","-C",str(root),"show","HEAD:"+f.relative_to(root).as_posix()],
                                check=True,capture_output=True,text=True).stdout
        clean,wrapped,sites=transform(f.read_text())
        total+=verify_generated(baseline,clean)
        counts.update(sites)
        if sites: staged.append((f,wrapped))
    if len(files)!=89 or total!=15484:
        raise ValueError(f"RF017 drift: {len(files)} files, {total} charges")
    print(f"verified {len(files)} generated files: {total} in-order charge statements, every block total unchanged",flush=True)
    if not counts: raise ValueError("no selected decoded AOT sites")
    for f,wrapped in staged:f.write_text(wrapped)
    print(json.dumps({"decoded_sites":sum(counts.values()),"unique_pcs":len(counts),"files":len(staged),"executed":False}),flush=True)

def native_wrappers():
    out=["\n/* Diagnostic context only. Save and restore around precisely one actual helper. */\nunsigned ur_input_pc, ur_input_width;\n"]
    for width in (8,16):
        for suffix in ("","_paced"):
            out.append(f"""uint{width} ur_input_read{width}{suffix}(CpuState *cpu, uint8 bank, uint16 addr, unsigned pc) {{
    unsigned previous_pc=ur_input_pc, previous_width=ur_input_width;
    ur_input_pc=pc; ur_input_width={width};
    uint{width} value=cpu_read{width}{suffix}(cpu,bank,addr);
    ur_input_pc=previous_pc; ur_input_width=previous_width;
    return value;
}}
""")
    return "".join(out)

def stage_native(root):
    p=root/"snesrecomp/runner/src/snes/snes.c"
    c=root/"snesrecomp/runner/src/cpu_state.c"
    s=c.read_text()
    if "ur_input_read" in s: raise ValueError("already instrumented")
    for width in (8,16):
        for suffix in ("","_paced"):
            if f"cpu_read{width}{suffix}(" not in s: raise ValueError("native helper missing")
    a=patch_native(p.read_text())
    p.write_text(a); c.write_text(s+native_wrappers())

def parse(s, native):
    if "QA01JOY_TRUNCATED" in s: raise ValueError("truncated register trace")
    rows=[]
    for line in s.splitlines():
        if "QA01JOY seq=" not in line: continue
        data=dict(x.split("=",1) for x in line[line.index("QA01JOY seq="):].split()[1:])
        if int(data["seq"])!=len(rows)+1: raise ValueError("invalid sequence")
        fields={"seq","f","reg","value","v","h","pc"}
        fields |= {"master","beam","pb","width"} if native else {"opcode"}
        if set(data)!=fields: raise ValueError("missing or unknown context")
        if int(data["reg"],16) not in (0x4016,0x4017,*range(0x4218,0x4220)): raise ValueError("invalid register")
        if rows and int(data["f"])<int(rows[-1]["f"]): raise ValueError("frame regression")
        if native and int(data["width"]) not in (0,8,16): raise ValueError("invalid width")
        if native and (int(data["pc"],16)==0)!=(int(data["width"])==0): raise ValueError("invalid context binding")
        rows.append(data)
    if not rows: raise ValueError("no real register returns")
    return rows

def review(root):
    a=parse((root/"reference.log").read_text(errors="replace"),False)
    b=parse((root/"native.log").read_text(errors="replace"),True)
    groups=lambda rows:[(f,list(g)) for f,g in groupby(rows,key=lambda x:x["f"])]
    ag,bg=groups(a),groups(b)
    key=lambda x:(x["reg"],x["value"])
    payload=lambda g:[key(r) for r in g]
    matched=[]; mismatch=[]; unbound=0; exact_pc=0; mirrored_pc=0; pc_pairs=Counter()
    for (fa,x),(fb,y) in zip(ag,bg):
        if payload(x)!=payload(y):
            mismatch.append({"original":x,"native":y}); continue
        matched.append((fa,fb))
        for o,n in zip(x,y):
            if int(o["pc"],16)==0 or int(n["pc"],16)==0:
                unbound+=1; continue
            exact_pc+=o["pc"]==n["pc"]
            mirrored_pc+=(o["pc"]!=n["pc"] and o["pc"][:2] in ("00","80") and n["pc"][:2] in ("00","80") and o["pc"][2:]==n["pc"][2:])
            pc_pairs[(o["reg"],o["pc"],o["opcode"],n["pc"],n["width"])]+=1
    result={"original_rows":len(a),"native_rows":len(b),"original_groups":len(ag),"native_groups":len(bg),
            "equal_ordered_group_payloads":len(matched),"unequal_group_payloads":len(mismatch),
            "first_unequal_group":mismatch[0] if mismatch else None,
            "paired_group_frame_offsets":dict(Counter(str(int(y)-int(x)) for x,y in matched)),
            "unbound_pairs":unbound,"exact_raw_pc_pairs":exact_pc,"separately_reported_00_80_mirror_pairs":mirrored_pc,
            "pc_pairs":[{"reg":k[0],"original_fetched_pc":k[1],"opcode":k[2],"native_decoded_aot_pc":k[3],"native_width":k[4],"count":v} for k,v in sorted(pc_pairs.items())],
            "native_pc_kind":"decoded executed AOT read context, not literal opcode fetch",
            "absolute_clock_equivalence":False,"instruction_phase_equivalence":False,"course_credit":0}
    print(json.dumps(result,indent=2))

def selftest():
    s=HEADER+"Op = CPU.PCBase[Registers.PCw];\nOp = S9xGetByte(Registers.PBPC);\n"+FETCH
    assert patch_exec(s).count("(*Opcodes[Op].S9xOpcode)();")==1
    row="    val = cpu_read16_paced(cpu, bank, addr); /* UR_INPUT_SITE:8080A0 */\n"
    c,w,k=transform(row)
    assert c=="    val = cpu_read16_paced(cpu, bank, addr);\n"
    assert "ur_input_read16_paced(cpu, bank, addr, 0x8080A0u);" in w and k["8080A0"]==1
    for width in (8,16):
        for suf in ("","_paced"):
            assert native_wrappers().count(f"value=cpu_read{width}{suf}(cpu,bank,addr);")==1
    a="QA01JOY seq=1 f=1020 reg=4218 value=01 v=242 h=238 pc=8080A0 opcode=AD"
    b="QA01JOY seq=1 f=1021 reg=4218 value=01 v=241 h=1168 master=1000 beam=900 pb=80 pc=8080A0 width=16"
    assert parse(a,False)[0]["pc"]==parse(b,True)[0]["pc"]
    for fn,val in ((transform,row.replace("8080A0","8180A0")),(transform,row.replace(" */","")),(lambda x:parse(x,True),b.replace("width=16","width=0")),(lambda x:parse(x,False),a+"\n"+a),(lambda x:parse(x,False),a+"\nQA01JOY_TRUNCATED")):
        try:fn(val)
        except ValueError:pass
        else:raise AssertionError("invalid witness accepted")
    print("input instruction staging and negative controls PASS")

if __name__=="__main__":
    op=sys.argv[1]
    if op=="selftest":selftest()
    else:
        {"reference":stage_reference,"generator":stage_generator,"verify-wrap":stage_generated,
         "native":stage_native,"review":review}[op](Path(sys.argv[2]))
