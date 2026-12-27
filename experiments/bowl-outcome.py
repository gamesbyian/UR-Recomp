#!/usr/bin/env python3
"""Paired actual Bowl score, ranked result and next-race observation."""
import hashlib, json, os, re, sys
from pathlib import Path
from qa01_verify_supplied_controller_streams import reopen
from probe_original_event_complete import observed_dump_frame, decode_qa01_crawler_battery_sram
from probe_tier_opponents import screen_texts
from extract_menu_visual_language import Dump

replay, producer, out = map(Path, sys.argv[1:4])
report = json.loads(producer.read_text())
assert report["name"] == "bowl" and report["course_id"] == "course:03"
assert report["qa01_capture_ab_control"]["repository_source_sha"] == os.environ["UR_EXPERIMENT_SOURCE_SHA"]
event = report["original_source_event"]
assert (event["original_entry_frame"], event["source_stunt_tally_frame"], event["original_result_frame"]) == (8620,11915,11985)
def sha(b): return hashlib.sha256(b).hexdigest()
def score(tokens):
    hits = [tokens[i+1].strip() for i,x in enumerate(tokens[:-1]) if x.strip()=="MIKE"]
    if len(hits)!=1 or not re.fullmatch(r":\s*[1-9]\d*",hits[0]): return None
    return int(hits[0].split(":")[1])
sides = {}
supplied = []
for side, sub, logname, inputname, key in (
    ("original","ref","reference.log","ref.input","reference_entry"),
    ("native","native","native.log","pinned-baldosa.input","native_entry")):
    folder=replay/sub; log=(replay/logname).read_text(); origin=report[key]
    raw, rows=reopen(replay/inputname,native=(side=="native"),pinned=True,origin=origin)
    supplied.append(rows)
    captures={}
    for tag in ("race-entered","result-tally","result-onset","result-stable","bowl-next-switcher-349","bowl-next-switcher-354"):
        p=folder/f"{tag}.wram.bin"
        w=p.read_bytes()
        assert len(w)==131072 and not p.is_symlink()
        frame=observed_dump_frame(log,tag)
        assert frame is not None
        captures[tag]={"frame":frame,"relative":frame-origin,"track":w[0xce],"menu":w[0x9f],
                       "in_race":w[0x313],"p1_rider":w[0x17d],
                       "rank":decode_qa01_crawler_battery_sram(folder/f"{tag}.sram.bin",2),
                       "wram_sha256":sha(w)}
    screens={tag:screen_texts(Dump(folder,tag)) for tag in ("result-tally","result-onset","result-stable")}
    entry,tally,result,stable,follow1,follow2=captures.values()
    rank=lambda c:c["rank"]["crawler_record_three_ranks"][0]
    valid=(entry["frame"]==origin and entry["track"]==2 and entry["in_race"]==1
           and entry["p1_rider"]==0 and tally["menu"]==0x2f
           and result["menu"]==stable["menu"]==0x18
           and result["in_race"]!=1 and stable["in_race"]!=1
           and stable["frame"]==result["frame"]+6 and tally["frame"]<result["frame"]
           and all(c["rank"]["record_table_checksum_matches_at_sample"] for c in (entry,follow1,follow2))
           and rank(entry)["value_word"]<764
           and all(rank(c)=={"rank":0,"value_word":764,"holder_index":0} for c in (follow1,follow2))
           and score(screens["result-stable"])==764)
    next_race=all(c["track"]==3 and c["in_race"]==1 and c["frame"]==result["frame"]+offset
                  for c,offset in ((follow1,349),(follow2,354)))
    sides[side]={"captures":captures,"screens":screens,"player_score":score(screens["result-stable"]),
                 "valid_earned_p1_score":valid,"next_switcher_active":next_race,
                 "supplied_input_sha256":sha(raw),"input_rows":len(rows)}
a,b=sides.values()
same_inputs=supplied[0]==supplied[1] and bool(supplied[0])
same_score=a["player_score"]==b["player_score"]==764
same_text=a["screens"]["result-stable"]==b["screens"]["result-stable"]
same_tally=a["screens"]["result-tally"]==b["screens"]["result-tally"]
keys=("all_150_record_words_sha256","all_150_record_holders_sha256","record_table_checksum_stored")
same_rank=all(a["captures"]["bowl-next-switcher-354"]["rank"][k]==b["captures"]["bowl-next-switcher-354"]["rank"][k] for k in keys)
handoff=report["bowl_next_switcher_handoff"]
receipt={"schema":"ur-current-bowl-competitive-outcome/1","source":os.environ["UR_EXPERIMENT_SOURCE_SHA"],
         "producer_exit":int(sys.argv[4]),"movie_sha256":report["original_movie_sha256"],
         "source_window_sha256":report["original_movie_window_sha256"],
         "supplied_relative_nonzero_input_runs_match":same_inputs,"cpu_consumed_input_proven":False,
         "both_actual_player_owned_scores":all(x["valid_earned_p1_score"] for x in sides.values()),
         "known_764_score_matched":same_score,"full_rank_tables_match":same_rank,
         "settled_result_text_matches":same_text,"tally_text_matches":same_tally,
         "both_next_switcher_active":all(x["next_switcher_active"] for x in sides.values()),
         "switcher_entry_brackets":{k:handoff[k] for k in ("original_movie_entry_bracket","fresh_reference_entry_bracket","fresh_native_entry_bracket")},
         "source_exact_switcher_payload_observed":handoff["source_exact_switcher_payload_observed"],
         "sides":sides,"usa_course_credit":0,"release_gate_credit":0}
(out/"bowl-outcome.json").write_text(json.dumps(receipt,indent=2)+"\n")
assert same_inputs and same_score and same_text and same_rank and receipt["both_actual_player_owned_scores"] and receipt["both_next_switcher_active"], "bounded competitive outcome/progression not established"
