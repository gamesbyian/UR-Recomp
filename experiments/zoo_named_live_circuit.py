#!/usr/bin/env python3
"""Actual named Modern Circuit route, live raw/typed transaction and external cut; diagnostic only."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import itertools
import signal
import time

exe,rom,root,out=map(Path,sys.argv[1:])
sys.path.insert(0,str(Path.cwd()/"tools"))
import probe_original_event_complete as p
import extract_historical_smv_scene_window as movie
from baldosa_windows_native_pause_route import verify_named_profile_boot_bytes
fixture=exe.parent/'ur-baldosa-modern-profile-fixture'
assert fixture.is_file() and not fixture.is_symlink()
profile='native-ci-rider'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

# Immutable archive from the previously executed original anchor, same Git blob
# as ff5401513b7f2f6066ed5630833f226b162d4930 (run 48977815625).
archive=movie.ARCHIVE
raw=archive.read_bytes()
assert hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()=="100be190913ca5aa5fe7eca49cdc329fd8448a3e"
data,_=movie.read_movie(archive)
meta=json.loads(movie.METADATA.read_text())
# Movie entry 3190, result 8353: previously observed original source trace.
duration=5163
tail=32
window=movie.window(data,meta,3190,duration+tail)
# The canonical runs() intentionally omits zero-valued spans. Recover
# those spans at their original offsets, including the leading/trailing gap.
words=[0]*(duration+tail)
end=0
for seg in window["relative_input_segments"]:
    start,count,mask=seg["start"],seg["duration"],int(seg["mask"],16)
    assert end<=start and count>0 and start+count<=len(words) and mask!=0
    words[start:start+count]=[mask]*count
    end=start+count
# Independently decode every raw movie sample, including implicit zeros.
off=meta["controller_data_offset"]+3190*2
raw_window=data[off:off+2*len(words)]
assert hashlib.sha256(raw_window).hexdigest()==window["raw_controller_window_sha256"]
raw_words=[movie.translate_mask(v[0]) for v in struct.iter_unpack("<H",raw_window)]
assert len(raw_words)==len(words) and raw_words==words
window["zero_input_frames"]=words.count(0)
window["translated_words_sha256"]=hashlib.sha256(struct.pack("<"+"H"*len(words),*words)).hexdigest()
assert len(words)==duration+tail
assert sum(a!=b and a!=0 and b!=0 for a,b in zip(words,words[1:]))>300
assert sha(rom)==p.entry.USA_ROM_SHA256
# Existing reset-anchored SRAM extractor, not a savestate transplant.
seed=root/"seed.srm"
subprocess.run([sys.executable,str(p.ROOT/"tools/extract_smv_input.py"),str(archive),"--input-out",str(root/"movie.input"),"--sram-out",str(seed),"--sram-size","8192","--json-out",str(root/"movie-meta.json")],check=True)
assert sha(seed)==meta["emitted_sram_sha256"]
window["archive_sha256"]=sha(archive)
window["movie_sha256"]=hashlib.sha256(data).hexdigest()
window["seed_sha256"]=sha(seed)
window["rom_sha256"]=sha(rom)
window["native_sha256"]=sha(exe)
window["original_entry_anchor_run"]=48977815625
window["source_entry"]=3190
window["source_result"]=8353
(out/"source-registration.json").write_text(json.dumps(window,indent=2)+"\n")

# Reuse the existing verified Modern root handoff, followed by the original
# stock course selectors. No title/main-menu script selection, WRAM write,
# synthetic result or second producer. Fail closed on a missing stock menu.
def modern_crawler_script():
    stock=p.stock_crawler_script(2)
    anchor="until 009F == 3C 1200\n"
    assert stock.count(anchor)==1
    return "turbo on\nuntil16 0053 == F60C\nwait 900\n"+anchor+stock.split(anchor,1)[1]

def encode(seq):
    return "".join(f"holdword {word:03x} {len(list(group))}\n" for word,group in itertools.groupby(seq))

# No implicit release between source runs, and no extra predicate-controlled
# frame advance between entry, fixed result observation and postresult sample.
script=modern_crawler_script()+encode(words[:duration])+"dump result-onset\n"+encode(words[duration:])+"dump original-follow-32\nquit\n"
(out/"complete.script").write_text(script,encoding="ascii")
# Independently expand emitted commands; every zero/transition must survive.
decoded=[]
for line in script.splitlines():
    if line.startswith("holdword "):
        _,word,count=line.split()
        decoded.extend([int(word,16)]*int(count))
assert decoded==words

def init_named(work):
    work.mkdir()
    user=work/"user";user.mkdir()
    subprocess.run([str(fixture),str(user),str(seed)],check=True,timeout=30)
    save=user/"saves"/("profile-"+profile)
    disk=save/"save.srm"
    assert sha(disk)==sha(seed)
    assert (save/"host-profile.txt").is_file()
    return user,save,disk

def verify_typed(user,tag):
    result=subprocess.run([str(fixture),str(user),profile,"--verify-native-save"],
                          capture_output=True,text=True,timeout=30)
    (out/(tag+"-typed-verification.txt")).write_text(result.stdout+result.stderr)
    assert result.returncode==0 and f"VERIFIED profile={profile} sram=8192" in result.stdout
    assert not (save/"native-sram-checkpoint.pending").exists()
    assert not (user/"saves"/"save.srm").exists()

def verify_handoff(log,boot):
    verify_named_profile_boot_bytes(log,boot,profile)
    assert log.count("UR_BALDOSA_MODERN_ROOT stock_entered players=1 menu=3c")==1

work=root/"circuit"
user,save,disk=init_named(work)
config=work/"config.ini"
config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
def run(name,script):
    dump=work/(name+"-dump");dump.mkdir()
    route=work/(name+".script");route.write_text(script,encoding="ascii")
    env=dict(os.environ,SNESRECOMP_USER_DATA_DIR=str(user),UR_EXECUTION_MODE="modern",UR_BALDOSA_MODERN_ROOT="1",UR_BALDOSA_MODERN_ROOT_KEY_SMOKE="1",UR_BALDOSA_MODERN_PROFILE_SELECT="1",UR_BALDOSA_PROFILE_BOOT_SRAM_WITNESS="1",UR_BALDOSA_MODERN_INPUT="1",UR_BALDOSA_PAUSE_SMOKE="0",UR_NOGAP_GUEST_WITNESS="1",SDL_AUDIODRIVER="dummy",SNESRECOMP_DUMP_DIR=str(dump),SNESRECOMP_FRAMEDUMP_PIXELS="0")
    boot=disk.read_bytes()
    result=subprocess.run(["xvfb-run","-a",str(exe),"--no-launcher","--config",str(config),"--script",str(route),str(rom)],cwd=work,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900)
    log=result.stdout.decode(errors="replace")
    (out/(name+".log")).write_text(log)
    assert result.returncode==0,(name,result.returncode,log[-1000:])
    verify_handoff(log,boot)
    verify_typed(user,name)
    for item in dump.iterdir():
        if item.name.endswith((".wram.bin",".sram.bin",".info.json")):
            shutil.copyfile(item,out/(name+"-"+item.name))
    return log,dump

# External cut of only this experiment's own child, never an ordinary shutdown.
def cut(name,route_script,tag):
    dump=work/(name+"-dump");dump.mkdir()
    route=work/(name+".script");route.write_text(route_script,encoding="ascii")
    pidfile=work/(name+".pid")
    env=dict(os.environ,SNESRECOMP_USER_DATA_DIR=str(user),UR_EXECUTION_MODE="modern",UR_BALDOSA_MODERN_ROOT="1",UR_BALDOSA_MODERN_ROOT_KEY_SMOKE="1",UR_BALDOSA_MODERN_PROFILE_SELECT="1",UR_BALDOSA_PROFILE_BOOT_SRAM_WITNESS="1",UR_BALDOSA_MODERN_INPUT="1",UR_BALDOSA_PAUSE_SMOKE="0",UR_NOGAP_GUEST_WITNESS="1",SDL_AUDIODRIVER="dummy",SNESRECOMP_DUMP_DIR=str(dump),SNESRECOMP_FRAMEDUMP_PIXELS="0")
    launcher="import os,sys;open(sys.argv[1],'w').write(str(os.getpid()));os.execv(sys.argv[2],sys.argv[2:])"
    logfile=out/(name+".log")
    pid=None
    boot=disk.read_bytes()
    meta_paths={"typed":save/"host-profile.txt","selector":user/"host-state-v1.txt","catalog":user/"profiles-v1.txt"}
    initial={k:sha(v) for k,v in meta_paths.items()}
    with logfile.open("wb") as stream:
        child=subprocess.Popen(["xvfb-run","-a",sys.executable,"-c",launcher,str(pidfile),str(exe),"--no-launcher","--config",str(config),"--script",str(route),str(rom)],cwd=work,env=env,stdout=stream,stderr=subprocess.STDOUT)
        try:
            deadline=time.monotonic()+180
            while time.monotonic()<deadline:
                assert child.poll() is None,"host exited before cut"
                if pidfile.exists():
                    value=pidfile.read_text().strip()
                    if value.isdigit(): pid=int(value)
                log=logfile.read_text(errors="replace")
                if pid and re.search(r"script f=\d+ dump "+re.escape(tag)+r" ok",log): break
                time.sleep(.025)
            else: raise AssertionError("cut anchor not reached")
            assert Path(f"/proc/{pid}/exe").resolve()==exe.resolve()
            os.kill(pid,signal.SIGSTOP)
            for _ in range(200):
                state=Path(f"/proc/{pid}/status").read_text()
                if re.search(r"^State:\s+T",state,re.M): break
                time.sleep(.01)
            else: raise AssertionError("host did not stop")
            assert child.poll() is None and disk.is_file() and disk.stat().st_size==8192
            shutil.copyfile(disk,out/(name+"-live-disk.sram.bin"))
            live_meta={k:sha(v) for k,v in meta_paths.items()}
            assert not (save/"native-sram-checkpoint.pending").exists()
            for k,v in meta_paths.items(): shutil.copyfile(v,out/(name+"-live-"+k+".txt"))
            for item in dump.iterdir():
                if item.name.endswith((".wram.bin",".sram.bin",".info.json")):
                    shutil.copyfile(item,out/(name+"-"+item.name))
            receipt={"pid":pid,"actual_elf_sha256":sha(exe),"stopped_before_kill":True,"live_disk_sha256":sha(disk)}
            os.kill(pid,signal.SIGKILL)
            pid=None
            receipt["wrapper_exit"]=child.wait(timeout=30)
            assert receipt["wrapper_exit"]==137,receipt
            receipt["postkill_disk_sha256"]=sha(disk)
            receipt["no_session_end"]="UR_SESSION_END persisted" not in logfile.read_text(errors="replace")
            assert receipt["no_session_end"] and receipt["live_disk_sha256"]==receipt["postkill_disk_sha256"],receipt
            receipt["initial_metadata"]=initial
            receipt["live_metadata"]=live_meta
            receipt["postkill_metadata"]={k:sha(v) for k,v in meta_paths.items()}
            (out/(name+"-cut.json")).write_text(json.dumps(receipt,indent=2)+"\n")
            assert receipt["postkill_metadata"]==live_meta
            assert live_meta["selector"]==initial["selector"] and live_meta["catalog"]==initial["catalog"]
            if name=="unearned": assert live_meta["typed"]==initial["typed"]
            else: assert live_meta["typed"]!=initial["typed"]
        finally:
            if pid and Path(f"/proc/{pid}/exe").resolve()==exe.resolve():
                os.kill(pid,signal.SIGKILL)
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=30)
    log=logfile.read_text(errors="replace")
    verify_handoff(log,boot)
    verify_typed(user,name+"-postkill")
    return log,dump

neglog,negdump=cut("unearned",modern_crawler_script()+"wait 30000\nquit\n","race-entered")
neg=p.decode_qa01_crawler_battery_sram(negdump/"race-entered.sram.bin",1)
negdisk=p.decode_qa01_crawler_battery_sram(disk,1)
# The registered reset seed is intentionally not an initialized ranked table.
# Run 49646932221 proved the pre-cut disk is still that exact seed, while
# genuine guest initialization produces the valid default table. Test both
# states without requiring the raw seed to decode as a valid ranked table.
assert p.validate_zoo_cold_record(neg,neg,60000,16)
assert sha(disk)==sha(seed)
negcoldlog,negcolddump=run("unearned-cold",modern_crawler_script()+"quit\n")
negcold=p.decode_qa01_crawler_battery_sram(negcolddump/"race-entered.sram.bin",1)
assert p.validate_zoo_cold_record(neg,negcold,60000,16)
assert not list(work.rglob("*.urrun"))
work=root/"earned"
user,save,disk=init_named(work)
config=work/"config.ini"
config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
assert script.endswith("quit\n")
log,dump=cut("earned",script[:-5]+"wait 30000\nquit\n","original-follow-32")
entry=p.observed_dump_frame(log,"race-entered")
result=p.observed_dump_frame(log,"result-onset")
follow=p.observed_dump_frame(log,"original-follow-32")
actual=[(int(f),int(w,16)) for f,w in re.findall(r"^UR_NOGAP_GUEST frame=(\d+) word=([0-9a-fA-F]{8})$",log,re.M) if entry<int(f)<=follow]
assert result-entry==duration and follow-result==tail
assert actual==[(entry+i+1,0x40000000|w) for i,w in enumerate(words)]
for tag,menu in (("result-onset",0xBC),("original-follow-32",0xF6)):
    w=(dump/(tag+".wram.bin")).read_bytes()
    assert w[0x9f]==menu and int.from_bytes(w[0xef1:0xef3],"little")==0
baseline=p.decode_qa01_crawler_battery_sram(dump/"race-entered.sram.bin",1)
earned=p.decode_qa01_crawler_battery_sram(dump/"original-follow-32.sram.bin",1)
live=p.decode_qa01_crawler_battery_sram(out/"earned-live-disk.sram.bin",1)
assert p.validate_zoo_cold_record(baseline,baseline,60000,16)
assert p.validate_zoo_cold_record(earned,earned,2510,0)
# Raw disk may still be the uninitialized seed: that is evidence of
# nondurability, not a reason to abort before the cold-process witness.
assert sha(disk)==sha(out/"earned-live-disk.sram.bin")
rank=live["crawler_record_three_ranks"][0]
coldlog,colddump=run("cold",modern_crawler_script()+"quit\n")
loaded=p.decode_qa01_crawler_battery_sram(colddump/"race-entered.sram.bin",1)
shutil.copyfile(disk,out/"cold-exit.sram.bin")
after=p.decode_qa01_crawler_battery_sram(disk,1)
assert (colddump/"race-entered.wram.bin").read_bytes()[0x313]==1
durable=p.validate_zoo_cold_record(earned,live,2510,0)
cold_earned=p.validate_zoo_cold_record(earned,loaded,2510,0)
cold_exit_earned=p.validate_zoo_cold_record(earned,after,2510,0)
cold_default=p.validate_zoo_cold_record(baseline,loaded,60000,16)
# Preserve raw evidence and classify only after the cold process completed.
# A checksum-invalid or unexpected disk must never become a passing witness.
report={"entry":entry,"result":result,"follow":follow,"input_frames":len(actual),"input_match":True,"unearned":neg,"unearned_live_disk":negdisk,"unearned_cold":negcold,"baseline":baseline,"earned":earned,"live_disk":live,"cold":loaded,"cold_exit_disk":after,"earned_durable":durable,"cold_earned":cold_earned,"cold_exit_earned":cold_exit_earned,"cold_default":cold_default,"live_is_raw_seed":sha(out/"earned-live-disk.sram.bin")==sha(seed),"no_phantom_race_record":not list(work.rglob("*.urrun")),"scope":"trace-disabled named Modern Linux diagnostic; native root handoff, actual profile raw/typed authority; no shipping PE, no gate credit","usa_course_credit":0}
(out/"cut-verdict.json").write_text(json.dumps(report,indent=2)+"\n")
assert report["no_phantom_race_record"]
# Admission evidence must identify the actual pre-kill completed guest frame.
writes=re.findall(r"^UR_BALDOSA_LIVE_CIRCUIT_SAVE status=(\w+) host_frame=(\d+)$",log,re.M)
assert not re.search(r"^UR_BALDOSA_LIVE_CIRCUIT_SAVE ",neglog,re.M)
assert not re.search(r"^UR_BALDOSA_LIVE_CIRCUIT_SAVE ",negcoldlog,re.M)
assert not re.search(r"^UR_BALDOSA_LIVE_CIRCUIT_SAVE ",coldlog,re.M)
report["actual_live_save_witness"]=writes
(out/"cut-verdict.json").write_text(json.dumps(report,indent=2)+"\n")
assert len(writes)==1 and writes[0][0]=="committed" and result<int(writes[0][1])<=follow,writes
assert durable and cold_earned and cold_exit_earned,"actual earned rank not durable through external termination and cold recovery"
