#!/usr/bin/env python3
"""Fresh original/native Hunter Neon stock-menu entry and bounded timed-event outcome."""
import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import probe_original_non_dragster_course_entry as entry
from baldosa_native_practice_courses_probe import CLEAN_SRAM
from probe_tier_opponents import seeded, checksum
import probe_original_event_complete as event
from analyze_rnc_streams import find_streams
from rnc_method1 import unpack_method1
from extract_menu_visual_language import Dump
from probe_tier_opponents import screen_texts

# Deliberate player input, not a score oracle.
CASES = {
    "steer_jump": ["press right 300", "press b 2", "press right 300",
                   "press y 2", "press right 300", "press b 2",
                   "press left 120", "press right 300", "wait 450"],
}
TAGS = ("race-entered", "stimulus-end")
SAMPLE_COUNT = 60
SAMPLE_STRIDE = 60
STABLE_GAP = 6
TRACK = 42
STOCK_PREFIX = "# Hunter-tour opponent probe. Pre-boot SRAM must give the rider tier 3 (all eight\n# main tours gold); TOUR_SELECT is then the nine-tour page 0x10, where Down steps\n# 009B by two down the left column and HUNTER is 009B == 08.\nuntil 009F == D7 3600\nwait 60\npress a 2\nuntil 009F == 3C 1200\nwait 60\npress a 2\nuntil 009F == 10 1200\nwait 60\npress down 1\nuntil 009B == 02 240\nwait 20\npress down 1\nuntil 009B == 04 240\nwait 20\npress down 1\nuntil 009B == 06 240\nwait 20\npress down 1\nuntil 009B == 08 240\nwait 20\npress a 2\nuntil 009F == F6 1200\nwait 60\npress down 2\nwait 12\npress down 2\nwait 20\nuntil 009B == 02 600\nwait 30\npress a 2\nuntil 009F == 16 1200\nwait 60\npress a 2\nuntil 0313 == 01 1800\ndump race-entered\n"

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
    seed = a.seed.resolve()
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
    try:
        with log.open("wb") as sink:
            proc = subprocess.run(["stdbuf", "-oL", "-eL", *cmd], env=env, cwd=folder, stdout=sink,
                                  stderr=subprocess.STDOUT, timeout=210)
        row["exit_code"] = proc.returncode
    except subprocess.TimeoutExpired:
        row["exit_code"] = None
        row["wall_timeout"] = True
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
    require(row["exit_code"] == 0, "guest exited unsuccessfully or timed out")
    require(not any("timeout" in l.lower() for l in bounded if l.startswith("script")),
            "guest predicate timed out")
    row["status"] = "sampled"
    row["stable_scored_result"] = next((p for p in row["result_pairs"]
                                         if p["stable_text"] and p["score_tokens"][1]), None)

def main():
    ap = argparse.ArgumentParser()
    for name in ("native", "snesref", "core", "rom", "work", "receipt"):
        ap.add_argument("--" + name, type=Path, required=True)
    a = ap.parse_args()
    require(digest(a.rom) == entry.USA_ROM_SHA256, "wrong USA ROM")
    streams = list(find_streams(a.rom.read_bytes()))
    require(len(streams) == 45, "wrong course corpus")
    decoded = unpack_method1(streams[TRACK][1])
    prefix = STOCK_PREFIX
    a.work.mkdir(parents=True, exist_ok=False)
    clean = CLEAN_SRAM.read_bytes()
    require(len(clean) == 8192 and clean[:12] == b"ASJIver3.30\xff", "invalid source clean fixture")
    # Existing source-derived all-gold MIKE recipe; preboot setup only.
    seed = bytearray(seeded(clean, 0, all_gold=True))
    seed[0x748] = 0
    require(seed[0x10D3] == seed[0x10FD] == 3 and checksum(seed) == int.from_bytes(seed[0x73C:0x73E], "little"), "invalid tier-3 fixture")
    a.seed = a.work / "tier3.srm"
    a.seed.write_bytes(seed)
    receipt = {"source_sha": os.environ.get("UR_EXPERIMENT_SOURCE_SHA"),
               "rom_sha256": digest(a.rom), "seed_sha256": digest(a.seed), "clean_fixture_sha256": digest(CLEAN_SRAM), "fixture": "source-derived synthetic MIKE tier 3; not earned unlock",
               "native_sha256": digest(a.native), "reference_core_sha256": digest(a.core),
               "reference_runner_sha256": digest(a.snesref),
               "course_id": "course:43", "course": "NEON",
               "scope": "fresh original and native Authentic stock Hunter menus from tier-3 setup; common deliberate script; no guest pokes; fixed 60-frame spaced pairs 6 frames apart after stimulus, no assumption of mandatory tally or exact result onset; no physical hardware",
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
        if o["status"] == n["status"] == "sampled":
            op, np = o["stable_scored_result"], n["stable_scored_result"]
            case["comparison"] = {
                "entry_state_equal": o["states"]["race-entered"] == n["states"]["race-entered"],
                "stimulus_elapsed_equal": o["relative_frames"]["stimulus-end"] == n["relative_frames"]["stimulus-end"],
                "stimulus_end_state_equal": o["states"]["stimulus-end"] == n["states"]["stimulus-end"],
                "sampled_state_difference_count": sum(x != y for x,y in zip(o["samples"], n["samples"])),
                "tally_pair_observed": [bool(o["tally_pairs"]), bool(n["tally_pairs"])],
                "stable_scored_result_observed": [op is not None, np is not None],
                "score_tokens_equal": op["score_tokens"][1] == np["score_tokens"][1] if op and np else None,
                "settled_text_equal": op["text"][1] == np["text"][1] if op and np else None,
                "native_minus_reference_first_scored_sample_frames": np["first_frame"]-op["first_frame"] if op and np else None,
            }
        record(a.receipt, receipt)
    # Success means the bounded timelines were collected, not that either
    # guest completed or that a skipped sampled phase never occurred.
    return 0 if all("comparison" in c for c in receipt["cases"]) else 1

if __name__ == "__main__":
    raise SystemExit(main())
