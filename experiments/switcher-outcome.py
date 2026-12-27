#!/usr/bin/env python3
"""Current Switcher race result and bounded follow-through; no raw export or gate credit."""
import hashlib, json, os, re, sys
from pathlib import Path
from qa01_verify_supplied_controller_streams import reopen
from probe_original_event_complete import observed_dump_frame, decode_qa01_crawler_battery_sram
from probe_tier_opponents import screen_texts
from extract_menu_visual_language import Dump

replay, producer, out = map(Path, sys.argv[1:4])
report = json.loads(producer.read_text())
assert report["name"] == "switcher" and report["course_id"] == "course:04"
assert report["qa01_capture_ab_control"]["repository_source_sha"] == os.environ["UR_EXPERIMENT_SOURCE_SHA"]
event = report["original_source_event"]
assert (event["original_entry_frame"], event["original_result_frame"]) == (12327, 17030)
def sha(b): return hashlib.sha256(b).hexdigest()
def time_token(tokens):
    hits = [tokens[i+1].strip() for i,x in enumerate(tokens[:-1]) if x.strip() == "MIKE"]
    if len(hits) != 1 or not re.fullmatch(r"\d+:[0-5]\d\.\d\d", hits[0]): return None
    m, sec = hits[0].split(":")
    a, b = sec.split(".")
    return int(m)*6000 + int(a)*100 + int(b)
sides, supplied = {}, []
tags = ("race-entered", "result-onset", "result-stable", "original-follow-08", "original-follow-16", "original-follow-24", "original-follow-32", "original-follow-64", "original-follow-72")
for side, sub, logname, inputname, key in (
    ("original", "ref", "reference.log", "ref.input", "reference_entry"),
    ("native", "native", "native.log", "pinned-baldosa.input", "native_entry")):
    folder = replay/sub
    log = (replay/logname).read_text()
    origin = report[key]
    raw, rows = reopen(replay/inputname, native=(side=="native"), pinned=True, origin=origin)
    supplied.append(rows)
    captures = {}
    for tag in tags:
        p = folder/f"{tag}.wram.bin"
        w = p.read_bytes()
        assert len(w) == 131072 and not p.is_symlink()
        frame = observed_dump_frame(log, tag)
        assert frame is not None
        captures[tag] = {"frame":frame,"relative":frame-origin,"track":w[0xce],"menu":w[0x9f],
                         "in_race":w[0x313],"p1_rider":w[0x17d],
                         "rank":decode_qa01_crawler_battery_sram(folder/f"{tag}.sram.bin",3),
                         "wram_sha256":sha(w)}
    screens = {tag:screen_texts(Dump(folder,tag)) for tag in tags[1:]}
    entry, result, stable = (captures[t] for t in tags[:3])
    time = time_token(screens["result-stable"])
    valid = (entry["frame"] == origin and entry["track"] == 3 and entry["in_race"] == 1
             and entry["p1_rider"] == 0 and stable["track"] == 3
             and result["menu"] == stable["menu"] == 0x99
             and result["in_race"] != 1 and stable["in_race"] != 1
             and stable["frame"] == result["frame"]+6 and time is not None
             and any("SWITCHER" in x for x in screens["result-stable"])
             and all(c["rank"]["record_table_checksum_matches_at_sample"] for c in captures.values()))
    ranks = captures[tags[-1]]["rank"]["crawler_record_three_ranks"]
    initial = entry["rank"]["crawler_record_three_ranks"]
    earned = any(x["holder_index"] == 0 and x["value_word"] == time and x not in initial for x in ranks)
    sides[side] = {"captures":captures,"screens":screens,"player_time_cs":time,
                   "valid_player_result":valid,"new_player_rank_matching_time":earned,
                   "supplied_input_sha256":sha(raw),"input_rows":len(rows)}
a,b = sides.values()
same_inputs = supplied[0] == supplied[1] and bool(supplied[0])
same_time = a["player_time_cs"] == b["player_time_cs"] == 6881
same_text = a["screens"]["result-stable"] == b["screens"]["result-stable"]
keys = ("all_150_record_words_sha256","all_150_record_holders_sha256","record_table_checksum_stored")
same_rank = all(a["captures"][tags[-1]]["rank"][k] == b["captures"][tags[-1]]["rank"][k] for k in keys)
follow = [{"tag":tag,"named_state_equal":all(a["captures"][tag][k]==b["captures"][tag][k] for k in ("menu","track","in_race")),"text_equal":a["screens"][tag]==b["screens"][tag]} for tag in tags[3:]]
receipt = {"schema":"ur-current-switcher-competitive-outcome/1","source":os.environ["UR_EXPERIMENT_SOURCE_SHA"],
           "producer_exit":int(sys.argv[4]),"movie_sha256":report["original_movie_sha256"],
           "source_window_sha256":report["original_movie_window_sha256"],
           "supplied_relative_nonzero_input_runs_match":same_inputs,"cpu_consumed_input_proven":False,
           "known_68_81_result_time_matched":same_time,"both_valid_player_results":all(x["valid_player_result"] for x in sides.values()),
           "both_new_player_ranks":all(x["new_player_rank_matching_time"] for x in sides.values()),
           "full_rank_tables_match":same_rank,"settled_result_text_matches":same_text,
           "followthrough":follow,"next_course_entry_proven":False,"sides":sides,"usa_course_credit":0,"release_gate_credit":0}
(out/"switcher-outcome.json").write_text(json.dumps(receipt,indent=2)+"\n")
assert same_inputs and same_time and same_text and same_rank and receipt["both_valid_player_results"], "bounded competitive outcome not established"
