#!/usr/bin/env python3
"""Fresh original/native Jumps outcome with common stock-menu and input scripts."""
import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import probe_original_non_dragster_course_entry as entry
import probe_jumpover_fallthrough_native as jf
import probe_original_event_complete as event
from analyze_rnc_streams import find_streams
from rnc_method1 import unpack_method1
from extract_menu_visual_language import Dump
from probe_tier_opponents import screen_texts

# Deliberate player input, not an archived Jumps performance or score oracle.
CASES = {
    "idle_control": ["wait 1800"],
    "steer_jump": ["press right 300", "press b 2", "press right 300",
                   "press y 2", "press right 300", "press b 2",
                   "press left 120", "press right 300", "wait 450"],
}
TAGS = ("race-entered", "stimulus-end", "result-tally", "result-onset", "result-stable")
TRACK = 12

def require(condition, why):
    if not condition:
        raise ValueError(why)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def record(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")

def run_side(a, side, folder, script, decoded, row):
    folder.mkdir(parents=True)
    out = folder / "dumps"
    out.mkdir()
    route = folder / "route.script"
    route.write_text(script, encoding="ascii")
    seed = jf.DEFAULT_SRAM.resolve()
    env = dict(os.environ)
    if side == "original":
        env.update(SNESREF_HEADLESS="1", SNESREF_WRAM_FILL="0",
                   SNESREF_SRAM_IN=str(seed), SNESREF_SCRIPT=str(route),
                   SNESREF_DUMP_DIR=str(out))
        cmd = [str(a.snesref), str(a.core), str(a.rom)]
    else:
        saves = folder / "saves"
        saves.mkdir()
        (saves / "save.srm").write_bytes(seed.read_bytes())
        cfg = folder / "config.ini"
        cfg.write_text("[Sound]\nEnableAudio = 0\n", encoding="ascii")
        env.update(UR_EXECUTION_MODE="authentic", SDL_AUDIODRIVER="dummy",
                   SDL_VIDEODRIVER="x11", SNESRECOMP_USER_DATA_DIR=str(folder),
                   SNESRECOMP_DUMP_DIR=str(out), SNESRECOMP_FRAMEDUMP_PIXELS="0")
        cmd = [str(a.native), "--no-launcher", "--config", str(cfg),
               "--script", str(route), str(a.rom)]
    log = folder / "guest.log"
    with log.open("wb") as sink:
        proc = subprocess.run(cmd, env=env, cwd=folder, stdout=sink,
                              stderr=subprocess.STDOUT, timeout=210)
    row["exit_code"] = proc.returncode
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    bounded = [l[:400] for l in lines if l.startswith("script f=") or
               l.startswith("script:") or "SRAM" in l]
    (a.receipt.parent / (folder.parent.name + "-" + side + ".filtered.log")).write_text(
        "\n".join(bounded[:200]) + "\n", encoding="utf-8")
    require(proc.returncode == 0, "guest exited unsuccessfully")
    require(not any("timeout" in l.lower() for l in bounded if l.startswith("script")),
            "guest predicate timed out")
    row["frames"] = {}
    row["states"] = {}
    row["text"] = {}
    for tag in TAGS:
        hits = re.findall(r"(?m)^script f=(\d+) dump " + tag + r"(?:\s+ok)?\s*$", "\n".join(lines))
        require(len(hits) == 1, "missing or duplicate actual dump " + tag)
        row["frames"][tag] = int(hits[0])
        path = out / (tag + ".wram.bin")
        row["states"][tag] = event.load_state(path, decoded, TRACK, tag in TAGS[:2])
        if tag in TAGS[2:]:
            row["text"][tag] = screen_texts(Dump(out, tag))
    times = [row["frames"][t] for t in TAGS]
    require(times == sorted(set(times)) and times[-1]-times[-2] == 6,
            "invalid terminal chronology")
    require(row["states"]["result-tally"]["menu"] == 0x2F, "no real tally")
    for tag in TAGS[-2:]:
        st = row["states"][tag]
        require(st["menu"] == 0x18 and st["in_race"] != 1, "not settled Stunt result")
    row["score_tokens"] = [s.strip() for s in row["text"]["result-stable"]
                           if re.fullmatch(r":\s*\d+", s.strip())]
    require(bool(row["score_tokens"]), "no decoded score token")
    row["relative_frames"] = {k: v-times[0] for k, v in row["frames"].items()}
    row["status"] = "observed"

def main():
    ap = argparse.ArgumentParser()
    for name in ("native", "snesref", "core", "rom", "work", "receipt"):
        ap.add_argument("--" + name, type=Path, required=True)
    a = ap.parse_args()
    require(digest(a.rom) == entry.USA_ROM_SHA256, "wrong USA ROM")
    streams = list(find_streams(a.rom.read_bytes()))
    require(len(streams) == 45, "wrong course corpus")
    decoded = unpack_method1(streams[TRACK][1])
    prefix = entry.original_menu_script("jumps").split("dump race-entered\n", 1)[0]
    prefix += "dump race-entered\n"
    a.work.mkdir(parents=True, exist_ok=False)
    receipt = {"source_sha": os.environ.get("UR_EXPERIMENT_SOURCE_SHA"),
               "rom_sha256": digest(a.rom), "seed_sha256": digest(jf.DEFAULT_SRAM),
               "native_sha256": digest(a.native), "reference_core_sha256": digest(a.core),
               "reference_runner_sha256": digest(a.snesref),
               "course_id": "course:13", "course": "JUMPS",
               "scope": "fresh original and native Authentic stock menus; common deliberate script; no guest pokes; sampled terminal observations; no physical hardware",
               "release_gate_credit": 0, "cases": []}
    for name, inputs in CASES.items():
        script = prefix + "\n".join(inputs) + "\ndump stimulus-end\n"
        script += ("until 009F == 2F 9000\ndump result-tally\n"
                   "until 009F == 18 9000\ndump result-onset\n"
                   "wait 6\ndump result-stable\nquit\n")
        case = {"name": name, "script_sha256": hashlib.sha256(script.encode("ascii")).hexdigest(),
                "input_commands": inputs, "sides": {}}
        receipt["cases"].append(case)
        for side in ("original", "native"):
            row = {"status": "incomplete"}
            case["sides"][side] = row
            try:
                run_side(a, side, a.work / name / side, script, decoded, row)
            except Exception as exc:
                row["error"] = (type(exc).__name__ + ": " + str(exc))[:700]
            finally:
                record(a.receipt, receipt)
        o, n = (case["sides"][s] for s in ("original", "native"))
        if o["status"] == n["status"] == "observed":
            case["comparison"] = {
                "entry_state_equal": o["states"]["race-entered"] == n["states"]["race-entered"],
                "stimulus_elapsed_equal": o["relative_frames"]["stimulus-end"] == n["relative_frames"]["stimulus-end"],
                "stimulus_end_state_equal": o["states"]["stimulus-end"] == n["states"]["stimulus-end"],
                "score_tokens_equal": o["score_tokens"] == n["score_tokens"],
                "settled_text_equal": o["text"]["result-stable"] == n["text"]["result-stable"],
                "tally_text_equal": o["text"]["result-tally"] == n["text"]["result-tally"],
                "native_minus_reference_result_frames": n["relative_frames"]["result-onset"]-o["relative_frames"]["result-onset"],
                "native_minus_reference_tally_frames": n["relative_frames"]["result-tally"]-o["relative_frames"]["result-tally"],
            }
        record(a.receipt, receipt)
    # A green execution only means both sides actually reached result. A
    # difference is retained explicitly for product assessment, not waived.
    return 0 if all("comparison" in c for c in receipt["cases"]) else 1

if __name__ == "__main__":
    raise SystemExit(main())
