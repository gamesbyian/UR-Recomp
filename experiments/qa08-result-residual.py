#!/usr/bin/env python3
"""Compare adjacent completed result fields; preserve phase and residuals separately."""
import collections, hashlib, json, struct, sys
from pathlib import Path
root, out = map(Path,sys.argv[1:])
def sha(b): return hashlib.sha256(b).hexdigest()
def norm(b):
    assert len(b)==256*224*4
    return bytes(c>>3 for i,c in enumerate(b) if i%4!=3)
def native(f):
    p=root/"native/frames"
    b=(p/f"frame_{f:06d}.bmp").read_bytes()
    assert b[:2]==b"BM" and struct.unpack_from("<I",b,10)[0]==54 and struct.unpack_from("<ii",b,18)==(256,-224) and struct.unpack_from("<H",b,28)[0]==32
    state=tuple((p/f"frame_{f:06d}_{k}.bin").read_bytes() for k in ("wram","oam","cgram"))
    assert tuple(map(len,state))==(131072,544,512)
    return norm(b[54:]),state
def original(f):
    stem=root/"ref/state"/f"phase_{f+1:06d}"
    def load(s): return stem.with_name(stem.name+"."+s).read_bytes()
    info=json.loads(load("info.json"))
    assert (info["frame"],info["fb_frame"],info["fb_width"],info["fb_height"])==(f+1,f+1,256,224)
    a=norm((root/"ref/frames"/f"frame_{f:06d}_256x224.raw").read_bytes())
    assert a==norm(load("fb.bgrx"))
    s=tuple(load(k+".bin") for k in ("wram","oam","cgram"))
    assert tuple(map(len,s))==(131072,544,512)
    return a,s
def diff(a,b):
    assert len(a)==len(b)
    return sum(x!=y for x,y in zip(a,b))
def flags(w): return [w[0x9f],w[0xce],w[0x313]]
def visual(a,b):
    wrong=0
    gray=[]; chrom=[]; pairs=collections.Counter()
    for i in range(256*224):
        k=i*3
        x,y=a[k:k+3],b[k:k+3]
        d=max(abs(u-v) for u,v in zip(x,y))
        wrong+=d!=0
        if d>1:
            (gray if len(set(x))==len(set(y))==1 else chrom).append(i)
            pairs[x,y]+=1
    def group(coords):
        return dict(count=len(coords),mask_sha256=sha(b"".join(struct.pack("<I",i) for i in coords)),
          bounds=[min(i%256 for i in coords),min(i//256 for i in coords),max(i%256 for i in coords),max(i//256 for i in coords)] if coords else None)
    return dict(wrong=wrong,gray=group(gray),chromatic=group(chrom),
        large=len(gray)+len(chrom),dominant_pairs=[dict(reference=list(x),native=list(y),count=n) for (x,y),n in pairs.most_common(6)])
assert "new_renderer=0" in (out/"race_2p-native.log").read_text(errors="replace")
a={f:original(f) for f in range(5188,5233)}
b={f:native(f) for f in range(5188,5233)}
anchors={
  5189:("5275a8cd3f468d42ae86da0beabee95bc49c30bbc9a7f55fcc59866712205d3b","5275a8cd3f468d42ae86da0beabee95bc49c30bbc9a7f55fcc59866712205d3b"),
  5190:("5275a8cd3f468d42ae86da0beabee95bc49c30bbc9a7f55fcc59866712205d3b","9f092126a17da005ad89e55ba1f47e7db239b053d0826a5748cd91c4c365283c"),
  5196:("2fb122f89bc0a7c21da6489af18c797ac6d88c09915c97cab970e5dc62a3ac18","a6076ee6754e74b24534378a0ff032b20fccc9654b35a8e58f60282a15f68d9a"),
  5211:("cb26d74e645e07687443b30da278bc00decb3839b44ffbda5c0357e93b70f309","b1d91a6a89e6762bd192df39b17b73baa41ef2d903abf338610fde52bf4469f1"),
  5229:("851037bbc1697d3ab2389c42d550bbfa4a76fb52d891af3ab86dde79787b3e8f","851037bbc1697d3ab2389c42d550bbfa4a76fb52d891af3ab86dde79787b3e8f")}
anchor_receipts=[dict(frame=f,reference_match=sha(a[f][0])==x,native_match=sha(b[f][0])==y) for f,(x,y) in anchors.items()]
rows=[]
for f in range(5189,5232):
    pix,st=b[f]
    comparisons=[]
    for d in (-1,0,1):
        ref,rs=a[f+d]
        comparisons.append(dict(reference_offset=d,reference_sha256=sha(ref),reference_flags=flags(rs[0]),
           state_diff=[diff(x,y) for x,y in zip(rs,st)],visual=visual(ref,pix)))
    rows.append(dict(native_frame=f,native_sha256=sha(pix),native_flags=flags(st[0]),
         original_motion_to_next=visual(a[f][0],a[f+1][0]),comparisons=comparisons))
(out/"result-residual.json").write_text(json.dumps(dict(anchors=anchor_receipts,rows=rows,
   scope="Actual pre-OSD staged legacy native versus original callback; adjacent offsets are diagnostic, not an acceptance mask. No raw rasters or state exported. No shipping or physical qualification."),indent=2))
assert all(x["reference_match"] and x["native_match"] for x in anchor_receipts), "prior exact route raster anchor mismatch; retain receipt"
