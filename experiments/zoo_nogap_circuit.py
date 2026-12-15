#!/usr/bin/env python3
"""Actual no-gap movie-derived Circuit transport and stock ranked SRAM; diagnostic only."""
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

exe,rom,root,out=map(Path,sys.argv[1:])
sys.path.insert(0,str(Path.cwd()/"tools"))
import probe_original_event_complete as p
import extract_historical_smv_scene_window as movie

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

def encode(seq):
    return "".join(f"holdword {word:03x} {len(list(group))}\n" for word,group in itertools.groupby(seq))

# No implicit release between source runs, and no extra predicate-controlled
# frame advance between entry, fixed result observation and postresult sample.
script=p.stock_crawler_script(2)+encode(words[:duration])+"dump result-onset\n"+encode(words[duration:])+"dump original-follow-32\nquit\n"
(out/"complete.script").write_text(script,encoding="ascii")
# Independently expand emitted commands; every zero/transition must survive.
decoded=[]
for line in script.splitlines():
    if line.startswith("holdword "):
        _,word,count=line.split()
        decoded.extend([int(word,16)]*int(count))
assert decoded==words

work=root/"circuit";work.mkdir()
user=work/"user";user.mkdir()
save=user/"saves";save.mkdir()
disk=save/"save.srm"
shutil.copyfile(seed,disk)
config=work/"config.ini"
config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
def run(name,script):
    dump=work/(name+"-dump");dump.mkdir()
    route=work/(name+".script");route.write_text(script,encoding="ascii")
    env=dict(os.environ,SNESRECOMP_USER_DATA_DIR=str(user),UR_EXECUTION_MODE="authentic",UR_NOGAP_GUEST_WITNESS="1",SDL_AUDIODRIVER="dummy",SNESRECOMP_DUMP_DIR=str(dump),SNESRECOMP_FRAMEDUMP_PIXELS="0")
    result=subprocess.run(["xvfb-run","-a",str(exe),"--no-launcher","--config",str(config),"--script",str(route),str(rom)],cwd=work,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900)
    log=result.stdout.decode(errors="replace")
    (out/(name+".log")).write_text(log)
    assert result.returncode==0,(name,result.returncode,log[-1000:])
    for item in dump.iterdir():
        if item.name.endswith((".wram.bin",".sram.bin",".info.json")):
            shutil.copyfile(item,out/(name+"-"+item.name))
    return log,dump

log,dump=run("route",script)
entry=p.observed_dump_frame(log,"race-entered")
result=p.observed_dump_frame(log,"result-onset")
follow=p.observed_dump_frame(log,"original-follow-32")
rows=[(int(f),int(w,16)) for f,w in re.findall(r"^UR_NOGAP_GUEST frame=(\d+) word=([0-9a-fA-F]{8})$",log,re.M)]
expected=list(range(entry+1,entry+len(words)+1))
actual=[(f,w) for f,w in rows if entry<f<=follow]
report={"entry":entry,"result":result,"follow":follow,"input_frames":len(actual),"expected_frames":len(words),"input_match":actual==list(zip(expected,words)),"first_input_mismatch":next(({"frame":f,"actual":w,"expected":word} for (f,w),word in zip(actual,words) if w!=word),None),"usa_course_credit":0,"scope":"trace-disabled authentic Linux host, diagnostic observer; not shipping PE or Modern result publication"}
(out/"route-verdict.json").write_text(json.dumps(report,indent=2)+"\n")
assert result-entry==duration and follow-result==tail,report
assert actual==list(zip(expected,words)),report
for tag,menu in (("race-entered",None),("result-onset",0xBC),("original-follow-32",0xBC)):
    w=(dump/(tag+".wram.bin")).read_bytes()
    assert len(w)==131072
    if menu is not None:
        assert w[0x9f]==menu and int.from_bytes(w[0xef1:0xef3],"little")==0,(tag,w[0x9f],w[0xef1:0xef3].hex())
baseline=p.decode_qa01_crawler_battery_sram(dump/"race-entered.sram.bin",1)
earned=p.decode_qa01_crawler_battery_sram(dump/"original-follow-32.sram.bin",1)
assert baseline["crawler_record_three_ranks"][0]["value_word"]!=2510,baseline
assert disk.is_file() and disk.stat().st_size==8192
shutil.copyfile(disk,out/"host-exit.sram.bin")
saved=p.decode_qa01_crawler_battery_sram(disk,1)
report.update(baseline=baseline,earned=earned,saved=saved)
(out/"route-verdict.json").write_text(json.dumps(report,indent=2)+"\n")
assert p.validate_zoo_cold_record(earned,saved,2510,0),(earned,saved)
assert not list(work.rglob("*.urrun"))
# Actual second process, same user directory; no reseeding or snapshot restore.
coldlog,colddump=run("cold",p.stock_crawler_script(2)+"quit\n")
loaded=p.decode_qa01_crawler_battery_sram(colddump/"race-entered.sram.bin",1)
report.update(cold=loaded,no_phantom_race_record=not list(work.rglob("*.urrun")))
(out/"route-verdict.json").write_text(json.dumps(report,indent=2)+"\n")
assert p.validate_zoo_cold_record(saved,loaded,2510,0)
assert report["no_phantom_race_record"]
print("Actual completed-frame source input, Circuit terminal laps, stock earned rank and normal-exit disk/cold guest passed; Linux authentic only, no gate credit.")
