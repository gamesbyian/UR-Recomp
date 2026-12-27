#!/usr/bin/env python3
"""Current integrated-timing Dragster competitive outcome; no raw export or gate credit."""
import hashlib, json, os, re, sys
from pathlib import Path
from qa01_verify_supplied_controller_streams import reopen
from probe_original_event_complete import observed_dump_frame
from probe_tier_opponents import screen_texts
from extract_menu_visual_language import Dump

replay, producer, out = map(Path, sys.argv[1:4])
report=json.loads(producer.read_text())
assert report["name"]=="dragster" and report["course_id"]=="course:01"
assert report["qa01_capture_ab_control"]["repository_source_sha"]==os.environ["UR_EXPERIMENT_SOURCE_SHA"]
event=report["original_source_event"]
assert (event["original_entry_frame"],event["original_result_frame"])==(794,2874)
def sha(b): return hashlib.sha256(b).hexdigest()
def read(folder,tag,kind,size):
    p=folder/f"{tag}.{kind}.bin"
    assert p.is_file() and not p.is_symlink()
    b=p.read_bytes()
    assert len(b)==size
    return b
def ranks(s):
    word=lambda a:int.from_bytes(s[a:a+2],"little")
    return {"record_cs":word(0x422),"holder":s[0x550],"stored_checksum":word(0x54e),
            "computed_checksum":sum(word(a) for a in range(0x422,0x54e,2))&65535,
            "all_rank_words_sha256":sha(s[0x422:0x54e]),"all_holders_sha256":sha(s[0x550:0x5e6])}
def time_token(tokens):
    hits=[tokens[i+1].strip() for i,x in enumerate(tokens[:-1]) if x.strip()=="MIKE"]
    if len(hits)!=1 or not re.fullmatch(r"\d+:[0-5]\d\.\d\d",hits[0]): return None
    m,sec=hits[0].split(":"); a,b=sec.split(".")
    return int(m)*6000+int(a)*100+int(b)
sides={}
supplied=[]
for side,sub,logname,inputname,key in (
    ("original","ref","reference.log","ref.input","reference_entry"),
    ("native","native","native.log","pinned-baldosa.input","native_entry")):
    folder=replay/sub; log=(replay/logname).read_text(); origin=report[key]
    raw,rows=reopen(replay/inputname,native=(side=="native"),pinned=True,origin=origin)
    supplied.append(rows)
    captures={}
    for tag in ("race-entered","result-onset","result-stable","dragster-next-zoo-336"):
        w=read(folder,tag,"wram",131072)
        s=read(folder,tag,"sram",8192)
        frame=observed_dump_frame(log,tag)
        assert frame is not None
        captures[tag]={"frame":frame,"relative":frame-origin,"track":w[0xce],"menu":w[0x9f],
                       "in_race":w[0x313],"p1_rider":w[0x17d],"p2_rider":w[0x17f],
                       "rank":ranks(s),"wram_sha256":sha(w),"sram_sha256":sha(s)}
    tokens=screen_texts(Dump(folder,"result-stable"))
    entry,result,stable,follow=(captures[t] for t in captures)
    valid=(entry["frame"]==origin and entry["track"]==0 and entry["in_race"]==1
           and entry["p1_rider"]==0 and result["menu"]==stable["menu"]==0x99
           and result["in_race"]!=1 and stable["in_race"]!=1
           and stable["frame"]==result["frame"]+6
           and follow["frame"]==result["frame"]+336 and follow["track"]==1 and follow["in_race"]==1
           and all(c["rank"]["stored_checksum"]==c["rank"]["computed_checksum"] for c in captures.values())
           and entry["rank"]["record_cs"]>follow["rank"]["record_cs"]>0
           and follow["rank"]["holder"]==0 and time_token(tokens)==follow["rank"]["record_cs"])
    sides[side]={"captures":captures,"result_text":tokens,"player_time_cs":time_token(tokens),
                 "valid_earned_p1_record":valid,"supplied_input_sha256":sha(raw),"input_rows":len(rows)}
a,b=sides.values()
same_inputs=supplied[0]==supplied[1] and bool(supplied[0])
same_time=a["player_time_cs"]==b["player_time_cs"]==2508
same_rank=a["captures"]["dragster-next-zoo-336"]["rank"]==b["captures"]["dragster-next-zoo-336"]["rank"]
result={"schema":"ur-current-dragster-competitive-outcome/1","source":os.environ["UR_EXPERIMENT_SOURCE_SHA"],
        "producer_exit":int(sys.argv[4]),"movie_sha256":report["original_movie_sha256"],
        "source_window_sha256":report["original_movie_window_sha256"],
        "supplied_relative_nonzero_input_runs_match":same_inputs,"cpu_consumed_input_proven":False,
        "both_actual_player_owned_records":all(x["valid_earned_p1_record"] for x in sides.values()),
        "known_25_08_result_time_matched":same_time,"full_rank_tables_match":same_rank,
        "result_screen_tokens_match":a["result_text"]==b["result_text"],
        "sides":sides,"usa_course_credit":0,"release_gate_credit":0}
(out/"competitive-outcome.json").write_text(json.dumps(result,indent=2)+"\n")
assert same_inputs and same_time and same_rank and result["both_actual_player_owned_records"] and result["result_screen_tokens_match"], "bounded competitive outcome not established"
