#!/usr/bin/env python3
"""Frozen-package Zoo persistence diagnostic; ordinary stock script input, not dense parity."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import zipfile

root, pkg, binding, source, out = map(lambda x: Path(x).resolve(), sys.argv[1:])
sys.path.insert(0, str(root / "tools"))
from baldosa_native_first_racer_probe import run_game, verify_creation, verify_boot_sram
from baldosa_native_1p_records_probe import native_records_reopened
from baldosa_windows_native_pause_route import USA_SHA256
from extract_historical_smv_scene_window import ARCHIVE, METADATA, read_movie, window
from assemble_baldosa_windows_candidate import EXE, PREFIX, MANIFEST, LAUNCHER, README

SOURCE = "08aeb05f985773e6a3b3d8239ca228c3218d0b0e"
ZIP = "918b473e4c110b18323082f714a1d3b6df7fb6f56855b342d5deda7ff2f97aa5"
PE = "47abf29a888e3763fa3f90ef1a1a3150af742c5a352a4ff72dc2a7d8e77c8442"
def sha(data): return hashlib.sha256(data).hexdigest()
def require(value, why):
    if not value: raise ValueError(why)
def unique(base, name):
    found=list(base.rglob(name))
    require(len(found)==1 and found[0].is_file(), "missing/ambiguous "+name)
    return found[0]
def write(name, data):
    (out/name).write_text(json.dumps(data, indent=2, sort_keys=True)+"\n")
def snapshots(user, stage):
    files={}
    for path in sorted(user.rglob("*")):
        require(not path.is_symlink(), "redirected disposable fixture")
        if path.is_file() and (path.name in ("save.srm","host-profile.txt","host-state-v1.txt","profiles-v1.txt") or path.suffix in (".urrun",".urghost")):
            rel=path.relative_to(user).as_posix()
            data=path.read_bytes()
            files[rel]=sha(data)
            dst=out/stage/rel
            dst.parent.mkdir(parents=True,exist_ok=True)
            dst.write_bytes(data)
    write(stage+".json",files)
    return files

ENTRY = """turbo on
until16 0053 == F60C
wait 900
press start 2
wait 200
press start 2
until 009F == F6 1200
wait 60
press down 2
until 009B == 01 600
wait 30
press a 2
until 009F == 16 1200
wait 60
press a 2
until 0313 == 01 1800
until 00CE == 01 600
dump race-entered
"""
BUTTONS = ("b","y","select","start","up","down","left","right","a","x","l","r")
def source_drive(events):
    # Stock press forces a released frame. Preserve start positions where
    # possible, document any shortened holds and unavoidable one-frame drift.
    pos=0
    lines=[]
    for start,duration,mask in events:
        start-=1017
        if start>=5163: break
        duration=min(duration,5163-start)
        require(start>=0 and duration>0 and 0<mask<=4095,"invalid movie tuple")
        if start>pos:
            lines.append(f"wait {start-pos}")
            pos=start
        buttons="+".join(b for i,b in enumerate(BUTTONS) if mask&(1<<i))
        hold=max(1,duration-1)
        lines.append(f"press {buttons} {hold}")
        pos+=hold+1
    return "\n".join(lines)+"\n"

def run_cut(exe,rom,user,work,label,script,positive):
    work.mkdir()
    route=work/"route.txt"; route.write_text(script,encoding="ascii")
    (work/"config.ini").write_text("[Sound]\nEnableAudio = 0\n",encoding="ascii")
    shutil.copyfile(route,out/(label+".script"))
    log_path=out/(label+".log")
    env=dict(os.environ,SNESRECOMP_USER_DATA_DIR=str(user),UR_EXECUTION_MODE="modern",
        UR_BALDOSA_MODERN_ROOT="1",UR_BALDOSA_MODERN_ROOT_KEY_SMOKE="1",
        UR_BALDOSA_MODERN_PROFILE_SELECT="1",UR_BALDOSA_PROFILE_BOOT_SRAM_WITNESS="1",
        UR_BALDOSA_MODERN_INPUT="1",UR_BALDOSA_PAUSE_SMOKE="0",SDL_VIDEODRIVER="windows",
        SDL_AUDIODRIVER="dummy",SNESRECOMP_DUMP_DIR=str(work))
    started=time.monotonic()
    triggered=False
    before_cut={}
    with log_path.open("wb") as log:
        p=subprocess.Popen([str(exe),"--no-launcher","--config",str(work/"config.ini"),
            "--script",str(route),str(rom)],cwd=work,env=env,stdout=log,stderr=subprocess.STDOUT)
        pid=p.pid
        try:
            while time.monotonic()-started<220:
                require(p.poll() is None,"guest exited before external cut")
                text=log_path.read_text(encoding="utf-8",errors="replace")
                entered=re.search(r"script f=(\d+) dump race-entered(?=\s|$)",text)
                records=list((user/"runs"/"mike").glob("*.urrun"))
                if positive:
                    published=re.search(r"(?m)^UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-1p .*published=1\s*$",text)
                    ready=entered and published and len(records)==1
                else:
                    ready=entered
                    require(not records,"negative route already minted record")
                if ready:
                    before_cut=snapshots(user,label+"-live")
                    require(p.poll() is None,"guest no longer live at cut")
                    p.kill()
                    p.wait(timeout=20)
                    triggered=True
                    break
                time.sleep(.025)
            require(triggered,"bounded live result/entry cut not observed")
        finally:
            if p.poll() is None: p.kill(); p.wait(timeout=20)
            write(label+"-process.json",dict(pid=pid,triggered=triggered,returncode=p.returncode,
                elapsed_seconds=time.monotonic()-started,external_kill=triggered))
    require(p.returncode!=0,"not an externally killed native process")
    require(snapshots(user,label+"-dead")==before_cut,"storage changed across observed cut")
    log=log_path.read_text(encoding="utf-8",errors="replace")
    require("UR_BALDOSA_MODERN_ROOT stock_entered players=1 menu=3c" in log,"no actual stock handoff")
    require("script quit" not in log,"graceful quit preceded cut")
    return log

out.mkdir(parents=True,exist_ok=True)
rom=root/"reference/roms/retail/Uniracers_USA.sfc"
require(sha(rom.read_bytes())==USA_SHA256,"wrong original ROM")
archive=unique(pkg,"UR-Recomp-Baldosa-Windows-x64-ROMLESS.zip")
b=json.loads(unique(binding,"candidate-binding.json").read_text())
require(b["source_revision"]==SOURCE and b["zip_sha256"]==ZIP and b["journey_and_packaged_executable_sha256"]==PE,"binding mismatch")
require(sha(archive.read_bytes())==ZIP,"candidate ZIP mismatch")
work=out.parent/"private-zoo-work"; work.mkdir()
with zipfile.ZipFile(archive) as z:
    require(sorted(z.namelist())==sorted(PREFIX+n for n in (EXE,MANIFEST,LAUNCHER,README)) and z.testzip() is None,"ROM-free package contract")
    manifest=json.loads(z.read(PREFIX+MANIFEST))
    require(manifest["project_revision"]==SOURCE,"wrong manifest source")
    require({x["path"]:x["sha256"] for x in manifest["immutable_files"]}==b["manifest_immutable_files"],"immutable binding mismatch")
    for name,digest in b["manifest_immutable_files"].items():
        require(sha(z.read(PREFIX+name))==digest,"immutable member changed")
    raw=z.read(PREFIX+EXE)
    require(sha(raw)==PE and raw[:2]==b"MZ","PE identity mismatch")
    exe=work/EXE;exe.write_bytes(raw)
write("candidate.json",dict(binding=b,manifest=manifest,producer_run=49245475383,package_artifact=16732541164,binding_artifact=16731393709))
source_data=json.loads(unique(source,"source.json").read_text())
original,_=read_movie(ARCHIVE)
meta=json.loads(METADATA.read_text())
w=window(original,meta,source_data["source"]["original_entry_frame"],5446)
require(w["raw_controller_window_sha256"]==source_data["source_window_sha256"],"movie input identity mismatch")
events=[(1017+x["start"],x["duration"],int(x["mask"],16)) for x in w["relative_input_segments"]]
require([list(x) for x in events]==source_data["events"],"movie tuples differ")
write("source-input.json",dict(events=events,window_sha256=w["raw_controller_window_sha256"],
    transport="historical source movie registration only; distinct sustained left stock route",av_run=49248072046))
user=work/"positive";user.mkdir()
created=run_game(exe,rom,user,work/"create","4","turbo on\nwait 900\nquit\n","windows",110)
(out/"create.log").write_text(created,encoding="utf-8")
verify_creation(created)
raw=user/"saves/profile-mike/save.srm"
seed=raw.read_bytes()
require(len(seed)==8192 and not list(user.rglob("*.urrun")),"unclean new profile")
snapshots(user,"initial")
# Prior exact-PE negative cut already passed. Do not repeat it.
write("historical-negative-reference.json",dict(run_id=49272054081,artifact_id=16742832656,
    artifact_sha256="830c7cd141d5f803adaf5686ae790ae9d7de21adc12c656a42458253b1d746a8",
    scope="prior independent pre-result cut only; not executed here"))
# Upstream game 10b864b9d14a7b7416dd909eb7b054c88faef101
# tests/routes/zoomzoo_1p.txt blob 46b3d37af2a43ac8aa31a4d86a6afff9b4897396
# describes the course as leftward, anchors steering on GO (0E1F != 00),
# and ends with press left 6000. Test a distinct non-stunt sustained
# forward-only stock route rather than repeating the invalid movie transport.
# This is not an exact original replay or a physical pad witness.
drive="until 0E1F != 00 1200\ndump go\npress left 12000\ndump after-left\nquit\n"
write("positive-route-provenance.json",dict(upstream_source="10b864b9d14a7b7416dd909eb7b054c88faef101",
    upstream_route_blob="46b3d37af2a43ac8aa31a4d86a6afff9b4897396",route_kind="GO-gated sustained left only",
    exact_movie_replay=False,physical_pad=False,previous_approximate_transport_run=49272054081))
log=run_cut(exe,rom,user,work/"positive-cut","positive",ENTRY+drive,True)
verify_boot_sram(log,seed)
require("profile=mike course=course:02 " in log,"not the Zoo source record")
runs=list((user/"runs"/"mike").glob("*.urrun"))
require(len(runs)==1,"not one canonical earned record")
run=runs[0]; record=run.read_bytes()
require(b"course:02" in record,"wrong archived course")
saved=raw.read_bytes()
require(len(saved)==8192 and saved!=seed,"source result did not durably change SRAM before kill")
fresh=run_game(exe,rom,user,work/"positive-restart","1","turbo on\nwait 1800\nquit\n","windows",110)
(out/"positive-restart.log").write_text(fresh,encoding="utf-8")
verify_boot_sram(fresh,saved)
native_records_reopened(fresh,profile="mike")
require(run.read_bytes()==record and len(list(user.rglob("*.urrun")))==1,"fresh Records changed earned run")
snapshots(user,"reopened")
write("result.json",dict(source=SOURCE,zip_sha256=ZIP,exe_sha256=PE,record_sha256=sha(record),
    raw_sram_sha256=sha(saved),real_external_kill=True,fresh_process_readback=True,
    historical_negative_run=49272054081,usa_course_credit=0,release_gate_credit=0))
