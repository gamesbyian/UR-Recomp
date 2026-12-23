#!/usr/bin/env python3
"""Same-source complete Zoo raster and PCM observation, no gate promotion."""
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
START, END = 1017, 6457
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

def validate_receipts(log, start, end):
    seen={}
    for match in re.finditer(r"script f=(\d+) dump (scene-\d{5})(?=\s|$)",log):
        tag=match[2]
        if tag in seen:
            raise ValueError("duplicate actual dump receipt "+tag)
        seen[tag]=int(match[1])
    want={f"scene-{i-start:05d}":i for i in range(start,end+1)}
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
    validate_receipts(valid,1017,1018)
    for bad in (valid+valid,valid.replace("1018","1019"),valid.splitlines()[0]):
        try: validate_receipts(bad,1017,1018)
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
    for name in ("work","out","rom","native","baseline","core","snesref"):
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
    import csv
    anchors=[0,1,30,120,799,1024,4096,5035,5040,5162,5163,5164,5226,5429,5430,5440]
    script=work/"complete.script"
    lines=[p.stock_crawler_script(2).rstrip()]
    prev=0
    for i in anchors:
        if i>prev: lines.append(f"wait {i-prev}")
        lines.append(f"dump scene-{i:05d}")
        prev=i
    lines.append("quit")
    script.write_text("\n".join(lines)+"\n")
    shutil.copyfile(script,out/"complete.script")
    (out/"source.json").write_text(json.dumps(dict(source=event,rom_sha256=file_sha(args.rom),
        movie_sha256=file_sha(args.movie),seed_sha256=file_sha(args.sram),input_sha256=file_sha(source_input),
        source_window_sha256=window["raw_controller_window_sha256"],events=events),default=str))
    binaries={"baseline":args.baseline,"corrected":args.native}
    results={}
    os.environ.update(UR_QA01_RF095_NATIVE_PCM="rf095-native.pcm",UR_QA01_RF095_NATIVE_MAP="rf095-native-map.csv")
    for label,binary in binaries.items():
        replay=work/label;replay.mkdir()
        args.native=binary
        log=p.replay_native(replay,args,script,events,0)
        dst=out/label;dst.mkdir()
        (dst/"native.log").write_text(log)
        assert p.engine.race_entry_frame(log)==START and "new_renderer=0" in log
        assert "QA01RF095NATIVE_" not in log and "[brk]" not in log and "rollback load FAILED" not in log
        assert (replay/"native"/"host-save-exit.txt").read_text().strip()=="0"
        counts=[tuple(map(int,m)) for m in re.findall(r"^SPCIMPACT (\d+) (\d+) (\d+)$",log,re.M)]
        assert [c[0] for c in counts]==list(range(4)) and all(0<=c[2]<=c[1] for c in counts)
        assert counts[0][1]>0
        examples=re.findall(r"^SPCEXAMPLE (\d+) ([0-9a-f]+) (\d+) (\d+)$",log,re.M)
        for i,total,hit in counts:
            assert sum(int(e[0])==i for e in examples)==min(8,hit)
        for name in ("pinned-baldosa.input","rf095-native.pcm","rf095-native-map.csv"):
            shutil.copyfile(replay/name,dst/name)
        raw=(dst/"rf095-native.pcm").read_bytes()
        with (dst/"rf095-native-map.csv").open() as f:
            rows=[(int(x["frame"]),int(x["samples"])) for x in csv.DictReader(f)]
        assert [r[0] for r in rows]==list(range(START,END+1))
        assert rows[0][1]==0 and rows[-1][1]*4==len(raw) and len(raw)>0
        assert all(a[1]<=b[1] for a,b in zip(rows,rows[1:]))
        receipts=[(int(m[1]),int(m[2])) for m in re.finditer(r"script f=(\d+) dump scene-(\d{5})(?=\s|$)",log)]
        assert receipts==[(START+i,i) for i in anchors],receipts
        scenes={}
        for i in anchors:
            tag=f"scene-{i:05d}"
            d=replay/"native"
            fb=(d/(tag+".fb.bgrx")).read_bytes()
            meta=json.loads((d/(tag+".info.json")).read_text())
            colors(fb,meta,"native",START+i)
            w=(d/(tag+".wram.bin")).read_bytes()
            s=(d/(tag+".sram.bin")).read_bytes()
            assert len(w)==131072 and len(s)==8192
            scenes[str(START+i)]={"raster":sha(fb),"wram":sha(w),"sram":sha(s),"menu":w[0x9f],"track":w[0xce],"in_race":w[0x313]}
            for suffix in ("fb.bgrx","info.json","wram.bin","sram.bin"):
                name=tag+"."+suffix
                shutil.copyfile(d/name,dst/name)
        shutil.copyfile(replay/"native"/"host-exit.sram.bin",dst/"host-exit.sram.bin")
        results[label]=dict(counts=counts,examples=examples,pcm_sha256=sha(raw),pairs=len(raw)//4,scenes=scenes)
    a,b=(out/x for x in ("baseline","corrected"))
    assert (a/"pinned-baldosa.input").read_bytes()==(b/"pinned-baldosa.input").read_bytes()
    ap,bp=[(d/"rf095-native.pcm").read_bytes() for d in (a,b)]
    import struct
    common=min(len(ap),len(bp))
    changed=sum(x!=y for x,y in zip(struct.iter_unpack("<hh",ap[:common]),struct.iter_unpack("<hh",bp[:common])))
    results["comparison"]=dict(pcm_equal=ap==bp,changed_common_pairs=changed,
        map_equal=(a/"rf095-native-map.csv").read_bytes()==(b/"rf095-native-map.csv").read_bytes(),
        scenes_equal=results["baseline"]["scenes"]==results["corrected"]["scenes"],
        disk_save_equal=(a/"host-exit.sram.bin").read_bytes()==(b/"host-exit.sram.bin").read_bytes(),
        course_credit=0)
    (out/"spc-game-review.json").write_text(json.dumps(results,indent=2))
    print(json.dumps(results["comparison"],indent=2))
if __name__=="__main__": main()
