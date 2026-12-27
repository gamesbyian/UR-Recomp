#!/usr/bin/env python3
"""Bounded old/new/reference comparison. No raw assets exported or gate credit."""
import hashlib, json, struct, sys
from pathlib import Path
root,out,route,lo,hi=sys.argv[1:]
root,out=Path(root),Path(out)
lo,hi=int(lo),int(hi)
def sha(b): return hashlib.sha256(b).hexdigest()
def norm(b):
    assert len(b)==256*224*4
    return bytes(c>>3 for i,c in enumerate(b) if i%4!=3)
def native(mode,f):
    p=root/mode/"frames"
    b=(p/f"frame_{f:06d}.bmp").read_bytes()
    assert b[:2]==b"BM" and struct.unpack_from("<I",b,10)[0]==54 and struct.unpack_from("<ii",b,18)==(256,-224) and struct.unpack_from("<H",b,28)[0]==32
    state=tuple((p/f"frame_{f:06d}_{k}.bin").read_bytes() for k in ("wram","oam","cgram"))
    assert tuple(map(len,state))==(131072,544,512)
    return norm(b[54:]),state
def diff(a,b):
    assert len(a)==len(b)
    return sum(x!=y for x,y in zip(a,b))
def visual(a,b):
    wrong=large=0
    bands=[0]*14
    for k in range(0,len(a),3):
        d=max(abs(x-y) for x,y in zip(a[k:k+3],b[k:k+3]))
        wrong+=d!=0
        if d>1:
            large+=1
            bands[k//3//256//16]+=1
    return dict(wrong=wrong,large=large,large_by_16_line_band=bands)
def flags(w): return [w[0x9f],w[0xce],w[0x313]]
for mode in ("before","after"):
    assert "new_renderer=0" in (out/f"{route}-{mode}.log").read_text(errors="replace")
rows=[]
for f in range(lo,hi+1):
    stem=root/"ref/state"/f"phase_{f+1:06d}"
    def load(s):return stem.with_name(stem.name+"."+s).read_bytes()
    info=json.loads(load("info.json"))
    assert (info["frame"],info["fb_frame"],info["fb_width"],info["fb_height"])==(f+1,f+1,256,224)
    a=norm((root/"ref/frames"/f"frame_{f:06d}_256x224.raw").read_bytes())
    assert a==norm(load("fb.bgrx"))
    s=tuple(load(k+".bin") for k in ("wram","oam","cgram"))
    assert tuple(map(len,s))==(131072,544,512)
    b,t=native("before",f)
    c,u=native("after",f)
    rows.append(dict(frame=f,flags=[flags(x[0]) for x in (s,t,u)],
        reference=sha(a),before=sha(b),after=sha(c),
        old_ref=visual(a,b),new_ref=visual(a,c),old_new=visual(b,c),
        state_old_new=[diff(x,y) for x,y in zip(t,u)],
        state_old_ref=[diff(x,y) for x,y in zip(s,t)],
        state_new_ref=[diff(x,y) for x,y in zip(s,u)]))
summary=dict(route=route,frames=len(rows),rows=rows,scope="Staged native before/after same-frame versus reference; route exits independently required; no shipping, physical or acceptance claim")
(out/f"{route}-regression.json").write_text(json.dumps(summary,indent=2))
