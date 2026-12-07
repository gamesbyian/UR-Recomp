#!/usr/bin/env python3
"""Independent raw Switcher score and cold guest reload witness; no gate credit."""
import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from types import SimpleNamespace

TAGS = ("race-entered", "result-onset", "result-stable",
        "original-follow-08", "original-follow-16", "original-follow-24",
        "original-follow-32", "original-follow-64", "original-follow-72")
CLOCK = (0xe0f, 0xe13, 0xe17, 0xe1b, 0xe1f)
# Capture the first observed menu/track disagreement and both nearby boundaries.
BOUNDARY_TAGS = tuple(f"scene-{f:05d}" for f in (4663,4664,4665,4666,4697,4698,4699,4700,4701))

def require(ok, why):
    if not ok:
        raise ValueError(why)

def digest(b):
    return hashlib.sha256(b).hexdigest()

def records(raw):
    require(len(raw) == 8192, "invalid battery size")
    word = lambda a: int.from_bytes(raw[a:a+2], "little")
    checksum = sum(word(0x422 + 2*i) for i in range(150)) & 65535
    return {"ranks": [[word(0x422+2*i), raw[0x550+i]] for i in (3,53,103)],
            "stored": word(0x54e), "computed": checksum, "sha256": digest(raw)}

def state(raw):
    require(len(raw) == 131072, "invalid WRAM size")
    word = lambda a: int.from_bytes(raw[a:a+2], "little")
    return {"track": raw[0xce], "menu": raw[0x9f], "in_race": raw[0x313],
            "clock": [raw[a] for a in CLOCK], "laps": [word(0xef1),word(0xef3)],
            "checkpoint": word(0x1199), "finish_gate": word(0x119d),
            "sha256": digest(raw)}

def earned(before, after):
    return (before["stored"] == before["computed"] and after["stored"] == after["computed"]
            and before["ranks"] == [[60000,16]]*3
            and 0 < after["ranks"][0][0] < 60000 and 0 <= after["ranks"][0][1] < 16
            and after["ranks"][1:] == before["ranks"][1:])

def reload_matches(seed, loaded):
    return (seed["stored"] == seed["computed"] == loaded["stored"] == loaded["computed"]
            and seed["ranks"] == loaded["ranks"])

def frame(log, tag):
    matches = re.findall(r"^script f=(\d+) dump "+re.escape(tag)+r"(?: ok| fb=\d+x\d+ \S+ sram=8192 ppuw=\d+)[ \t]*\r?$", log, re.M)
    require(len(matches)==1, "missing or ambiguous executed dump: "+tag)
    return int(matches[0])

def input_rows(path):
    rows = [tuple(int(x,16 if i==2 else 10) for i,x in enumerate(line.split(":")))
            for line in path.read_text().splitlines() if line.strip()]
    require(rows and all(len(r)==3 and r[0]>=0 and r[1]>0 and 0<r[2]<=4095 for r in rows),
            "invalid controller input rows")
    require(all(a[0]+a[1]<=b[0] for a,b in zip(rows,rows[1:])), "overlapping controller input")
    return rows

def shifted(a,b,delta):
    return [(f+delta,d,m) for f,d,m in a] == b

def retain(src, dst):
    require(src.is_file() and not src.is_symlink(), "missing raw capture: "+str(src))
    shutil.copyfile(src,dst)
    return dst.read_bytes()

def run(args):
    import probe_original_event_complete as p
    report=json.loads(args.work.joinpath("producer-report.json").read_text())
    event=report["original_source_event"]
    require(report["course_id"]=="course:04" and report["native_backend"]=="pinned-baldosa"
            and event["original_entry_frame"]==12327 and event["original_result_frame"]==17030,
            "wrong source-authentic Switcher event")
    work=args.work/"switcher"; replay=work/"replay"
    rf,nf=report["reference_entry"],report["native_entry"]
    require(shifted(input_rows(replay/"ref.input"),input_rows(replay/"pinned-baldosa.input"),nf-rf),
            "actual source controller rebasing diverged")
    for n in ("ref.input","pinned-baldosa.input","complete.script","reference.log","native.log"):
        retain(replay/n,args.out/n)
    # Retain the executed original and native complete-event raw pairs, not just hashes.
    sides={}
    for side, folder, logname, origin in (("original","ref","reference.log",rf),
                                         ("native","native","native.log",nf)):
        dest=args.out/side; dest.mkdir()
        log=(replay/logname).read_text()
        require(frame(log,"race-entered")==origin,"entry clock mismatch")
        rows={}
        for tag in TAGS:
            w=retain(replay/folder/(tag+".wram.bin"),dest/(tag+".wram.bin"))
            s=retain(replay/folder/(tag+".sram.bin"),dest/(tag+".sram.bin"))
            rows[tag]={"frame":frame(log,tag),"state":state(w),"records":records(s)}
        require(rows["race-entered"]["state"]["track"]==3
                and rows["race-entered"]["state"]["in_race"]==1
                and rows["result-onset"]["state"]["track"]==3
                and rows["result-onset"]["state"]["menu"]==0x99
                and rows["result-onset"]["state"]["in_race"]!=1,
                "missing genuine Switcher active entry or terminal")
        require(all(rows[a]["frame"]<rows[b]["frame"] for a,b in zip(TAGS,TAGS[1:])),
                "nonmonotonic guest captures")
        for tag in TAGS[3:]:
            require(rows[tag]["frame"]==rows["result-onset"]["frame"]+int(tag[-2:]),
                    "result-relative clock contradiction")
        boundary={}
        for tag in BOUNDARY_TAGS:
            w=retain(replay/folder/(tag+".wram.bin"),dest/(tag+".wram.bin"))
            require(frame(log,tag)==origin+int(tag[-5:]), "boundary capture clock mismatch")
            boundary[tag]={"frame":frame(log,tag),"state":state(w)}
        before=rows["race-entered"]["records"]
        # Use the last valid newly earned snapshot if present, without fabricating a record.
        candidates=[tag for tag in TAGS[2:] if earned(before,rows[tag]["records"])]
        selected=candidates[-1] if candidates else None
        reloads={}
        for label,tag in (("unearned","race-entered"),("earned",selected)):
            if tag is None:
                continue
            seed=replay/folder/(tag+".sram.bin")
            initial=seed.read_bytes()
            cold=work/("switcher-cold-"+side+"-"+label); cold.mkdir()
            script=cold/"cold.script"; script.write_text(p.stock_crawler_script(4)+"quit\n")
            opts=SimpleNamespace(sram=seed,case="switcher",native_backend="pinned-baldosa",
                                 rom=args.rom,native=args.native,snesref=args.snesref,core=args.core)
            coldlog=(p.engine.run_reference(cold,opts,script,[]) if side=="original"
                     else p.replay_native(cold,opts,script,[],0))
            require(seed.read_bytes()==initial,"cold reload changed seed")
            (dest/(label+"-cold.log")).write_text(coldlog)
            retain(script,dest/(label+"-cold.script"))
            w=retain(cold/folder/"race-entered.wram.bin",dest/(label+"-cold.wram.bin"))
            s=retain(cold/folder/"race-entered.sram.bin",dest/(label+"-cold.sram.bin"))
            loaded=records(s); active=state(w)
            reloads[label]={"seed_tag":tag,"seed":records(initial),"loaded":loaded,
                            "state":active,"frame":frame(coldlog,"race-entered"),
                            "passed":reload_matches(records(initial),loaded)
                            and active["track"]==3 and active["in_race"]==1}
        sides[side]={"rows":rows,"boundary":boundary,"earned_tag":selected,"reloads":reloads}
    a,b=(sides[k] for k in ("original","native"))
    score=lambda side: None if side["earned_tag"] is None else side["rows"][side["earned_tag"]]["records"]["ranks"]
    durations=[side["rows"]["result-onset"]["frame"]-side["rows"]["race-entered"]["frame"] for side in (a,b)]
    result={"schema":"ur-switcher-score-reload/1","source_sha":report["qa01_capture_ab_control"]["repository_source_sha"],
            "controller_rows":len(input_rows(replay/"ref.input")), "sides":sides,
            "earned_rank_match":score(a) is not None and score(a)==score(b),
            "strict_relative_result_frame_match":durations[0]==durations[1],
            "relative_result_frames":durations,
            "same_absolute_result_host_frame":a["rows"]["result-onset"]["frame"]==b["rows"]["result-onset"]["frame"],
            "all_four_cold_reloads_passed":all(set(side["reloads"])=={"earned","unearned"} and all(r["passed"] for r in side["reloads"].values()) for side in (a,b)),
            "usa_course_credit":0}
    (args.out/"switcher-score-reload.json").write_text(json.dumps(result,indent=2)+"\n")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("work","out","rom","native","snesref","core"):
        p.add_argument("--"+name,type=Path,required=True)
    run(p.parse_args())
