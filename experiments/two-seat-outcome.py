#!/usr/bin/env python3
"""Observe actual cold two-seat race and settled result text, without exporting assets."""
import hashlib,json,os,re,sys
from pathlib import Path
from extract_menu_visual_language import Dump,bg_layout,text_rows,small_text_rows
from probe_original_event_complete import observed_dump_frame

root,out=map(Path,sys.argv[1:])
def sha(b): return hashlib.sha256(b).hexdigest()
sides={}
for side in ("ref","native"):
    folder=root/side/"state"
    log=(out/f"{side}.log").read_text(errors="replace")
    tags={}
    for tag in ("race-entry","result-a","result-b","end"):
        d=Dump(folder,tag)
        assert len(d.wram)==131072 and len(d.vram)==65536 and len(d.oam)==544 and len(d.cgram)==512
        base,_,width,height=bg_layout(d.fillram,1)
        screen=((d.ppu["bg"][1]["hofs"] & 0x3ff)//256)%(width//32)
        rows=text_rows(d.vram,base,width,height,7,screen)+small_text_rows(d.vram,base,width,height,7,screen)
        rows=sorted(rows,key=lambda r:(r["y"],r["x_left"]))
        tags[tag]=dict(frame=observed_dump_frame(log,tag),menu=d.wram[0x9f],track=d.wram[0xce],
            in_race=d.wram[0x313],p1=d.wram[0x17d],p2=d.wram[0x17f],
            text=[{"y":r["y"],"x":r["x_left"],"text":r["text"]} for r in rows],
            wram_sha256=sha(d.wram))
    sides[side]=tags
a,b=sides.values()
def tokens(t): return [r["text"] for r in t["text"]]
def outcome(t):
    # Do not invent seat attribution from order or the input script.
    return [x for x in tokens(t) if re.search(r"\d+:[0-5]\d\.\d\d|WIN|MIKE|MARTIN|NO TIME|POINT",x)]
entry_ok=all(s["race-entry"]["in_race"]==1 and s["race-entry"]["p1"]!=s["race-entry"]["p2"] for s in sides.values())
entry_match=all(a["race-entry"][k]==b["race-entry"][k] for k in ("p1","p2","track"))
settled=all(s[t]["menu"]==249 and s[t]["in_race"]==0 for s in sides.values() for t in ("result-a","result-b"))
matched=all(tokens(a[t])==tokens(b[t]) for t in ("result-a","result-b"))
stable=all(outcome(s["result-a"])==outcome(s["result-b"]) and bool(outcome(s["result-a"])) for s in sides.values())
end_match=all(a["end"][k]==b["end"][k] for k in ("menu","track","in_race"))
report=dict(schema="ur-two-seat-outcome/1",source=os.environ["UR_EXPERIMENT_SOURCE_SHA"],sides=sides,
            distinct_riders=entry_ok,entry_match=entry_match,settled_results=settled,result_tokens_match=matched,
            stable_nonempty_candidate_outcome_tokens=stable,final_progression_flags_match=end_match,
            candidate_outcome_tokens={k:outcome(v["result-b"]) for k,v in sides.items()},
            scope="Same supplied stock two-pad route with inserted dumps; CPU-consumed input, winner attribution, physical presentation and shipping package not independently proved by script.",
            usa_course_credit=0,release_gate_credit=0)
(out/"two-seat-outcome.json").write_text(json.dumps(report,indent=2)+"\n")
assert entry_ok and entry_match and settled and matched and stable and end_match, "bounded two-seat outcome needs inspection"
