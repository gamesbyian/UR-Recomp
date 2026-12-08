#!/usr/bin/env python3
"""Compare corresponding decompressor value changes without confusing field phases."""
import collections
import json
import re
import sys
from pathlib import Path

def fields(line):
    return dict(re.findall(r"(\w+)=(\w+)",line))

def compare(original,native):
    o=[]
    for line in original.splitlines():
        if not line.startswith("URSWEARLY "):
            continue
        d=fields(line)
        if d["before"][:2]!=d["after"][:2]:
            o.append((int(d["cpu_f"]),int(d["v"]),int(d["h"]),int(d["after"][:2],16),d["pc"]))
    n=[]
    last=0
    previous=-1
    for line in native.splitlines():
        if not line.startswith("URSWDECOMPCLK "):
            continue
        d=fields(line)
        f,m,a,w,v=int(d["f"]),int(d["master"]),int(d["addr"],16),int(d["width"]),int(d["value"],16)
        if not a<=0x9f<a+w or m<previous:
            raise ValueError("invalid native clock observation")
        previous=m
        v=(v>>((0x9f-a)*8))&255
        if v!=last:
            n.append((f,m,v,d["func"]))
            last=v
    # A source-native intermediate write, absent from the original post-op
    # sample, has already been independently identified at sequence 44.
    if len(n)!=len(o)+1 or len(o)<3000 or n[43][2:]!=(6,"Decomp_ToRam_B98C_M0X0"):
        raise ValueError("unexpected mutation sequence")
    n.pop(43)
    if any(x[3]!=y[2] for x,y in zip(o,n)):
        raise ValueError("mutation value mismatch")
    # Original CPU frame starts at scanline zero. Native beam driver ends
    # each host slice at vblank scanline 225. Original timestamps are
    # pre-op and nominal field length, so residuals are approximate.
    oc=lambda x:x[0]*357368+x[1]*1364+x[2]
    phase=collections.Counter(y[0]-x[0]-(x[1]>=225) for x,y in zip(o,n))
    rows=[]
    for i,(x,y) in enumerate(zip(o,n)):
        if i<50 or i%100==0 or i>=len(o)-10:
            oe=oc(x)-oc(o[0])
            ne=y[1]-n[0][1]
            rows.append(dict(index=i,original=x,native=y,original_elapsed_nominal=oe,native_elapsed=ne,residual=ne-oe))
    return dict(count=len(o),phase_histogram=dict(phase),samples=rows,usa_course_credit=0)

if __name__=="__main__":
    print(json.dumps(compare(Path(sys.argv[1]).read_text(),Path(sys.argv[2]).read_text()),indent=2))
