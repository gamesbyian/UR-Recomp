#!/usr/bin/env python3
"""Switcher clean native host-save witness, distinct from guest SRAM snapshots."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace
import shutil
from qa01_switcher_score_reload import records, state, earned, reload_matches, frame, digest, require
import probe_original_event_complete as p

def run(a):
    replay=a.work/"switcher"/"replay"
    native=replay/"native"
    disk=native/"host-exit.sram.bin"
    seed=a.work/"switcher"/"anchored.srm"
    require((native/"host-save-exit.txt").read_text().strip()=="0","native process did not exit cleanly")
    old=records((native/"race-entered.sram.bin").read_bytes())
    report=json.loads((a.out/"switcher-score-reload.json").read_text())
    tag=report["sides"]["native"]["earned_tag"]
    require(tag is not None,"no earned native score")
    earned_raw=(native/(tag+".sram.bin")).read_bytes()
    actual=disk.read_bytes()
    saved=records(actual)
    require(earned(old,records(earned_raw)) and reload_matches(records(earned_raw),saved),"actual host save lacks earned rank")
    require(digest(seed.read_bytes())!=saved["sha256"],"disk equals original seed")
    dest=a.out/"native"
    for src,name in ((disk,"host-exit.sram.bin"),(seed,"host-source-seed.sram.bin"),(native/"host-save-exit.txt","host-save-exit.txt")):
        shutil.copyfile(src,dest/name)
    cold=a.work/"switcher-host-cold"
    cold.mkdir()
    script=cold/"cold.script"
    script.write_text(p.stock_crawler_script(4)+"quit\n")
    opts=SimpleNamespace(sram=disk,case="switcher",native_backend="pinned-baldosa",rom=a.rom,native=a.native,snesref=a.snesref,core=a.core)
    log=p.replay_native(cold,opts,script,[],0)
    (dest/"host-cold.log").write_text(log)
    shutil.copyfile(script,dest/"host-cold.script")
    for ext in ("wram.bin","sram.bin"):
        shutil.copyfile(cold/"native"/("race-entered."+ext),dest/("host-reloaded."+ext))
    loaded=records((dest/"host-reloaded.sram.bin").read_bytes())
    active=state((dest/"host-reloaded.wram.bin").read_bytes())
    require(disk.read_bytes()==actual and reload_matches(saved,loaded),"cold actual host file did not reload unchanged")
    require(active["track"]==3 and active["in_race"]==1,"cold host route failed")
    (a.out/"switcher-host-save.json").write_text(json.dumps(dict(schema="ur-switcher-host-save/1",saved=saved,loaded=loaded,state=active,frame=frame(log,"race-entered"),clean_exit=True,source_seed_sha256=digest(seed.read_bytes()),usa_course_credit=0),indent=2)+"\n")

if __name__=="__main__":
    q=argparse.ArgumentParser()
    for name in ("work","out","rom","native","snesref","core"):
        q.add_argument("--"+name,type=Path,required=True)
    run(q.parse_args())
