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
    script=modern_crawler_script()+encode(words[:duration])+"dump result-onset\n"+(encode(words[duration:duration+11])+"dump save-minus-one\n"+encode(words[duration+11:duration+12])+"dump save-frame\n"+encode(words[duration+12:duration+13])+"dump save-plus-one\n"+encode(words[duration+13:])+"turbo off\ndump original-follow-32\nquit\n")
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
    def run(name,script):
        dump=work/(name+"-dump");dump.mkdir()
        route=work/(name+".script");route.write_text(script,encoding="ascii")
        env=dict(os.environ,SNESRECOMP_USER_DATA_DIR=str(user),UR_EXECUTION_MODE="modern",UR_BALDOSA_MODERN_ROOT="1",UR_BALDOSA_MODERN_ROOT_KEY_SMOKE="1",UR_BALDOSA_MODERN_PROFILE_SELECT="1",UR_BALDOSA_PROFILE_BOOT_SRAM_WITNESS="1",UR_BALDOSA_MODERN_INPUT="1",UR_BALDOSA_PAUSE_SMOKE="0",UR_NOGAP_GUEST_WITNESS="1",SDL_AUDIODRIVER="dummy",SDL_VIDEODRIVER="windows",SNESRECOMP_DUMP_DIR=str(dump),SNESRECOMP_FRAMEDUMP_PIXELS="0")
        boot=disk.read_bytes()
        result=subprocess.run([str(exe),"--no-launcher","--config",str(config),"--script",str(route),str(rom)],cwd=work,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding="utf-8",errors="replace",timeout=900)
        # Text capture normalizes Win32 CRLF just as cut() read_text does.
        # Keep the strict line-anchored boot/ownership checks unchanged.
        log=result.stdout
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
        env=dict(os.environ,SNESRECOMP_USER_DATA_DIR=str(user),UR_EXECUTION_MODE="modern",UR_BALDOSA_MODERN_ROOT="1",UR_BALDOSA_MODERN_ROOT_KEY_SMOKE="1",UR_BALDOSA_MODERN_PROFILE_SELECT="1",UR_BALDOSA_PROFILE_BOOT_SRAM_WITNESS="1",UR_BALDOSA_MODERN_INPUT="1",UR_BALDOSA_PAUSE_SMOKE="0",UR_NOGAP_GUEST_WITNESS="1",SDL_AUDIODRIVER="dummy",SDL_VIDEODRIVER="windows",SNESRECOMP_DUMP_DIR=str(dump),SNESRECOMP_FRAMEDUMP_PIXELS="0")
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
    coldlog,colddump=run("cold",modern_crawler_script()+"quit\n")
    loaded=p.decode_qa01_crawler_battery_sram(colddump/"race-entered.sram.bin",1)
    shutil.copyfile(disk,out/"cold-exit.sram.bin")
    after=p.decode_qa01_crawler_battery_sram(disk,1)
    assert (colddump/"race-entered.wram.bin").read_bytes()[0x313]==1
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
    assert not re.search(r"^UR_BALDOSA_LIVE_CIRCUIT_SAVE ",coldlog,re.M)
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
        for tag in ("save-minus-one","save-frame","save-plus-one","original-follow-32")}
    report["cold_disk_comparison"]=compare_sample(out/"cold-exit.sram.bin")
    report["live_raw_exact_commit_frame"]=(
        len(writes)==1 and writes[0][0]=="committed"
        and report["save_boundary_samples"]["save-frame"]["host_frame"]==int(writes[0][1])
        and report["save_boundary_samples"]["save-frame"]["different_bytes"]==0)
    (out/"cut-verdict.json").write_text(json.dumps(report,indent=2)+"\n")
    assert len(writes)==1 and writes[0][0]=="committed" and result<int(writes[0][1])<=follow,writes
    assert changed_words==[1] and changed_holders==[1],"unexpected ranked table mutation"
    assert typed_changed and durable and cold_earned and cold_exit_earned and report["live_raw_exact_commit_frame"],"earned rank recovery or exact acknowledged save-frame identity failed"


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
            for name in ("cut-verdict","unearned-cut","earned-cut"):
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
