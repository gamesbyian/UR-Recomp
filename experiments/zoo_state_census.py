"""Continuous real Zoo RGB audit; host-frame comparison, not clock parity."""
import argparse
import hashlib
import gzip
import re
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import probe_original_event_complete as p
from qa01_frame_capture_replay import acknowledgments

DURATION=5163
TAIL=280
EXTS=("fb.bgrx","info.json","wram.bin","sram.bin","vram.bin","cgram.bin","oam.bin","regs.json")
SIZES={"fb.bgrx":256*224*4,"wram.bin":131072,"sram.bin":8192,"vram.bin":65536,"cgram.bin":512,"oam.bin":544}
def digest(data):
    return hashlib.sha256(data).hexdigest()
def sha(path):
    return digest(path.read_bytes())
def rgb(data):
    if len(data)!=SIZES["fb.bgrx"]:
        raise ValueError("truncated or wrong dimensions")
    return data[0::4]+data[1::4]+data[2::4]
def dense_tail(script):
    out=[]
    offset=None
    for line in script.splitlines():
        if line=="dump result-onset":
            offset=0
        if offset is not None and line.startswith("wait "):
            for _ in range(int(line.split()[1])):
                offset+=1
                out.extend(("wait 1",f"dump qa01-frame-{DURATION+offset:06d}"))
        else:
            out.append(line)
    if offset!=TAIL:
        raise ValueError("unexpected source terminal span")
    return "\n".join(out)+"\n"
def validate_info(info,host,side):
    if (info["frame"]!=host or (info["fb_width"],info["fb_height"])!=(256,224)
        or (info["fb_dump_format"] if side=="ref" else info["pixel_format"])!="BGRX8888"):
        raise ValueError("unbound or incompatible framebuffer")
    mask=int(info["layer_mask"],16) if side=="ref" else int(info["layer_mask"])
    if mask&31!=31:
        raise ValueError("layer filtering active")
    if side=="ref" and (info["no_clip"] or info["no_colormath"]):
        raise ValueError("reference treatment active")
    return side!="ref" or info["fb_frame"]==host

TRACE = re.compile(r"URSRAM (ref|native|cart) ([RW]) (\d+) (\d+) (\d+) ([0-9a-fA-F]+) ([0-9a-fA-F]+) ([0-9a-fA-F]+) (\d+) ([0-9a-fA-F]+) ([0-9a-fA-F]+)")
def parse_sram_trace(log,side):
    result=[]
    for line in log.splitlines():
        if "URSRAM " not in line: continue
        m=TRACE.search(line)
        if not m: raise ValueError("malformed SRAM access "+line)
        origin,op,frame,v,h,addr,off,value,width,pc,old=m.groups()
        frame,v,h,width=map(int,(frame,v,h,width))
        addr,off,value,pc,old=map(lambda x:int(x,16),(addr,off,value,pc,old))
        if (origin not in (("ref",) if side=="ref" else ("native","cart"))
            or not 6300<=frame<=6390 or not 0x700<=off<=0x840
            or width not in (1,2) or value>=1<<(width*8) or old>=1<<(width*8)
            or not 0<=addr<0x1000000 or not 0<=pc<0x1000000):
            raise ValueError("invalid access fields")
        result.append(dict(origin=origin,op=op,frame=frame,v=v,h=h,address=addr,offset=off,value=value,width=width,pc_context=pc,old=old))
    if not result or not any(x["op"]=="W" for x in result):
        raise ValueError("SRAM writer instrumentation did not activate: "+side)
    return result

def differences(a,b):
    if len(a)!=len(b): raise ValueError('unequal memory sizes')
    return [[i,x,y] for i,(x,y) in enumerate(zip(a,b)) if x!=y] if a!=b else []

def selftest():
    assert parse_sram_trace("URSRAM ref W 6345 225 12 700755 755 60 1 80abcd 00","ref")[0]["offset"]==0x755
    for bad in ("", "URSRAM ref W 6345 225 12 700755 755 100 1 80abcd 00", "URSRAM native W 6345 225 12 700755 755 60 1 80abcd 00"):
        try: parse_sram_trace(bad,"ref")
        except ValueError: pass
        else: raise AssertionError("bad writer trace accepted")
    assert differences(b'\x00\x01\x02',b'\x00\x02\x02')==[[1,1,2]]
    assert differences(b'\xff',b'\xff')==[]
    try: differences(b'',b'\x00')
    except ValueError: pass
    else: raise AssertionError('unequal memory sizes accepted')

    a=bytes(SIZES["fb.bgrx"]); b=bytearray(a); b[3]=255
    assert rgb(a)==rgb(b)
    b[0]=1
    assert rgb(a)!=rgb(b)
    try: rgb(a[:-1])
    except ValueError: pass
    else: raise AssertionError("truncated frame accepted")
    script="wait 4\ndump result-onset\nwait 6\ndump result-stable\nwait 274\nquit\n"
    s=dense_tail(script).splitlines()
    assert s.count("wait 1")==TAIL and s.count("wait 4")==1
    assert f"dump qa01-frame-{DURATION+TAIL:06d}" in s
    assert s.index("dump result-stable")==s.index(f"dump qa01-frame-{DURATION+6:06d}")+1
    info=dict(frame=1017,fb_width=256,fb_height=224,fb_dump_format="BGRX8888",
              layer_mask="1f",no_clip=False,no_colormath=False,fb_frame=1017)
    assert validate_info(info,1017,"ref")
    assert not validate_info(dict(info,fb_frame=1016),1017,"ref")
    for change in (dict(frame=1016),dict(fb_width=255),dict(layer_mask="0f"),dict(no_clip=True)):
        try: validate_info(dict(info,**change),1017,"ref")
        except ValueError: pass
        else: raise AssertionError("invalid framebuffer accepted")
    print("RGB padding, changed pixel, truncation, dense timing, stale frame and invalid metadata controls passed")
def main(args):
    work,out=args.work,args.out
    work.mkdir(parents=True);out.mkdir(parents=True)
    args.case="zoom-zoo";args.native_backend="pinned-baldosa"
    args.movie=p.movie.ARCHIVE;args.movie_meta=p.movie.METADATA
    args.source_horizon=p.SOURCE_HORIZON
    args.source_followthrough=args.zoo_next_bowl=True
    args.bowl_source_movie_memory=args.bowl_next_switcher=args.dragster_next_zoo=False
    for name in ("SNESREF_LAYERS","SNESRECOMP_LAYER_MASK","SNESREF_NO_CLIP","SNESREF_NO_COLORMATH","UR_WINDOW_ADVANCE"):
        os.environ.pop(name,None)
    if sha(args.rom)!=p.entry.USA_ROM_SHA256: raise ValueError("wrong ROM")
    source_input=work/"movie.input";args.sram=work/"anchored.srm"
    subprocess.run([sys.executable,str(p.ROOT/"tools/extract_smv_input.py"),
        str(args.movie),"--input-out",str(source_input),"--sram-out",str(args.sram),
        "--sram-size","8192","--json-out",str(work/"movie-meta.json")],check=True)
    streams=list(p.rnc.find_streams(args.rom.read_bytes()))
    if len(streams)!=45: raise ValueError("wrong source stream census")
    slot,track,menu,_=p.CASES[args.case]
    decoded=p.unpack_method1(streams[slot-1][1])
    event=p.scan_source(args,work,args.sram,source_input,decoded)
    if event["source_active_frames_to_result"]!=DURATION: raise ValueError("source duration drift")
    original_bytes,_=p.movie.read_movie(args.movie)
    window=p.movie.window(original_bytes,json.loads(args.movie_meta.read_text()),
                         event["original_entry_frame"],DURATION+TAIL+6)
    cal=work/"calibration";cal.mkdir()
    script=cal/"entry.script";script.write_text(p.stock_crawler_script(slot)+"quit\n")
    rl=p.engine.run_reference(cal,args,script,[])
    nl=p.replay_native(cal,args,script,[],0)
    rf,nf=p.engine.race_entry_frame(rl),p.engine.race_entry_frame(nl)
    if rf is None or nf!=rf: raise ValueError("unpaired race entry")
    events=[(rf+part["start"],part["duration"],int(part["mask"],16))
            for part in window["relative_input_segments"]]
    replay=work/"replay";replay.mkdir()
    script=replay/"complete.script"
    script.write_text(dense_tail(p.replay_script(slot,menu,[0],False,
        source_followthrough=True,zoo_next_bowl=True,continuous_window=(0,DURATION),
        source_result_frame=DURATION)))
    shutil.copyfile(script,out/"complete.script")
    (out/"source.json").write_text(json.dumps(dict(
        original_entry=event["original_entry_frame"],original_result=event["original_result_frame"],
        source_duration=DURATION,reference_entry=rf,native_entry=nf,
        seed_sha256=sha(args.sram),movie_sha256=sha(args.movie),source_input_sha256=sha(source_input),
        rom_sha256=sha(args.rom),native_sha256=sha(args.native),core_sha256=sha(args.core),
        reference_sha256=sha(args.snesref),events=events),indent=2))
    rl=p.engine.run_reference(replay,args,script,events)
    (out/"reference.log").write_text(rl)
    nl=p.replay_native(replay,args,script,events,0)
    (out/"native.log").write_text(nl)
    for side,log in (("ref",rl),("native",nl)):
        trace=parse_sram_trace(log,side)
        (out/(side+"-sram-access.json")).write_text(json.dumps(trace,separators=(",",":"))+"\n")
    if p.engine.race_entry_frame(rl)!=rf or p.engine.race_entry_frame(nl)!=nf:
        raise ValueError("entry changed")
    if "new_renderer=0" not in nl: raise ValueError("wrong renderer")
    for name in ("ref.input","pinned-baldosa.input"):
        shutil.copyfile(replay/name,out/name)
    observed={s:acknowledgments(out/log,"qa01-frame-",6,g) for s,log,g in
              (("ref","reference.log","original"),("native","native.log","native"))}
    required=set(range(DURATION+TAIL+1))
    if any(set(v)!=required for v in observed.values()):
        raise ValueError("missing or extra actual frame acknowledgments")
    rows=[];retained=set();previous=None
    census={k:Counter() for k in SIZES if k!='fb.bgrx'}
    first={};active=[];nonexact=[];sram_raw=[]
    def retain(f):
        if f in retained or not 0<=f<=DURATION+TAIL:return
        retained.add(f)
        for side in observed:
            dest=out/side;dest.mkdir(exist_ok=True)
            tag=f"qa01-frame-{f:06d}"
            for ext in EXTS:
                shutil.copyfile(replay/side/(tag+"."+ext),dest/(tag+"."+ext))
    # Frame labels are not silently rebased when the guest reaches a result early/late.
    for f in sorted(required):
        tag=f"qa01-frame-{f:06d}"
        row={"relative_frame":f,"sides":{}}
        payload={}
        for side in observed:
            host=observed[side][f];folder=replay/side
            if host!=rf+f: raise ValueError(f"unequal actual host anchor {side} {f}: {host}")
            info=json.loads((folder/(tag+".info.json")).read_text())
            fresh=validate_info(info,host,side)
            data={ext:(folder/(tag+"."+ext)).read_bytes() for ext in SIZES}
            if any(len(data[k])!=n for k,n in SIZES.items()):
                raise ValueError("invalid raw guest capture length")
            payload[side]=data
            row["sides"][side]={"host":host,"fresh":fresh,"rgb_sha256":digest(rgb(data["fb.bgrx"])),
                                "raw_sha256":{ext:digest(v) for ext,v in data.items()}}
        fresh=all(x["fresh"] for x in row["sides"].values())
        a,b=payload["ref"],payload["native"]
        row["rgb_equal"]=rgb(a["fb.bgrx"])==rgb(b["fb.bgrx"]) if fresh else None
        row["memory_equal"]={k:a[k]==b[k] for k in SIZES if k!="fb.bgrx"}
        row["menu"]=[a["wram.bin"][0x9f],b["wram.bin"][0x9f]]
        # Preserve every differing byte including both values; no address mask.
        delta={}
        for k in census:
            changes=differences(a[k],b[k])
            if changes:
                delta[k]=changes
                census[k].update(x[0] for x in changes)
                if k not in first:
                    first[k]=f
                    for selected in (f-1,f,f+1):retain(selected)
                if k=="sram.bin":sram_raw.append(f)
                if k!="wram.bin":
                    for side in observed:
                        dest=out/"region-differences"/side
                        dest.mkdir(parents=True,exist_ok=True)
                        (dest/(tag+"."+k)).write_bytes(payload[side][k])
        if delta:nonexact.append({"relative_frame":f,"regions":delta})
        # Include actual nonuniform gameplay raster controls, not just black transitions.
        if len(active)<6 and (not active or f-active[-1]>=600):
            if len(set(a["fb.bgrx"][0::4]))>1 and len(set(b["fb.bgrx"][0::4]))>1:
                active.append(f);retain(f)
        state=row["rgb_equal"]
        if f in (0,DURATION-1,DURATION,DURATION+1,DURATION+266,DURATION+267,DURATION+TAIL):
            retain(f)
        if state!=previous and len(retained)<30:
            for selected in (f-1,f,f+1):retain(selected)
        previous=state
        rows.append(row)
    if not active: raise ValueError('no independently retained active raster')
    with gzip.open(out/'unmasked-byte-differences.json.gz','wt',encoding='utf-8') as fp:
        json.dump(nonexact,fp,separators=(',',':'))
    (out/'state-census.json').write_text(json.dumps(dict(first_difference=first,
        differing_occurrences={k:sum(v.values()) for k,v in census.items()},
        addresses={k:dict(sorted(v.items())) for k,v in census.items()},
        active_raster_controls=active,sram_raw_frames=sram_raw,course_credit=0),separators=(',',':'))+'\n')
    result={"frames":len(rows),"rgb_equal":sum(x["rgb_equal"] is True for x in rows),
        "rgb_different":sum(x["rgb_equal"] is False for x in rows),
        "stale":sum(x["rgb_equal"] is None for x in rows),
        "first_rgb_difference":next((x["relative_frame"] for x in rows if x["rgb_equal"] is False),None),
        "first_stale":next((x["relative_frame"] for x in rows if x["rgb_equal"] is None),None),
        "retained_raw_frames":sorted(retained),"rows":rows,
        "clock_equivalence_proven":False,"usa_course_credit":0}
    (out/"continuous-rgb.json").write_text(json.dumps(result,separators=(",",":"))+"\n")
    print({k:v for k,v in result.items() if k!="rows"})
if __name__=="__main__":
    selftest()
    if sys.argv[1:]!=["selftest"]:
        ap=argparse.ArgumentParser()
        for name in ("work","out","rom","native","core","snesref"):
            ap.add_argument("--"+name,type=Path,required=True)
        main(ap.parse_args())
