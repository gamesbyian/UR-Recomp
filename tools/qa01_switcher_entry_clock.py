#!/usr/bin/env python3
"""Bounded same-host stock Switcher launch clock witness; never course credit."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

OFFSETS = (0, 1, 2, 4, 8, 16, 32, 64, 96, 128, 160, 192, 224, *range(230, 251))
SEED_SHA = "a6af0ddf25ae5feafba301100938f5ef81137ee76dcdc483a04fb6e961347828"

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

def script_text(prefix):
    lines = prefix.strip().splitlines()
    require(lines[-2:] == ["until 0313 == 01 1800", "dump race-entered"], "unexpected stock route")
    lines = lines[:-2]
    last = 0
    for offset in OFFSETS:
        if offset > last:
            lines.append(f"wait {offset-last}")
        lines.append(f"dump launch-{offset:03d}")
        last = offset
    return "\n".join(lines + ["quit"]) + "\n"

def frame(log, tag):
    matches = re.findall(r"^script f=(\d+) dump "+re.escape(tag)+r"(?: ok| fb=\d+x\d+ \S+ sram=8192 ppuw=\d+)[ \t]*\r?$", log, re.M)
    require(len(matches) == 1, "missing or duplicate dump: "+tag)
    return int(matches[0])

def decode(raw):
    require(len(raw) == 131072, "wrong WRAM size")
    return {"menu":raw[0x9f], "track":raw[0xce], "race":raw[0x313],
            "clock":[raw[i] for i in (0xe0f,0xe13,0xe17,0xe1b,0xe1f)],
            "sha256":hashlib.sha256(raw).hexdigest()}

def run(args):
    import probe_original_event_complete as p
    args.work.mkdir()
    seed = args.work/"seed.srm"
    subprocess.run([sys.executable, str(p.ROOT/"tools/extract_smv_input.py"),
                    str(p.movie.ARCHIVE), "--input-out", str(args.work/"source.input"),
                    "--sram-out", str(seed), "--sram-size", "8192",
                    "--json-out", str(args.work/"movie-meta.json")], check=True)
    require(hashlib.sha256(seed.read_bytes()).hexdigest() == SEED_SHA, "wrong original seed")
    script = args.work/"launch.script"
    script.write_text(script_text(p.stock_crawler_script(4)))
    shutil.copyfile(script,args.out/"launch.script")
    opts=SimpleNamespace(sram=seed, case="switcher", native_backend="pinned-baldosa",
                         rom=args.rom, native=args.native, snesref=args.snesref, core=args.core)
    # Scope the existing pre-commit writer recorder to this stock native run.
    def configure(env, output, **kwargs):
        for key in ("SNESRECOMP_WLOG_STATE","SNESRECOMP_WLOG_ADDR_HALT"):
            env.pop(key,None)
        path=args.out/"native-writers.log"
        env["SNESRECOMP_WLOG_ADDR"]=f"0000:0083:{path}"
        env["SNESRECOMP_WLOG_ADDR_CAP"]="100000"
        env["UR_QA_ZOO_NATIVE_WRITE_FIRST"]="1073"
        env["UR_QA_ZOO_NATIVE_WRITE_LAST"]="1083"
        return path
    p.configure_rf084_native_bus_wlog=configure
    os.environ["UR_QA01_RF058_ORIG_BOWL_WRAM"]="1"
    os.environ["UR_QA01_RF044_STACK_BUS"]="1"
    sides={}
    raw_sides={}
    for side,folder in (("original","ref"),("native","native")):
        work=args.work/side; work.mkdir()
        dst=args.out/side; dst.mkdir()
        log=(p.engine.run_reference(work,opts,script,[]) if side=="original"
             else p.replay_native(work,opts,script,[],0))
        (dst/"route.log").write_text(log)
        origin=frame(log,"launch-000")
        rows=[]
        raws=[]
        for offset in OFFSETS:
            tag=f"launch-{offset:03d}"
            f=frame(log,tag)
            require(f==origin+offset, "capture clock drift")
            src=work/folder/(tag+".wram.bin")
            raw=src.read_bytes()
            rows.append({"frame":f, **decode(raw)})
            raws.append(raw)
            shutil.copyfile(src,dst/src.name)
        require(re.search(r"^script f="+str(origin+OFFSETS[-1])+r" quit\b",log,re.M), "missing completed quit")
        require(rows[-1]["race"]==1 and rows[-1]["track"]==3, "did not enter Switcher")
        require(hashlib.sha256(seed.read_bytes()).hexdigest()==SEED_SHA,"seed mutated")
        sides[side]=rows
        raw_sides[side]=raws
    require([x["frame"] for x in sides["original"]]==[x["frame"] for x in sides["native"]], "stock launch origins differ")
    pairs=[]
    for a,b,ar,br in zip(sides["original"],sides["native"],raw_sides["original"],raw_sides["native"]):
        diff=[i for i,(x,y) in enumerate(zip(ar,br)) if x!=y]
        pairs.append({"frame":a["frame"],"fields":[k for k in ("menu","track","race","clock") if a[k]!=b[k]],
                      "different_bytes":len(diff),"first_offsets":diff[:64]})
    result={"schema":"ur-switcher-entry-clock/1","sides":sides,"pairs":pairs,
            "first_active_sample":{k:next(x["frame"] for x in v if x["race"]==1 and x["track"]==3)
                                   for k,v in sides.items()},"usa_course_credit":0}
    (args.out/"entry-clock.json").write_text(json.dumps(result,indent=2)+"\n")
    trace_report(args.out)


def trace_report(out):
    original=(out/"original/route.log").read_text()
    native=(out/"native/route.log").read_text()
    require("QA01RF058OPWRAM_TRUNCATED" not in original and "URSWBEAM_TRUNCATED" not in native,"truncated trace")
    hearts=re.findall(r"QA01RF058CPUHEART frame=(\d+)",original)
    require(hearts==[str(f) for f in range(1073,1084)],"missing original opcode heartbeat")
    mutations=re.findall(r"QA01RF058OPWRAM seq=(\d+) frame=(\d+)[^\n]+",original)
    require([int(n) for n,f in mutations]==list(range(1,len(mutations)+1)) and bool(mutations),"original mutation sequence gap")
    rows=re.findall(r"URSWBEAM seq=(\d+) f=(\d+) stage=(\w+)[^\n]*",native)
    require([int(n) for n,f,s in rows]==list(range(1,len(rows)+1)) and bool(rows),"native beam sequence gap")
    for f in range(1073,1084):
        stages=[s for n,g,s in rows if int(g)==f]
        require(stages.count("frame_begin")==stages.count("frame_end")==1,"missing native frame boundary")
        require(stages.count("interrupt_entry")==stages.count("interrupt_return"),"unpaired native interrupt")
    writers=(out/"native-writers.log").read_text().splitlines()
    require(0<len(writers)<100000,"native writer journal empty or capped")
    first=[line for line in original.splitlines() if "QA01RF058OPWRAM " in line and "addr=7E:0000 old=20 new=02" in line]
    require(bool(first),"original first watched mutation not observed")
    (out/"causal-trace.json").write_text(json.dumps({"original_heartbeats":hearts,"original_mutations":len(mutations),"original_20_to_02_intervals":first,"native_beam_rows":len(rows),"native_writer_rows":len(writers),"usa_course_credit":0},indent=2)+"\n")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for name in ("work","out","rom","native","snesref","core"):
        parser.add_argument("--"+name,type=Path,required=True)
    run(parser.parse_args())
