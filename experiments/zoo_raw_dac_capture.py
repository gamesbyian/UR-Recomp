#!/usr/bin/env python3
"""Sparse boot-to-late-Zoo timer configuration witness with paired noninterference controls."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import wave
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import probe_original_event_complete as p
ENTRY, START, END = 1017,6040,6104
NATIVE_SHIFT = 0  # both actual stock calibration logs reached race entry at 1017 (50661086025)
KEYS=("UR_QA_DAC_ORIGINAL_PCM","UR_QA_DAC_ORIGINAL_MAP","UR_QA_DAC_ORIGINAL_STATE",
      "UR_QA01_RF095_NATIVE_PCM","UR_QA01_RF095_NATIVE_MAP","UR_QA_DAC_NATIVE_STATE",
      "SNESREF_PCM_FRAME_MAP","UR_KON_NATIVE","UR_KON_ORIGINAL")
def sha(data): return hashlib.sha256(data).hexdigest()
def read_map(path,count,start=START,end=END):
    with path.open() as f:
        rows=[(int(x["frame"]),int(x["samples"])) for x in csv.DictReader(f)]
    if ([x[0] for x in rows]!=list(range(start,end+1)) or rows[0][1]!=0
        or rows[-1][1]!=count or any(a[1]>b[1] for a,b in zip(rows,rows[1:]))):
        raise ValueError("invalid completed-frame/sample registration")
    return dict(rows)
def samples(path):
    raw=path.read_bytes()
    if not raw or len(raw)%4: raise ValueError("truncated PCM")
    return list(struct.iter_unpack("<hh",raw))
def states(path,count):
    raw=path.read_bytes()
    if len(raw)!=count*50: raise ValueError("state/sample length mismatch")
    return list(struct.iter_unpack("<25h",raw))
def onset(pcm,m,st,start=START,end=END):
    idx=next((i for i,x in enumerate(pcm) if x!=(0,0)),None)
    if idx is None:return None
    f=next(f for f in range(start+1,end+1) if m[f]>idx)
    return dict(sample=idx,frame_interval_end=f,offset=idx-m[f-1],pcm=pcm[idx],
                state=st[idx],preceding_state=st[idx-1] if idx else None)
def selftest():
    assert onset([(0,0),(1,0)],{f:0 if f==START else 2 for f in range(START,END+1)},[(0,)*25,(1,)*25])["sample"]==1
    assert onset([(0,0)],{f:1 for f in range(START,END+1)},[(0,)*25]) is None
    assert onset([(0,0),(1,0)],{f:0 if f==START+1 else 2 for f in range(START+1,END+2)},[(0,)*25,(1,)*25],START+1,END+1)["frame_interval_end"]==START+2
    print("raw DAC onset exact-sample controls passed")
def main():
    selftest()
    if sys.argv[1:]==["selftest"]:return
    ap=argparse.ArgumentParser()
    for name in ("work","out","rom","native","core","snesref"):
        ap.add_argument("--"+name,type=Path,required=True)
    a=ap.parse_args()
    work,out=a.work,a.out
    work.mkdir(parents=True);out.mkdir(exist_ok=True)
    a.native_backend="pinned-baldosa";a.case="zoom-zoo";a.zoo_next_bowl=False
    a.sram=work/"anchored.srm"
    require_rom="859ec99fdc25dd9b239d9085bf656e4f49c93a32faa5bb248da83efd68ebd478"
    if sha(a.rom.read_bytes())!=require_rom: raise ValueError("wrong USA ROM")
    source_input=work/"movie.input"
    subprocess.run([sys.executable,str(p.ROOT/"tools/extract_smv_input.py"),str(p.movie.ARCHIVE),
        "--input-out",str(source_input),"--sram-out",str(a.sram),"--sram-size","8192",
        "--json-out",str(work/"movie-meta.json")],check=True)
    movie,_=p.movie.read_movie(p.movie.ARCHIVE)
    window=p.movie.window(movie,json.loads(p.movie.METADATA.read_text()),3190,5446)
    expected="a3fd9d56830f7bf1e898ff663660182c95d7731b6e6812cfa179a8f5e3d05b80"
    if window["raw_controller_window_sha256"]!=expected or sha(a.sram.read_bytes())!="a6af0ddf25ae5feafba301100938f5ef81137ee76dcdc483a04fb6e961347828" or sha(source_input.read_bytes())!="2e6a0c4adb69b50cd3bec8f6e2679387587adddf7c9677a40ada7dc159cdf0d9":
        raise ValueError("prior independently authenticated source input identity changed")
    events=[(ENTRY+x["start"],min(x["duration"],END-ENTRY-x["start"]),int(x["mask"],16))
            for x in window["relative_input_segments"] if x["start"]<END-ENTRY]
    os.environ.update(SNESREF_LAYERS="1f",SNESRECOMP_LAYER_MASK="0x1f")
    for k in KEYS:os.environ.pop(k,None)
    cal=work/"cal";cal.mkdir();script=cal/"entry.script"
    script.write_text(p.stock_crawler_script(2)+"quit\n")
    for side,runner in (("ref",lambda:p.engine.run_reference(cal,a,script,[])),("native",lambda:p.replay_native(cal,a,script,[],0))):
        log=runner();(out/(side+"-cal.log")).write_text(log)
        if p.engine.race_entry_frame(log)!=ENTRY+(NATIVE_SHIFT if side=="native" else 0):raise ValueError("source entry calibration changed "+side)
    (out/"source.json").write_text(json.dumps(dict(rom_sha256=require_rom,source_window_sha256=expected,
        prior_run=49248072046,movie_entry=3190,events=events,interval=[START,END],native_entry_shift=NATIVE_SHIFT,native_interval=[START+NATIVE_SHIFT,END+NATIVE_SHIFT]),indent=2))
    for mode in ("control","trace"):
        folder=work/mode;folder.mkdir()
        script=folder/"route.script"
        anchors=[6040,6055,6056,6057,6104]
        lines=[p.stock_crawler_script(2).rstrip()]
        cursor=ENTRY
        for frame in anchors:
            lines.extend((f"wait {frame-cursor}",f"dump late-{frame}"))
            cursor=frame
        lines.append("quit")
        script.write_text("\n".join(lines)+"\n")
        for k in KEYS:os.environ.pop(k,None)
        os.environ.update(UR_QA_DAC_ORIGINAL_PCM="original.pcm",UR_QA_DAC_ORIGINAL_MAP="original-map.csv",
            UR_QA_DAC_ORIGINAL_STATE="original-state.bin",SNESREF_PCM_FRAME_MAP="original-callback-map.csv")
        if mode=="trace": os.environ["UR_KON_ORIGINAL"]="original-kon.bin"
        rl=p.engine.run_reference(folder,a,script,events)
        os.environ.update(UR_QA01_RF095_NATIVE_PCM="native.pcm",
            UR_QA01_RF095_NATIVE_MAP="native-map.csv",UR_QA_DAC_NATIVE_STATE="native-state.bin")
        if mode=="trace": os.environ["UR_KON_NATIVE"]="native-kon.bin"
        nl=p.replay_native(folder,a,script,events,NATIVE_SHIFT)
        for side,log in (("ref",rl),("native",nl)):
            (out/(mode+"-"+side+".log")).write_text(log)
            shift=NATIVE_SHIFT if side=="native" else 0
            if p.engine.race_entry_frame(log)!=ENTRY+shift or any(p.observed_dump_frame(log,f"late-{f}")!=f+shift for f in anchors):
                raise ValueError("actual guest observation phase changed")
            target=out/mode/side;target.mkdir(parents=True)
            for anchor in ("race-entered",*(f"late-{f}" for f in anchors)):
                for suffix in ("wram.bin","sram.bin","fb.bgrx","info.json"):
                    name=anchor+"."+suffix
                    shutil.copyfile(folder/side/name,target/name)
    for side in ("ref","native"):
        for anchor in ("race-entered",*(f"late-{f}" for f in anchors)):
            for suffix in ("wram.bin","sram.bin","fb.bgrx"):
                name=anchor+"."+suffix
                if (out/"control"/side/name).read_bytes()!=(out/"trace"/side/name).read_bytes():
                    raise ValueError("observation changed actual guest state/raster "+side+"/"+name)
    for name in ("original.pcm","original-map.csv","original-state.bin","native.pcm","native-map.csv","native-state.bin"):
        if (work/"control"/name).read_bytes()!=(work/"trace"/name).read_bytes():
            raise ValueError("KON trace changed raw PCM/state/map: "+name)
    for name in ("original-kon.bin","native-kon.bin"):
        if (work/"control"/name).exists(): raise ValueError("disabled chronology produced output")
    t=work/"trace"
    for name in ("original.pcm","original-map.csv","original-state.bin","native.pcm","native-map.csv",
                 "native-state.bin","ref.input","pinned-baldosa.input","route.script","original-kon.bin","native-kon.bin"):
        shutil.copyfile(t/name,out/name)
    orig=samples(out/"original.pcm");nat=samples(out/"native.pcm")
    om=read_map(out/"original-map.csv",len(orig));nm=read_map(out/"native-map.csv",len(nat),START,END+NATIVE_SHIFT)
    os_=states(out/"original-state.bin",len(orig));ns=states(out/"native-state.bin",len(nat))
    if "UR_DAC_ORIGINAL_CAPTURE samples="+str(len(orig))+" failed=0" not in (out/"trace-ref.log").read_text():
        raise ValueError("original source capture did not acknowledge")
    if "QA01RF095NATIVE_" in (out/"trace-native.log").read_text():
        raise ValueError("native source capture error")
    chronology={}
    for side,mapping,logside in (("original",om,"ref"),("native",nm,"native")):
        raw=(out/(side+"-kon.bin")).read_bytes()
        if not raw or len(raw)%36: raise ValueError("invalid trace "+side)
        ev=list(struct.iter_unpack("<9i",raw))
        all_bounds=[(x[1],x[2]) for x in ev if x[0]==0]
        bounds=[x for x in all_bounds if x[0]>=START]
        if not all_bounds or any(b[0]!=a[0]+1 for a,b in zip(all_bounds,all_bounds[1:])): raise ValueError("frame continuity "+side)
        if bounds!=list(mapping.items()): raise ValueError("trace DAC boundary mismatch "+side)
        if any(a[1]>b[1] or a[2]>b[2] for a,b in zip(ev,ev[1:])): raise ValueError("trace order "+side)
        if ev[-1][0]!=0 or any(x[0] not in (0,12,13,14,15,16) for x in ev): raise ValueError("trace type/end "+side)
        receipt=f"UR_KON_CHRONOLOGY rows={len(ev)} samples={bounds[-1][1]} failed=0"
        if receipt not in (out/("trace-"+logside+".log")).read_text(): raise ValueError("missing trace receipt "+side)
        accesses=[x for x in ev if x[0] in (18,19)]
        producer=[x for x in ev if x[0] in (16,17)]
        io=[x for x in ev if x[0] in (12,13)]
        ops=[x for x in ev if x[0]==14]
        if not ops or not io: raise ValueError("missing actual SPC execution "+side)
        if any(x[3] not in range(4) or x[4] not in range(256) or not 0<=x[5]<1<<24 or x[8] not in (1,2) for x in accesses): raise ValueError("invalid CPU access "+side)
        if any(x[3] not in range(4) or x[4] not in range(256) for x in producer): raise ValueError("invalid producer "+side)
        if any(x[3] not in range(0xf0,0x100) or x[4] not in range(256) for x in io): raise ValueError("invalid SPC MMIO "+side)
        config=[x for x in io if x[0]==13]
        reads=[x for x in io if x[0]==12]
        command=[x for x in producer if x[3]==0 and x[4]==255 and 6052<=x[1]<6068]
        if not config or not reads or not command: raise ValueError("missing timer configuration/read/late delivery "+side)
        if any(x[3] not in (0xf1,0xfa,0xfb,0xfc) for x in config) or any(x[3]!=0xff for x in reads):
            raise ValueError("invalid sparse MMIO "+side)
        if len({x[1] for x in reads})!=len(reads) or len({x[1] for x in ops})!=len(ops):
            raise ValueError("not sparse "+side)
        for i,x in enumerate(ev):
            if x[0] not in (12,13): continue
            snapshots=ev[i+1:i+4]
            if len(snapshots)!=3 or any(t[0]!=15 or t[3]!=j or t[5]!=x[3] or t[6]!=x[6] or t[8]!=x[0]
                for j,t in enumerate(snapshots)):
                raise ValueError("incomplete timer MMIO snapshots "+side)
        if sum(x[0]==15 for x in ev)!=3*len(io): raise ValueError("orphan snapshots "+side)
        chronology[side]=dict(rows=len(ev),counts={str(k):sum(x[0]==k for x in ev) for k in range(20)},
            first_boundary=all_bounds[0],first_instruction=ops[0],first_configuration=config[0],
            clock_nonincreasing_edges=[(a,b) for a,b in zip(ops,ops[1:]) if a[6]>=b[6]],
            last_configuration_before_late_ff=[x for x in config if x[6]<=command[0][6]][-8:],
            late_ff_delivery=command)
    rows=[]
    for f in anchors:
        w=[]
        for side in ("ref","native"):
            raw=(out/"trace"/side/f"late-{f}.wram.bin").read_bytes()
            if len(raw)!=131072: raise ValueError("invalid full WRAM")
            w.append(raw)
        diffs=[i for i,(x,y) in enumerate(zip(*w)) if x!=y]
        rows.append(dict(frame=f,race_relative=f-ENTRY,exact=not diffs,diff_count=len(diffs),first_diffs=diffs[:64],
                         pointer_counter_ref=[w[0][i] for i in (0x63,0x64,0x69)],
                         pointer_counter_native=[w[1][i] for i in (0x63,0x64,0x69)],
                         ref_sha=sha(w[0]),native_sha=sha(w[1])))
    (out/"late-transfer-review.json").write_text(json.dumps(dict(rows=rows,trace=chronology,
        fields="12 first FF read/frame; 13 all F1/FA..FC writes; 15 all three post-MMIO timer snapshots; 14 first actual SPC instruction/frame; 16 actual port0 FF delivery; pre-first-observation reset history unobserved; local clocks not aligned",
        control_trace_equal=True,course_credit=0),indent=2))
    print("Sparse actual Zoo timer configuration witness retained; no course admission")
if __name__=="__main__":main()
