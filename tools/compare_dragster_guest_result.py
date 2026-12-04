#!/usr/bin/env python3
"""Strict original/native Dragster result + acknowledgement snapshot comparison.

Compares *actual* separately produced 128-KiB guest WRAM dumps; this is a
bounded behavioral regression, NOT whole-course USA parity or release credit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

TAGS = ("race-results", "after-result-confirm", "after-second-confirm", "after-third-confirm")
OFFSETS = {"menu": 0x9F, "track": 0xCE, "race": 0x313, "selection": 0x9B}
WRAM_BYTES = 131072
SCHEMA = "ur-dragster-guest-result-pair/1"


def read_dump(directory: Path, tag: str) -> bytes:
    path = directory / f"{tag}.wram.bin"
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"missing or linked WRAM checkpoint: {tag}")
    data = path.read_bytes()
    if len(data) != WRAM_BYTES:
        raise ValueError(f"invalid WRAM byte count at {tag}: {len(data)}")
    return data


def compare_progression(original_dir: Path, native_dir: Path) -> dict:
    if original_dir.resolve() == native_dir.resolve():
        raise ValueError("original/native must be separate capture directories")
    rows = []
    for tag in TAGS:
        original = read_dump(original_dir, tag)
        native = read_dump(native_dir, tag)
        values_o = {name: original[offset] for name, offset in OFFSETS.items()}
        values_n = {name: native[offset] for name, offset in OFFSETS.items()}
        rows.append({
            "tag": tag,
            "original": values_o,
            "native": values_n,
            "selected_fields_match": values_o == values_n,
            "different_wram_bytes": sum(a != b for a, b in zip(original, native)),
            "original_sha256": hashlib.sha256(original).hexdigest(),
            "native_sha256": hashlib.sha256(native).hexdigest(),
        })
    # The result must have genuinely appeared in both independent captures.
    # The following original AND native frames must exit results and follow
    # matching stock menu/track/race/selection states, not just name a dump.
    observed_result = all(row[side]["menu"] == 0x99 for side in ("original", "native")
                          for row in rows[:1])
    exited_result = all(rows[1][side]["menu"] != 0x99 for side in ("original", "native"))
    states_match = all(row["selected_fields_match"] for row in rows)
    return {
        "schema": SCHEMA,
        "pass": observed_result and exited_result and states_match,
        "result_seen_on_both": observed_result,
        "both_left_results": exited_result,
        "selected_guest_states_match": states_match,
        "stages": rows,
        "usa_course_credit": 0,
        "release_gate_credit": 0,
        "scope": "Four source-bound guest menu/track/race/selection snapshots only; no full visual/audio/clock parity",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = compare_progression(args.original, args.native)
    except (ValueError, OSError) as error:
        result = {
            "schema": SCHEMA,
            "pass": False,
            "error": str(error),
            "usa_course_credit": 0,
            "release_gate_credit": 0,
        }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print("DRAGSTER_GUEST_RESULT_PAIR", json.dumps({
        "pass": result["pass"],
        "result": result.get("result_seen_on_both"),
        "left_result": result.get("both_left_results"),
        "states_match": result.get("selected_guest_states_match"),
        "error": result.get("error"),
    }))
    if not result["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
