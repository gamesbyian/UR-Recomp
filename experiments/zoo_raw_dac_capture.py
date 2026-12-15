#!/usr/bin/env python3
"""64 actual guest-frame intervals: original raw DSP DAC vs native raw DSP DAC."""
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
START, END = 1017,1081
NATIVE_SHIFT = 1  # independently observed candidate calibration, not a runtime adjustment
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
    events=[(START+x["start"],min(x["duration"],END-START-x["start"]),int(x["mask"],16))
            for x in window["relative_input_segments"] if x["start"]<END-START]
    os.environ.update(SNESREF_LAYERS="1f",SNESRECOMP_LAYER_MASK="0x1f")
    for k in KEYS:os.environ.pop(k,None)
    cal=work/"cal";cal.mkdir();script=cal/"entry.script"
    script.write_text(p.stock_crawler_script(2)+"quit\n")
    for side,runner in (("ref",lambda:p.engine.run_reference(cal,a,script,[])),("native",lambda:p.replay_native(cal,a,script,[],0))):
        log=runner();(out/(side+"-cal.log")).write_text(log)
        if p.engine.race_entry_frame(log)!=START+(NATIVE_SHIFT if side=="native" else 0):raise ValueError("source entry calibration changed "+side)
    (out/"source.json").write_text(json.dumps(dict(rom_sha256=require_rom,source_window_sha256=expected,
        prior_run=49248072046,movie_entry=3190,events=events,interval=[START,END],native_entry_shift=NATIVE_SHIFT,native_interval=[START+NATIVE_SHIFT,END+NATIVE_SHIFT]),indent=2))
    for mode in ("control","trace"):
        folder=work/mode;folder.mkdir()
        script=folder/"route.script"
        script.write_text(p.stock_crawler_script(2)+f"wait {END-START}\ndump dac-end\nquit\n")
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
            if p.engine.race_entry_frame(log)!=START+shift or p.observed_dump_frame(log,"dac-end")!=END+shift:
                raise ValueError("actual guest observation phase changed")
            target=out/mode/side;target.mkdir(parents=True)
            for anchor in ("race-entered","dac-end"):
                for suffix in ("wram.bin","sram.bin","fb.bgrx","info.json"):
                    name=anchor+"."+suffix
                    shutil.copyfile(folder/side/name,target/name)
    for side in ("ref","native"):
        for anchor in ("race-entered","dac-end"):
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
                 "native-state.bin","original-callback-map.csv","snesref_audio.wav","ref.input","pinned-baldosa.input","route.script","original-kon.bin","native-kon.bin"):
        shutil.copyfile(t/name,out/name)
    orig=samples(out/"original.pcm");nat=samples(out/"native.pcm")
    om=read_map(out/"original-map.csv",len(orig));nm=read_map(out/"native-map.csv",len(nat),START,END+NATIVE_SHIFT)
    os_=states(out/"original-state.bin",len(orig));ns=states(out/"native-state.bin",len(nat))
    if "UR_DAC_ORIGINAL_CAPTURE samples="+str(len(orig))+" failed=0" not in (out/"trace-ref.log").read_text():
        raise ValueError("original source capture did not acknowledge")
    if "QA01RF095NATIVE_" in (out/"trace-native.log").read_text():
        raise ValueError("native source capture error")
    chronology={}
    for side,end,mapping,logside in (("original",END,om,"ref"),("native",END+NATIVE_SHIFT,nm,"native")):
        data=(out/(side+"-kon.bin")).read_bytes()
        if not data or len(data)%36: raise ValueError("invalid chronology binary "+side)
        ev=list(struct.iter_unpack("<9i",data))
        boundaries=[(x[1],x[2]) for x in ev if x[0]==0]
        if [x[0] for x in boundaries]!=list(range(805,end+1)) or boundaries[0][1]!=0:
            raise ValueError("chronology boundary population "+side)
        bm=dict(boundaries)
        if any(bm[f]-bm[START]!=v for f,v in mapping.items()):
            raise ValueError("chronology DAC clock disagrees with independent map "+side)
        if any(a[2]>b[2] or a[1]>b[1] for a,b in zip(ev,ev[1:])):
            raise ValueError("chronology order "+side)
        if ev[-1][0]!=0 or any(x[0] not in (0,1,2,3,4,5,6,7,8,9,10,11,12) for x in ev):
            raise ValueError("chronology event type/end "+side)
        receipt=f"UR_KON_CHRONOLOGY rows={len(ev)} samples={boundaries[-1][1]} failed=0"
        if receipt not in (out/("trace-"+logside+".log")).read_text(): raise ValueError("missing chronology receipt "+side)
        writes=[x for x in ev if x[0]==1]
        voices=[x for x in ev if x[0]==3]
        if not writes or not voices or not any(x[6]&1 for x in voices):
            raise ValueError("nonvacuous command/acceptance witness absent "+side)
        ports=[x for x in ev if 4<=x[0]<=9]
        issue=[x for x in ev if x[0]==10]
        scheduled=[x for x in ports if x[0]==4 and 919<=x[1]<=921]
        if not issue or [(x[1],x[3],x[4]) for x in issue]!=[(x[1],x[3],x[4]) for x in scheduled]:
            raise ValueError("CPU issue coordinates absent or unpaired "+side)
        path_rows=[x for x in ev if x[0]==11]
        reset_rows=[x for x in ev if x[0]==12]
        resets=[x for x in issue if x[4]==255 and x[1]<=920]
        tag=1 if side=="native" else 0
        if not path_rows or not resets or len(reset_rows)!=len(resets):
            raise ValueError("CPU path or reset receipt absent "+side)
        if any(not 805<=x[1]<=920 or (x[1]<919 and not 912<=x[1]<=914 and (x[3]&0x7fffff) not in (0x019a5a,0x019a67,0x019e04,0x019e11,0x019e14,0x019e29)) or not 0<=x[3]<=0xffffff or x[4]!=tag or x[5]<0 or x[6]<0 for x in path_rows):
            raise ValueError("invalid CPU path coordinates "+side)
        if not all(any(x[1]==f for x in path_rows) for f in range(912,915)):
            raise ValueError('earlier full caller path absent '+side)
        rotation=[x for x in path_rows if (x[3]&0x7fffff) in (0x019a5a,0x019a67,0x019e04,0x019e11,0x019e14,0x019e29)]
        if not any((x[3]&0x7fffff)==0x019a5a and x[1]<919 for x in rotation):
            raise ValueError('rotation table entry absent before prior capture window '+side)
        if not any((x[3]&0x7fffff)==0x019e14 for x in rotation):
            raise ValueError('rotation table exit absent '+side)
        last=None
        for row in ev:
            if row[0]==11: last=row
            if row[0]==12:
                if last is None or (row[5],row[6],row[7])!=(last[3],last[1],last[4]):
                    raise ValueError("reset caller not bound to actual preceding CPU path "+side)
        if [(x[1],x[2],x[3],x[4]) for x in resets]!=[(x[1],x[2],x[3],x[4]) for x in reset_rows]:
            raise ValueError("reset caller receipt not paired "+side)
        if not any(x[4]==255 for x in issue):
            raise ValueError("FF reset coordinate absent "+side)
        if any(not 0<=x[5]<=262 or x[6]<0 or x[8]<0 for x in issue):
            raise ValueError("CPU issue coordinate out of bounds "+side)
        if side=="native":
            if any(a[7]<0 or (a[7]+a[8])*15664//328125!=b[5] for a,b in zip(issue,scheduled)):
                raise ValueError("native issue master/guest clock disagreement")
        elif any(x[8]>=328125 for x in issue):
            raise ValueError("reference clock remainder out of range")
        if any(not 805<=x[1]<=1022 or not 0<=x[3]<(3 if x[0]==8 else 4) or not 0<=x[4]<=255 for x in ports):
            raise ValueError("invalid port/timer chronology "+side)
        if not all(any(x[0]==k and 1010<=x[1]<=1022 for x in ports) for k in (6,8,9)):
            raise ValueError("nonvacuous actual SPC port/timer read witness absent "+side)
        if any(x[1]<1010 and x[0] in (6,8) for x in ports):
            raise ValueError("early compact trace scope violated")
        if not any(x[1]<1010 and x[0]==4 for x in ports):
            raise ValueError("early CPU issue witness absent")
        reads=[x for x in ports if x[0]==9]
        if any(x[5] not in ((0,) if side=="original" else (0,1,2)) for x in reads):
            raise ValueError("CPU read path tag invalid "+side)
        if side=="native":
            words=[x for x in reads if x[5]]
            if len(words)%2 or any(a[5]!=1 or b[5]!=2 or (a[3]+1)%4!=b[3] or a[6:]!=b[6:] for a,b in zip(words[::2],words[1::2])):
                raise ValueError("atomic word snapshot pairing invalid")
        chronology[side]=dict(rows=len(ev),writes=len(writes),voice_events=len(voices),
            cpu_issue_coordinates=issue,
            cpu_path_rows=len(path_rows),cpu_path_reset_receipts=reset_rows,rotation_table_anchors=rotation,
            cpu_read_paths={str(k):sum(x[5]==k for x in reads) for k in range(3)},
            port_counts={str(k):sum(x[0]==k for x in ports) for k in range(4,10)},
            first_port_records={str(k):[x for x in ports if x[0]==k][:20] for k in range(4,10)},
            accepted_kon=sum(bool(x[6]&1) for x in voices),accepted_koff=sum(bool(x[6]&2) for x in voices),
            simultaneous=sum(x[4] and x[5] for x in voices),
            first_writes=writes[:20],first_voice_events=voices[:20],sample_boundary_1017=bm[1017])
    (out/"chronology-review.json").write_text(json.dumps(dict(sides=chronology,
        columns=["kind","last_completed_frame","dac_pairs_since_805","voice_or_write_address","kon_or_write_value","koff","decision_bits","reference_voice_or_poll_phase","stage_specific_extra"],
        decision="1=KON,2=KOFF; reference may accept both in order; native KOFF priority",
        phase="Reference V3c source phase; native whole-sample implementation; write clock phase unavailable, actual event order retained",
        port_schema="Kinds4..9 in frames805..1022 (before 1010 all issue/apply/reply and changed/first-after-write CPU byte reads; no SPC reads/timers; word reads complete): 4 CPU write issued (native scheduled guest/target cols5/6), 5 actual input applied, 6 SPC read, 7 SPC out write, 8 timer read, 9 actual CPU-consumed port value (col5 path 0 byte, 1 atomic word low, 2 atomic word high). col3 port/timer, col4 byte, col8 native actual portClock. Kind9 col6 native master_cycles or reference CPU.Cycles, distinct clock domains. Original CPU write/read API after S9xAPUExecute; reference 4/5 col6 CPU.Cycles.",
        cpu_issue_schema="Kind10: frames919..921; col3/4 port/value; reference col5/6 V_Counter/Cycles before S9xAPUExecute, col7/8 reference_time/remainder; native col5/6 observed (possibly stale) vPos/hPos, col7/8 within-iteration master ticks/master timeline origin. Kind4 retains scheduled target; DAC count is observation only.",
        cpu_path_schema="Kind11: fields 805..911 and 915..918 retain selected rotation-table entry/loop/exit PCs only; fields 912..914 and 919..920 retain full path. Reference actual instruction entry (tag0, PC24, V_Counter, Cycles); native existing AOT block hook (tag1, PC24, snes_frame_counter, master_cycles). Kind12 pairs FF issue with preceding observed PC, observation frame and tag. Different granularity; no inference of native instruction identity.",
        raw_control_trace_exact=True,course_credit=0),indent=2))
    rows=[]
    for f in range(START+1,END+1):
        l=orig[om[f-1]:om[f]];r=nat[nm[f-1+NATIVE_SHIFT]:nm[f+NATIVE_SHIFT]]
        rows.append(dict(frame=f,native_frame=f+NATIVE_SHIFT,original=len(l),native=len(r),equal=l==r,absolute_native=len(nat[nm[f-1]:nm[f]]),absolute_equal=l==nat[nm[f-1]:nm[f]]))
    # The two raw DACs are stage-equivalent, voice columns are NOT: original
    # env and latched OUTX vs native current gain/sampleOut. Mute is consumed.
    base=nm[START+NATIVE_SHIFT]
    matched=nat[base:]; matched_state=ns[base:]
    matched_map={f:nm[f]-base for f in range(START+NATIVE_SHIFT,END+NATIVE_SHIFT+1)}
    absolute=nat[:nm[END]]
    (out/"review.json").write_text(json.dumps(dict(rows=rows,original_samples=len(orig),
        native_samples=len(matched),native_full_samples=len(nat),native_absolute_samples=len(absolute),native_entry_shift=NATIVE_SHIFT,original_onset=onset(orig,om,os_),native_onset=onset(matched,matched_map,matched_state,START+NATIVE_SHIFT,END+NATIVE_SHIFT),native_absolute_onset=onset(absolute,nm,ns[:len(absolute)]),
        original_state_fields="mute,FLG,KON,KOFF,ENDX,MVOLL,MVOLR,EVOLL,EVOLR,env[8],latched OUTX[8]",
        native_state_fields="mute,FLG,KON,KOFF,ENDX,MVOLL,MVOLR,EVOLL,EVOLR,gain[8],sampleOut[8]",
        traced_control_raw_anchors_identical=True,course_credit=0),indent=2))
    print("64 actual raw DAC intervals captured; no timing modification or course admission")
if __name__=="__main__":main()
