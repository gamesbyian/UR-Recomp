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
        if [x[0] for x in boundaries]!=list(range(990,end+1)) or boundaries[0][1]!=0:
            raise ValueError("chronology boundary population "+side)
        bm=dict(boundaries)
        if any(bm[f]-bm[START]!=v for f,v in mapping.items()):
            raise ValueError("chronology DAC clock disagrees with independent map "+side)
        if any(a[2]>b[2] or a[1]>b[1] for a,b in zip(ev,ev[1:])):
            raise ValueError("chronology order "+side)
        if ev[-1][0]!=0 or any(x[0] not in range(20) for x in ev):
            raise ValueError("chronology event type/end "+side)
        receipt=f"UR_KON_CHRONOLOGY rows={len(ev)} samples={boundaries[-1][1]} failed=0"
        if receipt not in (out/("trace-"+logside+".log")).read_text(): raise ValueError("missing chronology receipt "+side)
        writes=[x for x in ev if x[0]==1]
        voices=[x for x in ev if x[0]==3]
        if not writes or not voices or not any(x[6]&1 for x in voices):
            raise ValueError("nonvacuous command/acceptance witness absent "+side)
        chronology[side]=dict(rows=len(ev),writes=len(writes),voice_events=len(voices),
            accepted_kon=sum(bool(x[6]&1) for x in voices),accepted_koff=sum(bool(x[6]&2) for x in voices),
            simultaneous=sum(x[4] and x[5] for x in voices),
            first_writes=writes[:20],first_voice_events=voices[:20],sample_boundary_1017=bm[1017], detail_counts={str(k):sum(x[0]==k for x in ev) for k in range(4,16)})
        io=[x for x in ev if x[0] in (12,13)]
        if any(x[3] not in range(0xf0,0x100) or x[4] not in range(256) for x in io):
            raise ValueError("invalid SPC I/O witness "+side)
        if any(x[6]>y[6] for x,y in zip(io,io[1:])):
            raise ValueError("SPC I/O cycle order "+side)
        if not any(x[0]==12 and x[3] in range(0xfd,0x100) for x in io) or not any(x[0]==13 and x[3]==0xf3 for x in io):
            raise ValueError("missing timer read/DSP write witness "+side)
        ops=[x for x in ev if x[0]==14]
        timers=[x for x in ev if x[0]==15]
        if not ops or not timers or any(a[6]>=b[6] for a,b in zip(ops,ops[1:])):
            raise ValueError("missing or nonmonotonic opcode starts "+side)
        if any(x[3] not in range(65536) or x[4] not in range(256) or x[7] not in range(256) for x in ops):
            raise ValueError("invalid opcode witness "+side)
        if any(x[3] not in range(3) or x[4] not in range(1<<21) or x[5] not in (0xf1,0xfa,0xfb,0xfc,0xfd,0xfe,0xff) or x[8] not in (12,13) for x in timers):
            raise ValueError("invalid timer witness "+side)
        if not any(0x400<=x[3]<0x700 for x in ops) or not any(x[5]==0xf1 and x[8]==13 for x in timers):
            raise ValueError("missing driver or timer-enable witness "+side)
        producer=[x for x in ev if x[0] in (16,17)]
        applied=[x for x in producer if x[0]==16]
        command_values=[x[4] for x in applied if x[3]==2]
        matched=0
        for value in command_values:
            if matched<3 and value==(0x48,0x87,0x41)[matched]: matched+=1
        if matched!=3:
            raise ValueError("missing ordered actual CPU-to-SPC command 48/87/41 producer "+side)
        if any(x[3] not in range(4) or x[4] not in range(256) for x in producer):
            raise ValueError("invalid CPU port producer "+side)
        if any(a[6]>b[6] for a,b in zip(producer,producer[1:])):
            raise ValueError("CPU port producer local order "+side)
        chronology[side]["port_producer"]=dict(applied=len(applied),queued=len(producer)-len(applied),
            events=producer,fields="16: port/value, native SPC PC or reference CPU.Cycles, local SPC cycle, native remaining opcode cycles or reference SMP clock, native portClock or zero; 17 native queue: port/value, guest target cycle, local SPC cycle, scheduled portClock target, queue depth")
        accesses=[x for x in ev if x[0] in (18,19)]
        if not accesses or not any(x[0]==18 for x in accesses):
            raise ValueError("missing CPU port read witness "+side)
        if any(x[3] not in range(4) or x[4] not in range(256) or not 0<=x[5]<1<<24 or x[8] not in (1,2) for x in accesses):
            raise ValueError("invalid CPU dispatch/port witness "+side)
        writes=[x for x in accesses if x[0]==19 and x[3]==2]
        matched=0
        for x in writes:
            if matched<3 and x[4]==(0x48,0x87,0x41)[matched]: matched+=1
        if matched!=3: raise ValueError("missing CPU issue command sequence "+side)
        chronology[side]["cpu_access"]={"reads":sum(x[0]==18 for x in accesses),
            "writes":sum(x[0]==19 for x in accesses),
            "fields":"18/19 read/write: port,value,reference instruction PC or native AOT block PC, reference H master count or native master timeline, reference V counter or native packed V/H, access width (word-read lanes 2)"} 
        chronology[side]["driver_fields"]="14: PC, fetched opcode, packed A/X/Y/SP, local cycle before fetch, PSW, DSPADDR; 15: timer index, packed divider/target/output/enabled, accessed MMIO, cycle, raw phase, read/write kind (post-access)"
        chronology[side]["spc_io_counts"]={f"{kind}:{addr:02x}":sum(x[0]==kind and x[3]==addr for x in io) for kind in (12,13) for addr in range(0xf0,0x100)}
        if not all(chronology[side]["detail_counts"][str(k)]>0 for k in (4,5,6,7,8,10,11,12,13,14,15)):
            raise ValueError("missing early detailed stage witness "+side)
    (out/"chronology-review.json").write_text(json.dumps(dict(sides=chronology,
        columns=["kind","last_completed_frame","dac_pairs_since_990","voice_or_write_address","kon_or_write_value","koff","decision_bits","reference_voice_or_poll_phase","stage_specific_extra"],
        decision="1=KON,2=KOFF; reference may accept both in order; native independent poll for streaming voices",
        phase="Reference V3c source phase; native whole-sample implementation; actual event order retained",
        spc_io_fields="Kinds 12/13: MMIO read/write; address, value, post-fetch PC, local executed SPC cycle counter, reference pending DSP clocks or native cycles modulo32, timer read phase (reference elapsed vs native countdown). Reference DAC ordinal may lag SMP accesses until DSP sync; neither local cycle origin nor phase is cross-engine aligned.",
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
    # Recompute both raw onsets; prior reference callback is a different stage.
    oi=next(i for i,x in enumerate(orig) if x!=(0,0))
    ni=next(i for i,x in enumerate(nat) if x!=(0,0))
    review={"raw_onsets":{"original":oi,"native":ni},
            "previous_callback_onset_relative_residuals":[152,376],
            "raw_onset_relative_first_differences":[i for i in range(1024) if orig[oi+i]!=nat[ni+i]][:64],
            "fields":{"4":"pre-envelope interpolated signed15, envelope, pitch position, effective pitch",
                      "5":"four interpolation ring samples normalized signed15",
                      "6":"BRR address, byte offset, header, ring position",
                      "7":"post-envelope output signed15, envelope, KON delay",
                      "8":"dry mixer total L/R before master term",
                      "9":"DSP register write", "10":"actual consumed BRR header/first/second byte/address",
                      "11":"FIR echo sum and signed volume by channel before volume term",
                      "12":"SPC MMIO read; address, value, post-fetch PC, local cycles, DSP pending/native subcycle, timer phase",
                      "13":"SPC MMIO write; same address/value/PC/cycle/subcycle fields"},
            "notes":"Reference phase30 voice0 and phases1..19 voices1..7 are between DAC outputs. Native entire tick executes together; native detailed voice rows cover streaming only. Compare local ordinals; do not force absolute clock or callback equivalence.",
            "neighborhoods":[]}
    for delta in (152,376):
        row={"relative":delta}
        for side,idx,pcm in (("original",oi,orig),("native",ni,nat)):
            ticks=chronology[side]["sample_boundary_1017"]
            ev=struct.iter_unpack("<9i",(out/(side+"-kon.bin")).read_bytes())
            row[side]={"raw_pcm":pcm[idx+delta-2:idx+delta+3],
                       "center_dac_ordinal":ticks+idx+delta,
                       "events":[x for x in ev if abs(x[2]-(ticks+idx+delta))<=2]}
        review["neighborhoods"].append(row)
    (out/"stream-voice-review.json").write_text(json.dumps(review,indent=2))
    print("64 actual raw DAC intervals and early per-voice stages captured; no timing modification or course admission")
if __name__=="__main__":main()
