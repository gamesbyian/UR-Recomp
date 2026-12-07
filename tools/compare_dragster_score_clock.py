#!/usr/bin/env python3
"""Compare independently captured Dragster score, guest clock and result latency.

Offsets follow probe_original_event_complete.py and qa01_dragster_cold_record.py.
Host script frames are relative to observed race entry, not CPU cycles.
A mismatch is evidence, not a claim that game runtime rather than script
sampling is responsible. Never grants course or release credit.
"""
import argparse
import json
from pathlib import Path

CLOCK = (0xE0F, 0xE13, 0xE17, 0xE1B, 0xE1F)
TAGS = ("race-entered", "finish-probe-start", *(
    f"finish-probe-{n:02}" for n in range(5, 31, 5)),
    "race-results", "after-result-confirm")


def raw(root, tag, kind, size):
    path = root / f"{tag}.{kind}.bin"
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"missing or linked {path}")
    data = path.read_bytes()
    if len(data) != size:
        raise ValueError(f"wrong size {path}")
    return data


def sample(root, tag):
    w = raw(root, tag, "wram", 131072)
    s = raw(root, tag, "sram", 8192)
    word = lambda a: int.from_bytes(w[a:a+2], "little")
    record = lambda a: int.from_bytes(s[a:a+2], "little")
    path = root / f"{tag}.info.json"
    if path.is_symlink():
        raise ValueError("linked frame metadata")
    frame = json.loads(path.read_text())["frame"]
    if type(frame) is not int or frame < 0:
        raise ValueError("invalid frame metadata")
    clock = [w[a] for a in CLOCK]
    if any(n > 9 for n in clock):
        raise ValueError("invalid guest clock digits")
    return {"frame": frame, "track": w[0xCE], "menu": w[0x9F],
            "in_race": w[0x313], "laps": [word(0xEF1), word(0xEF3)],
            "clock": clock, "record": record(0x422), "holder": s[0x550],
            "checksum_valid": record(0x54E) ==
            (sum(record(a) for a in range(0x422, 0x54E, 2)) & 0xFFFF)}


def compare(original, native):
    if original.resolve() == native.resolve():
        raise ValueError("separate original/native capture directories required")
    sides = [[sample(root, tag) for tag in TAGS] for root in (original, native)]
    for rows in sides:
        if (any(a["frame"] >= b["frame"] for a, b in zip(rows, rows[1:]))
                or any(row["track"] != 0 or not row["checksum_valid"] for row in rows)):
            raise ValueError("invalid Dragster chronology or ranked checksum")
        if (rows[0]["in_race"] != 1 or rows[0]["laps"] != [2, 2]
                or rows[-2]["menu"] != 0x99 or rows[-2]["in_race"] != 0
                or rows[-2]["laps"] != [0, 0] or rows[-1]["menu"] == 0x99
                or rows[-1]["record"] >= rows[0]["record"]
                or rows[-1]["record"] <= 0 or rows[-1]["holder"] >= 16):
            raise ValueError("missing live start, completed result or newly earned record")
    a, b = sides
    clocks = all(x["clock"] == y["clock"] and x["laps"] == y["laps"]
                 for x, y in zip(a, b))
    scores = (a[-1]["record"], a[-1]["holder"]) == (b[-1]["record"], b[-1]["holder"])
    relative = [[row["frame"] - rows[0]["frame"] for row in rows] for rows in sides]
    return {"schema": "ur-dragster-score-clock/1",
            "guest_clock_and_laps_match": clocks,
            "earned_record_and_holder_match": scores,
            "strict_result_sample_frame_match": relative[0][-2] == relative[1][-2],
            "native_result_sample_delta_frames": relative[1][-2] - relative[0][-2],
            "stages": [{"tag": tag, "original": x, "native": y,
                        "original_relative_frame": i, "native_relative_frame": j}
                       for tag, x, y, i, j in zip(TAGS, a, b, *relative)],
            "usa_course_credit": 0, "release_gate_credit": 0}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "native", "out"):
        p.add_argument("--" + name, required=True, type=Path)
    args = p.parse_args()
    result = compare(args.original, args.native)
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    # Score mismatch is fatal; report frame discrepancy separately, without
    # declaring a timing pass or manufacturing a tolerance.
    return 0 if result["guest_clock_and_laps_match"] and result["earned_record_and_holder_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
