#!/usr/bin/env python3
"""Bounded non-invasive writer/clock witness at Zoo +5040, after a byte-exact frame."""
import json
import re
import sys
from pathlib import Path
import qa01_switcher_terminal_trace as trace
import qa01_switcher_late_nmi_candidate as late
import qa01_zoo_apu_poll as poll

FIRST, LAST = 6055, 6064
TARGETS = (0x62, 0x63, 0x64, 0x68, 0x69)
CAP = 100000

def window(source):
    return source.replace("5695", str(FIRST)).replace("5790", str(LAST))

def original(source):
    s = late.original(trace.original(source))
    s = trace.once(s, "0x009fu,0x00c6u,0x00c8u,0x00ceu,0x0313u",
                   "0x0062u,0x0063u,0x0064u,0x0068u,0x0069u")
    s = trace.once(s, "ur_rf058_rows <= 8192u", "ur_rf058_rows <= 16384u")
    s = trace.once(s, "ur_rf058_rows==8193u", "ur_rf058_rows==16385u")
    return poll.original(window(s))

def native(source):
    previous = trace.TARGETS
    try:
        trace.TARGETS = TARGETS
        return trace.native(source)
    finally:
        trace.TARGETS = previous

def patch(root, reference):
    files = [(root/"snes/snes.c", lambda s: window(late.regs(s))),
             (root/"snes/snes.h", late.header),
             (root/"snes/interp_bridge.c", late.bridge),
             (root/"beam_frame_driver.c", lambda s: window(late.scheduler(trace.beam(s)))),
             (root/"cpu_state.c", native), (reference, original)]
    staged = [(p, fn(p.read_text())) for p, fn in files]
    for p, s in staged:
        p.write_text(s)

def configure(env, output, *, case, script_name):
    for k in ("SNESRECOMP_WLOG_ADDR", "SNESRECOMP_WLOG_ADDR_CAP", "SNESRECOMP_WLOG_STATE", "SNESRECOMP_WLOG_ADDR_HALT"):
        env.pop(k, None)
    if case != "zoom-zoo" or script_name != "complete.script":
        return None
    path = output/"dp-clock-writers.log"
    env.update(SNESRECOMP_WLOG_ADDR=f"0061:0069:{path}",
               SNESRECOMP_WLOG_ADDR_CAP=str(CAP),
               UR_QA_ZOO_NATIVE_WRITE_FIRST=str(FIRST),
               UR_QA_ZOO_NATIVE_WRITE_LAST=str(LAST))
    return path

def validate(original_log, native_log, writer_log):
    if "URSWTERM_TRUNCATED" in original_log or "URSWBEAM_TRUNCATED" in native_log:
        raise ValueError("truncated observer")
    hearts = [int(f) for f in re.findall(r"^URSWTERMHEART frame=(\d+) ", original_log, re.M)]
    if hearts != list(range(FIRST, LAST+1)):
        raise ValueError("original frame coverage")
    rows = re.findall(r"^URSWTERM seq=(\d+) frame=(\d+) .* addr=7E:([0-9A-F]+) old=([0-9A-F]+) new=([0-9A-F]+)$", original_log, re.M)
    if not rows or [int(r[0]) for r in rows] != list(range(1,len(rows)+1)):
        raise ValueError("original mutation sequence")
    if any(not FIRST <= int(f) <= LAST or int(a,16) not in TARGETS or old == new for _,f,a,old,new in rows):
        raise ValueError("unexpected original mutation")
    if not {0x63,0x69} <= {int(r[2],16) for r in rows}:
        raise ValueError("missing original DP changes")
    clocks = re.findall(r"^URSWTERMCLK f=(\d+) master=(\d+) addr=([0-9A-F]+) width=(\d+) value=([0-9A-F]+) func=(\S+)$",native_log,re.M)
    writes = re.findall(r"^f(\d+)\s+[0-9A-F]+:([0-9A-F]+)=([0-9A-F]+) w(\d+) (\S+)",writer_log,re.M)
    if not 0 < len(clocks) < CAP or len(writes) != len(writer_log.splitlines()):
        raise ValueError("missing or capped native trace")
    if [(int(f),int(a,16),int(w),int(v,16),s) for f,_,a,w,v,s in clocks] != [(int(f),int(a,16),int(w),int(v,16),s) for f,a,v,w,s in writes]:
        raise ValueError("native clock key mismatch")
    if any(not FIRST <= int(f) <= LAST for f,*_ in clocks):
        raise ValueError("native clock outside window")
    if any(int(b[1]) < int(a[1]) for a,b in zip(clocks,clocks[1:])):
        raise ValueError("native clock reversal")
    if not {0x63,0x69} <= {t for _,_,a,w,_,_ in clocks for t in TARGETS if int(a,16)<=t<int(a,16)+int(w)}:
        raise ValueError("missing native DP writes")
    return {"original_mutations":len(rows),"native_clocked_writes":len(clocks),"frame_window":[FIRST,LAST],"credit":0}

def verify(root):
    r = json.loads((root/"report.json").read_text())
    if r["name"] != "zoom-zoo" or r["reference_entry"] != 1017 or r["native_entry"] != 1017:
        raise ValueError("entry controls changed")
    for side in ("ref","native"):
        for f in range(5034,5047):
            if (root/side/f"scene-{f:05d}.wram.bin").stat().st_size != 0x20000:
                raise ValueError("invalid raw DP capture")
    if (root/"ref/scene-05039.wram.bin").read_bytes() != (root/"native/scene-05039.wram.bin").read_bytes():
        raise ValueError("preceding exact frame no longer exact")
    return validate(*[(root/p).read_text() for p in ("reference.log","native.log","dp-clock-writers.log")])

if __name__ == "__main__":
    if sys.argv[1] == "patch":
        patch(Path(sys.argv[2]),Path(sys.argv[3]))
    elif sys.argv[1] == "replay":
        import probe_original_event_complete as p
        p.configure_rf084_native_bus_wlog = configure
        raise SystemExit(p.main(sys.argv[2:]))
    elif sys.argv[1] == "verify":
        print(json.dumps(verify(Path(sys.argv[2])),indent=2))
    else:
        raise ValueError("unknown mode")
