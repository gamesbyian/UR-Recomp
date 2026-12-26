#!/usr/bin/env python3
"""Bounded event-aligned pre-resampler DSP comparison, numeric evidence only."""
import argparse, bisect, collections, csv, hashlib, json, math, os, struct, subprocess, sys, wave
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import probe_original_event_complete as p
ENTRY, START, END = 1017, 3237, 3397
KEYS=("UR_QA_DAC_ORIGINAL_PCM","UR_QA_DAC_ORIGINAL_MAP","UR_QA_DAC_ORIGINAL_STATE",
      "UR_QA01_RF095_NATIVE_PCM","UR_QA01_RF095_NATIVE_MAP","UR_QA_DAC_NATIVE_STATE","SNESREF_PCM_FRAME_MAP")
def sha(b): return hashlib.sha256(b).hexdigest()
def load_map(path,start,end,count):
    with path.open() as f: rows=[(int(x["frame"]),int(x["samples"])) for x in csv.DictReader(f)]
    if [x[0] for x in rows]!=list(range(start,end+1)) or rows[0][1]!=0 or rows[-1][1]!=count or any(a[1]>b[1] for a,b in zip(rows,rows[1:])):
        raise ValueError("invalid sample boundary map "+str(path))
    return dict(rows)
def read_pcm(path):
    b=path.read_bytes()
    if not b or len(b)%4: raise ValueError("bad PCM")
    return b
def stats(b):
    # RMS and normalized 500..1000 Hz band energy, descriptive only.
    # Hann 2048, 50% overlap, two channels. Nominal 32040-Hz labels.
    pairs=list(struct.iter_unpack("<hh",b))
    if len(pairs)<2048: raise ValueError("short window")
    n=2048
    hann=[.5-.5*math.cos(2*math.pi*i/(n-1)) for i in range(n)]
    bins=range(math.ceil(500*n/32040),math.ceil(1000*n/32040))
    tables=[([math.cos(2*math.pi*k*i/n) for i in range(n)],
             [math.sin(2*math.pi*k*i/n) for i in range(n)]) for k in bins]
    band=total=0.
    for pos in range(0,len(pairs)-n+1,n//2):
        for ch in (0,1):
            a=[pairs[pos+i][ch]*hann[i] for i in range(n)]
            total+=n*sum(x*x for x in a)
            for cs,ss in tables:
                real=sum(x*y for x,y in zip(a,cs))
                imag=sum(x*y for x,y in zip(a,ss))
                band+=2*(real*real+imag*imag)
    return dict(pairs=len(pairs),sha256=sha(b),
        rms=math.sqrt(sum(l*l+r*r for l,r in pairs)/(2*len(pairs))),
        band_fraction=band/total if total else 0.)
def voice_review(folder, raw, maps):
    # Aggregate only; no PCM, voice register streams, or game content retained.
    # Raw sample coordinates from capture start; 32 stereo pairs per block.
    # Native and reference clocks differ slightly, so lag is descriptive.
    step=32
    signals={}
    for side in ("original","native"):
        st=list(struct.iter_unpack("<29h",(folder/(side+"-state.bin")).read_bytes()))
        pcm=list(struct.iter_unpack("<hh",raw[side]))
        if len(st)!=len(pcm): raise ValueError("voice population mismatch")
        series={"mix":[]}
        for v in range(8):
            series[f"env{v}"]=[];series[f"out{v}"]=[]
        for i in range(0,len(pcm)-step+1,step):
            sl=st[i:i+step]; p=pcm[i:i+step]
            series["mix"].append(math.sqrt(sum(l*l+r*r for l,r in p)/(2*step)))
            for v in range(8):
                series[f"env{v}"].append(sum(x[9+v] for x in sl)/step)
                series[f"out{v}"].append(math.sqrt(sum(x[17+v]**2 for x in sl)/step))
        signals[side]=series
    def corr(x,y):
        mx,my=sum(x)/len(x),sum(y)/len(y)
        a=[v-mx for v in x];b=[v-my for v in y]
        den=math.sqrt(sum(v*v for v in a)*sum(v*v for v in b))
        return sum(v*w for v,w in zip(a,b))/den if den else None
    def score(ref,nat,lo,hi,lag):
        return corr(ref[lo:hi],nat[lo+lag:hi+lag])
    # All search lags use an identical reference population; no shrinking
    # windows, no selection of an arbitrary "pass" correlation.
    radius=120
    results=[]
    for a,b in ((3252,3282),(3282,3312),(3312,3322),(3302,3342),(3332,3362),(3362,3382)):
        lo=maps["original"][a]//step;hi=maps["original"][b]//step
        if lo<radius or hi+radius>len(signals["native"]["mix"]): raise ValueError("lag window outside capture")
        row={"start_frame":a,"end_frame":b,"reference_blocks":hi-lo,"signals":{}}
        for key,ref in signals["original"].items():
            nat=signals["native"][key]
            candidates=[(lag,score(ref,nat,lo,hi,lag)) for lag in range(-radius,radius+1)]
            valid=[(lag,c) for lag,c in candidates if c is not None]
            best=max(valid,key=lambda t:(t[1],-abs(t[0]))) if valid else (None,None)
            r=ref[lo:hi];n=nat[lo:hi]
            row["signals"][key]={"zero_lag_correlation":score(ref,nat,lo,hi,0),"best_lag_blocks":best[0],"best_correlation":best[1],
                "reference_mean":sum(r)/len(r),"native_mean_at_zero_lag":sum(n)/len(n),
                "reference_nonzero_blocks":sum(x!=0 for x in r),"native_nonzero_blocks_at_zero_lag":sum(x!=0 for x in n),
                "native_mean_at_best_lag":sum(nat[lo+best[0]:hi+best[0]])/len(r) if best[0] is not None else None}
        # Test whether the lag fitted to the whole mix transfers to the
        # individual voice features. Per-voice best lags are exploratory.
        lag=row["signals"]["mix"]["best_lag_blocks"]
        if lag is not None:
            for key,ref in signals["original"].items():
                row["signals"][key]["correlation_at_mix_lag"]=score(ref,signals["native"][key],lo,hi,lag)
        results.append(row)
    return {"block_pairs":step,"lag_search_blocks":radius,"lag_sign":"positive means later native relative to original capture start",
        "method":"Pearson correlation on 32-pair RMS mix/OUTX and mean envelope. Native sampleOut and reference signed OUTX may differ in scale/phase; no absolute cross-engine voice amplitude assertion. Clock drift and periodic aliases remain possible. Independent best lags are exploratory; shared mix lag is a consistency check. No waveform or listening claim.",
        "rows":results}

def effect_review(folder, maps):
    # Observe programmed SRCN/pitch only, not latched BRR addresses or content.
    # Per-side frame maps anchor the actual envelope activity in gameplay time.
    result={}
    for side in ("original","native"):
        st=list(struct.iter_unpack("<29h",(folder/(side+"-state.bin")).read_bytes()))
        boundaries=[maps[side][f] for f in range(START,END+1)]
        def frame_at(i):
            f=bisect.bisect_right(boundaries,i)-1
            return START+f if f==END-START else START+f+(i-boundaries[f])/(boundaries[f+1]-boundaries[f])
        lanes={}
        for voice in (6,7):
            si=25+2*(voice-6)
            def active(i):
                row=st[i]
                if not 0<=row[si]<=255 or not 0<=row[si+1]<=16383 or not 0<=row[9+voice]<=2047:
                    raise ValueError("bad effect register or envelope")
                return row[si] if row[9+voice] else None
            # Active samples grouped by identical programmed source register.
            # Keep exact run populations but bound publication to aggregate facts.
            runs=[]; start=0; key=active(0)
            for i in range(1,len(st)+1):
                nxt=active(i) if i<len(st) else None
                if nxt==key and i<len(st): continue
                if key is not None:
                    pitches=[row[si+1] for row in st[start:i]]
                    runs.append(dict(source=key,start_frame=frame_at(start),end_frame=frame_at(i),
                        samples=i-start,pitch_min=min(pitches),pitch_max=max(pitches)))
                start=i; key=nxt
            if len(runs)>256: raise ValueError("effect-run summary exceeds bounded scope")
            windows=[]
            for lo in range(START,END,5):
                counts=collections.Counter(active(i) for i in range(maps[side][lo],maps[side][lo+5]))
                idle=counts.pop(None,0)
                windows.append(dict(start=lo,end=lo+5,idle_samples=idle,active_by_source=dict(sorted(counts.items()))))
            lanes[str(voice)]=dict(runs=runs,windows=windows)
        result[side]=lanes
    return dict(method="Nonzero internal envelope grouped by programmed SRCN and pitch register; source numbers do not prove latched playback identity, envelope does not prove audibility. Frame-local timing is descriptive. No BRR data, PCM or raw register stream retained.",sides=result)

def main():
    ap=argparse.ArgumentParser()
    for name in ("work","out","rom","native","core","snesref"):
        ap.add_argument("--"+name,type=Path,required=True)
    a=ap.parse_args(); work,out=a.work,a.out
    work.mkdir(parents=True);out.mkdir(exist_ok=True)
    a.native_backend="pinned-baldosa";a.case="zoom-zoo";a.zoo_next_bowl=False
    a.sram=work/"anchored.srm"
    rom="859ec99fdc25dd9b239d9085bf656e4f49c93a32faa5bb248da83efd68ebd478"
    if sha(a.rom.read_bytes())!=rom: raise ValueError("wrong USA ROM")
    src=work/"movie.input"
    subprocess.run([sys.executable,str(p.ROOT/"tools/extract_smv_input.py"),str(p.movie.ARCHIVE),
        "--input-out",str(src),"--sram-out",str(a.sram),"--sram-size","8192","--json-out",str(work/"movie-meta.json")],check=True)
    movie,_=p.movie.read_movie(p.movie.ARCHIVE)
    window=p.movie.window(movie,json.loads(p.movie.METADATA.read_text()),3190,5446)
    expected="a3fd9d56830f7bf1e898ff663660182c95d7731b6e6812cfa179a8f5e3d05b80"
    if window["raw_controller_window_sha256"]!=expected or sha(a.sram.read_bytes())!="a6af0ddf25ae5feafba301100938f5ef81137ee76dcdc483a04fb6e961347828" or sha(src.read_bytes())!="2e6a0c4adb69b50cd3bec8f6e2679387587adddf7c9677a40ada7dc159cdf0d9":
        raise ValueError("source input identity changed")
    events=[(ENTRY+x["start"],min(x["duration"],END-ENTRY-x["start"]),int(x["mask"],16))
        for x in window["relative_input_segments"] if x["start"]<END-ENTRY]
    os.environ.update(SNESREF_LAYERS="1f",SNESRECOMP_LAYER_MASK="0x1f")
    for k in KEYS: os.environ.pop(k,None)
    folder=work/"event";folder.mkdir();script=folder/"route.script"
    script.write_text(p.stock_crawler_script(2)+f"wait {START-ENTRY}\ndump transient-start\nwait {3317-START}\ndump transient-center\nwait {END-3317}\ndump transient-end\nquit\n")
    os.environ.update(UR_QA_DAC_ORIGINAL_PCM="original.pcm",UR_QA_DAC_ORIGINAL_MAP="original-map.csv",
        UR_QA_DAC_ORIGINAL_STATE="original-state.bin",SNESREF_PCM_FRAME_MAP="original-callback-map.csv")
    rl=p.engine.run_reference(folder,a,script,events)
    print("original route returned",flush=True)
    for k in KEYS:os.environ.pop(k,None)
    os.environ.update(UR_QA01_RF095_NATIVE_PCM="native.pcm",UR_QA01_RF095_NATIVE_MAP="native-map.csv",UR_QA_DAC_NATIVE_STATE="native-state.bin")
    nl=p.replay_native(folder,a,script,events,0)
    print("native route returned",flush=True)
    anchors=[]
    for side,log in (("ref",rl),("native",nl)):
        if p.engine.race_entry_frame(log)!=ENTRY: raise ValueError("entry changed "+side)
        for tag,f in (("transient-start",START),("transient-center",3317),("transient-end",END)):
            if p.observed_dump_frame(log,tag)!=f:raise ValueError("frame changed "+side+" "+tag)
            w=(folder/side/(tag+".wram.bin")).read_bytes()
            fb=(folder/side/(tag+".fb.bgrx")).read_bytes()
            if len(w)!=131072 or len(fb)!=256*224*4 or w[0xce]!=1 or not w[0x313]:
                raise ValueError("not expected active Zoo "+side)
            anchors.append(dict(side=side,frame=f,track=w[0xce],race=w[0x313],menu=w[0x9f],wram_sha256=sha(w),raster_sha256=sha(fb)))
    raw={s:read_pcm(folder/(s+".pcm")) for s in ("original","native")}
    maps={s:load_map(folder/(s+"-map.csv"),START,END,len(raw[s])//4) for s in raw}
    for s in raw:
        if (folder/(s+"-state.bin")).stat().st_size!=len(raw[s])//4*58:raise ValueError("invalid voice-state capture "+s)
    if "UR_DAC_ORIGINAL_CAPTURE samples="+str(len(raw["original"])//4)+" failed=0" not in rl or "QA01RF095NATIVE_" in nl:
        raise ValueError("capture failed")
    with wave.open(str(folder/"snesref_audio.wav"),"rb") as f:
        if f.getnchannels()!=2 or f.getsampwidth()!=2:raise ValueError("callback format")
        rate=f.getframerate(); raw["callback"]=f.readframes(f.getnframes())
    maps["callback"]=load_map(folder/"original-callback-map.csv",0,END,len(raw["callback"])//4)
    rows=[]
    for lo,hi in [(f,f+5) for f in range(START,END,5)]+[(3237,3297),(3297,3357),(3357,3397)]:
        row={"start":lo,"end":hi}
        for s in raw:
            row[s]=stats(raw[s][maps[s][lo]*4:maps[s][hi]*4])
        for comp in ("original","callback"):
            n,r=row["native"],row[comp]
            row["native_vs_"+comp+"_rms_db"]=20*math.log10(n["rms"]/r["rms"]) if min(n["rms"],r["rms"])>0 else None
            row["native_vs_"+comp+"_band_db"]=10*math.log10(n["band_fraction"]/r["band_fraction"]) if min(n["band_fraction"],r["band_fraction"])>0 else None
        rows.append(row)
    (out/"transient-review.json").write_text(json.dumps(dict(source_sha=os.environ.get("UR_EXPERIMENT_SOURCE_SHA"),prior_run=50931199634,rom_sha256=rom,input_window_sha256=expected,entry=ENTRY,interval=[START,END],
        reference_callback_rate=rate,anchors=anchors,rows=rows,voice_review=voice_review(folder,raw,maps),effect_review=effect_review(folder,maps),method="Raw post-mute DACs versus original callback; frame windows, Hann 2048 half-overlap, pooled stereo band energy; no waveform alignment or physical playback. Only numeric summaries and hashes retained.",course_credit=0),indent=2))
    print("Actual bounded original/native DAC and original callback observations summarized; no raw game audio, state or images uploaded.")
if __name__=="__main__":main()
