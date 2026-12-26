#!/usr/bin/env python3
"""Actual native Practice timed-Stunt completion, not a reference oracle."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path

import baldosa_native_practice_courses_probe as practice
from baldosa_native_first_racer_real_run_probe import exact_movie_words
from extract_historical_smv_scene_window import ARCHIVE, METADATA, read_movie, window
from qa01_bowl_cold_record import ENTRY
from extract_menu_visual_language import Dump
from probe_tier_opponents import screen_texts

CASES = ((42, "NEON"),)
PREFIX_FRAMES = 2400
MOVIE_SHA = "06dce29e9d36997fc2a1fac4bab72180ab6c8096366cfcf05780c1b2dea4b442"
TAGS = ("stunt-active", "stunt-mid", "stunt-tally", "stunt-result", "stunt-stable")

def sha(data):
    return hashlib.sha256(data).hexdigest()

def require(condition, message):
    if not condition:
        raise ValueError(message)

def save_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")

def inspect_case(log, work, track, name, row):
    # Retain actual bounded decoded observations even if a later check fails.
    row["frames"] = {}
    row["states"] = {}
    row["screen_text"] = {}
    for tag in TAGS:
        matches = re.findall(r"(?m)^script f=(\d+) dump " + tag + r" ok\s*$", log)
        if len(matches) != 1:
            continue
        row["frames"][tag] = int(matches[0])
        w = (work / (tag + ".wram.bin")).read_bytes()
        require(len(w) == 0x20000, "short guest WRAM: " + tag)
        row["states"][tag] = {"track": w[0xCE], "menu": w[0x9F],
            "in_race": w[0x313], "p1_rider": w[0x17D],
            "clock_raw": [w[a] for a in (0xE0F, 0xE13, 0xE17, 0xE1B, 0xE1F)],
            "p1_xy": [int.from_bytes(w[a:a+2], "little") for a in (0x411, 0x415)],
            "wram_sha256": sha(w)}
        if tag in ("stunt-tally", "stunt-result", "stunt-stable"):
            row["screen_text"][tag] = screen_texts(Dump(work, tag))
    practice.verify_case(log, track, name, 45)
    require(set(row["frames"]) == set(TAGS), "missing acknowledged guest milestone")
    frames = [row["frames"][t] for t in TAGS]
    require(frames == sorted(set(frames)) and frames[1]-frames[0] == PREFIX_FRAMES
            and frames[4]-frames[3] == 6, "invalid milestone chronology")
    states = row["states"]
    for tag in TAGS:
        require(states[tag]["track"] == track, "unexpected course at " + tag)
    for tag in TAGS[:2]:
        require(states[tag]["in_race"] == 1, "not active at " + tag)
    require(states[TAGS[2]]["menu"] == 0x2F, "missing timed Stunt tally")
    for tag in TAGS[3:]:
        require(states[tag]["menu"] == 0x18 and states[tag]["in_race"] != 1,
                "not settled outside active race: " + tag)
    scores = [s for s in row["screen_text"][TAGS[-1]]
              if re.fullmatch(r":\s*\d+", s.strip())]
    row["rendered_score_tokens"] = scores
    require(bool(scores), "no decoded score token on settled result")
    row["elapsed_entry_to_tally_host_frames"] = frames[2]-frames[0]
    row["elapsed_entry_to_result_host_frames"] = frames[3]-frames[0]
    row["tally_to_result_host_frames"] = frames[3]-frames[2]
    # The rendered score token is not asserted to be P1 or independently correct.
    require("timeout" not in "\n".join(l for l in log.splitlines()
            if l.startswith("script f=")), "script predicate timed out")

def main():
    ap = argparse.ArgumentParser()
    for name in ("exe", "rom", "work", "receipt"):
        ap.add_argument("--" + name, type=Path, required=True)
    a = ap.parse_args()
    require(practice.sha256(a.rom) == practice.USA_SHA256, "wrong ROM")
    require(practice.sha256(ARCHIVE) == MOVIE_SHA, "wrong recorded input source")
    data, _ = read_movie(ARCHIVE)
    meta = json.loads(METADATA.read_text(encoding="utf-8"))
    prefix = window(data, meta, ENTRY, PREFIX_FRAMES)
    inputs = exact_movie_words(prefix["relative_input_segments"], PREFIX_FRAMES)
    seed_path = practice.CLEAN_SRAM.with_name("All Silvers - With Hunter.srm")
    seed = seed_path.read_bytes()
    require(len(seed) == 8192 and seed[:12] == b"ASJIver3.30\xff", "invalid archived Hunter save")
    require(hashlib.sha1(b"blob 8192\x00" + seed).hexdigest() == "70ae6b34d30397921a1b1323d7421247e9a4261d", "wrong archived Hunter fixture")
    a.work.mkdir(parents=True, exist_ok=False)
    receipt = {
        "source_sha": os.environ.get("UR_EXPERIMENT_SOURCE_SHA"),
        "exe_sha256": practice.sha256(a.exe),
        "rom_sha256": practice.USA_SHA256, "seed_sha256": sha(seed),
        "source_movie_sha256": MOVIE_SHA, "input_prefix_frames": PREFIX_FRAMES,
        "input_prefix_sha256": prefix["raw_controller_window_sha256"],
        "scope": "actual native Linux Modern Practice; archived With Hunter stock save (not a demonstrated unlock journey); Bowl recorded input prefix reused as controller stimulus, not a score oracle",
        "seed_source_git_blob": "70ae6b34d30397921a1b1323d7421247e9a4261d", "seed_selected_rider": seed[0x748],
        "independent_reference_result": False, "release_gate_credit": 0, "cases": []}
    for track, name in CASES:
        case = a.work / f"course-{track+1:02d}"
        user = a.work / f"course-{track+1:02d}-user"
        (user / "saves").mkdir(parents=True)
        save = user / "saves" / "save.srm"
        save.write_bytes(seed)
        route = ("turbo on\nuntil 0313 == 01 9000\n"
                 f"until 00CE == {track:02X} 9000\n"
                 "dump stunt-active\n" + inputs +
                 "dump stunt-mid\nuntil 009F == 2F 9000\ndump stunt-tally\n"
                 "until 009F == 18 9000\ndump stunt-result\n"
                 "wait 6\ndump stunt-stable\nquit\n")
        row = {"course_id": f"course:{track+1:02d}", "name": name,
               "route_sha256": sha(route.encode("ascii")), "status": "unverified"}
        receipt["cases"].append(row)
        try:
            practice.STAY = route
            # Native host initialization can change cwd. Bind the dump
            # destination explicitly to this process's disposable case.
            log = practice.run_native(a.exe, a.rom, user, case, track, "x11", 150,
                                      extra_env={"SNESRECOMP_DUMP_DIR": str(case.resolve())})
            row["save_unchanged"] = save.read_bytes() == seed
            row["no_earned_artifact"] = not (list(user.rglob("*.urrun")) or
                                             list(user.rglob("*.urghost")))
            # Preserve the sandbox observations even if decoding fails.
            inspect_case(log, case, track, name, row)
            require(row["save_unchanged"], "Practice changed stock save")
            require(row["no_earned_artifact"], "Practice published earned authority")
            row["status"] = "native_terminal_observed"
        except Exception as exc:
            row["error"] = (type(exc).__name__ + ": " + str(exc))[:600]
            row["status"] = "incomplete"
        finally:
            # Keep no raw ROM, guest memory or private save in artifact output.
            logpath = case / "log.txt"
            if logpath.is_file():
                lines = [l[:400] for l in logpath.read_text(encoding="utf-8", errors="replace").splitlines()
                         if l.startswith("script f=") or
                         ("UR_BALDOSA_MODERN_ROOT " in l and "practice_" in l) or
                         "UR_BALDOSA_NATIVE_RESULT observed=" in l or
                         "UR_BALDOSA_NATIVE_RUN CAPTURED=" in l]
                (a.receipt.parent / (row["course_id"].replace(":", "-") + ".filtered.log")).write_text(
                    "\n".join(lines[:250]) + "\n", encoding="utf-8")
            save_json(a.receipt, receipt)
    return 0 if all(r["status"] == "native_terminal_observed" for r in receipt["cases"]) else 1

if __name__ == "__main__":
    raise SystemExit(main())
