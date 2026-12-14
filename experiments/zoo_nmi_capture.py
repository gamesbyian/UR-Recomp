"""Paired source NMI/fetch/operand observation; same-binary trace/control."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import probe_original_event_complete as p

MASKS = ((31, '1f'), (31, 'candidate'))
FRAMES = {"zoom-zoo": tuple(range(13)) + (16, 120, 240)}
EXTS = ("fb.bgrx", "info.json", "wram.bin", "sram.bin", "vram.bin",
        "cgram.bin", "oam.bin", "regs.json")
def layer_env(mask):
    if not 0 <= mask <= 31:
        raise ValueError("invalid layer mask")
    return {"SNESREF_LAYERS": f"{mask:02x}", "SNESRECOMP_LAYER_MASK": f"0x{mask:02x}"}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def raster_stats(a, b, width, height):
    if len(a) != len(b) or len(a) != width*height*4:
        raise ValueError("invalid raster length")
    different = above = below = 0
    stride = width*4
    for i in range(0,len(a),4):
        if a[i:i+3] != b[i:i+3]:
            different += 1
            above += i >= stride and b[i:i+3] == a[i-stride:i-stride+3]
            below += i+stride < len(a) and b[i:i+3] == a[i+stride:i+stride+3]
    return dict(different=different, native_matches_ref_above=above,
                native_matches_ref_below=below)

def validate_native_receipts(log, frames, entry):
    expected=[(entry+f,f"scene-{f:05d}","ok") for f in frames]
    actual=[]
    for line in log.splitlines():
        match=re.fullmatch(r"script f=(\d+) dump (scene-\d{5}) (ok|partial)",line)
        if match is None:
            raise ValueError("mixed or malformed source dump receipt")
        actual.append((int(match[1]),match[2],match[3]))
    if actual != expected:
        raise ValueError("native dump receipt missing, duplicate, partial or off-anchor")


def selftest():
    valid="script f=1017 dump scene-00000 ok\nscript f=1018 dump scene-00001 ok\n"
    validate_native_receipts(valid,[0,1],1017)
    for invalid in (valid.splitlines()[0],valid+valid,valid.replace("ok","partial"),
                    valid.replace("1018","1019"),valid.replace("dump","dTRACEump")):
        try: validate_native_receipts(invalid,[0,1],1017)
        except ValueError: pass
        else: raise AssertionError("invalid native dump receipt accepted")
    for mask, label in MASKS:
        env = layer_env(mask)
        assert int(env['SNESREF_LAYERS'], 16) == mask
        assert int(env['SNESRECOMP_LAYER_MASK'], 16) == mask
        assert label != 'shift' or env['SNESREF_LAYERS'] == '1f'
    a=bytes([1,0,0,0,2,0,0,0,3,0,0,0])
    b=bytes([0,0,0,0,1,0,0,0,2,0,0,0])
    assert raster_stats(a,b,1,3)==dict(different=3,native_matches_ref_above=2,native_matches_ref_below=0)
    assert raster_stats(a,a,1,3)["different"]==0
    assert raster_stats(a,bytes([1,0,0,255])+a[4:],1,3)["different"]==0
    try:
        raster_stats(a,b[:-1],1,3)
    except ValueError:
        return
    raise AssertionError("truncated raster accepted")

def capture(args, course):
    args.case=course
    work=args.work/course
    out=args.out/course
    work.mkdir(parents=True)
    out.mkdir(parents=True)
    source_input=work/"movie.input"
    args.sram=work/"anchored.srm"
    subprocess.run([sys.executable,str(p.ROOT/"tools/extract_smv_input.py"),
        str(args.movie),"--input-out",str(source_input),"--sram-out",str(args.sram),
        "--sram-size","8192","--json-out",str(work/"movie-meta.json")],check=True)
    streams=list(p.rnc.find_streams(args.rom.read_bytes()))
    assert len(streams)==45
    slot, track, _, _=p.CASES[course]
    decoded=p.unpack_method1(streams[slot-1][1])
    event=p.scan_source(args,work,args.sram,source_input,decoded)
    original_bytes,_=p.movie.read_movie(args.movie)
    window=p.movie.window(original_bytes,json.loads(args.movie_meta.read_text()),
                          event["original_entry_frame"],event["source_active_frames_to_result"]+40)
    duration=event["source_active_frames_to_result"]
    expected={"zoom-zoo":5163,"dragster":2080}[course]
    if duration!=expected:
        raise ValueError("unverified source duration")
    frames=sorted(set(FRAMES[course]+(duration-5,duration,duration+30)))
    cal=work/"calibration"
    cal.mkdir()
    script=cal/"entry.script"
    script.write_text(p.stock_crawler_script(slot)+"quit\n")
    rl=p.engine.run_reference(cal,args,script,[])
    nl=p.replay_native(cal,args,script,[],0)
    rf,nf=p.engine.race_entry_frame(rl),p.engine.race_entry_frame(nl)
    if rf is None or nf is None or rf != nf:
        raise ValueError("unpaired stock entry")
    events=[(rf+part["start"],part["duration"],int(part["mask"],16))
            for part in window["relative_input_segments"]]
    # Exact source controller segments; the script ends after the last requested dump.
    lines=p.stock_crawler_script(slot).rstrip().splitlines()
    previous=0
    for frame in frames:
        lines.extend([f"wait {frame-previous}",f"dump scene-{frame:05d}"])
        previous=frame
    lines.append("quit")
    script_text="\n".join(lines)+"\n"
    (out/"source.json").write_text(json.dumps(dict(
        original_entry=event["original_entry_frame"],original_result=event["original_result_frame"],
        reference_entry=rf,native_entry=nf,seed_sha256=sha(args.sram),
        movie_sha256=sha(args.movie),source_input_sha256=sha(source_input),
        rom_sha256=sha(args.rom),native_sha256=sha(args.native),core_sha256=sha(args.core),
        reference_sha256=sha(args.snesref),candidate_sha256=sha(args.candidate),events=events),indent=2))
    (out/"complete.script").write_text(script_text)
    baseline={}
    summary={}
    memory_changes={}
    reference_rasters={}
    register_changes={}
    for mask, label in MASKS:
        control = label == '1f'
        arm=work/label
        arm.mkdir()
        dest=out/label
        dest.mkdir()
        script=arm/"complete.script"
        script.write_text(script_text)
        os.environ.update(layer_env(mask))
        flags=("UR_QA01_RF044_STACK_BUS","UR_QA01_RF045_STACK_PUSH_PULL",
               "UR_QA01_RF063_SOURCE_ORDER","UR_QA01_RF064_POST_CALL_PULL",
               "UR_QA01_RF066_ORIGINAL_CONSUMED_ORDER","UR_QA01_RF076_ORIGINAL_FETCH_PC",
               "UR_QA01_RF047_NATIVE_NMI_RETURN","UR_QA01_RF047_EXEC_PC",
               "UR_QA01_RF074_NMI_RESUME_ORIGIN","UR_QA01_RF079_ORIGINAL_BIT_BPL",
               "UR_QA01_RF079_NATIVE_BIT_BPL")
        for flag in flags:
            os.environ.pop(flag,None)
            if not control:
                os.environ[flag]="1"
        os.environ.pop("UR_QA01_RF047_EVENT_SIDECAR",None)
        if not control:
            os.environ["UR_QA01_RF047_EVENT_SIDECAR"]=str((dest/"native-source.log").resolve())
        rl=p.engine.run_reference(arm,args,script,events)
        receipt=dest/'native-dump-receipt.txt'
        if receipt.exists(): raise ValueError('stale native dump receipt')
        os.environ['UR_QA01_DUMP_RECEIPT']=str(receipt.resolve())
        original_native=args.native
        if not control:
            args.native=args.candidate
        try:
            nl=p.replay_native(arm,args,script,events,nf-rf)
        finally:
            args.native=original_native
            os.environ.pop('UR_QA01_DUMP_RECEIPT',None)
        native_receipts=receipt.read_text()
        validate_native_receipts(native_receipts,frames,nf)
        (dest/"reference.log").write_text(rl)
        (dest/"native.log").write_text(nl)
        if p.engine.race_entry_frame(rl)!=rf or p.engine.race_entry_frame(nl)!=nf:
            raise ValueError("mask changed entry")
        if "new_renderer=0" not in nl:
            raise ValueError("not active legacy renderer")
        for name in ("ref.input","pinned-baldosa.input"):
            shutil.copyfile(arm/name,dest/name)
            key=("input",name)
            digest=sha(dest/name)
            if control:
                baseline[key]=digest
            elif baseline[key]!=digest:
                raise ValueError("layer changed input transport")
        summary[label]={}
        for frame in frames:
            tag=f"scene-{frame:05d}"
            pair={}
            for side,log in (("ref",rl),("native",nl)):
                folder=dest/side
                folder.mkdir(exist_ok=True)
                for ext in EXTS:
                    path=arm/side/(tag+"."+ext)
                    if path.is_file():
                        shutil.copyfile(path,folder/path.name)
                    elif ext in ("fb.bgrx","info.json","wram.bin","sram.bin"):
                        raise ValueError(f"missing required {path}")
                def read(ext):
                    return (folder/(tag+"."+ext)).read_bytes()
                info=json.loads(read("info.json"))
                observed=int(info["layer_mask"],16) if side=="ref" else int(info["layer_mask"])
                if observed & 31 != mask:
                    raise ValueError("layer filter not active")
                anchor_log=native_receipts if side=="native" else log
                if info["frame"]!=rf+frame or p.observed_dump_frame(anchor_log,tag)!=rf+frame:
                    raise ValueError("unpaired host anchor")
                if side=="ref" and (info["fb_frame"]!=info["frame"] or info["no_clip"] or info["no_colormath"]):
                    raise ValueError("stale or overridden reference")
                if (info["fb_width"],info["fb_height"])!=(256,224):
                    raise ValueError("unexpected raster dimensions")
                fmt=info["fb_dump_format"] if side=="ref" else info["pixel_format"]
                if fmt!="BGRX8888":
                    raise ValueError("unexpected pixel format")
                for ext,length in (("wram.bin",131072),("sram.bin",8192),("vram.bin",65536),("cgram.bin",512),("oam.bin",544)):
                    data=read(ext)
                    if len(data)!=length:
                        raise ValueError("truncated guest data")
                    key=(side,tag,ext)
                    digest=hashlib.sha256(data).hexdigest()
                    if control:
                        baseline[key]=digest
                    elif baseline[key]!=digest:
                        if side=="ref":
                            raise ValueError("reference guest state changed")
                        memory_changes[f"{tag}/{ext}"] = [baseline[key],digest]
                key=(side,tag,"regs.json")
                registers=json.loads(read("regs.json"))
                if control:
                    baseline[key]=registers
                elif baseline[key]!=registers:
                    if side=="ref":
                        raise ValueError("reference registers changed")
                    register_changes[tag]=[baseline[key],registers]
                pair[side]=read("fb.bgrx")
            if control:
                reference_rasters[tag]=pair["ref"]
            elif pair["ref"]!=reference_rasters[tag]:
                raise ValueError("reference raster changed")
            summary[label][tag]=raster_stats(pair["ref"],pair["native"],256,224)
    for flag in flags+("UR_QA01_RF047_EVENT_SIDECAR",):
        os.environ.pop(flag,None)
    os.environ.pop("SNESREF_LAYERS",None)
    os.environ.pop("SNESRECOMP_LAYER_MASK",None)
    (out/"review.json").write_text(json.dumps({"rasters":summary,"native_memory_changes":memory_changes,"native_register_changes":register_changes,"source_duration":duration,"frames":frames},indent=2))

def main():
    selftest()
    if sys.argv[1:]==["selftest"]:
        print("4 raster fixtures and 2 layer-arm transport controls passed")
        return
    a=argparse.ArgumentParser()
    for name in ("work","out","rom","native","candidate","core","snesref"):
        a.add_argument("--"+name,type=Path,required=True)
    args=a.parse_args()
    args.movie=p.movie.ARCHIVE
    args.movie_meta=p.movie.METADATA
    args.source_horizon=p.SOURCE_HORIZON
    args.native_backend="pinned-baldosa"
    for name in ("bowl_source_movie_memory","source_followthrough","zoo_next_bowl",
                 "bowl_next_switcher","dragster_next_zoo"):
        setattr(args,name,False)
    for name in ("SNESREF_LAYERS","SNESRECOMP_LAYER_MASK","SNESREF_NO_CLIP","SNESREF_NO_COLORMATH","UR_WINDOW_ADVANCE"):
        os.environ.pop(name,None)
    if sha(args.rom)!=p.entry.USA_ROM_SHA256:
        raise ValueError("wrong ROM")
    for course in FRAMES:
        capture(args,course)
    for course in FRAMES:
        review=json.loads((args.out/course/"review.json").read_text())
        if review["native_memory_changes"] or review["native_register_changes"]:
            raise ValueError("candidate changed native sampled guest state")
        for tag, before in review["rasters"]["1f"].items():
            after=review["rasters"]["candidate"][tag]
            if after!=before:
                raise ValueError("candidate changed sampled original/native raster discrepancy")
            a=(args.out/course/"1f/native"/(tag+".fb.bgrx")).read_bytes()
            b=(args.out/course/"candidate/native"/(tag+".fb.bgrx")).read_bytes()
            if a!=b: raise ValueError("candidate changed sampled native raster")
    print("Same-binary trace/control sampled guest state and raster noninterference; no course credit")
if __name__=="__main__":
    main()
