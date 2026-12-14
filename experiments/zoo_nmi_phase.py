"""Use existing RF076/RF077/RF079 producers; compare actual phase-local operations.

Selected opcode markers do not claim literal native ROM fetches. A common
completed BIT/BPL/exit sequence after an actual interrupt return qualifies
that operation, not equality of interrupt entry clocks or whole course state.
"""
import hashlib
import json
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import qa01_rf079_original_post_bit_branch as ob
import qa01_rf079_native_real_bit_branch as nb
import qa01_rf076_executed_pc_vs_resume as nr
import qa01_rf076_original_opcode_fetch_report as orig_report
import qa01_rf077_same_archive_nmi_consumption as rt

def once(s,a,b):
    if s.count(a)!=1:
        raise ValueError("source anchor missing/ambiguous: "+a)
    return s.replace(a,b,1)

def patch_host(source):
    # Separate source-only receipt from raw stderr, which can be split by
    # the RF047 write(2) recorder even inside a single stdio call.
    anchor = '  fprintf(stderr, "script f=%u dump %s %s\\n", frame, tag, rc ? "partial" : "ok");'
    if "UR_QA01_DUMP_RECEIPT" in source:
        raise ValueError("duplicate host dump receipt patch")
    return once(source, anchor, anchor + r'''
  const char *receipt = getenv("UR_QA01_DUMP_RECEIPT");
  if (receipt && *receipt) {
    FILE *proof = fopen(receipt, "a");
    if (!proof) abort();
    int written = fprintf(proof, "script f=%u dump %s %s\n", frame, tag, rc ? "partial" : "ok");
    int closed = fclose(proof);
    if (written < 0 || closed != 0) abort();
  }''')


def stage_host(root):
    p=root/"snesrecomp/runner/src/desktop/host_main.c"
    p.write_text(patch_host(p.read_text()))


def stage_original(root):
    p=root/ob.SOURCE
    s=ob.patch(p.read_text())
    s=once(s,"((unsigned)ICPU.Frame != 1017u && (unsigned)ICPU.Frame != 1018u)",
           "((unsigned)ICPU.Frame < 1017u || (unsigned)ICPU.Frame > 1025u)")
    s=once(s,"32768u","131072u")
    s=once(s,"32769u","131073u")
    p.write_text(s)

def stage_native(root):
    b,c=root/nb.BEAM,root/nb.CPU
    beam,cpu=nb.patch(b.read_text(),c.read_text())
    beam=once(beam,"(snes_frame_counter==1017 || snes_frame_counter==1018)",
              "(snes_frame_counter>=1017 && snes_frame_counter<=1025)")
    b.write_text(beam);c.write_text(cpu)

def generated(old,new):
    files=sorted(old.glob("bank*_v2.c"))
    assert files and {x.name for x in files}=={x.name for x in new.glob("bank*_v2.c")}
    pattern=re.compile(r"^\s*(?:extern void ur_rf047_mark_executed_pc\(uint32_t, unsigned\);|ur_rf047_mark_executed_pc\(0x[0-9A-F]{6}u, 1u\);)\s*$")
    count=0
    for p in files:
        a=p.read_text().splitlines()
        b=(new/p.name).read_text().splitlines()
        filtered=[line for line in b if not pattern.fullmatch(line)]
        count+=len(b)-len(filtered)
        if filtered!=a:
            raise ValueError("nonobserver generated difference: "+p.name)
    assert count>0
    print("Exact generated C noninterference after removing observer calls/declarations:",count)

def require(ok,reason):
    if not ok: raise ValueError(reason)

def row(line,tag):
    require(line.startswith(tag),"mixed source row")
    return rt.fields(line,tag)

def original_operations(rows):
    # Only a full BIT then BPL after the real return. Initial BPL can
    # consume pre-NMI flags, and is retained separately by RF077.
    pairs=[]
    for a,b in zip(rows,rows[1:]):
        if a["before"]!="82D4EE" or b["before"]!="82D4F0": continue
        require(a["after"]=="82D4F0" and a["opcode"]=="24" and b["opcode"]=="10"
                and a["M"]==b["M"]=="1" and a["D"]==b["D"],
                "original BIT/BPL source mismatch")
        value=int(a["Nbyte"],16); n=int(b["N"])
        require(0<=value<=255 and n==int(bool(value&128)) and a["N"]==b["N"]
                and b["after"]==("82D4F2" if n else "82D4EE"),"original real branch disagrees")
        pairs.append(dict(value=value,n=n,landing=b["after"],D=a["D"],
                          source_seq=[int(a["seq"]),int(b["seq"])]))
    return pairs

def native_operations(rows):
    ops=[]
    for i,e in enumerate(rows):
        if e.get("stage")!="opcode" or e.get("guestPC")!="82D4EE": continue
        # Exact sequence must be AOT BIT, returned byte, AOT BPL, its real
        # N-input, then the next observed selected target (EE or F2).
        if i+4>=len(rows): continue
        read,bpl,flag,after=rows[i+1:i+5]
        require([x["stage"] for x in (read,bpl,flag,after)]==
                ["bit_real_return","opcode","bpl_actual_input","opcode"],
                "native BIT/BPL/next executed target sequence not contiguous")
        value=int(read["value"],16);n=int(flag["N"])
        require(e["tier"]==bpl["tier"]==after["tier"]=="aot" and
                read["guestPC"]=="82D4EE" and bpl["guestPC"]==flag["guestPC"]=="82D4F0"
                and flag["bitReadSeen"]=="1" and read["D"]==flag["D"] and
                int(read["addr"],16)==((int(read["D"],16)+0x57)&0xffff)
                and 0<=value<=255 and n==int(bool(value&128)) and
                after["guestPC"]==("82D4F2" if n else "82D4EE"),
                "native real returned operand/branch disagreement")
        ops.append(dict(value=value,n=n,landing=after["guestPC"],D=read["D"],
                        source_seq=[e["seq"],read["seq"],bpl["seq"],flag["seq"],after["seq"]]))
    return ops

def phase(o,n):
    # Both source-local phase intervals must contain a unique taken exit to F2.
    # Pair on complete semantic operation, not on a host timestamp.
    require(o and n,"complete post-return BIT/BPL pair absent")
    oe=[x for x in o if x["landing"]=="82D4F2"]
    ne=[x for x in n if x["landing"]=="82D4F2"]
    require(len(oe)==len(ne)==1,"unique observed wait-loop exit absent")
    def compare(a,b):
        return dict(original=a,native=b,operand_equal=a["value"]==b["value"],
                    branch_equal=a["landing"]==b["landing"],dp_equal=a["D"]==b["D"])
    return dict(first_complete_pair=compare(o[0],n[0]),actual_exit_pair=compare(oe[0],ne[0]),
                original_complete_operations=len(o),native_complete_operations=len(n),
                full_nmi_entry_phase_equal_proven=False)

def inspect(folder,out):
    original=(folder/"reference.log").read_text()
    raw_native=(folder/"native.log").read_text()
    native=(folder/"native-source.log").read_text()
    require(all(l.startswith(nr.TAG) for l in native.splitlines()),"mixed/non-source native sidecar")
    require("TRUNCATED" not in native and "QA01RF076ORIGPC_TRUNCATED" not in original
            and "QA01RF079ORIG_TRUNCATED" not in original
            and "QA01RF047NATIVE_TRUNCATED" not in raw_native,"trace overflow")
    original_fetch_report=orig_report.inspect(original)
    require(original_fetch_report['complete_nine_original_NMI_frames_observed'], 'original fetch census incomplete')
    nat=nr.parse(native)
    native_report=nr.inspect(native)
    local=rt.parse(original,native)
    orig_lines=original.splitlines()
    original_ops=[]
    for i,line in enumerate(orig_lines):
        if "QA01RF079ORIG " not in line: continue
        a=row(line,"QA01RF079ORIG ")
        require(int(a["seq"])==len(original_ops)+1 and a["phase"]=="after_real_guest_opcode",
                "original post-op ordinal or source phase")
        original_ops.append((i,a))
    require(original_ops,"original post-op trace missing")
    pushes=[i for i,l in enumerate(orig_lines) if l.startswith(rt.ORIG_NMI)]
    require(len(pushes)==9,"original NMI census changed")
    entries=[i for i,e in enumerate(nat) if e["stage"]=="entry"]
    returns=[i for i,e in enumerate(nat) if e["stage"]=="handler_return"]
    require(len(entries)==len(returns)==9,"native NMI census changed")
    pairs=[]
    for k,(push,entry,done) in enumerate(zip(pushes,entries,returns)):
        lim=pushes[k+1] if k+1<len(pushes) else len(orig_lines)
        nlim=entries[k+1] if k+1<len(entries) else len(nat)
        require(entry<done<nlim,"native NMI entry/return reorder")
        # Original architectural PC/PB pull (RF077 independently validates).
        pulls=[i for i in range(push+1,lim) if orig_lines[i].startswith(rt.ORIG_GET)]
        require(len(pulls)>=3,"original actual RTI getter missing")
        o=[a for i,a in original_ops if pulls[2]<i<lim]
        n=nat[done+1:nlim]
        # Native selected markers before first EE after handler return may
        # contain unrelated selected sites. Restrict to loop up to actual F2.
        end=next((i for i,x in enumerate(n) if x["stage"]=="opcode" and x["guestPC"]=="82D4F2"),None)
        require(end is not None,"native actual loop exit marker missing")
        o_end=next((i for i,x in enumerate(o) if x["before"]=="82D4F0" and x["after"]=="82D4F2"),None)
        require(o_end is not None,"original actual loop exit missing")
        pairs.append(dict(nmi_ordinal=k+1,original_entry_host_label=row(orig_lines[push],rt.ORIG_NMI)["f"],
                          native_entry_host_label=nat[entry]["f"],
                          **phase(original_operations(o[:o_end+1]),native_operations(n[:end+1]))))
    # Raw stderr is retained, never repaired. Sidecar is a separate source.
    side=set(native.splitlines())
    matched=sum(l in side for l in raw_native.splitlines())
    require(0<matched<=len(nat),"native sidecar does not match raw guest stderr")
    report=dict(original_post_ops=len(original_ops),native_events=len(nat),
                raw_native_exact_source_lines=matched,native_source_records_missing_as_complete_raw_lines=len(nat)-matched,
                original_local_rti=local,native_local_opcode=native_report,
                original_fetch_report=original_fetch_report,
                phase_pairs=pairs,accepted_USA_events=0)
    out.write_text(json.dumps(report,indent=2))
    print("Actual original/native local RTI and nine complete post-return wait-loop exit pairs; no event admission")

def selftest():
    anchor='  fprintf(stderr, "script f=%u dump %s %s\\n", frame, tag, rc ? "partial" : "ok");'
    patched=patch_host(anchor)
    assert patched.count(anchor)==1 and "UR_QA01_DUMP_RECEIPT" in patched
    for bad in ("",anchor+anchor,patched):
        try: patch_host(bad)
        except ValueError: pass
        else: raise AssertionError("invalid host source patch accepted")
    a=dict(value=0,n=0,landing="82D4EE",D="0000",source_seq=[1,2])
    b=dict(value=128,n=1,landing="82D4F2",D="0000",source_seq=[3,4])
    assert phase([a,b],[b])["actual_exit_pair"]["operand_equal"]
    assert not phase([a,b],[b])["first_complete_pair"]["operand_equal"]
    for o,n in (([a],[b]),([b,b],[b]),([],[b])):
        try: phase(o,n)
        except ValueError: pass
        else: raise AssertionError("invalid semantic phase passed")
    print("five phase pairing controls passed")

if __name__=="__main__":
    cmd=sys.argv[1]
    if cmd=="selftest": selftest()
    elif cmd=="stage-host": stage_host(Path(sys.argv[2]))
    elif cmd=="stage-original": stage_original(Path(sys.argv[2]))
    elif cmd=="stage-native": stage_native(Path(sys.argv[2]))
    elif cmd=="generated": generated(Path(sys.argv[2]),Path(sys.argv[3]))
    elif cmd=="inspect": inspect(Path(sys.argv[2]),Path(sys.argv[3]))
    else: raise ValueError(cmd)
