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

if __name__ == "__main__":
    import sys
    if sys.argv[1]=="selftest":
        selftest()
    elif sys.argv[1]=="patch":
        a,b=map(Path,sys.argv[2:])
        x,y=original(a.read_text()),native(b.read_text())
        a.write_text(x); b.write_text(y)
    elif sys.argv[1]=="report":
        a,b=map(Path,sys.argv[2:])
        print(json.dumps(report(a.read_text(),b.read_text()),indent=2))
    else:
        raise ValueError("unknown mode")
