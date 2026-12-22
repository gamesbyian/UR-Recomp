#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
g++ -std=c++17 -Wall -Wextra -Werror -I native/presentation tests/qa11-source-obj/source_obj_ghost_probe.cpp -o "$tmp/probe"
"$tmp/probe"
python - "$tmp" <<'PY'
import hashlib,json,os,subprocess,sys
from functools import lru_cache
from pathlib import Path
sys.path.insert(0,"tools")
from extract_racer_presentation_family import extract_frame,compose_racer_staging,decode_4bpp_tile,lorom_offset
tmp=Path(sys.argv[1])
rompath=Path("reference/roms/retail/Uniracers_USA.sfc")
rom=rompath.read_bytes()
assert hashlib.sha256(rom).hexdigest()=="859ec99fdc25dd9b239d9085bf656e4f49c93a32faa5bb248da83efd68ebd478"
# Tuple metadata from actual Windows artifact 17528954086 (run 51011923652).
# Previous primary, companion, selector, gate, current H/V flips, frequency.
tuples=[[0,3340,0,1,1,0,1],[0,3340,2,1,1,0,1],[64,3340,0,1,1,0,1],[121,3108,0,1,1,0,3],[185,3108,0,1,1,0,1],[192,3340,0,1,1,0,1],[384,3340,0,1,1,0,1],[441,3108,0,1,1,0,4],[505,3108,0,1,1,0,1],[576,3340,0,1,1,0,1],[697,3108,0,1,1,0,2],[761,3108,0,1,1,0,3],[768,3340,0,1,1,0,1],[896,3340,0,1,1,0,1],[1017,3108,0,1,1,0,3],[1024,3340,0,1,1,0,1],[1081,3108,0,1,1,0,2],[1152,3340,0,1,1,0,1],[1280,3340,0,1,1,0,1],[1337,3108,0,1,1,0,4],[1344,3340,0,1,1,0,25],[1344,3372,0,1,1,0,6],[1345,3341,0,1,1,0,4],[1345,3373,0,1,1,0,1],[1345,3405,0,1,1,0,1],[1346,3342,0,1,1,0,2],[1346,3374,0,1,1,0,1],[1346,3406,0,1,1,0,1],[1347,3343,0,1,1,0,2],[1347,3375,0,1,1,0,1],[1401,3108,0,1,1,0,1],[1401,3364,0,1,1,0,4],[1402,3365,0,1,1,0,4],[1404,3399,0,1,1,0,2],[1405,3368,0,1,1,0,2],[1405,3400,0,1,1,0,18],[1406,3369,0,1,1,0,3],[1406,3401,0,1,1,0,10],[1406,3433,0,1,1,0,1],[1407,3370,0,1,1,0,5],[1407,3402,0,1,1,0,5],[1407,3434,0,1,1,0,1],[1408,3340,0,1,1,0,2],[1472,3340,0,1,1,0,1],[1472,3340,2,1,1,0,1],[2133,3360,0,1,1,0,11],[2133,3392,0,1,1,0,21],[2133,3424,0,1,1,0,37],[2133,3456,0,1,1,0,53],[2133,3488,0,1,1,0,49],[2133,3520,0,1,1,0,16],[2133,3552,0,1,1,0,49],[2197,3360,0,1,1,0,14],[2197,3392,0,1,1,0,22],[2197,3424,0,1,1,0,35],[2197,3456,0,1,1,0,51],[2197,3488,0,1,1,0,54],[2197,3520,0,1,1,0,17],[2197,3552,0,1,1,0,50],[2261,3360,0,1,1,0,12],[2261,3392,0,1,1,0,23],[2261,3424,0,1,1,0,34],[2261,3456,0,1,1,0,52],[2261,3488,0,1,1,0,57],[2261,3520,0,1,1,0,15],[2261,3552,0,1,1,0,51]]
assert len(tuples)==66 and sum(t[-1] for t in tuples)==861
@lru_cache(None)
def frame(n):
    return extract_frame(rom,n)
def expected(p,c,s,enabled,h,v):
    comp=compose_racer_staging(frame(p),frame(p),frame(c),frame(c),
        p1_selector=s,p2_selector=0,p1_companion_enabled=enabled,p2_companion_enabled=False)
    out=bytearray(4096)
    for cell in comp["cells"]:
        if cell["player"]!="p1": continue
        off=lorom_offset(cell["source_bank"],cell["source_addr"])
        tile=decode_4bpp_tile(rom[off:off+32])
        for dy,row in enumerate(tile):
            for dx,index in enumerate(row):
                x=(1+cell["minor_slot"])*8+dx
                y=cell["major_slot"]*8+dy
                out[(63-y if v else y)*64+(63-x if h else x)]=index
    return bytes(out)
def actual(p,c,s,enabled,h,v):
    out=tmp/"indices.bin"
    out.unlink(missing_ok=True)
    res=subprocess.run([str(tmp/"probe"),"--resolve",str(rompath),str(p),str(c),str(s),str(int(enabled)),str(h),str(v),str(out)],capture_output=True)
    return res.returncode,out.read_bytes() if res.returncode==0 else b""
def diff(a,b):
    assert len(a)==len(b)==4096
    return sum(x!=y for x,y in zip(a,b))
report={"source":os.environ["UR_EXPERIMENT_SOURCE_SHA"],"earned_artifact":17528954086,"earned_run":51011923652,"earned_zip_sha256":"f684fcb3fa04ee2e797dd813081a79081e4864b967115aa8c49874c516a6e03d","earned_record_sha256":"877d8dafd6b466f3716b19215242b7c3b60d416a678e968e2aee973905150d8c","earned_trace_sha256":"45c27360c122c6818e39da0e9e3d2602a97074cd15f11939e54e68b0355cf495","rows":[]}
target=Path(os.environ["UR_EXPERIMENT_OUTPUT_DIR"])/"pose-comparison.json"
def save():
    target.write_text(json.dumps(report,indent=2)+"\n")
for p,c,s,g,h,v,n in tuples:
    row={"primary":p,"companion":c,"selector":s,"gate":g,"hflip":h,"vflip":v,"earned_frames":n}
    report["rows"].append(row)
    try:
        e=expected(p,c,s,bool(g),h,v)
        code,a=actual(p,c,s,bool(g),h,v)
        row.update(exit=code,expected_nonzero=sum(x!=0 for x in e),expected_hash=hashlib.sha256(e).hexdigest(),mismatch=diff(e,a) if code==0 else None,companion_disabled_mismatch=diff(e,expected(p,c,s,False,h,v)),selector_zero_mismatch=diff(e,expected(p,c,0,bool(g),h,v)))
        if code==0: row["actual_hash"]=hashlib.sha256(a).hexdigest()
    except Exception as ex:
        row["error"]=str(ex)
    save()
report["summary"]={"tested":len(report["rows"]),"exact":sum(x.get("mismatch")==0 for x in report["rows"]),"exact_earned_frames":sum(x["earned_frames"] for x in report["rows"] if x.get("mismatch")==0),"companion_sensitive_frames":sum(x["earned_frames"] for x in report["rows"] if x.get("companion_disabled_mismatch",0)>0),"selector_sensitive_frames":sum(x["earned_frames"] for x in report["rows"] if x.get("selector_zero_mismatch",0)>0)}
save()
print(json.dumps(report["summary"]))
assert report["summary"]["exact"]==66
assert report["summary"]["companion_sensitive_frames"]>0
PY
