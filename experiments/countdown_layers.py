"""Bounded original/native countdown layer isolation; diagnostics, never QA credit."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import probe_original_event_complete as p

MASKS = ((31, '1f'), (2, '02'), (31, 'shift'))
FRAMES = {"zoom-zoo": (16, 120, 217, 240), "dragster": (16, 64, 120, 240)}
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

def selftest():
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
                          event["original_entry_frame"],300)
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
    for frame in FRAMES[course]:
        lines.extend([f"wait {frame-previous}",f"dump scene-{frame:05d}"])
        previous=frame
    lines.append("quit")
    script_text="\n".join(lines)+"\n"
    (out/"source.json").write_text(json.dumps(dict(
        original_entry=event["original_entry_frame"],original_result=event["original_result_frame"],
        reference_entry=rf,native_entry=nf,seed_sha256=sha(args.sram),
        movie_sha256=sha(args.movie),source_input_sha256=sha(source_input),
        rom_sha256=sha(args.rom),native_sha256=sha(args.native),core_sha256=sha(args.core),
        reference_sha256=sha(args.snesref),events=events),indent=2))
    (out/"complete.script").write_text(script_text)
    baseline={}
    summary={}
    for mask, label in MASKS:
        control = label == '1f'
        arm=work/label
        arm.mkdir()
        dest=out/label
        dest.mkdir()
        script=arm/"complete.script"
        script.write_text(script_text)
        os.environ.update(layer_env(mask))
        # Trace only the full-mask arm; isolated arms are uninstrumented at runtime.
        if control:
            os.environ["UR_BG_LINE_TRACE"]=str(arm/"ref-lines.csv")
        rl=p.engine.run_reference(arm,args,script,events)
        if control:
            os.environ["UR_BG_LINE_TRACE"]=str(arm/"native-lines.csv")
        if label == 'shift':
            os.environ['UR_WINDOW_ADVANCE']=str(work/'1f'/'native-lines.csv')
        nl=p.replay_native(arm,args,script,events,nf-rf)
        os.environ.pop('UR_WINDOW_ADVANCE',None)
        os.environ.pop("UR_BG_LINE_TRACE",None)
        if control:
            # Both render counters can name the in-progress frame differently.
            # Retain the target and immediate neighbors, no phase claim here.
            wanted={rf+f+d for f in FRAMES[course] for d in (-1,0,1)}
            for side in ("ref","native"):
                trace=arm/(side+"-lines.csv")
                rows=trace.read_text().splitlines()
                selected=[row for row in rows if int(row.split(",",1)[0]) in wanted]
                if not selected:
                    raise ValueError(f"missing {side} scanline trace")
                (dest/trace.name).write_text("\n".join(selected)+"\n")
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
        for frame in FRAMES[course]:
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
                if info["frame"]!=rf+frame or p.observed_dump_frame(log,tag)!=rf+frame:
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
                        raise ValueError("debug mask changed guest state")
                pair[side]=read("fb.bgrx")
            summary[label][tag]=raster_stats(pair["ref"],pair["native"],256,224)
    os.environ.pop("SNESREF_LAYERS",None)
    os.environ.pop("SNESRECOMP_LAYER_MASK",None)
    (out/"review.json").write_text(json.dumps(summary,indent=2))

def main():
    selftest()
    if sys.argv[1:]==["selftest"]:
        print("4 raster fixtures and 3 layer-arm transport controls passed")
        return
    a=argparse.ArgumentParser()
    for name in ("work","out","rom","native","core","snesref"):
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
    print("Layer diagnostic only; zero course and release credit")
if __name__=="__main__":
    main()
