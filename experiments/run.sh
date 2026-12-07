#!/usr/bin/env bash
set -euo pipefail
bash tests/native/run_dragster_paired_progression.sh
python3 - "$UR_EXPERIMENT_OUTPUT_DIR" <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0, "tools")
from compare_dragster_score_clock import sample
root = Path(sys.argv[1])
offsets = [30, 60, 90, 120, *range(121, 181), 210, 240, 270, 300, 330, 360, 390, *range(391, 421), 450, 480, *range(481, 541)]
tags = ["finish-probe-terminal", *(f"terminal-trace-{n:03d}" for n in offsets), "race-flag-cleared", "result-menu-entered", "race-results"]
sides = {}
for side in ("dumps", "native"):
    directory = root / side
    rows = [dict(tag=tag, **sample(directory, tag)) for tag in tags]
    base = rows[0]["frame"]
    for row in rows:
        row["terminal_relative"] = row["frame"] - base
    assert [row["terminal_relative"] for row in rows[1:-3]] == offsets, (side, "sampling advanced guest frame unexpectedly")
    assert rows[-3]["in_race"] != 1 and rows[-2]["menu"] == 0x99
    assert all(row["in_race"] == 1 for row in rows[:-3])
    assert all(a["frame"] < b["frame"] for a,b in zip(rows, rows[1:]))
    sides[side] = rows
    # Retain independently observed raw WRAM, SRAM and frame metadata; drop
    # bulky auxiliary captures for intermediate trace points only.
    for path in directory.glob("terminal-trace-*"):
        if not path.name.endswith((".wram.bin", ".sram.bin", ".info.json", ".regs.json")):
            path.unlink()
a,b = sides["dumps"], sides["native"]
fields = ("clock","laps","menu","in_race","track","record")
first = {field: next((x["terminal_relative"] for x,y in zip(a[:-3],b[:-3]) if x[field] != y[field]), None) for field in fields}
transitions = {side: {field: [{"frame": y["terminal_relative"], "value": y[field]} for x,y in zip(rows,rows[1:]) if x[field] != y[field]] for field in ("laps","clock","menu","in_race")} for side,rows in sides.items()}
result = {"transitions":transitions,"sides": sides, "first_sampled_field_divergence":first,
          "native_boundary_delta":{x["tag"]:y["terminal_relative"]-x["terminal_relative"] for x,y in zip(a[-3:],b[-3:])},
          "usa_course_credit":0}
(root / "terminal-trace.json").write_text(json.dumps(result,indent=2)+"\n")
print("DRAGSTER_TERMINAL_TRACE", json.dumps({"first_sampled_field_divergence":first,"native_boundary_delta":result["native_boundary_delta"]}))
PY
