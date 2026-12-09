"""Read actual Bowl replay clocks without relaxing the strict producer gate."""
import argparse
import hashlib
import json
from pathlib import Path
import re

TAGS = ("race-entered", "result-tally", "result-onset", "result-stable")

def clocks(log):
    rows = {}
    for tag in TAGS:
        matches = re.findall(r"script f=(\d+) dump " + re.escape(tag) + r"(?=\s|$)", log)
        if len(matches) != 1:
            raise ValueError(f"{tag}: expected one actual dump, got {len(matches)}")
        rows[tag] = int(matches[0])
    if not all(rows[a] < rows[b] for a,b in zip(TAGS,TAGS[1:])):
        raise ValueError("nonmonotonic actual guest anchors")
    return rows

def compare(root):
    a = clocks((root / "reference.log").read_text())
    b = clocks((root / "native.log").read_text())
    raw = {}
    for side in ("ref", "native"):
        raw[side] = {}
        for tag in TAGS:
            p = root / side / (tag + ".wram.bin")
            data = p.read_bytes()
            if len(data) != 131072:
                raise ValueError(f"{side}/{tag}: wrong WRAM size")
            raw[side][tag] = {"sha256":hashlib.sha256(data).hexdigest(),
                "menu":data[0x9f],"track":data[0xce],"in_race":data[0x313]}
    return {"original":a,"native":b,"native_minus_original":{tag:b[tag]-a[tag] for tag in TAGS},
        "original_relative":{tag:a[tag]-a[TAGS[0]] for tag in TAGS},
        "native_relative":{tag:b[tag]-b[TAGS[0]] for tag in TAGS},
        "tally_to_result":{"original":a["result-onset"]-a["result-tally"],
                           "native":b["result-onset"]-b["result-tally"]},
        "equal_tally_anchor":a["result-tally"]==b["result-tally"],
        "equal_result_anchor":a["result-onset"]==b["result-onset"],
        "raw":raw,"usa_acceptance_credit":0}

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("replay",type=Path)
    args=p.parse_args()
    print(json.dumps(compare(args.replay),indent=2))
