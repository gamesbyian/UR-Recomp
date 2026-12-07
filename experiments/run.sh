#!/usr/bin/env bash
set -euo pipefail
bash tests/native/run_dragster_paired_progression.sh
python3 - "$UR_EXPERIMENT_OUTPUT_DIR" <<'PY'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
tags = ("race-entered", "finish-probe-terminal", "race-flag-cleared", "result-menu-entered", "race-results")
sides = {}
for side in ("dumps", "native"):
    rows = []
    for tag in tags:
        directory = root / side
        w = (directory / (tag + ".wram.bin")).read_bytes()
        assert len(w) == 131072
        frame = json.loads((directory / (tag + ".info.json")).read_text())["frame"]
        rows.append({"tag":tag, "frame":frame, "flag":w[0x313], "menu":w[0x9f], "laps":[int.from_bytes(w[a:a+2],"little") for a in (0xef1,0xef3)]})
    assert rows[0]["flag"] == rows[1]["flag"] == 1
    assert rows[2]["flag"] != 1 and rows[3]["menu"] == 0x99
    assert all(a["frame"] <= b["frame"] for a,b in zip(rows, rows[1:]))
    for row in rows:
        row["relative"] = row["frame"] - rows[0]["frame"]
    sides[side] = rows
delta = {a["tag"]:b["relative"]-a["relative"] for a,b in zip(sides["dumps"],sides["native"])}
report = {"sides":sides,"native_relative_delta":delta,"usa_course_credit":0}
(root / "finish-boundaries.json").write_text(json.dumps(report,indent=2)+"\n")
print("DRAGSTER_FINISH_BOUNDARIES",json.dumps(report))
PY
