"""Continuous real Zoo RGB audit; host-frame comparison, not clock parity."""
import argparse
import hashlib
import gzip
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

def differences(a,b):
    if len(a)!=len(b): raise ValueError('unequal memory sizes')
    return [[i,x,y] for i,(x,y) in enumerate(zip(a,b)) if x!=y] if a!=b else []

def selftest():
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
    if rf!=1017: raise ValueError("capture start differs from observed race entry")
    os.environ["UR_STAGE_REF_PCM"]=str(replay/"stage-original.pcm")
    os.environ["UR_STAGE_REF_MAP"]=str(replay/"stage-original.csv")
    rl=p.engine.run_reference(replay,args,script,events)
    os.environ.pop("UR_STAGE_REF_PCM")
    os.environ.pop("UR_STAGE_REF_MAP")
    (out/"reference.log").write_text(rl)
    os.environ["UR_QA01_RF095_NATIVE_PCM"]=str(replay/"stage-native.pcm")
    os.environ["UR_QA01_RF095_NATIVE_MAP"]=str(replay/"stage-native.csv")
    nl=p.replay_native(replay,args,script,events,0)
    (out/"native.log").write_text(nl)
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
    for s,acks in observed.items():
        if any(acks[f]!=rf+f for f in required):
            raise ValueError("incorrect actual host boundary "+s)
    for name in ("stage-original.pcm","stage-original.csv","stage-native.pcm","stage-native.csv"):
        shutil.copyfile(replay/name,out/name)
    for s in observed:
        dest=out/s;dest.mkdir()
        for f in (0,16,1216,5162,5163,5164,5327,5328,5329,5430,5443):
            tag=f"qa01-frame-{f:06d}"
            for ext in EXTS:
                shutil.copyfile(replay/s/(tag+"."+ext),dest/(tag+"."+ext))
    print("Both guests: 5444 actual acknowledged frames; same source input schedule")
if __name__=="__main__":
    selftest()
    if sys.argv[1:]!=["selftest"]:
        ap=argparse.ArgumentParser()
        for name in ("work","out","rom","native","core","snesref"):
            ap.add_argument("--"+name,type=Path,required=True)
        main(ap.parse_args())
