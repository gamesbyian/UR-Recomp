#!/usr/bin/env python3
"""Bounded same-host stock Switcher launch clock witness; never course credit."""
import argparse
import hashlib
import json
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

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for name in ("work","out","rom","native","snesref","core"):
        parser.add_argument("--"+name,type=Path,required=True)
    run(parser.parse_args())
