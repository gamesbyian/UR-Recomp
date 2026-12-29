#!/usr/bin/env python3
"""Exact packaged Win32 Zoo Circuit durability probe; public output is hashes and bounded receipts only."""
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
import argparse
import ctypes
from ctypes import wintypes
import io
import tempfile
import traceback
import zipfile
import time

from assemble_baldosa_windows_candidate import EXE, PREFIX, MANIFEST, LAUNCHER, README
import probe_original_event_complete as p
import extract_historical_smv_scene_window as movie
from baldosa_windows_native_pause_route import verify_named_profile_boot_bytes

def actual_image(child):
    # Query the original Popen handle, not a mutable PID lookup.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    query = kernel.QueryFullProcessImageNameW
    query.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                      ctypes.POINTER(wintypes.DWORD))
    query.restype = wintypes.BOOL
    buf = ctypes.create_unicode_buffer(32768)
    size = wintypes.DWORD(len(buf))
    if not query(int(child._handle), 0, buf, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    return Path(buf.value).resolve(strict=True)

def execute(exe, rom, root, out, fixture):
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
    subprocess.run([sys.executable,str(p.ROOT/"tools/extract_smv_input.py"),str(archive),"--input-out",str(root/"movie.input"),"--sram-out",str(seed),"--sram-size","8192","--json-out",str(root/"movie-meta.json")],check=True,capture_output=True,timeout=30)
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
    script=modern_crawler_script()+encode(words[:duration])+"dump result-onset\n"+(encode(words[duration:duration+11])+"dump save-minus-one\n"+encode(words[duration+11:duration+12])+"dump save-frame\n"+encode(words[duration+12:duration+13])+"dump save-plus-one\n"+("".join(encode([words[duration+i-1]])+f"dump tail-{i:02d}\n" for i in range(14,33)))+"turbo off\ndump original-follow-32\nquit\n")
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
        subprocess.run([str(fixture),str(user),str(seed)],check=True,capture_output=True,timeout=30)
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
    def run(name,script,smoke="1",require_stock=True):
        dump=work/(name+"-dump");dump.mkdir()
        route=work/(name+".script");route.write_text(script,encoding="ascii")
        env=dict(os.environ,SNESRECOMP_USER_DATA_DIR=str(user),UR_EXECUTION_MODE="modern",UR_BALDOSA_MODERN_ROOT="1",UR_BALDOSA_MODERN_ROOT_KEY_SMOKE=smoke,UR_BALDOSA_MODERN_PROFILE_SELECT="1",UR_BALDOSA_PROFILE_BOOT_SRAM_WITNESS="1",UR_BALDOSA_MODERN_INPUT="1",UR_BALDOSA_PAUSE_SMOKE="0",UR_BALDOSA_EARNED_TOUR_TRACE="1",UR_NOGAP_GUEST_WITNESS="1",SDL_AUDIODRIVER="dummy",SDL_VIDEODRIVER="windows",SNESRECOMP_DUMP_DIR=str(dump),SNESRECOMP_FRAMEDUMP_PIXELS="0")
        boot=disk.read_bytes()
        result=subprocess.run([str(exe),"--no-launcher","--config",str(config),"--script",str(route),str(rom)],cwd=work,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding="utf-8",errors="replace",timeout=900)
        # Text capture normalizes Win32 CRLF just as cut() read_text does.
        # Keep the strict line-anchored boot/ownership checks unchanged.
        log=result.stdout
        (out/(name+".log")).write_text(log)
        assert result.returncode==0,(name,result.returncode,log[-1000:])
        if require_stock:
            verify_handoff(log,boot)
        else:
            verify_named_profile_boot_bytes(log,boot,profile)
        verify_typed(user,name)
        for item in dump.iterdir():
            if item.name.endswith((".wram.bin",".sram.bin",".info.json")):
                shutil.copyfile(item,out/(name+"-"+item.name))
        return log,dump

    # External cut of only this experiment's own child, never an ordinary shutdown.
    def cut(name,route_script,tag):
        dump=work/(name+"-dump");dump.mkdir()
        route=work/(name+".script");route.write_text(route_script,encoding="ascii")
        env=dict(os.environ,SNESRECOMP_USER_DATA_DIR=str(user),UR_EXECUTION_MODE="modern",UR_BALDOSA_MODERN_ROOT="1",UR_BALDOSA_MODERN_ROOT_KEY_SMOKE="1",UR_BALDOSA_MODERN_PROFILE_SELECT="1",UR_BALDOSA_PROFILE_BOOT_SRAM_WITNESS="1",UR_BALDOSA_MODERN_INPUT="1",UR_BALDOSA_PAUSE_SMOKE="0",UR_BALDOSA_EARNED_TOUR_TRACE="1",UR_NOGAP_GUEST_WITNESS="1",SDL_AUDIODRIVER="dummy",SDL_VIDEODRIVER="windows",SNESRECOMP_DUMP_DIR=str(dump),SNESRECOMP_FRAMEDUMP_PIXELS="0")
        logfile=out/(name+".log")
        boot=disk.read_bytes()
        meta_paths={"typed":save/"host-profile.txt","selector":user/"host-state-v1.txt","catalog":user/"profiles-v1.txt"}
        initial={k:sha(v) for k,v in meta_paths.items()}
        with logfile.open("wb") as stream:
            child=subprocess.Popen([str(exe),"--no-launcher","--config",str(config),"--script",str(route),str(rom)],cwd=work,env=env,stdout=stream,stderr=subprocess.STDOUT)
            try:
                deadline=time.monotonic()+180
                while time.monotonic()<deadline:
                    assert child.poll() is None,"host exited before cut"
                    log=logfile.read_text(errors="replace")
                    if re.search(r"script f=\d+ dump "+re.escape(tag)+r" ok(?:\s|$)",log):
                        break
                    time.sleep(.025)
                else: raise AssertionError("cut anchor not reached")
                # The opt-in completed-word stage flushes stderr at the dump ACK.
                # Turbo was turned off at the same zero-frame script boundary.
                assert actual_image(child)==exe.resolve(strict=True)
                assert child.poll() is None and disk.is_file() and disk.stat().st_size==8192
                shutil.copyfile(disk,out/(name+"-live-disk.sram.bin"))
                live_meta={k:sha(v) for k,v in meta_paths.items()}
                assert not (save/"native-sram-checkpoint.pending").exists()
                for k,v in meta_paths.items(): shutil.copyfile(v,out/(name+"-live-"+k+".txt"))
                for item in dump.iterdir():
                    if item.name.endswith((".wram.bin",".sram.bin",".info.json")):
                        shutil.copyfile(item,out/(name+"-"+item.name))
                receipt={"pid":child.pid,"actual_pe_sha256":sha(exe),"alive_before_external_kill":True,
                         "live_disk_sha256":sha(out/(name+"-live-disk.sram.bin")),
                         "termination":"TerminateProcess through original Popen handle"}
                assert child.poll() is None
                child.kill()
                receipt["exit_code"]=child.wait(timeout=30)
                assert receipt["exit_code"]!=0,receipt
                receipt["postkill_disk_sha256"]=sha(disk)
                killed_log=logfile.read_text(errors="replace")
                receipt["no_session_end"]="UR_SESSION_END persisted" not in killed_log
                receipt["no_script_quit"]=not re.search(r"^script f=\d+ quit$",killed_log,re.M)
                receipt["initial_metadata"]=initial
                receipt["live_metadata"]=live_meta
                receipt["postkill_metadata"]={k:sha(v) for k,v in meta_paths.items()}
                (out/(name+"-cut.json")).write_text(json.dumps(receipt,indent=2)+"\n")
                assert receipt["no_session_end"] and receipt["no_script_quit"]
                assert receipt["live_disk_sha256"]==receipt["postkill_disk_sha256"],receipt
                assert receipt["postkill_metadata"]==live_meta
                assert live_meta["selector"]==initial["selector"] and live_meta["catalog"]==initial["catalog"]
                # An unchanged earned typed record is the demonstrated loss
                # signature, not a reason to suppress the cold-process witness.
                # Authority, identity and post-kill immutability still fail closed.
                receipt["typed_changed"]=live_meta["typed"]!=initial["typed"]
                (out/(name+"-cut.json")).write_text(json.dumps(receipt,indent=2)+"\n")
                if name=="unearned": assert not receipt["typed_changed"]
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=30)
        log=logfile.read_text(errors="replace")
        verify_handoff(log,boot)
        verify_typed(user,name+"-postkill")
        return log,dump

    neglog,negdump=cut("unearned",modern_crawler_script()+"holdword 000 1\nturbo off\ndump unearned-cut\nwait 30000\nquit\n","unearned-cut")
    neg=p.decode_qa01_crawler_battery_sram(negdump/"race-entered.sram.bin",1)
    negdisk=p.decode_qa01_crawler_battery_sram(disk,1)
    # The registered reset seed is intentionally not an initialized ranked table.
    # Run 49646932221 proved the pre-cut disk is still that exact seed, while
    # genuine guest initialization produces the valid default table. Test both
    # states without requiring the raw seed to decode as a valid ranked table.
    assert p.validate_zoo_cold_record(neg,p.decode_qa01_crawler_battery_sram(negdump/"unearned-cut.sram.bin",1),60000,16)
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
    # Preserve an exact isolated copy of the terminated profile before
    # either cold journey writes it. No reseeding or synthetic progression.
    resume_work=root/"cold-resume"
    resume_work.mkdir()
    resume_user=resume_work/"user"
    shutil.copytree(user,resume_user)
    resume_save=resume_user/"saves"/("profile-"+profile)
    resume_disk=resume_save/"save.srm"
    assert all(sha(user/rel)==sha(resume_user/rel) for rel in (
        "host-state-v1.txt","profiles-v1.txt",
        "saves/profile-"+profile+"/save.srm",
        "saves/profile-"+profile+"/host-profile.txt"))

    def progress(raw,row):
        assert len(raw)==8192
        rider=raw[0x748]
        return {"row":row,"rider":rider,"mode":raw[0x10ad],
                "medal":raw[0x69c+16*row+rider] if row<9 and rider<16 else None,
                "flags":list(raw[0x1075+5*row:0x107a+5*row]) if row<9 else None}

    def guest_progress(directory,tag):
        w=(directory/(tag+".wram.bin")).read_bytes()
        return dict(progress((directory/(tag+".sram.bin")).read_bytes(),w[0xd0]),
                    menu=w[0x9f],active=w[0x313])

    def typed_progress(path):
        matches=re.findall(r"^tour_resume=([^\r\n]*)$",path.read_text(),re.M)
        assert len(matches)==1
        if not matches[0]: return None
        match=re.fullmatch(r"([0-9]{1,2}):([0-8]):([0-3]):([01]{5})",matches[0])
        assert match and int(match[1])<16
        flags=[int(f) for f in match[4]]
        assert 0<sum(flags)<5
        return {"rider":int(match[1]),"row":int(match[2]),
                "medal":int(match[3]),"flags":flags}

    def observer_lines(log):
        return re.findall(r"^UR_BALDOSA_EARNED_TOUR_TRACE frame=\d+ previous_frame=\d+ menu=[0-9a-f]{2} active=\d+ course=\d+ players=\d+ owned=[01] authentic=[01] named=[01] replay=[01] mode=\d+ row=\d+ rider=\d+ medal=\d+ flags=[0-9a-f]{2}$",log,re.M)[:512]

    def tour_events(log):
        patterns=(
            r"^UR_BALDOSA_LIVE_TOUR_(?:SAVE|COMPLETION) status=(?:committed|refused) rider=\d+ tour=\d+ host_frame=\d+$",
            r"^UR_BALDOSA_NATIVE_TOUR (?:play_actions_opened=1|play_admission_refused=1|route_requested=(?:resume|restart|next_event) rider=\d+ row=\d+|route_settled=(?:resume|restart) menu=f6 rider=\d+ row=\d+|next_event_restored=1 menu=f6 rider=\d+ row=\d+ slot=\d+|next_event_entered=1 course=\d+ rider=\d+ row=\d+|route_rejected=[a-z_0-9-]+ snapshot_retained=1)$",
            r"^UR_BALDOSA_MODERN_ROOT stock_entered players=\d+ menu=[0-9a-f]{2}$",
            r"^UR_BALDOSA_TOUR_WITNESS mode=(?:43|50|51) edge=\d+ panel=\d+$")
        return [line for line in log.splitlines()
                if any(re.fullmatch(pattern,line) for pattern in patterns)][:64]

    samples={tag:guest_progress(dump,tag) for tag in
             ("race-entered","result-onset","save-minus-one","save-frame",
              "save-plus-one","original-follow-32")}
    final=samples["original-follow-32"]
    row=final["row"]
    projection={"samples":samples,
                "zoo_row_at_cut":progress(resume_disk.read_bytes(),0),
                "selected_row_at_cut":progress(resume_disk.read_bytes(),row),
                "typed_at_cut":typed_progress(resume_save/"host-profile.txt"),
                "observer_transitions":observer_lines(log),
                "observer_trace_capped":"UR_BALDOSA_EARNED_TOUR_TRACE capped=1" in log,
                "tour_events":tour_events(log)}
    (out/"tour-progression.json").write_text(json.dumps(projection,indent=2)+"\n")
    # A repaired profile now opens Play actions rather than directly entering
    # stock. Exercise actual Resume on the verified isolated copy, and use
    # its cold guest/disk rank tables for the same durability controls.
    work,user,save,disk=resume_work,resume_user,resume_save,resume_disk
    config=work/"config.ini"
    config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
    resume_log,resume_dump=run("resume-cold",
        "turbo on\nuntil 009F == D7 3600\ndump resume-root\nwait 1200\ndump resume-follow\nquit\n",
        smoke="43",require_stock=False)
    loaded=p.decode_qa01_crawler_battery_sram(resume_dump/"resume-follow.sram.bin",1)
    shutil.copyfile(disk,out/"cold-exit.sram.bin")
    after=p.decode_qa01_crawler_battery_sram(disk,1)
    durable=p.validate_zoo_cold_record(earned,live,2510,0)
    cold_earned=p.validate_zoo_cold_record(earned,loaded,2510,0)
    cold_exit_earned=p.validate_zoo_cold_record(earned,after,2510,0)
    cold_default=p.validate_zoo_cold_record(baseline,loaded,60000,16)
    # Verify that the genuine guest changed only the expected rank, rather
    # than silently accepting collateral record/holder changes across courses.
    before_bytes=(dump/"race-entered.sram.bin").read_bytes()
    earned_bytes=(dump/"original-follow-32.sram.bin").read_bytes()
    changed_words=[i for i in range(150) if before_bytes[0x422+2*i:0x424+2*i]!=earned_bytes[0x422+2*i:0x424+2*i]]
    changed_holders=[i for i in range(150) if before_bytes[0x550+i]!=earned_bytes[0x550+i]]
    typed_changed=json.loads((out/"earned-cut.json").read_text())["typed_changed"]
    # Preserve raw evidence and classify only after the cold process completed.
    # A checksum-invalid or unexpected disk must never become a passing witness.
    report={"entry":entry,"result":result,"follow":follow,"input_frames":len(actual),"input_match":True,"unearned":neg,"unearned_live_disk":negdisk,"unearned_cold":negcold,"baseline":baseline,"earned":earned,"live_disk":live,"cold":loaded,"cold_exit_disk":after,"earned_durable":durable,"cold_earned":cold_earned,"cold_exit_earned":cold_exit_earned,"cold_default":cold_default,"live_is_raw_seed":sha(out/"earned-live-disk.sram.bin")==sha(seed),"no_phantom_race_record":not list(work.rglob("*.urrun")),"scope":"trace-disabled actual packaged Win32 PE; named Modern diagnostic, native root handoff, raw/typed authority; no physical or gate credit","usa_course_credit":0}
    (out/"cut-verdict.json").write_text(json.dumps(report,indent=2)+"\n")
    assert report["no_phantom_race_record"]
    # Admission evidence must identify the actual pre-kill completed guest frame.
    writes=re.findall(r"^UR_BALDOSA_LIVE_CIRCUIT_SAVE status=(\w+) host_frame=(\d+)$",log,re.M)
    assert not re.search(r"^UR_BALDOSA_LIVE_CIRCUIT_SAVE ",neglog,re.M)
    assert not re.search(r"^UR_BALDOSA_LIVE_CIRCUIT_SAVE ",negcoldlog,re.M)
    assert not re.search(r"^UR_BALDOSA_LIVE_CIRCUIT_SAVE ",resume_log,re.M)
    report["changed_rank_word_indices"]=changed_words
    report["changed_rank_holder_indices"]=changed_holders
    report["earned_typed_changed"]=typed_changed
    report["actual_live_save_witness"]=writes
    # Prior run committed at result +12, not the later +32 sample. Preserve
    # exact byte comparison, now at the acknowledged save frame; distinguish
    # subsequent guest changes and cold initialization without exposing bytes.
    live_bytes=(out/"earned-live-disk.sram.bin").read_bytes()
    def compare_sample(path):
        data=path.read_bytes()
        assert len(data)==len(live_bytes)==8192
        offsets=[i for i,(a,b) in enumerate(zip(live_bytes,data)) if a!=b]
        return {"sha256":hashlib.sha256(data).hexdigest(),
                "different_bytes":len(offsets),
                "different_offsets":offsets[:64],
                "offsets_truncated":len(offsets)>64}
    report["live_raw_exact_guest"]=earned["sram_sha256"]==live["sram_sha256"]
    report["save_boundary_samples"]={tag:dict(
        compare_sample(dump/(tag+".sram.bin")),
        host_frame=p.observed_dump_frame(log,tag))
        for tag in ("save-minus-one","save-frame","save-plus-one",
                    *(f"tail-{i:02d}" for i in range(14,33)),
                    "original-follow-32")}
    report["cold_disk_comparison"]=compare_sample(out/"cold-exit.sram.bin")
    tour_writes=re.findall(r"^UR_BALDOSA_LIVE_TOUR_SAVE status=(\w+) rider=(\d+) tour=(\d+) host_frame=(\d+)$",log,re.M)
    report["actual_live_tour_save_witness"]=tour_writes
    report["rank_save_guest_frame_valid"]=(
        len(writes)==1 and writes[0][0]=="committed"
        and report["save_boundary_samples"]["save-frame"]["host_frame"]==int(writes[0][1])
        and p.validate_zoo_cold_record(earned,
            p.decode_qa01_crawler_battery_sram(dump/"save-frame.sram.bin",1),2510,0))
    # The later earned-tour publication legitimately supersedes the rank
    # save. Compare full disk bytes to the last acknowledged frame only;
    # no masking or arbitrary selection of an agreeing unacknowledged frame.
    latest=int(writes[0][1]) if len(writes)==1 and writes[0][0]=="committed" else -1
    if len(tour_writes)==1 and tour_writes[0][:3]==("committed","0","0"):
        latest=int(tour_writes[0][3])
    report["latest_acknowledged_save_frame"]=latest
    report["live_raw_exact_commit_frame"]=any(
        sample["host_frame"]==latest and sample["different_bytes"]==0
        for sample in report["save_boundary_samples"].values())
    (out/"cut-verdict.json").write_text(json.dumps(report,indent=2)+"\n")
    assert len(writes)==1 and writes[0][0]=="committed" and result<int(writes[0][1])<=follow,writes
    assert changed_words==[1] and changed_holders==[1],"unexpected ranked table mutation"
    # Publish progression evidence before asserting the positive result,
    # so the old missing-continuation failure stays diagnostically useful.
    projection["cold_root"]=guest_progress(resume_dump,"resume-root")
    projection["cold_follow"]=guest_progress(resume_dump,"resume-follow")
    projection["cold_events"]=tour_events(resume_log)
    projection["cold_observer_transitions"]=observer_lines(resume_log)
    projection["typed_after_cold"]=typed_progress(save/"host-profile.txt")
    identity={k:final[k] for k in ("rider","row","medal","flags")}
    baseline_row=samples["race-entered"]
    earned_qualification=(final["mode"]==1 and final["rider"]<16
        and row==0 and final["medal"] in range(4)
        and all(f in (0,1) for f in final["flags"])
        and 0<sum(final["flags"])<5 and final["flags"][1]==1
        and baseline_row["row"]==row and baseline_row["flags"][1]==0)
    projection["earned_unfinished_zoo_qualification"]=earned_qualification
    projection["typed_matches_earned"]=projection["typed_at_cut"]==identity
    projection["cold_resume_settled"]=any(
        "route_settled=resume" in line for line in projection["cold_events"])
    projection["cold_row_matches_earned"]=all(
        projection["cold_follow"][k]==identity[k] for k in identity)
    (out/"tour-progression.json").write_text(json.dumps(projection,indent=2)+"\n")
    assert typed_changed and durable and cold_earned and cold_exit_earned and report["rank_save_guest_frame_valid"] and report["live_raw_exact_commit_frame"],"earned rank recovery or exact acknowledged save-frame identity failed"
    assert earned_qualification,"expected genuine unfinished Zoo qualification not observed"
    assert len(tour_writes)==1 and tour_writes[0][:3]==("committed","0","0") and int(writes[0][1])<latest<=follow,"missing or unexpected earned-tour publication"
    assert not re.search(r"^UR_BALDOSA_LIVE_TOUR_SAVE ",neglog,re.M)
    assert not re.search(r"^UR_BALDOSA_LIVE_TOUR_SAVE ",negcoldlog,re.M)
    assert not re.search(r"^UR_BALDOSA_LIVE_TOUR_SAVE ",resume_log,re.M)
    assert projection["typed_matches_earned"] and projection["cold_resume_settled"] and projection["cold_row_matches_earned"] and projection["typed_after_cold"]==identity and projection["cold_follow"]["menu"]==0xf6,"earned tour continuation missing or not resumed"
    assert projection["selected_row_at_cut"]["flags"]==identity["flags"],"raw tour row was not published"


    # Distinct player journey: start the next actual event from the same
    # genuinely earned cut, rather than treating a settled menu as play.
    # Reuse the first cold route's observed cursor; assert it on the new
    # isolated copy before issuing ordinary directional/confirm input.
    next_work=root/"cold-next-bowl"
    next_work.mkdir()
    next_user=next_work/"user"
    cut_user=root/"earned"/"user"
    shutil.copytree(cut_user,next_user)
    rels=("host-state-v1.txt","profiles-v1.txt",
          "saves/profile-"+profile+"/save.srm",
          "saves/profile-"+profile+"/host-profile.txt")
    assert all(sha(cut_user/rel)==sha(next_user/rel) for rel in rels)
    work,user=next_work,next_user
    save=user/"saves"/("profile-"+profile)
    disk=save/"save.srm"
    assert sha(disk)==sha(out/"earned-live-disk.sram.bin")
    config=work/"config.ini"
    config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
    cursor=(resume_dump/"resume-follow.wram.bin").read_bytes()[0x9b]
    assert 0<=cursor<5
    selection="".join("press "+("down" if cursor<2 else "up")+" 2\nwait 12\n"
                      for _ in range(abs(2-cursor)))
    # Bowl source entry 8620, scored Stunt result 11985; prior paired
    # reference/native run 52098438575 yielded 764, but the new cold
    # route has a different history. Do not assume that score.
    bowl_entry,bowl_duration,bowl_tail=8620,3365,32
    off=meta["controller_data_offset"]+2*bowl_entry
    bowl_raw=data[off:off+2*(bowl_duration+bowl_tail)]
    bowl_words=[movie.translate_mask(v[0]) for v in struct.iter_unpack("<H",bowl_raw)]
    assert len(bowl_words)==bowl_duration+bowl_tail
    next_script=("turbo on\nuntil 009F == D7 3600\ndump next-root\n"
        "wait 1200\ndump next-select\nuntil 009F == F6 1\n"
        +f"until 009B == {cursor:02X} 1\n"+selection+
        "until 009B == 02 600\nwait 30\npress a 2\n"
        "until 009F == 16 1200\nwait 60\npress a 2\n"
        "until 0313 == 01 1800\ndump next-entry\n"+
        encode(bowl_words[:3295])+"dump next-tally\n"+
        encode(bowl_words[3295:bowl_duration])+"dump next-result\n"+
        encode(bowl_words[bowl_duration:])+"dump next-follow\nquit\n")
    next_receipt={"source_movie_entry":bowl_entry,"source_movie_result":11985,
        "reference_run":52098438575,"observed_selection_cursor":cursor,
        "source_window_sha256":hashlib.sha256(bowl_raw).hexdigest(),
        "expected_input_frames":len(bowl_words),"scope":
        "actual cold resume followed by ordinary Bowl selection and recorded inputs; score may differ from earlier continuous original route"}
    try:
        next_log,next_dump=run("next-bowl",next_script,smoke="43",require_stock=False)
    finally:
        next_dump=work/"next-bowl-dump"
        next_log_path=out/"next-bowl.log"
        next_log=next_log_path.read_text(errors="replace") if next_log_path.exists() else ""
        next_receipt["events"]=tour_events(next_log)
        next_receipt["observer_transitions"]=observer_lines(next_log)
        next_receipt["route_commands"]=[line for line in next_log.splitlines()
            if re.fullmatch(r"script f=\d+ (?:dump next-[a-z]+ ok|quit)",line)][:16]
        next_samples={}
        for tag in ("next-root","next-select","next-entry","next-tally","next-result","next-follow"):
            if not all((next_dump/(tag+ext)).is_file() for ext in (".sram.bin",".wram.bin")):
                continue
            state=guest_progress(next_dump,tag)
            w=(next_dump/(tag+".wram.bin")).read_bytes()
            state.update(cursor=w[0x9b],track=w[0xce],
                zoo_rank=p.decode_qa01_crawler_battery_sram(next_dump/(tag+".sram.bin"),1),
                bowl_rank=p.decode_qa01_crawler_battery_sram(next_dump/(tag+".sram.bin"),2))
            next_samples[tag]=state
        next_receipt["samples"]=next_samples
        next_receipt["typed_after_exit"]=typed_progress(save/"host-profile.txt")
        next_receipt["disk_after_exit"]=progress(disk.read_bytes(),0)
        if "next-entry" in next_samples and "next-follow" in next_samples:
            start=p.observed_dump_frame(next_log,"next-entry")
            finish=p.observed_dump_frame(next_log,"next-follow")
            actual_bowl=[(int(f),int(w,16)) for f,w in re.findall(
                r"^UR_NOGAP_GUEST frame=(\d+) word=([0-9a-fA-F]{8})$",next_log,re.M)
                if start<int(f)<=finish]
            next_receipt["actual_input_frames"]=len(actual_bowl)
            next_receipt["input_match"]=(finish-start==len(bowl_words) and
                actual_bowl==[(start+i+1,0x40000000|w) for i,w in enumerate(bowl_words)])
        (out/"resumed-bowl.json").write_text(json.dumps(next_receipt,indent=2)+"\n")
    assert any("route_settled=resume" in line for line in next_receipt["events"])
    for tag in ("next-select","next-entry","next-follow"):
        assert next_samples[tag]["flags"][1]==1, "earned Zoo flag lost after cold resume"
        assert next_samples[tag]["row"]==0 and next_samples[tag]["rider"]==0
        assert next_samples[tag]["zoo_rank"]["crawler_record_three_ranks"]==earned["crawler_record_three_ranks"]
    assert next_samples["next-entry"]["track"]==2 and next_samples["next-entry"]["active"]==1
    assert next_receipt["input_match"]
    # A different score/settlement timing is a diagnostic outcome, not by
    # itself a defect; require a genuine terminal state before claiming one.
    if next_samples["next-result"]["menu"]==0x18 and next_samples["next-result"]["active"]!=1:
        next_receipt["settled_result_observed"]=True
    else:
        next_receipt["settled_result_observed"]=False
    end_flags=next_samples["next-follow"]["flags"]
    expected_identity={**identity,"flags":end_flags}
    next_receipt["new_bowl_qualification"]=end_flags[2]==1
    next_receipt["preserved_on_exit"]=(next_receipt["typed_after_exit"]==expected_identity
        and next_receipt["disk_after_exit"]["flags"]==end_flags)
    (out/"resumed-bowl.json").write_text(json.dumps(next_receipt,indent=2)+"\n")
    # The exact registered input window has now demonstrated a genuine
    # settled qualifying Bowl result on the cold route. Fail closed if
    # that journey regresses; retain the receipt above to distinguish
    # changed gameplay/timing from persistence failure.
    assert next_receipt["settled_result_observed"],"Bowl result not settled at registered frame"
    assert next_samples["next-entry"]["flags"][2]==0 and next_receipt["new_bowl_qualification"],"expected newly earned Bowl qualification not observed"
    assert next_receipt["preserved_on_exit"],"resumed tour progression not preserved on normal exit"
    assert all(next_receipt["disk_after_exit"][k]==expected_identity[k]
               for k in ("row","rider","medal","flags")),"raw tour identity changed on exit"
    bowl_rank=next_samples["next-follow"]["bowl_rank"]
    assert bowl_rank["record_table_checksum_matches_at_sample"]
    best=bowl_rank["crawler_record_three_ranks"][0]
    assert best["holder_index"]==identity["rider"] and best["value_word"]>0,"earned Bowl rank missing"

    # Distinct Race-family journey: cold resume after two genuinely earned
    # flags, then complete Switcher using the registered original input.
    # Survey the selection cursor on an isolated copy, not on the save
    # subsequently used for the gameplay process.
    bowl_user=user
    bowl_before={rel:sha(bowl_user/rel) for rel in rels}
    survey_work=root/"cold-switcher-survey"
    survey_work.mkdir()
    survey_user=survey_work/"user"
    shutil.copytree(bowl_user,survey_user)
    assert all(sha(survey_user/rel)==v for rel,v in bowl_before.items())
    work,user=survey_work,survey_user
    save=user/"saves"/("profile-"+profile)
    disk=save/"save.srm"
    config=work/"config.ini"
    config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
    survey_log,survey_dump=run("switcher-survey",
        "turbo on\nuntil 009F == D7 3600\nwait 1200\ndump switcher-select\nquit\n",
        smoke="43",require_stock=False)
    survey_state=guest_progress(survey_dump,"switcher-select")
    survey_cursor=(survey_dump/"switcher-select.wram.bin").read_bytes()[0x9b]
    switcher_receipt={"survey_state":survey_state,"survey_cursor":survey_cursor,
        "survey_events":tour_events(survey_log),"source_movie_entry":12327,
        "source_movie_result":17030,"reference_run":52112769399,
        "scope":"actual cold resume after Zoo and Bowl, followed by ordinary Switcher selection and original input; result timing and score are not assumed"}
    (out/"resumed-switcher.json").write_text(json.dumps(switcher_receipt,indent=2)+"\n")
    assert any("route_settled=resume" in line for line in switcher_receipt["survey_events"])
    assert survey_state["menu"]==0xf6 and survey_state["flags"]==end_flags
    assert 0<=survey_cursor<5
    race_work=root/"cold-next-switcher"
    race_work.mkdir()
    race_user=race_work/"user"
    shutil.copytree(bowl_user,race_user)
    assert all(sha(race_user/rel)==v for rel,v in bowl_before.items())
    work,user=race_work,race_user
    save=user/"saves"/("profile-"+profile)
    disk=save/"save.srm"
    config=work/"config.ini"
    config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
    select_switcher="".join("press "+("down" if survey_cursor<3 else "up")+" 2\nwait 12\n"
                          for _ in range(abs(3-survey_cursor)))
    race_entry,race_duration,race_tail=12327,4703,72
    off=meta["controller_data_offset"]+2*race_entry
    race_raw=data[off:off+2*(race_duration+race_tail)]
    race_words=[movie.translate_mask(v[0]) for v in struct.iter_unpack("<H",race_raw)]
    assert len(race_words)==race_duration+race_tail
    race_script=("turbo on\nuntil 009F == D7 3600\nwait 1200\ndump switcher-select\n"
        "until 009F == F6 1\n"+f"until 009B == {survey_cursor:02X} 1\n"+
        select_switcher+"until 009B == 03 600\nwait 30\npress a 2\n"
        "until 009F == 16 1200\nwait 60\npress a 2\n"
        "until 0313 == 01 1800\ndump switcher-entry\n"+
        encode(race_words[:race_duration])+"dump switcher-result\n"+
        encode(race_words[race_duration:race_duration+8])+"dump switcher-plus8\n"+
        encode(race_words[race_duration+8:race_duration+32])+"dump switcher-plus32\n"+
        encode(race_words[race_duration+32:])+"dump switcher-follow\nquit\n")
    switcher_receipt.update(source_window_sha256=hashlib.sha256(race_raw).hexdigest(),
        expected_input_frames=len(race_words))
    before_runs={str(p.relative_to(user)):sha(p) for p in user.rglob("*.urrun") if p.is_file()}
    race_samples={}
    try:
        race_log,race_dump=run("next-switcher",race_script,smoke="43",require_stock=False)
    finally:
        race_dump=work/"next-switcher-dump"
        race_log_path=out/"next-switcher.log"
        race_log=race_log_path.read_text(errors="replace") if race_log_path.exists() else ""
        switcher_receipt["events"]=tour_events(race_log)
        switcher_receipt["observer_transitions"]=observer_lines(race_log)
        for tag in ("switcher-select","switcher-entry","switcher-result","switcher-plus8",
                    "switcher-plus32","switcher-follow"):
            if not all((race_dump/(tag+ext)).is_file() for ext in (".sram.bin",".wram.bin")):
                continue
            state=guest_progress(race_dump,tag)
            w=(race_dump/(tag+".wram.bin")).read_bytes()
            state.update(track=w[0xce],
                ranks={str(t):p.decode_qa01_crawler_battery_sram(race_dump/(tag+".sram.bin"),t)
                       for t in (1,2,3)})
            race_samples[tag]=state
        switcher_receipt["samples"]=race_samples
        switcher_receipt["typed_after_exit"]=typed_progress(save/"host-profile.txt")
        switcher_receipt["disk_after_exit"]=progress(disk.read_bytes(),0)
        after_runs={str(p.relative_to(user)):sha(p) for p in user.rglob("*.urrun") if p.is_file()}
        switcher_receipt["run_files"]={"before_count":len(before_runs),"after_count":len(after_runs),
            "previous_preserved":all(after_runs.get(k)==v for k,v in before_runs.items()),
            "new_sha256":[v for k,v in after_runs.items() if k not in before_runs]}
        if "switcher-entry" in race_samples and "switcher-follow" in race_samples:
            start=p.observed_dump_frame(race_log,"switcher-entry")
            finish=p.observed_dump_frame(race_log,"switcher-follow")
            actual_race=[(int(f),int(w,16)) for f,w in re.findall(
                r"^UR_NOGAP_GUEST frame=(\d+) word=([0-9a-fA-F]{8})$",race_log,re.M)
                if start<int(f)<=finish]
            switcher_receipt["actual_input_frames"]=len(actual_race)
            switcher_receipt["input_match"]=(finish-start==len(race_words) and
                actual_race==[(start+i+1,0x40000000|w) for i,w in enumerate(race_words)])
        (out/"resumed-switcher.json").write_text(json.dumps(switcher_receipt,indent=2)+"\n")
    assert any("route_settled=resume" in line for line in switcher_receipt["events"])
    assert race_samples["switcher-entry"]["track"]==3 and race_samples["switcher-entry"]["active"]==1
    assert switcher_receipt["input_match"]
    for tag in ("switcher-select","switcher-entry","switcher-follow"):
        s=race_samples[tag]
        assert s["row"]==0 and s["rider"]==0 and s["flags"][1:3]==[1,1]
        assert s["ranks"]["1"]["crawler_record_three_ranks"]==earned["crawler_record_three_ranks"]
        assert s["ranks"]["2"]["crawler_record_three_ranks"]==bowl_rank["crawler_record_three_ranks"]
    # Distinguish a missed observation window or different outcome from
    # persistence failure. Keep all sampled states in the bounded receipt.
    switcher_receipt["settled_result_observed"]=any(
        race_samples[tag]["menu"]==0x99 and race_samples[tag]["active"]!=1
        for tag in ("switcher-result","switcher-plus8","switcher-plus32","switcher-follow"))
    race_final=race_samples["switcher-follow"]
    switcher_receipt["new_switcher_qualification"]=race_final["flags"][3]==1
    expected_race_identity={**identity,"flags":race_final["flags"]}
    switcher_receipt["preserved_on_exit"]=(switcher_receipt["typed_after_exit"]==expected_race_identity
        and all(switcher_receipt["disk_after_exit"][k]==expected_race_identity[k]
                for k in ("row","rider","medal","flags")))
    (out/"resumed-switcher.json").write_text(json.dumps(switcher_receipt,indent=2)+"\n")
    assert switcher_receipt["settled_result_observed"],"Switcher result not observed within registered window"
    # This registered cold route has actually earned Switcher qualification.
    # A different outcome warrants investigation; do not silently accept
    # a route that no longer demonstrates the qualifying journey.
    assert race_samples["switcher-entry"]["flags"][3]==0 and switcher_receipt["new_switcher_qualification"],"expected newly earned Switcher qualification not observed"
    assert race_final["menu"]==0xf6,"Switcher did not return to tour selection"
    assert switcher_receipt["preserved_on_exit"],"resumed Race tour progression not preserved"
    assert switcher_receipt["run_files"]["previous_preserved"]
    race_rank=race_final["ranks"]["3"]
    assert race_rank["record_table_checksum_matches_at_sample"]
    best_race=race_rank["crawler_record_three_ranks"][0]
    assert best_race["holder_index"]==identity["rider"] and 0<best_race["value_word"]<60000,"earned Switcher rank missing"
    assert len(switcher_receipt["run_files"]["new_sha256"])==1,"expected one new completed Race archive"
    # A changed outcome is not itself a persistence failure. Compare the
    # actual earned rank at follow-through with the fresh on-disk table.
    assert p.decode_qa01_crawler_battery_sram(disk,3)["crawler_record_three_ranks"]==race_rank["crawler_record_three_ranks"]

    # Isolate the four-event branch from the subsequent private replay test.
    three_event_context=work,user,save,disk,config
    # Fourth genuinely earned qualification, on a copy of the three-event
    # continuation. Prior stages are setup, not new independent evidence.
    three_user=user
    before={rel:sha(three_user/rel) for rel in rels}
    def archive_hashes(folder):
        return {str(x.relative_to(folder)):sha(x) for x in (folder/"runs"/profile).rglob("*") if x.is_file()}
    previous_archives=archive_hashes(three_user)
    expected_before=[0,1,1,1,0]
    assert typed_progress(save/"host-profile.txt")["flags"]==expected_before
    receipt={"scope":"cold ordinary Dragster following three genuinely earned Crawler qualifications; no seeded flags, no full-tour claim","passed":False}
    receipt_path=out/"resumed-dragster.json"
    def retain():
        receipt_path.write_text(json.dumps(receipt,indent=2)+"\n")
    retain()
    def clone(name):
        w=root/name
        w.mkdir()
        u=w/"user"
        shutil.copytree(three_user,u)
        assert before=={rel:sha(u/rel) for rel in rels}
        assert previous_archives==archive_hashes(u)
        c=w/"config.ini"
        c.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
        s=u/"saves"/("profile-"+profile)
        return w,u,s,s/"save.srm",c
    work,user,save,disk,config=clone("dragster-survey")
    survey_log,survey_dump=run("dragster-survey",
        "turbo on\nuntil 009F == D7 3600\nwait 1200\ndump dragster-select\nquit\n",
        smoke="43",require_stock=False)
    survey=guest_progress(survey_dump,"dragster-select")
    cursor=(survey_dump/"dragster-select.wram.bin").read_bytes()[0x9b]
    receipt.update(survey=survey,cursor=cursor,survey_events=tour_events(survey_log))
    retain()
    assert survey["menu"]==0xf6 and survey["flags"]==expected_before and 0<=cursor<5
    assert any("route_settled=resume" in line for line in receipt["survey_events"])
    work,user,save,disk,config=clone("cold-next-dragster")
    # Registered original movie entry/result 794/2874; independent paired
    # run 52072117536 established a positive 25.08s player-owned result.
    # A cold route has a different history, so do not require that time.
    entry_frame,duration,tail=794,2080,72
    source_window=movie.window(data,meta,entry_frame,duration+tail)
    offset=meta["controller_data_offset"]+entry_frame*2
    raw=data[offset:offset+2*(duration+tail)]
    drag_words=[movie.translate_mask(v[0]) for v in struct.iter_unpack("<H",raw)]
    assert len(drag_words)==duration+tail
    assert hashlib.sha256(raw).hexdigest()==source_window["raw_controller_window_sha256"]
    selection="".join("press up 2\nwait 12\n" for _ in range(cursor))
    route=("turbo on\nuntil 009F == D7 3600\nwait 1200\ndump dragster-select\n"
        "until 009F == F6 1\n"+f"until 009B == {cursor:02X} 1\n"+selection+
        "until 009B == 00 600\nwait 30\npress a 2\n"
        "until 009F == 16 1200\nwait 60\npress a 2\n"
        "until 0313 == 01 1800\ndump dragster-entry\n"+
        encode(drag_words[:duration])+"dump dragster-result\n"+
        encode(drag_words[duration:duration+8])+"dump dragster-plus8\n"+
        encode(drag_words[duration+8:duration+32])+"dump dragster-plus32\n"+
        encode(drag_words[duration+32:])+"dump dragster-follow\n"+
        "wait 180\ndump dragster-settle\nquit\n")
    receipt.update(source_movie_entry=entry_frame,source_movie_result=2874,
        reference_run=52072117536,source_window_sha256=hashlib.sha256(raw).hexdigest(),
        expected_input_frames=len(drag_words))
    retain()
    samples={}
    try:
        drag_log,drag_dump=run("next-dragster",route,smoke="43",require_stock=False)
    finally:
        drag_dump=work/"next-dragster-dump"
        logfile=out/"next-dragster.log"
        drag_log=logfile.read_text(errors="replace") if logfile.is_file() else ""
        receipt.update(events=tour_events(drag_log),observer_transitions=observer_lines(drag_log))
        for tag in ("dragster-select","dragster-entry","dragster-result","dragster-plus8",
                    "dragster-plus32","dragster-follow","dragster-settle"):
            if not all((drag_dump/(tag+ext)).is_file() for ext in (".sram.bin",".wram.bin")):
                continue
            w=(drag_dump/(tag+".wram.bin")).read_bytes()
            state=guest_progress(drag_dump,tag)
            state.update(track=w[0xce],ranks={str(t):p.decode_qa01_crawler_battery_sram(
                drag_dump/(tag+".sram.bin"),t) for t in range(4)})
            samples[tag]=state
        receipt.update(samples=samples,typed_after_exit=typed_progress(save/"host-profile.txt"),
            disk_after_exit=progress(disk.read_bytes(),0),
            source_preserved=(before=={rel:sha(three_user/rel) for rel in rels}
                and previous_archives==archive_hashes(three_user)))
        after_archives=archive_hashes(user)
        receipt["archive_previous_preserved"]=all(after_archives.get(k)==v for k,v in previous_archives.items())
        receipt["new_run_count"]=sum(k not in previous_archives and k.endswith(".urrun") for k in after_archives)
        if "dragster-entry" in samples and "dragster-follow" in samples:
            first=p.observed_dump_frame(drag_log,"dragster-entry")
            last=p.observed_dump_frame(drag_log,"dragster-follow")
            actual=[(int(f),int(w,16)) for f,w in re.findall(
                r"^UR_NOGAP_GUEST frame=(\d+) word=([0-9a-fA-F]{8})$",drag_log,re.M)
                if first<int(f)<=last]
            receipt.update(actual_input_frames=len(actual),input_match=(last-first==len(drag_words)
                and actual==[(first+i+1,0x40000000|w) for i,w in enumerate(drag_words)]))
        retain()
    assert any("route_settled=resume" in line for line in receipt["events"])
    assert samples["dragster-entry"]["track"]==0 and samples["dragster-entry"]["active"]==1
    assert samples["dragster-entry"]["flags"]==expected_before and receipt["input_match"]
    assert any(samples[t]["menu"]==0x99 and samples[t]["active"]!=1 for t in
        ("dragster-result","dragster-plus8","dragster-plus32","dragster-follow","dragster-settle"))
    final=samples["dragster-settle"]
    new_identity={**identity,"flags":[1,1,1,1,0]}
    assert all(final[k]==v for k,v in new_identity.items())
    assert receipt["typed_after_exit"]==new_identity
    assert all(receipt["disk_after_exit"][k]==v for k,v in new_identity.items())
    rank=final["ranks"]["0"]
    best=rank["crawler_record_three_ranks"][0]
    assert rank["record_table_checksum_matches_at_sample"] and best["holder_index"]==identity["rider"]
    assert 0<best["value_word"]<60000
    assert p.decode_qa01_crawler_battery_sram(disk,0)["crawler_record_three_ranks"]==rank["crawler_record_three_ranks"]
    for t in ("1","2","3"):
        assert final["ranks"][t]["crawler_record_three_ranks"]==race_final["ranks"][t]["crawler_record_three_ranks"]
    assert receipt["source_preserved"] and receipt["archive_previous_preserved"] and receipt["new_run_count"]==1
    # Actual restart from the new four-event continuation, not just disk read.
    cold_log,cold_dump=run("dragster-cold",
        "turbo on\nuntil 009F == D7 3600\nwait 1200\ndump four-earned\nquit\n",
        smoke="43",require_stock=False)
    receipt.update(cold_events=tour_events(cold_log),cold_state=guest_progress(cold_dump,"four-earned"),
        cold_typed=typed_progress(save/"host-profile.txt"))
    retain()
    assert any("route_settled=resume" in line for line in receipt["cold_events"])
    assert receipt["cold_state"]["menu"]==0xf6 and all(receipt["cold_state"][k]==v for k,v in new_identity.items())
    assert receipt["cold_typed"]==new_identity
    receipt["passed"]=True
    retain()

    # Distinct pre-result interruption: ordinary stock selection of the
    # remaining Monster from the genuine four-earned career. The earlier
    # fixed racing attempt did not establish an ordinary quit/cold recovery.
    four_user=user
    four_before={rel:sha(four_user/rel) for rel in rels}
    four_archives=archive_hashes(four_user)
    four_raw=disk.read_bytes()
    four_ranks={t:p.decode_qa01_crawler_battery_sram(disk,t)["crawler_record_three_ranks"]
                for t in range(5)}
    monster_cursor=(cold_dump/"four-earned.wram.bin").read_bytes()[0x9b]
    assert 0<=monster_cursor<5
    monster_receipt={"scope":"ordinary cold Resume, manual Monster selection, active race quit before result, then cold Resume; no automatic Next Event or fifth qualification claim","passed":False,"cursor":monster_cursor}
    monster_path=out/"monster-interrupted.json"
    def retain_monster():
        monster_path.write_text(json.dumps(monster_receipt,indent=2)+"\n")
    retain_monster()
    work=root/"monster-interrupted"
    work.mkdir()
    user=work/"user"
    shutil.copytree(four_user,user)
    assert four_before=={rel:sha(user/rel) for rel in rels}
    assert four_archives==archive_hashes(user)
    save=user/"saves"/("profile-"+profile)
    disk=save/"save.srm"
    config=work/"config.ini"
    config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
    selection="".join("press down 2\nwait 12\n" for _ in range(4-monster_cursor))
    route=("turbo on\nuntil 009F == D7 3600\nwait 1200\ndump monster-select\n"
        "until 009F == F6 1\n"+f"until 009B == {monster_cursor:02X} 1\n"+selection+
        "until 009B == 04 600\nwait 30\npress a 2\n"
        "until 009F == 16 1200\nwait 60\npress a 2\n"
        "until 0313 == 01 1800\ndump monster-entry\n"
        "holdword 100 120\ndump monster-before-quit\nquit\n")
    def no_publication(log):
        return not re.search(r"^UR_BALDOSA_LIVE_(?:TOUR_(?:SAVE|COMPLETION)|CIRCUIT_SAVE) |^UR_RUN_RECORD CAPTURED ",log,re.M)
    def career_preserved():
        raw=disk.read_bytes()
        return (typed_progress(save/"host-profile.txt")==new_identity
            and all(progress(raw,0)[k]==v for k,v in new_identity.items())
            and raw[0x69c:0x72c]==four_raw[0x69c:0x72c]
            and raw[0x1075:0x10a2]==four_raw[0x1075:0x10a2]
            and all(p.decode_qa01_crawler_battery_sram(disk,t)["crawler_record_three_ranks"]==v
                    for t,v in four_ranks.items())
            and archive_hashes(user)==four_archives)
    try:
        monster_log,monster_dump=run("monster-interrupted",route,smoke="43",require_stock=False)
    finally:
        monster_dump=work/"monster-interrupted-dump"
        logfile=out/"monster-interrupted.log"
        monster_log=logfile.read_text(errors="replace") if logfile.is_file() else ""
        monster_samples={}
        for tag in ("monster-select","monster-entry","monster-before-quit"):
            if all((monster_dump/(tag+ext)).is_file() for ext in (".sram.bin",".wram.bin")):
                w=(monster_dump/(tag+".wram.bin")).read_bytes()
                monster_samples[tag]=dict(guest_progress(monster_dump,tag),track=w[0xce])
        monster_receipt.update(events=tour_events(monster_log),
            samples=monster_samples,no_publication=no_publication(monster_log),
            source_preserved=(four_before=={rel:sha(four_user/rel) for rel in rels}
                and four_archives==archive_hashes(four_user)))
        retain_monster()
    assert any("route_settled=resume" in line for line in monster_receipt["events"])
    assert monster_samples["monster-select"]["menu"]==0xf6
    for tag in ("monster-entry","monster-before-quit"):
        state=monster_samples[tag]
        assert state["track"]==4 and state["active"]==1
        assert all(state[k]==v for k,v in new_identity.items())
    monster_receipt["career_preserved_after_exit"]=career_preserved()
    retain_monster()
    assert monster_receipt["no_publication"] and monster_receipt["source_preserved"]
    assert monster_receipt["career_preserved_after_exit"]
    reopened_log,reopened_dump=run("monster-reopen",
        "turbo on\nuntil 009F == D7 3600\nwait 1200\ndump monster-reopened\nquit\n",
        smoke="43",require_stock=False)
    monster_receipt.update(cold_state=guest_progress(reopened_dump,"monster-reopened"),
        cold_events=tour_events(reopened_log),cold_career_preserved=career_preserved(),
        cold_no_publication=no_publication(reopened_log))
    retain_monster()
    assert any("route_settled=resume" in line for line in monster_receipt["cold_events"])
    assert monster_receipt["cold_state"]["menu"]==0xf6
    assert all(monster_receipt["cold_state"][k]==v for k,v in new_identity.items())
    assert monster_receipt["cold_career_preserved"] and monster_receipt["cold_no_publication"]
    monster_receipt["passed"]=True
    retain_monster()

    # Contextual Next Event uses a separate copy of the same untouched four-earned
    # career. Keep the manual-selection regression above independent.
    next_event_receipt={"scope":"contextual keyboard Next Event automatic Monster selection, active race quit before result, then cold Resume; no fifth qualification claim","passed":False,"cursor":monster_cursor}
    next_event_path=out/"next-event-interrupted.json"
    def retain_next_event():
        next_event_path.write_text(json.dumps(next_event_receipt,indent=2)+"\n")
    retain_next_event()
    work=root/"next-event-interrupted"
    work.mkdir()
    user=work/"user"
    shutil.copytree(four_user,user)
    assert four_before=={rel:sha(user/rel) for rel in rels}
    assert four_archives==archive_hashes(user)
    save=user/"saves"/("profile-"+profile)
    disk=save/"save.srm"
    config=work/"config.ini"
    config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
    # No guest menu-selection commands: native root owns the route until GO.
    route=("turbo on\nuntil 009F == D7 3600\n"
        "until 0313 == 01 6000\ndump monster-entry\n"
        "holdword 100 120\ndump monster-before-quit\nquit\n")
    try:
        monster_log,monster_dump=run("next-event-interrupted",route,smoke="50",require_stock=False)
    finally:
        monster_dump=work/"next-event-interrupted-dump"
        logfile=out/"next-event-interrupted.log"
        monster_log=logfile.read_text(errors="replace") if logfile.is_file() else ""
        monster_samples={}
        for tag in ("monster-entry","monster-before-quit"):
            if all((monster_dump/(tag+ext)).is_file() for ext in (".sram.bin",".wram.bin")):
                w=(monster_dump/(tag+".wram.bin")).read_bytes()
                monster_samples[tag]=dict(guest_progress(monster_dump,tag),track=w[0xce])
        next_event_receipt.update(events=tour_events(monster_log),
            samples=monster_samples,no_publication=no_publication(monster_log),
            source_preserved=(four_before=={rel:sha(four_user/rel) for rel in rels}
                and four_archives==archive_hashes(four_user)))
        retain_next_event()
    assert any("route_requested=next_event" in line for line in next_event_receipt["events"])
    assert any("next_event_restored=1" in line and "slot=4" in line for line in next_event_receipt["events"])
    assert any("next_event_entered=1 course=5 " in line for line in next_event_receipt["events"])
    assert any("mode=50 edge=3" in line for line in next_event_receipt["events"])
    assert not any("route_rejected=" in line for line in next_event_receipt["events"])
    for tag in ("monster-entry","monster-before-quit"):
        state=monster_samples[tag]
        assert state["track"]==4 and state["active"]==1
        assert all(state[k]==v for k,v in new_identity.items())
    next_event_receipt["career_preserved_after_exit"]=career_preserved()
    retain_next_event()
    assert next_event_receipt["no_publication"] and next_event_receipt["source_preserved"]
    assert next_event_receipt["career_preserved_after_exit"]
    reopened_log,reopened_dump=run("next-event-reopen",
        "turbo on\nuntil 009F == D7 3600\nwait 1200\ndump next-event-reopened\nquit\n",
        smoke="43",require_stock=False)
    next_event_receipt.update(cold_state=guest_progress(reopened_dump,"next-event-reopened"),
        cold_events=tour_events(reopened_log),cold_career_preserved=career_preserved(),
        cold_no_publication=no_publication(reopened_log))
    retain_next_event()
    assert any("route_settled=resume" in line for line in next_event_receipt["cold_events"])
    assert next_event_receipt["cold_state"]["menu"]==0xf6
    assert all(next_event_receipt["cold_state"][k]==v for k,v in new_identity.items())
    assert next_event_receipt["cold_career_preserved"] and next_event_receipt["cold_no_publication"]
    next_event_receipt["passed"]=True
    retain_next_event()


    # Independent clone of exactly the same four-earned career: escape after
    # the root restores Track Select, before the active-race handoff.
    work=root/"next-event-cancel"
    work.mkdir()
    user=work/"user"
    shutil.copytree(four_user,user)
    assert four_before=={rel:sha(user/rel) for rel in rels}
    assert four_archives==archive_hashes(user)
    save=user/"saves"/("profile-"+profile)
    disk=save/"save.srm"
    config=work/"config.ini"
    config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
    cancel_receipt={"scope":"keyboard Next Event cancellation after restored F6, before handoff; ordinary exit and cold Resume","passed":False}
    cancel_path=out/"next-event-cancel.json"
    def retain_cancel():
        cancel_path.write_text(json.dumps(cancel_receipt,indent=2)+"\n")
    retain_cancel()
    try:
        cancel_log,cancel_dump=run("next-event-cancel",
            "turbo on\nuntil 009F == D7 3600\nwait 2400\ndump cancelled\nquit\n",
            smoke="51",require_stock=False)
    finally:
        logfile=out/"next-event-cancel.log"
        cancel_log=logfile.read_text(errors="replace") if logfile.is_file() else ""
        cancel_dump=work/"next-event-cancel-dump"
        if all((cancel_dump/("cancelled"+ext)).is_file() for ext in (".sram.bin",".wram.bin")):
            cancel_receipt["sample"]=guest_progress(cancel_dump,"cancelled")
        cancel_receipt.update(events=tour_events(cancel_log),
            no_publication=no_publication(cancel_log),
            source_preserved=(four_before=={rel:sha(four_user/rel) for rel in rels}
                and four_archives==archive_hashes(four_user)))
        retain_cancel()
    events=cancel_receipt["events"]
    requested=next(i for i,line in enumerate(events) if "route_requested=next_event" in line)
    restored=next(i for i,line in enumerate(events) if "next_event_restored=1" in line and "slot=4" in line)
    cancelled=next(i for i,line in enumerate(events) if "route_rejected=cancelled snapshot_retained=1" in line)
    assert requested<restored<cancelled
    assert any("mode=51 edge=4" in line for line in events)
    assert not any("next_event_entered=1" in line for line in events)
    assert cancel_receipt["sample"]["active"]!=1
    cancel_receipt["career_preserved_after_exit"]=career_preserved()
    retain_cancel()
    assert cancel_receipt["no_publication"] and cancel_receipt["source_preserved"]
    assert cancel_receipt["career_preserved_after_exit"]
    reopened_log,reopened_dump=run("next-event-cancel-reopen",
        "turbo on\nuntil 009F == D7 3600\nwait 1200\ndump cancelled-reopened\nquit\n",
        smoke="43",require_stock=False)
    cancel_receipt.update(cold_state=guest_progress(reopened_dump,"cancelled-reopened"),
        cold_events=tour_events(reopened_log),cold_career_preserved=career_preserved(),
        cold_no_publication=no_publication(reopened_log))
    retain_cancel()
    assert any("route_settled=resume" in line for line in cancel_receipt["cold_events"])
    assert cancel_receipt["cold_state"]["menu"]==0xf6
    assert all(cancel_receipt["cold_state"][k]==v for k,v in new_identity.items())
    assert cancel_receipt["cold_career_preserved"] and cancel_receipt["cold_no_publication"]
    cancel_receipt["passed"]=True
    retain_cancel()
    work,user,save,disk,config=three_event_context

    # New QA11 discriminator: use the actual earned Switcher archive above
    # as the source of a cold Records -> Replay journey. Do not inject a run,
    # fabricate a qualification, or alter the source user's authority.
    replay_receipt={"scope":"cold private replay of genuinely earned Switcher archive",
                    "passed":False}
    receipt_path=out/"switcher-replay.json"
    def retain_replay():
        receipt_path.write_text(json.dumps(replay_receipt,indent=2)+"\n")
    retain_replay()
    source_runs=list((user/"runs"/profile).glob("*.urrun"))
    replay_receipt["source_count"]=len(source_runs)
    retain_replay()
    assert len(source_runs)==1 and source_runs[0].is_file() and not source_runs[0].is_symlink()
    source=source_runs[0]
    record_lines=source.read_bytes().decode("ascii").splitlines()
    fields=dict(line.split(" ",1) for line in record_lines if " " in line)
    def checksum(lines,value):
        for byte in ("\n".join(lines)+"\n").encode("ascii"):
            value=((value^byte)*1099511628211)&0xffffffffffffffff
        return f"checksum {value:016x}"
    replay_receipt.update(course=fields.get("course"),mode=fields.get("mode"),
        record_sha256=sha(source),
        record_checksum_valid=record_lines[-1]==checksum(record_lines[:-1],14695981039346656037))
    retain_replay()
    assert replay_receipt["course"]=="course:04" and replay_receipt["mode"]=="race-1p"
    assert replay_receipt["record_checksum_valid"]
    frame_count=int(fields["frame_count"])
    ticks=int(fields["elapsed_ticks60"])
    assert frame_count>0 and ticks>0
    replay_receipt.update(frame_count=frame_count,finish_ticks60=ticks)
    ghost=Path(str(source)+".urghost")
    replay_receipt["ghost_present"]=ghost.is_file() and not ghost.is_symlink()
    if replay_receipt["ghost_present"]:
        ghost_lines=ghost.read_bytes().decode("ascii").splitlines()
        bound=(len(ghost_lines)>=4 and ghost_lines[0]=="URRUN_GHOST_TRACE 1"
            and ghost_lines[1]=="run_checksum "+fields["checksum"]
            and ghost_lines[-2]=="END"
            and ghost_lines[-1]==checksum(ghost_lines[:-1],1469598103934665603))
        rows=[line.split() for line in ghost_lines[2:-2]]
        samples=[tuple(map(int,row[1:])) for row in rows
                 if len(row)==16 and row[0]=="sample"]
        frames=[row[0] for row in samples]
        replay_receipt.update(ghost_sha256=sha(ghost),ghost_bound=bound,
            ghost_samples=len(samples),ghost_distinct_positions=len({row[1:3] for row in samples}),
            ghost_frame_aligned=(len(rows)==len(samples) and len(frames)>=100
                and frames==sorted(set(frames)) and frames[0]==0 and frames[-1]<frame_count))
    retain_replay()
    def archive_snapshot(folder):
        return {str(p.relative_to(folder)):sha(p)
                for p in (folder/"runs"/profile).rglob("*") if p.is_file()}
    original_user=user
    authority_before={rel:sha(user/rel) for rel in rels}
    archive_before=archive_snapshot(user)
    work=root/"cold-switcher-private-replay"
    work.mkdir()
    user=work/"user"
    shutil.copytree(original_user,user)
    save=user/"saves"/("profile-"+profile)
    disk=save/"save.srm"
    config=work/"config.ini"
    config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
    assert authority_before=={rel:sha(user/rel) for rel in rels}
    assert archive_before==archive_snapshot(user)
    required=("UR_BALDOSA_MODERN_ROOT records_opened=1 profile=selected validated=1 unavailable=0",
        "UR_BALDOSA_PRIVATE_REPLAY armed=1 course=4",
        "UR_BALDOSA_PRIVATE_REPLAY admitted=1",
        "UR_BALDOSA_PRIVATE_REPLAY settled=1 exact_record_bytes=1",
        "practice_sram_restored=1",
        "UR_BALDOSA_PRIVATE_REPLAY career_baseline_preserved=1")
    prohibited=("UR_BALDOSA_NATIVE_RUN CAPTURED=1","UR_BALDOSA_NATIVE_RESULT observed=1",
        "UR_BALDOSA_NATIVE_GHOST saved=1")
    try:
        replay_log,_=run("switcher-private-replay","turbo on\nwait 12000\nquit\n",
                         smoke="38",require_stock=False)
    finally:
        log_path=out/"switcher-private-replay.log"
        replay_log=log_path.read_text(errors="replace") if log_path.is_file() else ""
        replay_receipt.update(required_marker_counts={m:replay_log.count(m) for m in required},
            prohibited_marker_counts={m:replay_log.count(m) for m in prohibited},
            replay_refused_count=replay_log.count("replay_refused="),
            authority_preserved=all((user/rel).is_file() and sha(user/rel)==v
                                    for rel,v in authority_before.items()),
            archives_preserved=archive_before==archive_snapshot(user),
            source_user_preserved=(authority_before=={rel:sha(original_user/rel) for rel in rels}
                and archive_before==archive_snapshot(original_user)))
        retain_replay()
    assert all(v==1 for v in replay_receipt["required_marker_counts"].values()),"private replay did not settle"
    assert not any(replay_receipt["prohibited_marker_counts"].values()),"private replay published career evidence"
    assert replay_receipt["authority_preserved"] and replay_receipt["archives_preserved"] and replay_receipt["source_user_preserved"]
    assert replay_receipt.get("ghost_bound") and replay_receipt.get("ghost_frame_aligned") and replay_receipt.get("ghost_distinct_positions",0)>=10,"missing bound moving source ghost"
    replay_receipt["passed"]=True
    retain_replay()




    # Controlled completion test: three extra qualifications are fixture data,
    # not earned events. The final Bowl result and medal must come from the
    # guest. Never write to the genuinely earned source profile.
    rels=("host-state-v1.txt","profiles-v1.txt",
          "saves/profile-"+profile+"/save.srm",
          "saves/profile-"+profile+"/host-profile.txt")
    cut_user=root/"earned"/"user"
    before={rel:sha(cut_user/rel) for rel in rels}
    work=root/"final-award";work.mkdir()
    user=work/"user";shutil.copytree(cut_user,user)
    save=user/"saves"/("profile-"+profile)
    disk=save/"save.srm"
    typed=save/"host-profile.txt"
    raw=disk.read_bytes()
    assert progress(raw,0)["flags"]==[0,1,0,0,0]
    assert typed_progress(typed)=={"rider":0,"row":0,"medal":0,"flags":[0,1,0,0,0]}
    seeded=bytearray(raw);seeded[0x1075:0x107a]=bytes([1,1,0,1,1])
    old=typed.read_bytes()
    stock=b"stock_sram="+raw.hex().encode("ascii")
    flag=b"tour_resume=0:0:0:01000"
    assert old.count(stock)==1 and old.count(flag)==1
    disk.write_bytes(seeded)
    typed.write_bytes(old.replace(stock,b"stock_sram="+seeded.hex().encode("ascii")).replace(flag,b"tour_resume=0:0:0:11011"))
    verify_typed(user,"final-award-seed")
    config=work/"config.ini"
    config.write_text("[Sound]\nEnableAudio = 0\n[General]\nDisableFrameDelay = 1\n",encoding="ascii")
    seeded_work,seeded_user=work,user
    seeded_before={rel:sha(user/rel) for rel in rels}
    # Survey the stock cursor on a separate clone, so it cannot alter the
    # fixture consumed by the actual final-event process.
    work=root/"final-award-survey";work.mkdir()
    user=work/"user";shutil.copytree(seeded_user,user)
    save=user/"saves"/("profile-"+profile);disk=save/"save.srm"
    config=work/"config.ini";shutil.copyfile(seeded_work/"config.ini",config)
    survey_log,survey_dump=run("final-survey","turbo on\nuntil 009F == D7 3600\nwait 1200\ndump survey\nquit\n",smoke="43",require_stock=False)
    cursor=(survey_dump/"survey.wram.bin").read_bytes()[0x9b]
    assert 0<=cursor<5 and guest_progress(survey_dump,"survey")["menu"]==0xf6
    assert guest_progress(survey_dump,"survey")["flags"]==[1,1,0,1,1]
    work,user=seeded_work,seeded_user
    save=user/"saves"/("profile-"+profile);disk=save/"save.srm"
    config=work/"config.ini";typed=save/"host-profile.txt"
    assert all(sha(user/rel)==seeded_before[rel] for rel in rels)
    selection="".join("press "+("down" if cursor<2 else "up")+" 2\nwait 12\n"
                      for _ in range(abs(2-cursor)))
    entry,duration,tail=8620,3365,32
    off=meta["controller_data_offset"]+2*entry
    bowl_raw=data[off:off+2*(duration+tail)]
    words=[movie.translate_mask(v[0]) for v in struct.iter_unpack("<H",bowl_raw)]
    assert len(words)==duration+tail
    script=("turbo on\nuntil 009F == D7 3600\nwait 1200\ndump final-select\nuntil 009F == F6 1\n"
        +f"until 009B == {cursor:02X} 1\n"+selection+
        "until 009B == 02 600\nwait 30\npress a 2\n"
        "until 009F == 16 1200\nwait 60\npress a 2\n"
        "until 0313 == 01 1800\ndump final-entry\n"+
        encode(words[:3295])+"dump final-tally\n"+
        encode(words[3295:duration])+"dump final-result\n"+
        encode(words[duration:])+"dump final-follow\nwait 120\ndump final-late\n"
        "press a 2\nwait 180\ndump final-ack-1\n"
        "press a 2\nwait 360\ndump final-ack-2\nquit\n")
    receipt={"scope":"controlled four-qualification fixture; only Zoo genuinely earned before final Bowl; not a five-event tour",
             "seed_flags":[1,1,0,1,1],"seed_raw_sha256":sha(disk),
             "observed_selection_cursor":cursor,"expected_input_frames":len(words),
             "source_window_sha256":hashlib.sha256(bowl_raw).hexdigest()}
    def medal_checksum_words(b):
        return {"calculated":sum(struct.unpack("<170H",b[0x05e8:0x073c]))&0xffff,
                "stored":int.from_bytes(b[0x073c:0x073e],"little")}
    def medal_checksum(b):
        words=medal_checksum_words(b)
        return words["calculated"]==words["stored"]
    try:
        final_log,final_dump=run("final-award",script,smoke="43",require_stock=False)
    finally:
        final_dump=work/"final-award-dump"
        log_path=out/"final-award.log"
        final_log=log_path.read_text(errors="replace") if log_path.exists() else ""
        receipt["events"]=tour_events(final_log)
        receipt["observer_transitions"]=observer_lines(final_log)
        receipt["profile_rejections"]=[line for line in final_log.splitlines()
            if re.fullmatch(r"UR_BALDOSA_NATIVE_PROFILE (?:REJECTED reason=[a-z_0-9]+|PREFLIGHT_REJECTED status=\d+)",line)][:32]
        samples={}
        for tag in ("final-select","final-entry","final-tally","final-result","final-follow","final-late","final-ack-1","final-ack-2"):
            if not all((final_dump/(tag+ext)).is_file() for ext in (".sram.bin",".wram.bin")):
                continue
            state=guest_progress(final_dump,tag)
            b=(final_dump/(tag+".sram.bin")).read_bytes()
            w=(final_dump/(tag+".wram.bin")).read_bytes()
            state.update(track=w[0xce],host_frame=p.observed_dump_frame(final_log,tag),
                         medal_checksum=medal_checksum(b),
                         medal_checksum_words=medal_checksum_words(b),
                         bowl_rank=p.decode_qa01_crawler_battery_sram(final_dump/(tag+".sram.bin"),2))
            samples[tag]=state
        receipt["samples"]=samples
        end=disk.read_bytes()
        receipt["disk_after_exit"]=progress(end,0)
        receipt["disk_medal_checksum"]=medal_checksum(end)
        receipt["disk_medal_checksum_words"]=medal_checksum_words(end)
        receipt["unrelated_medals_preserved"]=end[0x69d:0x72c]==seeded[0x69d:0x72c]
        receipt["unrelated_flags_preserved"]=end[0x107a:0x10a2]==seeded[0x107a:0x10a2]
        receipt["typed_after_exit"]=typed_progress(typed)
        receipt["source_user_preserved"]=all(sha(cut_user/rel)==before[rel] for rel in rels)
        receipt["completion_events"]=[line for line in receipt["events"] if "UR_BALDOSA_LIVE_TOUR_COMPLETION" in line]
        if "final-entry" in samples and "final-follow" in samples:
            start=p.observed_dump_frame(final_log,"final-entry")
            finish=p.observed_dump_frame(final_log,"final-follow")
            actual=[(int(f),int(w,16)) for f,w in re.findall(
                r"^UR_NOGAP_GUEST frame=(\d+) word=([0-9a-fA-F]{8})$",final_log,re.M)
                if start<int(f)<=finish]
            receipt["actual_input_frames"]=len(actual)
            receipt["input_match"]=(finish-start==len(words) and
                actual==[(start+i+1,0x40000000|w) for i,w in enumerate(words)])
        (out/"final-award.json").write_text(json.dumps(receipt,indent=2)+"\n")
    assert any("route_settled=resume" in line for line in receipt["events"])
    assert samples["final-entry"]["track"]==2 and samples["final-entry"]["active"]==1
    assert samples["final-entry"]["flags"]==[1,1,0,1,1] and samples["final-entry"]["medal"]==0
    assert receipt["input_match"]
    assert any(s["medal"]==1 and s["flags"]==[0]*5 and s["active"]!=1 for s in samples.values()),"guest final award not observed"
    assert len(receipt["completion_events"])==1 and "status=committed rider=0 tour=0" in receipt["completion_events"][0]
    assert receipt["typed_after_exit"] is None
    assert receipt["disk_after_exit"]["medal"]==1 and receipt["disk_after_exit"]["flags"]==[0]*5
    assert receipt["disk_medal_checksum"] and receipt["unrelated_medals_preserved"] and receipt["unrelated_flags_preserved"]
    assert receipt["source_user_preserved"]
    # Acknowledgement must settle the guest checksum before the host
    # consumes the completion witness; the known delayed route is not a
    # license to accept a pre-ack publication.
    event=re.fullmatch(r"UR_BALDOSA_LIVE_TOUR_COMPLETION status=committed rider=0 tour=0 host_frame=(\d+)",
                       receipt["completion_events"][0])
    assert event
    commit_frame=int(event[1])
    assert samples["final-ack-1"]["medal_checksum"]
    if not samples["final-late"]["medal_checksum"]:
        assert samples["final-late"]["host_frame"]<commit_frame<=samples["final-ack-1"]["host_frame"]
    assert not any("native_sram_intent_not_durable" in line for line in receipt["profile_rejections"])
    # Fresh process with the completed profile. Verify raw/typed authority
    # via the existing fixture verifier and guest boot-byte witness; no
    # continuation may reappear on ordinary Play or shutdown.
    receipt["completion_frame"]=commit_frame
    (out/"final-award.json").write_text(json.dumps(receipt,indent=2)+"\n")
    cold_log,cold_dump=run("final-award-cold","turbo on\nuntil 009F == D7 3600\ndump cold-completed\nquit\n",
                           require_stock=False)
    cold=(cold_dump/"cold-completed.sram.bin").read_bytes()
    cold_disk=disk.read_bytes()
    receipt["cold"]={"guest_medal":cold[0x69c],
        "guest_medal_checksum":medal_checksum(cold),
        "disk_medal":cold_disk[0x69c],
        "disk_medal_checksum":medal_checksum(cold_disk),
        "disk_flags":list(cold_disk[0x1075:0x107a]),
        "typed":typed_progress(typed),
        "events":tour_events(cold_log),
        "unrelated_medals_preserved":cold_disk[0x69d:0x72c]==seeded[0x69d:0x72c],
        "unrelated_flags_preserved":cold_disk[0x107a:0x10a2]==seeded[0x107a:0x10a2]}
    (out/"final-award.json").write_text(json.dumps(receipt,indent=2)+"\n")
    assert receipt["cold"]["guest_medal"]==receipt["cold"]["disk_medal"]==1
    assert receipt["cold"]["guest_medal_checksum"] and receipt["cold"]["disk_medal_checksum"]
    assert receipt["cold"]["typed"] is None and receipt["cold"]["disk_flags"]==[0]*5
    assert receipt["cold"]["unrelated_medals_preserved"] and receipt["cold"]["unrelated_flags_preserved"]
    assert not any("UR_BALDOSA_LIVE_TOUR_COMPLETION" in line for line in receipt["cold"]["events"])


def verify_export_cohort(fixture, source_sha, exe_sha256, zip_sha256, fixture_sha256):
    """Bind the fixture to the existing exact-source reusable Windows export."""
    root = fixture.parent
    names = {EXE: exe_sha256,
             "ur-baldosa-modern-profile-fixture.exe": fixture_sha256,
             "UR-Recomp-Baldosa-Windows-x64-ROMLESS.zip": zip_sha256}
    expected = set(names) | {"source-commit.txt", "SHA256SUMS"}
    assert fixture.name == "ur-baldosa-modern-profile-fixture.exe"
    assert {p.name for p in root.iterdir()} == expected
    assert all((root / n).is_file() and not (root / n).is_symlink() for n in expected)
    assert (root / "source-commit.txt").read_text(encoding="ascii").splitlines() == [source_sha]
    checksums = {}
    for line in (root / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", line)
        assert match is not None and match[2] not in checksums
        checksums[match[2]] = match[1]
    assert checksums == names
    for name, expected_sha in names.items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == expected_sha
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
            for name in ("source-commit.txt", "SHA256SUMS")}


def main():
    if os.name != "nt" or not __debug__:
        raise RuntimeError("requires Win32 and enabled strict assertions")
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("zip","binding","fixture","rom","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    for name in ("source-sha","zip-sha256","exe-sha256","fixture-sha256"):
        parser.add_argument("--"+name,required=True)
    for name in ("candidate-run-id","package-artifact-id","binding-artifact-id","fixture-artifact-id"):
        parser.add_argument("--"+name,type=int,required=True)
    args=parser.parse_args()
    if min(args.candidate_run_id,args.package_artifact_id,args.binding_artifact_id,args.fixture_artifact_id)<1:
        raise ValueError("invalid candidate artifact locator")
    for value,length in ((args.source_sha,40),(args.zip_sha256,64),(args.exe_sha256,64),(args.fixture_sha256,64)):
        if not re.fullmatch(r"[0-9a-f]{"+str(length)+r"}",value):
            raise ValueError("invalid immutable candidate identity")
    digest=lambda data:hashlib.sha256(data).hexdigest()
    for path in (args.zip,args.binding,args.fixture,args.rom):
        if path.is_symlink() or not path.is_file():
            raise ValueError("missing or redirected candidate input")
    archive=args.zip.read_bytes()
    receipt=json.loads(args.binding.read_text(encoding="utf-8"))
    assert digest(archive)==args.zip_sha256==receipt["zip_sha256"]
    assert receipt["source_revision"]==args.source_sha
    assert receipt["journey_and_packaged_executable_sha256"]==args.exe_sha256
    cohort_receipts=verify_export_cohort(args.fixture,args.source_sha,args.exe_sha256,args.zip_sha256,args.fixture_sha256)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        assert z.testzip() is None
        assert len(z.namelist())==len(set(z.namelist()))
        manifest=json.loads(z.read(PREFIX+MANIFEST))
        assert manifest["format"]=="ur-recomp-baldosa-windows-x64-romless-candidate-v1"
        assert manifest["project_revision"]==args.source_sha
        assert manifest["rom_bundled"] is False and manifest["profile_data_bundled"] is False
        assert manifest["rom_sha256_required"]==p.entry.USA_ROM_SHA256
        listed={i["path"]:i["sha256"] for i in manifest["immutable_files"]}
        assert len(listed)==len(manifest["immutable_files"])
        assert set(listed)=={EXE,LAUNCHER,README}
        assert set(z.namelist())=={PREFIX+n for n in (*listed,MANIFEST)}
        assert listed==receipt["manifest_immutable_files"]
        for item in manifest["immutable_files"]:
            payload=z.read(PREFIX+item["path"])
            assert len(payload)==item["bytes"] and digest(payload)==item["sha256"]
        image=z.read(PREFIX+EXE)
    assert listed[EXE]==digest(image)==args.exe_sha256
    assert image[:2]==b"MZ" and image[struct.unpack_from("<I",image,0x3c)[0]:][:6]==b"PE\0\0\x64\x86"
    args.out.mkdir(parents=True,exist_ok=False)
    public={"source_sha":args.source_sha,"zip_sha256":args.zip_sha256,
            "candidate_run_id":args.candidate_run_id,"package_artifact_id":args.package_artifact_id,
            "binding_artifact_id":args.binding_artifact_id,"fixture_artifact_id":args.fixture_artifact_id,
            "exe_sha256":args.exe_sha256,"fixture_sha256":args.fixture_sha256,
            "binding_sha256":digest(args.binding.read_bytes()),
            "fixture_export_receipt_sha256":cohort_receipts,
            "usa_course_credit":0,"physical":False,"passed":False,
            "scope":"producer-side bounded diagnostic; no independent adjudication or private raw retention"}
    with tempfile.TemporaryDirectory(prefix="ur-zoo-cut-") as tmp:
        root=Path(tmp)
        raw=root/"private-scratch";raw.mkdir()
        exe=root/EXE;exe.write_bytes(image)
        try:
            execute(exe,args.rom.resolve(),root,raw,args.fixture.resolve())
            assert digest(exe.read_bytes())==args.exe_sha256
            public["passed"]=True
        except Exception as exc:
            # No raw log, input movie, SRAM, typed profile or exception data
            # enters a public artifact or CI error message.
            public["failure_type"]=type(exc).__name__
            public["failure_line"]=traceback.extract_tb(exc.__traceback__)[-1].lineno
            raise RuntimeError("Zoo cut diagnostic failed; inspect bounded receipt") from None
        finally:
            for name in ("cut-verdict","unearned-cut","earned-cut","tour-progression","resumed-bowl","resumed-switcher","resumed-dragster","monster-interrupted","next-event-interrupted","next-event-cancel","switcher-replay","final-award"):
                path=raw/(name+".json")
                if path.is_file():
                    public[name]=json.loads(path.read_text(encoding="utf-8"))
            registration=raw/"source-registration.json"
            if registration.is_file():
                data=json.loads(registration.read_text(encoding="utf-8"))
                public["source_registration"]={k:v for k,v in data.items()
                    if k.endswith("sha256") or k in ("zero_input_frames","source_entry","source_result","original_entry_anchor_run")}
            # Exact byte identities are useful; raw private scratch stays local
            # to the ephemeral job, never uploaded by this tool.
            public["scratch_hashes"]={p.name:digest(p.read_bytes())
                for p in sorted(raw.iterdir()) if p.is_file() and not p.is_symlink()}
            (args.out/"zoo-cut-receipt.json").write_text(json.dumps(public,indent=2)+"\n",encoding="utf-8")

if __name__=="__main__":
    main()
