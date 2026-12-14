"""Cold replay of exact authenticated run 49157327040 SRAM (not ROM).
Reciprocal one-byte variants are diagnostic interventions, never admission inputs."""
import argparse,base64,hashlib,json,os,sys,zlib
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import probe_original_event_complete as p
EARNED="eNrtl89v0zAUx5+Tdm1DkTLEOG3qLgNxYCB2KkgIJKQBQlzYziFtzbCaxMgprcpp4sD4D7hx4g+YtD8AhDiP/6CHHXsZJ05Fxkma1ulExfjRTeh9LEfvq+f42U7kZ995/OB+m4q11bVr0mdN6iikdGLcoCFoZ6x9V7RYoGnqsTB0x+39rqO/77tenXv+WLP6M+p5NNXKGXU38jfcdiZ+iwddXdddwT1dC5dtabpJg0x8wWs1RrX5eKxONX/You2M5j7lAR3pmuBBqPoc+ZnXZu64/Rb3Gp1uoK1Xi115EbBUAzToU6Y69JMpv93N6iPI0+6/uEyAwEliADJbnvT3S9EzKWhNs4KBDfYpZPf9cd/oLa1XZveP2T+pJ4sxwaR/4QvAGzDyZiTmCSFSSvgEd6FX2i9dt9JfIym9pb8xpBXYG9mR1bQ2rZ2JSOuVHBTVNl2cunXqfgK5qVEXVXXibcDpJwUttNBCCy20fs06LANYcTZRSfJ5nPSHHDsJ5mBZPa/uvYLyt+2bB68P1Fnh9ufYtRmFeJc23I6irXw0QCY6r+qlr2UyvMJsDEcTZcY8XDDJw9z3yHcebPKo0odFU2VGA8xMdiyDQZKcqc9hUEovj4eGuidVV6vVy9J5ybms8Y4nww7AYEHQOheNG06m6R8eCMgwsZvxuiRTnFO1cKTlPNxSK2KCOVc8c9Y+R2wo5AoFEq9DpzmL45Qa34fSjmXC79whiVb/OQTuUUE31OfD+x+CIAiCIAiCIAjyP/ADPW0z3g=="
DISK="eNrtl89rFDEUx9/sTC27LDhLrQdR2pOC4A8olKIgCgV/IHiw9zg7G9uwmQQy4w57Kz1U/wNvnvwDCv4Bgniu/4GHHvdST55WYjLT2Z1pUVzEaZH3CQnvy3tJJtmZTd6D508eD6haublyW0esT4lBa5IRiJ6i6VRHgUqYKGnKWRwH0/hoSMr9o4CHkkdTzcItyjkttHHa4Sb+XjCozJ9IMSzrMFCSl7UK2GZJ96mozK9kt8toaT2chbTkjxM6qGgZUSnoRHeVFLEZc+JnfMCCafym5L10KEr7lbAbrwQrNECPvmRmwChf8tu9qj6BPuv+q8sOOHCaNACplxej/aZt84LW7ywx9sE/g+y9n7XH1ysPl+p7x/xf1NOlcYzj/sUvAG+gMZeJjgnQWsMnWJ+8FNXybz7OumYi2d8AGeUFLbTQQgsttP7MOmwDtICsrulVWINte8D7+0171Zj5KPJg2bS3PuxA+/v23YPdA3NXuP859y2Y+q4ItLPYMxl0ru1Jfe1bu0hhrkPmz5KKObjoOk+9H47xXQDfebY0gstgItfBNRN+bL5u5Z0uHaUgeVtcl8bNInk8bJg8SQrSlSnXccoSk/MqHUkYL24xEodS0TukEvxXx7Jz9Chuti/5Es+ZOn8isgP3zI645r4y32qf75g98xY8z/bdgLRfx3XKPJvdRxdmzyHz38ypKwF04BFVdENKDQiCIAiCIAiCIAjyH/ATHpw8pQ=="
ROUTE="""until 009F == D7 3600
wait 60
press a 2
until 009F == 3C 1200
wait 60
press a 2
until 009F == 6D 1200
wait 60
press a 2
until 009F == F6 1200
wait 60
press down 2
wait 12
until 009B == 01 600
wait 30
press a 2
until 009F == 16 1200
wait 10
dump record-menu-10
wait 20
dump record-menu-30
wait 30
dump record-menu-60
press a 2
until 0313 == 01 1800
dump race-entered
quit
"""
OFFSET=0x10b1
TAGS=("record-menu-10","record-menu-30","record-menu-60","race-entered")
def sha(b): return hashlib.sha256(b).hexdigest()
def decode(s,digest):
    b=zlib.decompress(base64.b64decode(s,validate=True))
    if len(b)!=8192 or sha(b)!=digest: raise ValueError("unauthenticated seed")
    return b
def delta(a,b):
    if len(a)!=len(b): raise ValueError("length mismatch")
    return [[i,x,y] for i,(x,y) in enumerate(zip(a,b)) if x!=y]
def swap(a,b):
    return a[:OFFSET]+b[OFFSET:OFFSET+1]+a[OFFSET+1:]
def fixtures():
    a=decode(EARNED,"c943f4eb135fc62e282d9ee1bf8f5479177bc31cdfe170c52f02dfd6975f77ae")
    b=decode(DISK,"96183a040bd94e8a5540c276ab40a2cf7599fa56a029ee9247e39a611ddcb96b")
    assert len(delta(a,b))==119 and a[OFFSET]!=b[OFFSET]
    assert sha(ROUTE.encode())=="3e289c518050d03329d6a7bf84468def1d89eae0e69a00d40e2ed907598e6e01"
    assert delta(a,swap(a,b))==[[OFFSET,a[OFFSET],b[OFFSET]]]
    assert delta(b,swap(b,a))==[[OFFSET,b[OFFSET],a[OFFSET]]]
    try: decode(EARNED,"0"*64)
    except ValueError: pass
    else: raise AssertionError("wrong seed hash accepted")
    try: delta(a,b[:-1])
    except ValueError: pass
    else: raise AssertionError("truncated comparison accepted")
    return {"earned":a,"disk":b,"earned-swap":swap(a,b),"disk-swap":swap(b,a)}
def main():
    seeds=fixtures()
    if sys.argv[1:]==["selftest"]:
        print("exact seed/route hashes, 119 differences, reciprocal one-byte interventions and two negatives passed")
        return
    ap=argparse.ArgumentParser()
    for n in ("work","out","rom","core","native","snesref"):
        ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument('--trace',action='store_true')
    a=ap.parse_args()
    if p.sha(a.rom)!=p.entry.USA_ROM_SHA256: raise ValueError("wrong ROM")
    a.out.mkdir(parents=True)
    a.work.mkdir(parents=True)
    report={"prior_run":49157327040,"prior_artifact":16694388894,"prior_zip_sha256":"81df0c58c3db8524bc6c75fa389d6f7468d519d5b59756ca1d0779c6c195d5f9","route_sha256":sha(ROUTE.encode()),"seed_differences":delta(seeds["earned"],seeds["disk"]),"cases":{},"course_credit":0,"read_writer_trace":False}
    for name,seed in seeds.items():
        for side in ("ref","native"):
            key=name+"-"+side
            work=a.work/key;work.mkdir()
            out=a.out/key;out.mkdir()
            script=work/"cold.script";script.write_text(ROUTE)
            path=work/"seed.srm";path.write_bytes(seed)
            cfg=SimpleNamespace(rom=a.rom,core=a.core,native=a.native,snesref=a.snesref,sram=path)
            trace=out/'sram-access.txt'
            if a.trace: os.environ['UR_ZOO_SRAM_TRACE_PATH']=str(trace.resolve())
            else: os.environ.pop('UR_ZOO_SRAM_TRACE_PATH',None)
            log=p.engine.run_reference(work,cfg,script,[]) if side=="ref" else p.run_pinned_baldosa(work,cfg,script,[],0)
            os.environ.pop('UR_ZOO_SRAM_TRACE_PATH',None)
            (out/"log.txt").write_text(log)
            if a.trace and (not trace.is_file() or not trace.stat().st_size): raise ValueError('missing actual SRAM access trace: '+key)
            if path.read_bytes()!=seed: raise ValueError("input seed mutated")
            (out/"seed.sram.bin").write_bytes(seed)
            row={"seed":sha(seed),"seed_offset":seed[OFFSET],"samples":{}}
            for tag in TAGS:
                frame=p.observed_dump_frame(log,tag)
                snap={"frame":frame}
                for ext,size in (("sram.bin",8192),("wram.bin",131072)):
                    data=(work/side/(tag+"."+ext)).read_bytes()
                    if len(data)!=size: raise ValueError("truncated capture")
                    (out/(tag+"."+ext)).write_bytes(data)
                    snap[ext]=sha(data)
                    if ext=="sram.bin": snap["offset_10b1"]=data[OFFSET]
                row["samples"][tag]=snap
            report["cases"][key]=row
            (a.out/"report.json").write_text(json.dumps(report,indent=2))
    comparisons={}
    for name in seeds:
        for tag in TAGS:
            x,y=[report["cases"][name+"-"+s]["samples"][tag] for s in ("ref","native")]
            result={"frames":[x["frame"],y["frame"]],"offset_10b1":[x["offset_10b1"],y["offset_10b1"]]}
            for ext in ("sram.bin","wram.bin"):
                r,n=[(a.out/(name+"-"+s)/(tag+"."+ext)).read_bytes() for s in ("ref","native")]
                result[ext+"_differences"]=delta(r,n)
            comparisons[name+"/"+tag]=result
    report["comparisons"]=comparisons
    (a.out/"report.json").write_text(json.dumps(report,indent=2))
    print("Eight exact-route cold guest processes completed; diagnostic only, no read/write attribution or course admission.")
if __name__=="__main__": main()
