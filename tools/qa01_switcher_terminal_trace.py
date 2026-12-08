#!/usr/bin/env python3
"""Non-invasive terminal mutation witness for the repaired Switcher runtime."""
import argparse
import os
import re
import sys
from pathlib import Path
import qa01_rf058_source_opcode_wram_transition_patch as orig
import baldosa_qa_native_writer_window_patch as writer

FIRST, LAST = 5695, 5790
TARGETS = (0x9f, 0xc6, 0xc8, 0xce, 0x313)
CAP = 100000

def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("missing or ambiguous pinned marker: " + old)
    return source.replace(old, new, 1)

def original(source):
    if "URSWTERM" in source:
        raise ValueError("terminal observer already installed")
    source = orig.patch(source)
    source = once(source, "ur_rf058_frame >= 4686u && ur_rf058_frame <= 4694u",
                  f"ur_rf058_frame >= {FIRST}u && ur_rf058_frame <= {LAST}u")
    source = once(source, "ur_rf058_addr[4]={0x0000u,0x0057u,0x006fu,0x0083u}",
                  "ur_rf058_addr[5]={0x009fu,0x00c6u,0x00c8u,0x00ceu,0x0313u}")
    source = once(source, "ur_rf058_before[4]={0,0,0,0}", "ur_rf058_before[5]={0,0,0,0,0}")
    if source.count("ur_rf058_i<4") != 2:
        raise ValueError("pinned original observer slot count drift")
    return source.replace("ur_rf058_i<4", "ur_rf058_i<5").replace("QA01RF058CPUHEART", "URSWTERMHEART").replace("QA01RF058OPWRAM", "URSWTERM")

def native(source):
    if "URSWTERM" in source:
        raise ValueError("terminal observer already installed")
    source = writer.patch(source)
    old = "    if (g_wlog_addr_n++ >= g_wlog_addr_cap) return;"
    condition = " || ".join(f"(addr <= 0x{t:x} && (unsigned)addr + width > 0x{t:x})" for t in TARGETS)
    source = once(source, old, "    /* URSWTERM: bound actual byte overlap before consuming capacity. */\n"
                  + "    if (!(" + condition + ")) return;\n" + old)
    return source

def configure(env, output, *, case, script_name):
    for key in ("SNESRECOMP_WLOG_ADDR", "SNESRECOMP_WLOG_ADDR_CAP", "SNESRECOMP_WLOG_STATE", "SNESRECOMP_WLOG_ADDR_HALT"):
        env.pop(key, None)
    if case != "switcher" or script_name != "complete.script":
        return None
    path = output / "terminal-writers.log"
    env["SNESRECOMP_WLOG_ADDR"] = f"009e:0313:{path}"
    env["SNESRECOMP_WLOG_ADDR_CAP"] = str(CAP)
    env["UR_QA_ZOO_NATIVE_WRITE_FIRST"] = str(FIRST)
    env["UR_QA_ZOO_NATIVE_WRITE_LAST"] = str(LAST)
    return path

def validate(original_log, native_log):
    if "URSWTERM_TRUNCATED" in original_log:
        raise ValueError("original mutation cap exhausted")
    hearts = [int(f) for f in re.findall(r"^URSWTERMHEART frame=(\d+) ", original_log, re.M)]
    if hearts != list(range(FIRST, LAST + 1)):
        raise ValueError("original terminal frame coverage missing")
    rows = re.findall(r"^URSWTERM seq=(\d+) frame=(\d+) .* addr=7E:([0-9A-F]+) old=([0-9A-F]+) new=([0-9A-F]+)$", original_log, re.M)
    if not rows or [int(r[0]) for r in rows] != list(range(1,len(rows)+1)):
        raise ValueError("missing or nonconsecutive original mutation sequence")
    if any(not FIRST <= int(f) <= LAST or int(a,16) not in TARGETS or old == new for _,f,a,old,new in rows):
        raise ValueError("bad original mutation")
    lines = native_log.splitlines()
    if not 0 < len(lines) < CAP:
        raise ValueError("empty or capped native journal")
    hits = set()
    for line in lines:
        m = re.fullmatch(r"f(\d+)\s+([0-9A-Fa-f]+):([0-9A-Fa-f]+)=([0-9A-Fa-f]+) w(\d+) (.+)", line)
        if not m:
            raise ValueError("unrecognized native writer row: " + line)
        f,bank,a,v,w,src = m.groups()
        a,w = int(a,16),int(w)
        matched = {t for t in TARGETS if a <= t < a+w}
        if not matched or not FIRST <= int(f) <= LAST:
            raise ValueError("unscoped native writer row: " + line)
        hits.update(matched)
    if not {0x9f,0xce,0x313} <= hits or not {0x9f,0xce,0x313} <= {int(r[2],16) for r in rows}:
        raise ValueError("terminal transition targets not observed on both guests")
    print("ORIGINAL_MUTATIONS",len(rows),"NATIVE_WRITES",len(lines),"ORIGINAL_FRAME_COVERAGE",len(hearts))

if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "patch":
        a,b=map(Path,sys.argv[2:])
        a.write_text(original(a.read_text()))
        b.write_text(native(b.read_text()))
    elif mode == "replay":
        import probe_original_event_complete as p
        os.environ["UR_QA01_RF058_ORIG_BOWL_WRAM"]="1"
        p.configure_rf084_native_bus_wlog=configure
        raise SystemExit(p.main(sys.argv[2:]))
    elif mode == "validate":
        validate(*(Path(x).read_text() for x in sys.argv[2:]))
    else:
        raise ValueError("unknown mode")
