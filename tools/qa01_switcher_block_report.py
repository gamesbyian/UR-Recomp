#!/usr/bin/env python3
"""Compare adjacent corresponding block entries, without matching on time."""
import collections
import difflib
import json
import re
import sys
from pathlib import Path
from qa01_switcher_block_patch import PCS, LIMIT

def rows(log,tag):
    result=[]
    for line in log.splitlines():
        if not line.startswith(tag+" "):
            continue
        d=dict(re.findall(r"(\w+)=(\w+)",line))
        row=dict(seq=int(d["seq"]), f=int(d["f"]),
                 key=tuple(int(d[k],16) for k in ("pc","a","x","y")))
        if row["key"][0] not in PCS:
            raise ValueError("unexpected block PC")
        if "master" in d:
            row.update(time=int(d["master"]), memsel=int(d["memsel"]))
        else:
            row.update(v=int(d["v"]), h=int(d["h"]),
                       time=int(d["f"])*357368+int(d["v"])*1364+int(d["h"]))
        result.append(row)
    if not result or len(result)>LIMIT or [r["seq"] for r in result]!=list(range(1,len(result)+1)):
        raise ValueError("missing or noncontiguous bounded trace")
    if any(a["time"]>b["time"] for a,b in zip(result,result[1:])):
        raise ValueError("nonmonotonic clock")
    return result

def compare(original,native,minimum=100):
    o=rows(original,"URSWBLOCKORIG")
    n=rows(native,"URSWBLOCKNATIVE")
    matcher=difflib.SequenceMatcher(None,[r["key"] for r in o],[r["key"] for r in n],autojunk=False)
    matches=matcher.get_matching_blocks()
    count=sum(b.size for b in matches)
    if count<minimum:
        raise ValueError("insufficient independently matching register/PC entries")
    # Require both adjacent endpoints to be in one contiguous matched run.
    # Restrict original to one scanline and native to one host field.
    # This does not guarantee the native has no refresh tax, so report
    # distributions and source states rather than assert an exact charge.
    groups=collections.defaultdict(collections.Counter)
    examples={}
    for b in matches:
        for offset in range(b.size-1):
            oa,ob=o[b.a+offset:b.a+offset+2]
            na,nb=n[b.b+offset:b.b+offset+2]
            if (oa["f"],oa["v"])!=(ob["f"],ob["v"]) or na["f"]!=nb["f"]:
                continue
            if na["memsel"]!=nb["memsel"]:
                continue
            dt_o,dt_n=ob["time"]-oa["time"],nb["time"]-na["time"]
            if not 0<dt_o<1364 or not 0<dt_n<1364:
                continue
            key="%04X->%04X memsel=%d"%(oa["key"][0],ob["key"][0],na["memsel"])
            residual=dt_n-dt_o
            groups[key][residual]+=1
            examples.setdefault(key,{}).setdefault(residual,
                dict(original=[oa,ob],native=[na,nb],original_clocks=dt_o,native_clocks=dt_n))
    if not groups:
        raise ValueError("no adjacent same-line timing comparisons")
    return dict(original_rows=len(o),native_rows=len(n),matched_entries=count,
                same_line_pairs=sum(sum(c.values()) for c in groups.values()),
                residual_histograms=groups, examples=examples, usa_course_credit=0)

if __name__=="__main__":
    print(json.dumps(compare(Path(sys.argv[1]).read_text(),Path(sys.argv[2]).read_text()),indent=2))
