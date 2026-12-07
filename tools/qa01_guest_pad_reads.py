#!/usr/bin/env python3
"""Reopen actual $4218/$4219 byte reads, source intervals and A/B raw controls.
A host/core frame offset is reported, never fitted away or counted as parity.
"""
import argparse
import hashlib
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
import probe_original_event_complete as producer
from controller_input import load_controller_runs

READ = re.compile(r"URPADREAD f=(\d+) v=(\d+) h=(\d+) addr=(421[89]) value=([0-9A-F]{2}) phase=([0-9A-F]{2}) menu=([0-9A-F]{2})")
HOST = re.compile(r"URPADHOST f=(\d+) mask=([0-9a-f]{3})")

def require(ok, message):
    if not ok:
        raise ValueError(message)

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def expected(runs, frame):
    # All gaps, including released frames, are explicitly zero.
    return next((r.p1_mask for r in runs if r.start <= frame < r.end), 0)

def word(mask):
    return int(f"{mask:016b}"[::-1], 2)

def byte(mask, address):
    return (word(mask) >> (8 if address == 0x4219 else 0)) & 255

def parse(log, original):
    require("URPADOVERFLOW" not in log, "controller read capacity exhausted")
    host = None
    rows = []
    for line in log.splitlines():
        m = HOST.fullmatch(line)
        if m:
            host = (int(m[1]), int(m[2], 16))
            continue
        m = READ.fullmatch(line)
        if not m:
            require(not line.startswith("URPADREAD"), "malformed read")
            continue
        f,v,h = map(int, m.groups()[:3])
        adr,val,phase,menu = (int(s,16) for s in m.groups()[3:])
        require(not original or host is not None, "read before host marker")
        rows.append({"frame": host[0] if original else f, "core_frame":f,
                     "v":v,"h":h,"addr":adr,"value":val,"phase":phase,"menu":menu,
                     "frontend_mask":host[1] if original else None})
    require(0 < len(rows) < 100000, "missing or capped bus-read evidence")
    require(all(a["frame"] <= b["frame"] for a,b in zip(rows,rows[1:])), "nonmonotonic host frame")
    return rows

def compare(rows, runs, origin):
    start, end = runs[0].start, runs[-1].end
    # Use actual source input clock, do not select an alignment by optimization.
    # The alternative offsets are diagnostic only.
    active = [r for r in rows if start+2 <= r["frame"] < end-2]
    require(len(active) > 100 and {r["addr"] for r in active} == {0x4218,0x4219}, "insufficient P1 coverage")
    mismatches = {}
    for shift in (-2,-1,0,1,2):
        bad = [r for r in active if byte(expected(runs,r["frame"]+shift),r["addr"]) != r["value"]]
        mismatches[str(shift)] = {"count":len(bad),"first":bad[0] if bad else None}
    by_frame = defaultdict(list)
    for r in active:
        by_frame[r["frame"]-origin].append((r["addr"],r["value"]))
    require(any(expected(runs,r["frame"]) == 0 for r in active), "no released source interval observed")
    return {"reads":len(active),"source_interval":[start,end],
            "observed_relative_frames":len(by_frame),
            "mismatches_by_input_clock_offset":mismatches}, dict(by_frame)

def run(args):
    off = args.baseline / "zoom-zoo" / "replay"
    report = json.loads((args.baseline/"producer-report.json").read_text())
    rf,nf = report["reference_entry"],report["native_entry"]
    native_input = off/"pinned-baldosa.input"
    orig_input = off/"ref.input"
    runs = load_controller_runs(orig_input)
    nruns = load_controller_runs(native_input)
    require([(r.start-rf,r.duration,r.p1_mask) for r in runs] ==
            [(r.start-nf,r.duration,r.p1_mask) for r in nruns], "different source transport")
    events = [(r.start,r.duration,r.p1_mask) for r in runs]
    target = args.traced
    target.mkdir()
    script = off/"complete.script"
    opts = SimpleNamespace(sram=off.parent/"anchored.srm",case="zoom-zoo",
                           snesref=args.snesref,core=args.core,native=args.native,rom=args.rom)
    os.environ["UR_QA_PAD_READ_TRACE"] = "1"
    rl = producer.engine.run_reference(target,opts,script,events)
    (target/"reference.log").write_text(rl)
    nl = producer.run_pinned_baldosa(target,opts,script,events,nf-rf)
    (target/"native.log").write_text(nl)
    for name in ("ref.input","pinned-baldosa.input"):
        require((off/name).read_bytes() == (target/name).read_bytes(), "observer changed input bytes")
    out = args.out
    out.mkdir(exist_ok=True)
    controls = {}
    for side, logname, origin in (("ref","reference.log",rf),("native","native.log",nf)):
        baseline_log = (off/logname).read_text()
        traced_log = (target/logname).read_text()
        require("URPADREAD" not in baseline_log, "observer off was active")
        require(producer.engine.race_entry_frame(traced_log) == origin, "entry changed with observer")
        require(producer.observed_dump_frame(baseline_log,"result-onset") ==
                producer.observed_dump_frame(traced_log,"result-onset"), "result timing changed")
        files = sorted(p for p in (off/side).glob("*") if p.name.endswith((".wram.bin",".sram.bin")))
        require(len(files) >= 4, "missing baseline raw controls")
        controls[side] = {}
        for p in files:
            q = target/side/p.name
            require(q.is_file() and digest(p)==digest(q), f"observer changed raw {side}/{p.name}")
            controls[side][p.name]=digest(p)
        (out/(side+"-reads.log")).write_text("\n".join(s for s in traced_log.splitlines()
            if s.startswith(("URPADREAD","URPADHOST","URPADOVERFLOW"))) + "\n")
        (out/(side+"-off-script.log")).write_text("\n".join(s for s in baseline_log.splitlines() if s.startswith("script "))+"\n")
        (out/(side+"-on-script.log")).write_text("\n".join(s for s in traced_log.splitlines() if s.startswith("script "))+"\n")
        for tag in ("race-entered","result-stable"):
            for suffix in ("wram.bin","sram.bin"):
                p=off/side/(tag+"."+suffix)
                if p.is_file():
                    (out/(side+"-"+p.name)).write_bytes(p.read_bytes())
    for name in ("ref.input","pinned-baldosa.input"):
        (out/name).write_bytes((off/name).read_bytes())
    original = parse(rl,True)
    native = parse(nl,False)
    a,at = compare(original,runs,rf)
    b,bt = compare(native,nruns,nf)
    shared=sorted(at.keys() & bt.keys())
    different=[f for f in shared if at[f]!=bt[f]]
    (out/"controller-read-report.json").write_text(json.dumps({
        "source_sha":os.environ.get("UR_EXPERIMENT_SOURCE_SHA"),
        "original_origin":rf,"native_origin":nf,"original":a,"native":b,
        "paired_relative_frames":len(shared),"differing_shared_frames":len(different),
        "first_different_shared_frame":different[0] if different else None,
        "original_only_frames":len(at.keys()-bt.keys()),"native_only_frames":len(bt.keys()-at.keys()),
        "observer_raw_controls":controls,"usa_course_credit":0,
        "scope":"actual P1 auto-read register returned bytes; no claim of serial reads or strict course acceptance"
    },indent=2)+"\n")

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    for name in ("baseline","traced","out","snesref","core","native","rom"):
        p.add_argument("--"+name,required=True,type=Path)
    run(p.parse_args())
