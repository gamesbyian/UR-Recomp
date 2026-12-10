"""Bounded original NMI service and native interrupt dispatch witness."""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

def once(s, old, new):
    if s.count(old) != 1:
        raise ValueError("missing or ambiguous source marker: " + old)
    return s.replace(old, new, 1)

def original(s):
    old = "\t\t\t\tS9xOpcode_NMI();"
    return once(s, old, r'''                const unsigned ur_f = (unsigned)ICPU.Frame;
                const unsigned ur_pc = ((unsigned)Registers.PB << 16) | (unsigned)Registers.PCw;
                const unsigned ur_v = (unsigned)CPU.V_Counter;
                const int ur_h = (int)CPU.Cycles;
                S9xOpcode_NMI();
                if (ur_f >= 1017u && ur_f <= 6451u) {
                    static unsigned ur_seq = 0;
                    if (++ur_seq <= 30000u)
                        fprintf(stderr,"URNMI_ORIG seq=%u f=%u v=%u h=%d resume=%06X target=%06X\n",
                            ur_seq,ur_f,ur_v,ur_h,ur_pc,
                            ((unsigned)Registers.PB << 16) | (unsigned)Registers.PCw);
                    else if (ur_seq == 30001u) fprintf(stderr,"URNMI_TRUNCATED\n");
                }''')

def native(s):
    s = once(s, "#include <stdint.h>", "#include <stdint.h>\n#include <stdio.h>")
    old = "static void run_interrupt(uint32_t vector, uint64_t deadline) {"
    return once(s, old, old + r'''
  extern int snes_frame_counter;
  if (snes_frame_counter >= 1017 && snes_frame_counter <= 6451) {
    static unsigned ur_seq = 0;
    if (++ur_seq <= 30000u)
      fprintf(stderr,"URNMI_NATIVE seq=%u f=%d v=%u h=%u resume=%06X target=%06X master=%llu beam=%llu nmi=%u wai=%u\n",
        ur_seq,snes_frame_counter,(unsigned)g_snes->vPos,(unsigned)g_snes->hPos,
        (unsigned)s_resume_pc,(unsigned)vector,
        (unsigned long long)g_cpu.master_cycles,(unsigned long long)g_snes->beamMasterLast,
        (unsigned)g_snes->inNmi,(unsigned)s_wai_halted);
    else if (ur_seq == 30001u) fprintf(stderr,"URNMI_TRUNCATED\n");
  }
''')

PAT = re.compile(r"URNMI_(ORIG|NATIVE) seq=(\d+) f=(\d+) v=(\d+) h=(-?\d+) resume=([0-9A-F]+) target=([0-9A-F]+)(?: master=(\d+) beam=(\d+) nmi=(\d+) wai=(\d+))?")
def parse(log, side):
    if "URNMI_TRUNCATED" in log:
        raise ValueError("truncated interrupt witness")
    rows = []
    for line in log.splitlines():
        if "URNMI_" not in line:
            continue
        m = PAT.fullmatch(line[line.index("URNMI_"):])
        if not m or m[1] != side:
            raise ValueError("malformed interrupt row")
        _,seq,f,v,h,resume,target,master,beam,nmi,wai = m.groups()
        if int(seq) != len(rows)+1 or not 1017 <= int(f) <= 6451:
            raise ValueError("sequence or frame bounds")
        if (side == "NATIVE") != (master is not None):
            raise ValueError("wrong clock fields")
        if rows and int(f) < rows[-1]["f"]:
            raise ValueError("frame reversal")
        rows.append(dict(f=int(f),v=int(v),h=int(h),resume=resume,target=target,
                         master=int(master) if master else None,beam=int(beam) if beam else None,
                         nmi=int(nmi) if nmi else None,wai=int(wai) if wai else None))
    if not rows:
        raise ValueError("no observed interrupt")
    return rows

def report(a,b):
    orig,native_rows = parse(a,"ORIG"),parse(b,"NATIVE")
    # inNmi identifies scheduler dispatch, not a fetched native opcode.
    nmi = [r for r in native_rows if r["nmi"] == 1]
    if not nmi:
        raise ValueError("no native NMI dispatch")
    return dict(original_count=len(orig),native_dispatch_count=len(native_rows),
        native_nmi_count=len(nmi),original_targets=dict(Counter(r["target"] for r in orig)),
        native_nmi_targets=dict(Counter(r["target"] for r in nmi)),
        original_by_frame=dict(Counter(r["f"] for r in orig)),
        native_nmi_by_frame=dict(Counter(r["f"] for r in nmi)),
        original_samples=orig[:12]+orig[-12:],native_samples=nmi[:12]+nmi[-12:],
        fetched_native_opcode_proven=False,absolute_phase_proven=False,accepted_USA_events=0)

def selftest():
    a="URNMI_ORIG seq=1 f=1017 v=225 h=12 resume=808000 target=808123"
    b="URNMI_NATIVE seq=1 f=1018 v=225 h=12 resume=808000 target=808123 master=100 beam=90 nmi=1 wai=0"
    assert report(a,b)["native_nmi_count"] == 1
    for bad in (b.replace("seq=1","seq=2"),b+"\nURNMI_TRUNCATED",b.replace("nmi=1","nmi=0")):
        try: report(a,bad)
        except ValueError: pass
        else: raise AssertionError("negative control accepted")
    assert original("\t\t\t\tS9xOpcode_NMI();").count("S9xOpcode_NMI();")==1
    try: original("unknown")
    except ValueError: pass
    else: raise AssertionError("unknown source accepted")
    print("NMI observer positive and negative contracts passed")


# Actual LLE opcode read or separately classified compiled RTI outcome.
def bridge(s):
    old = "    const RecompReturn r = cpu_dispatch_pc_from(cpu, target, cpu->S, target);"
    s = once(s, old, r'''    const uint64_t ur_entry_master = cpu->master_cycles;
    const uint64_t ur_entry_beam = g_snes ? g_snes->beamMasterLast : 0;
    const RecompReturn r = cpu_dispatch_pc_from(cpu, target, cpu->S, target);
    if (stop_on_rti && target == 0x008588u && snes_frame_counter >= 1017 &&
        snes_frame_counter <= 6451) {
        fprintf(stderr,"URHAND_AOT f=%d pc=%06X start=%llu beam=%llu end=%llu sp0=%04X sp1=%04X complete=%u missed=%u unwind=%u\n",
            snes_frame_counter,(unsigned)target,
            (unsigned long long)ur_entry_master,(unsigned long long)ur_entry_beam,
            (unsigned long long)cpu->master_cycles,(unsigned)s_before,(unsigned)cpu->S,
            (unsigned)(r == RECOMP_RETURN_NORMAL && !g_dispatch_handoff_missed && !s_lle_unwind_active),
            (unsigned)!!g_dispatch_handoff_missed,(unsigned)!!s_lle_unwind_active);
    }''')
    old = "        const uint8_t  op = bridge_bus_read(cpu, pc_before);"
    return once(s, old, old + r'''
        if (stop_on_rti && entry_pc24 == 0x008588u && pc_before == entry_pc24 &&
            snes_frame_counter >= 1017 && snes_frame_counter <= 6451)
            fprintf(stderr,"URHAND_FETCH f=%d pc=%06X op=%02X master=%llu beam=%llu sp=%04X\n",
                snes_frame_counter,(unsigned)pc_before,(unsigned)op,
                (unsigned long long)cpu->master_cycles,
                (unsigned long long)(g_snes ? g_snes->beamMasterLast : 0),(unsigned)in.sp);
''')

AOT = re.compile(r"URHAND_AOT f=(\d+) pc=([0-9A-F]{6}) start=(\d+) beam=(\d+) end=(\d+) sp0=([0-9A-F]{4}) sp1=([0-9A-F]{4}) complete=([01]) missed=([01]) unwind=([01])")
FETCH = re.compile(r"URHAND_FETCH f=(\d+) pc=([0-9A-F]{6}) op=([0-9A-F]{2}) master=(\d+) beam=(\d+) sp=([0-9A-F]{4})")
def handler_rows(log, dispatch):
    out=[]
    frames=Counter(r["f"] for r in dispatch if r["nmi"] == 1 and r["target"] == "008588")
    for line in log.splitlines():
        if "URHAND_" not in line:
            continue
        s=line[line.index("URHAND_"):]
        a,b=AOT.fullmatch(s),FETCH.fullmatch(s)
        if not a and not b:
            raise ValueError("malformed handler event")
        if a:
            f,pc,start,beam,end,sp0,sp1,complete,miss,unwind=a.groups()
            if not int(beam)<=int(start)<=int(end) or (complete=="1" and (miss=="1" or unwind=="1")):
                raise ValueError("invalid handoff completion")
            row=dict(f=int(f),pc=pc,kind="aot_rti" if complete=="1" else "aot_attempt",
                     start=int(start),beam=int(beam),end=int(end),sp0=sp0,sp1=sp1)
        else:
            f,pc,op,master,beam,sp=b.groups()
            if int(beam)>int(master):
                raise ValueError("beam ahead of master at fetch")
            row=dict(f=int(f),pc=pc,kind="lle_fetch",op=op,master=int(master),beam=int(beam),sp=sp)
        if row["pc"]!="008588" or not frames[row["f"]]:
            raise ValueError("unpaired handler event")
        out.append(row)
        if len(out)>30000:
            raise ValueError("handler trace exceeds bound")
    if not out:
        raise ValueError("no handler event")
    seen=Counter(r["f"] for r in out if r["kind"] in ("aot_rti","lle_fetch"))
    return dict(counts=dict(Counter(r["kind"] for r in out)),unwitnessed_dispatch_frames=sorted(frames.keys()-seen.keys()),
                multiple_handler_witness_frames=sorted(f for f in seen if seen[f]>frames[f]),
                first=out[:12],last=out[-12:],rows=out)

def handler_selftest():
    dispatch=[dict(f=1017,nmi=1,target="008588")]
    a="URHAND_AOT f=1017 pc=008588 start=100 beam=90 end=200 sp0=01FB sp1=01FF complete=1 missed=0 unwind=0"
    b="URHAND_FETCH f=1017 pc=008588 op=08 master=110 beam=100 sp=01FB"
    assert handler_rows(a,dispatch)["counts"]=={"aot_rti":1}
    assert handler_rows(b,dispatch)["counts"]=={"lle_fetch":1}
    assert handler_rows(a.replace("complete=1","complete=0"),dispatch)["unwitnessed_dispatch_frames"]==[1017]
    for bad in (a.replace("missed=0","missed=1"),b.replace("f=1017","f=1018"),b.replace("beam=100","beam=111"),"URHAND_BROKEN"):
        try: handler_rows(bad,dispatch)
        except ValueError: pass
        else: raise AssertionError("bad handler event accepted")
    fixture="    const RecompReturn r = cpu_dispatch_pc_from(cpu, target, cpu->S, target);\n        const uint8_t  op = bridge_bus_read(cpu, pc_before);"
    assert bridge(fixture).count("URHAND_")==2
    try: bridge(fixture+fixture)
    except ValueError: pass
    else: raise AssertionError("ambiguous source accepted")
    print("Handler witness contracts passed")

if __name__ == "__main__":
    import sys
    if sys.argv[1]=="selftest":
        selftest(); handler_selftest()
    elif sys.argv[1]=="patch":
        a,b,c=map(Path,sys.argv[2:])
        x,y,w=original(a.read_text()),native(b.read_text()),bridge(c.read_text())
        a.write_text(x); b.write_text(y); c.write_text(w)
    elif sys.argv[1]=="report":
        a,b=map(Path,sys.argv[2:])
        result=report(a.read_text(),b.read_text())
        result["handler"]=handler_rows(b.read_text(),parse(b.read_text(),"NATIVE"))
        print(json.dumps(result,indent=2))
    else:
        raise ValueError("unknown mode")
