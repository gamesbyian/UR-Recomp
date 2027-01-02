#!/usr/bin/env python3
"""Original-USA Jumps scoring input calibration; no native parity claim."""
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
# Manual-described stationary head bounce: jump, then hold Z-flip (X).
# Distinct from the earlier steer/jump and unrelated Bowl recording.
# Vary recovery interval, not game state. Start the course clock with
# ordinary movement, brake, then attempt the trick at low speed.
def bounce(hold, recovery):
    return ["press b 2", f"press x {hold}", f"wait {recovery}"]

CASES = {
    "head_bounce_short": ["press right 60", "press y 60", "wait 30"] + bounce(24, 36)*24 + ["press right 180", "wait 450"],
    "head_bounce_long": ["press right 60", "press y 60", "wait 30"] + bounce(90, 30)*12 + ["press right 180", "wait 450"],
}
TAGS = ("race-entered", "stimulus-end")
SAMPLE_COUNT = 36
SAMPLE_STRIDE = 120
STABLE_GAP = 6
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
    require(side == "original", "calibration is original-only")
    env.update(SNESREF_HEADLESS="1", SNESREF_WRAM_FILL="0",
               SNESREF_SRAM_IN=str(seed), SNESREF_SCRIPT=str(route),
               SNESREF_DUMP_DIR=str(out))
    cmd = [str(a.snesref), str(a.core), str(a.rom)]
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
    row["frames"] = {}
    row["states"] = {}
    row["samples"] = []
    def frame(tag):
        # snesref appends framebuffer/SRAM metadata; native appends "ok".
        hits = re.findall(r"(?m)^script f=(\d+) dump " + re.escape(tag) + r"(?=\s|$)", "\n".join(lines))
        require(len(hits) == 1, "missing or duplicate actual dump " + tag)
        return int(hits[0])
    def raw(tag):
        w = (out / (tag + ".wram.bin")).read_bytes()
        require(len(w) == 0x20000, "short WRAM " + tag)
        return {"track": w[0xCE], "menu": w[0x9F], "in_race": w[0x313],
                "clock_raw": [w[i] for i in (0xE0F, 0xE13, 0xE17, 0xE1B, 0xE1F)],
                "p1_xy": [int.from_bytes(w[i:i+2], "little") for i in (0x411, 0x415)],
                "p1_vx": int.from_bytes(w[0x4B7:0x4B9], "little", signed=True)}
    row["selection_text"] = screen_texts(Dump(out, "rider-selected"))
    row["card_text"] = screen_texts(Dump(out, "now-playing"))
    row["frames"]["race-entered"] = frame("race-entered")
    row["states"]["race-entered"] = event.load_state(out / "race-entered.wram.bin", decoded, TRACK, True)
    row["frames"]["stimulus-end"] = frame("stimulus-end")
    row["states"]["stimulus-end"] = raw("stimulus-end")
    base = row["frames"]["race-entered"]
    end = row["frames"]["stimulus-end"]
    row["relative_frames"] = {"race-entered": 0, "stimulus-end": end-base}
    row["tally_pairs"] = []
    row["result_pairs"] = []
    for i in range(SAMPLE_COUNT):
        tags = (f"sample-{i:03d}", f"sample-{i:03d}-stable")
        observed = []
        for j, tag in enumerate(tags):
            f = frame(tag)
            require(f == end + (i+1)*SAMPLE_STRIDE + j*STABLE_GAP, "sample timing drift")
            st = raw(tag)
            sample = {"frame": f-base, **st}
            row["samples"].append(sample)
            observed.append(sample)
        first, last = observed
        # Only a same-course, non-race pair can witness a result. A
        # single scratch-menu value or an unrelated course cannot qualify.
        if not all(st["track"] == TRACK and st["in_race"] != 1 for st in observed):
            continue
        if first["menu"] != last["menu"] or first["menu"] not in (0x2F, 0x18):
            continue
        key = "tally_pairs" if first["menu"] == 0x2F else "result_pairs"
        if not row[key]:
            texts = [screen_texts(Dump(out, tag)) for tag in tags]
            tokens = [[v.strip() for v in txt if re.fullmatch(r":\s*\d+", v.strip())] for txt in texts]
            row[key].append({"first_frame": first["frame"], "last_frame": last["frame"],
                             "text": texts, "score_tokens": tokens,
                             "stable_text": texts[0] == texts[1]})
        # Keep the earliest score-bearing stable result, not just its menu.
        if key == "result_pairs" and not any(p["stable_text"] and p["score_tokens"][1] for p in row[key]):
            texts = [screen_texts(Dump(out, tag)) for tag in tags]
            tokens = [[v.strip() for v in txt if re.fullmatch(r":\s*\d+", v.strip())] for txt in texts]
            if texts[0] == texts[1] and tokens[1]:
                row[key].append({"first_frame": first["frame"], "last_frame": last["frame"],
                                 "text": texts, "score_tokens": tokens, "stable_text": True})
    require(proc.returncode == 0, "guest exited unsuccessfully")
    require(not any("timeout" in l.lower() for l in bounded if l.startswith("script")),
            "guest predicate timed out")
    row["status"] = "sampled"
    row["stable_scored_result"] = next((p for p in row["result_pairs"]
                                         if p["stable_text"] and p["score_tokens"][1]), None)

def main():
    ap = argparse.ArgumentParser()
    for name in ("snesref", "core", "rom", "work", "receipt"):
        ap.add_argument("--" + name, type=Path, required=True)
    a = ap.parse_args()
    require(digest(a.rom) == entry.USA_ROM_SHA256, "wrong USA ROM")
    streams = list(find_streams(a.rom.read_bytes()))
    require(len(streams) == 45, "wrong course corpus")
    decoded = unpack_method1(streams[TRACK][1])
    prefix = entry.original_menu_script("jumps").split("dump race-entered\n", 1)[0]
    prefix += "dump race-entered\n"
    # Record actual selection and pre-start card, not an assumed MIKE score. 
    prefix = prefix.replace("until 009F == 3C 1200\nwait 60\n", "until 009F == 3C 1200\nwait 60\ndump rider-selected\n", 1)
    prefix = prefix.replace("until 009F == 16 1200\nwait 60\n", "until 009F == 16 1200\nwait 60\ndump now-playing\n", 1)
    a.work.mkdir(parents=True, exist_ok=False)
    receipt = {"source_sha": os.environ.get("UR_EXPERIMENT_SOURCE_SHA"),
               "rom_sha256": digest(a.rom), "seed_sha256": digest(jf.DEFAULT_SRAM),
               "reference_core_sha256": digest(a.core),
               "reference_runner_sha256": digest(a.snesref),
               "course_id": "course:13", "course": "JUMPS",
               "scope": "original-USA stock menus, deliberate head-bounce input calibration, no guest pokes, fixed 120-frame spaced pairs 6 frames apart after stimulus. Record rider/card and result text; no native build or product parity claim.",
               "release_gate_credit": 0, "cases": []}
    for name, inputs in CASES.items():
        script = prefix + "\n".join(inputs) + "\ndump stimulus-end\n"
        # Do not wait on a mandatory menu value which both guests failed
        # to reach in attempt 1. Observe both bounded timelines, including
        # non-completion, and never treat missed tally samples as absence.
        for i in range(SAMPLE_COUNT):
            script += (f"wait {SAMPLE_STRIDE if i == 0 else SAMPLE_STRIDE-STABLE_GAP}\n"
                       f"dump sample-{i:03d}\nwait {STABLE_GAP}\n"
                       f"dump sample-{i:03d}-stable\n")
        script += "quit\n"
        case = {"name": name, "script_sha256": hashlib.sha256(script.encode("ascii")).hexdigest(),
                "input_commands": inputs, "sides": {}}
        receipt["cases"].append(case)
        for side in ("original",):
            row = {"status": "incomplete"}
            case["sides"][side] = row
            try:
                run_side(a, side, a.work / name / side, script, decoded, row)
            except Exception as exc:
                row["error"] = (type(exc).__name__ + ": " + str(exc))[:700]
            finally:
                record(a.receipt, receipt)
        record(a.receipt, receipt)
    # Calibration success requires collection, not a positive score.
    return 0 if all(c["sides"]["original"]["status"] == "sampled" for c in receipt["cases"]) else 1

if __name__ == "__main__":
    raise SystemExit(main())
