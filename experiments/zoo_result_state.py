#!/usr/bin/env python3
"""Bounded raw state at Zoo result and return, no gate promotion."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import probe_original_event_complete as p
START, END = 1017, 6186
FRAMES = [START, *range(6170, 6187)]
SIZES = {"wram":131072,"sram":8192,"vram":65536,"cgram":512}
PIXELS = 256*224

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def file_sha(path):
    return sha(path.read_bytes())

def colors(raw, info, side, frame):
    if len(raw)!=PIXELS*4 or (info["fb_width"],info["fb_height"])!=(256,224):
        raise ValueError("invalid framebuffer extent")
    if info["frame"]!=frame:
        raise ValueError("wrong host frame")
    fmt=info["fb_dump_format"] if side=="ref" else info["pixel_format"]
    if fmt!="BGRX8888":
        raise ValueError("wrong pixel format")
    mask=int(info["layer_mask"],16) if side=="ref" else int(info["layer_mask"])
    if mask&31!=31:
        raise ValueError("layer mask changed")
    if side=="ref" and (info["fb_frame"]!=frame or info["no_clip"] or info["no_colormath"]):
        raise ValueError("stale or modified original framebuffer")
    # Ignore only the documented unused X byte, retain raw hash separately.
    bgr=bytearray(PIXELS*3)
    for channel in range(3):
        bgr[channel::3]=raw[channel::4]
    return bytes(bgr)

def validate_receipts(log, frames):
    seen={}
    for match in re.finditer(r"script f=(\d+) dump (scene-\d{5})(?=\s|$)",log):
        tag=match[2]
        if tag in seen:
            raise ValueError("duplicate actual dump receipt "+tag)
        seen[tag]=int(match[1])
    want={f"scene-{i-START:05d}":i for i in frames}
    if seen!=want or list(seen)!=list(want):
        raise ValueError("incomplete or out-of-order actual raster receipts")

def selftest():
    info={"fb_width":256,"fb_height":224,"frame":1017,"fb_frame":1017,
          "fb_dump_format":"BGRX8888","no_clip":False,"no_colormath":False,"layer_mask":"1f"}
    a=bytes(PIXELS*4)
    b=bytearray(a); b[3]=255
    assert colors(a,info,"ref",1017)==colors(b,info,"ref",1017)
    b[2]=1
    assert colors(a,info,"ref",1017)!=colors(b,info,"ref",1017)
    valid="script f=1017 dump scene-00000 ok\nscript f=1018 dump scene-00001 ok\n"
    validate_receipts(valid,[1017,1018])
    for bad in (valid+valid,valid.replace("1018","1019"),valid.splitlines()[0]):
        try: validate_receipts(bad,[1017,1018])
        except ValueError: pass
        else: raise AssertionError("invalid receipt accepted")
    for raw,meta in ((a[:-1],info),(a,dict(info,fb_frame=1016)),(a,dict(info,layer_mask="0f"))):
        try: colors(raw,meta,"ref",1017)
        except ValueError: pass
        else: raise AssertionError("invalid raster accepted")
    print("AV raw-color, padding, stale-frame, layer-mask, truncated and receipt controls passed")

def main():
    selftest()
    if sys.argv[1:]==["selftest"]: return
    ap=argparse.ArgumentParser()
    for name in ("work","out","rom","native","core","snesref"):
        ap.add_argument("--"+name,type=Path,required=True)
    args=ap.parse_args()
    args.movie=p.movie.ARCHIVE
    args.movie_meta=p.movie.METADATA
    args.source_horizon=p.SOURCE_HORIZON
    args.native_backend="pinned-baldosa"
    args.case="zoom-zoo"
    args.source_followthrough=True
    args.zoo_next_bowl=True
    for name in ("bowl_source_movie_memory","bowl_next_switcher","dragster_next_zoo"):
        setattr(args,name,False)
    for name in ("SNESREF_NO_CLIP","SNESREF_NO_COLORMATH","UR_WINDOW_ADVANCE",
                 "SNESREF_PCM_FRAME_MAP","UR_QA01_RF095_NATIVE_PCM","UR_QA01_RF095_NATIVE_MAP"):
        os.environ.pop(name,None)
    os.environ.update(SNESREF_LAYERS="1f",SNESRECOMP_LAYER_MASK="0x1f")
    work,out=args.work,args.out
    work.mkdir(parents=True)
    out.mkdir(exist_ok=True)
    if file_sha(args.rom)!=p.entry.USA_ROM_SHA256:
        raise ValueError("wrong USA ROM")
    args.sram=work/"anchored.srm"
    source_input=work/"movie.input"
    subprocess.run([sys.executable,str(p.ROOT/"tools/extract_smv_input.py"),
        str(args.movie),"--input-out",str(source_input),"--sram-out",str(args.sram),
        "--sram-size","8192","--json-out",str(work/"movie-meta.json")],check=True)
    streams=list(p.rnc.find_streams(args.rom.read_bytes()))
    assert len(streams)==45
    event=p.scan_source(args,work,args.sram,source_input,p.unpack_method1(streams[1][1]))
    if event["source_active_frames_to_result"]!=5163 or event["source_next_bowl"]["source_result_to_next_active_entry_frames"]!=267:
        raise ValueError("original route changed")
    original,_=p.movie.read_movie(args.movie)
    window=p.movie.window(original,json.loads(args.movie_meta.read_text()),event["original_entry_frame"],END-START+6)
    cal=work/"calibration";cal.mkdir()
    script=cal/"entry.script"
    script.write_text(p.stock_crawler_script(2)+"quit\n")
    rl=p.engine.run_reference(cal,args,script,[])
    nl=p.replay_native(cal,args,script,[],0)
    rf,nf=p.engine.race_entry_frame(rl),p.engine.race_entry_frame(nl)
    if rf!=START or nf!=START:
        raise ValueError(f"unpaired calibrated entry {rf}/{nf}")
    events=[(rf+x["start"],x["duration"],int(x["mask"],16)) for x in window["relative_input_segments"]]
    replay=work/"replay"; replay.mkdir()
    script=replay/"complete.script"
    lines=[p.stock_crawler_script(2).rstrip()]
    last=START
    for frame in FRAMES:
        if frame>last: lines.append(f"wait {frame-last}")
        lines.append(f"dump scene-{frame-START:05d}")
        last=frame
    lines.append("quit")
    script.write_text("\n".join(lines)+"\n")
    shutil.copyfile(script,out/"complete.script")
    (out/"source.json").write_text(json.dumps(dict(source=event,rom_sha256=file_sha(args.rom),
        movie_sha256=file_sha(args.movie),seed_sha256=file_sha(args.sram),
        input_sha256=file_sha(source_input),native_sha256=file_sha(args.native),
        reference_sha256=file_sha(args.snesref),core_sha256=file_sha(args.core),
        source_window_sha256=window["raw_controller_window_sha256"],events=events),default=str))
    
    rl=p.engine.run_reference(replay,args,script,events)
    (out/"reference.log").write_text(rl)
    nl=p.replay_native(replay,args,script,events,0)
    (out/"native.log").write_text(nl)
    for name in ("ref.input","pinned-baldosa.input"):
        shutil.copyfile(replay/name,out/name)
    if p.engine.race_entry_frame(rl)!=START or p.engine.race_entry_frame(nl)!=START or "new_renderer=0" not in nl:
        raise ValueError("replay changed route or renderer")
    validate_receipts(rl,FRAMES);validate_receipts(nl,FRAMES)
    for side,log,marker in (("ref",rl,"UR_ZPAL_REF"),("native",nl,"UR_ZPAL_NATIVE")):
        trace=[line for line in log.splitlines() if line.startswith(marker+" ")]
        if not trace or not any("port=2122" in line for line in trace):
            raise ValueError("missing actual palette observer "+side)
        (out/(side+"-palette.log")).write_text("\n".join(trace)+"\n")
    (out/"native-dma-palette.log").write_text("\n".join(line for line in nl.splitlines() if line.startswith("UR_ZPAL_DMA "))+"\n")
    for side in ("ref","native"): (out/side).mkdir()
    rows=[]
    for frame in FRAMES:
        tag=f"scene-{frame-START:05d}"
        pair={}; row={"frame":frame}
        for side in ("ref","native"):
            base=replay/side
            raw=(base/(tag+".fb.bgrx")).read_bytes()
            meta=json.loads((base/(tag+".info.json")).read_text())
            pair[side]={"color":colors(raw,meta,side,frame)}
            for kind,size in SIZES.items():
                data=(base/(tag+"."+kind+".bin")).read_bytes()
                if len(data)!=size: raise ValueError("invalid "+kind+" size")
                pair[side][kind]=data
            w=pair[side]["wram"]
            row[side]={k:sha(v) for k,v in pair[side].items()}
            row[side].update(raw_raster=sha(raw),menu=w[0x9f],track=w[0xce],in_race=w[0x313])
            for suffix in ("fb.bgrx","info.json","regs.json",*(k+".bin" for k in SIZES)):
                name=tag+"."+suffix
                shutil.copyfile(base/name,out/side/name)
        row["difference_counts"]={k:sum(a!=b for a,b in zip(pair["ref"][k],pair["native"][k])) for k in pair["ref"]}
        row["palette_differences"]=[{"index":i//2,"ref":int.from_bytes(pair["ref"]["cgram"][i:i+2],"little"),"native":int.from_bytes(pair["native"]["cgram"][i:i+2],"little")} for i in range(0,512,2) if pair["ref"]["cgram"][i:i+2]!=pair["native"]["cgram"][i:i+2]]
        rows.append(row)
    (out/"result-state.json").write_text(json.dumps(dict(frames=len(rows),rows=rows,course_credit=0)))
    print("Bounded raw result/return state captured, zero course credit.")

if __name__=="__main__": main()
