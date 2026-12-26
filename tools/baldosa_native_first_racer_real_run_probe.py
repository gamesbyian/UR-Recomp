#!/usr/bin/env python3
"""Native first-user Windows Modern journey: create -> played 1P -> Records.

Runs three genuinely separate instances of the *same* pinned Windows Baldosa
executable, with the existing exact Modern codecs and stock source route.
The only test-synthetic actions are frontend SDL edges and guest controller
inputs. The original guest must publish an actual settled Race result.

This witness does not claim physical pads, original-emulator parity, or
independent release acceptance. It never embeds or uploads ROM/SRAM bytes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from baldosa_native_first_racer_probe import (
    P1,
    run_game,
    verify_boot_sram,
    verify_creation,
    verify_native_save_codec,
    verify_reboot,
)
from baldosa_native_existing_p1_ui_probe import require_switch
from baldosa_native_second_racer_probe import require_p2_creation
from baldosa_native_1p_records_probe import (
    native_records_reopened,
    source_finish_script,
    source_result_published,
)
from baldosa_windows_native_pause_route import (
    USA_SHA256,
    sha256,
    verify_named_profile_boot_bytes,
    verify_native_profile_checkpoint,
)


def require_regular_file(path: Path, label: str) -> bytes:
    if not path.is_file() or path.is_symlink():
        raise ValueError("Missing/redirected canonical " + label)
    return path.read_bytes()


def assert_exact_one_named_run(user: Path, profile: str) -> tuple[Path, str]:
    root = user / "runs" / profile
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Played native event lost isolated Records root")
    # The product may legitimately attach .urghost or future immutable
    # sidecars. Require exactly one canonical .urrun, never demand an
    # otherwise empty directory or suppress unrelated replay artifacts.
    runs = list(root.glob("*.urrun"))
    if (len(runs) != 1 or runs[0].is_symlink() or
            not runs[0].is_file() or runs[0].suffix != ".urrun"):
        raise ValueError("Real 1P source result must publish one .urrun")
    content = runs[0].read_bytes()
    if not content:
        raise ValueError("Played guest produced an empty run")
    return runs[0], hashlib.sha256(content).hexdigest()


def exact_movie_words(segments: list[dict], frames: int) -> str:
    """Use existing no-gap script transport, including every neutral sample."""
    words = []
    cursor = 0
    for item in segments:
        start, duration = item["start"], item["duration"]
        mask = int(item["mask"], 16)
        if not (cursor <= start < frames and 0 < duration <= frames - start
                and 0 < mask <= 0xfff):
            raise ValueError("Invalid source-relative input segment")
        if cursor < start:
            words.append(f"holdword 000 {start - cursor}")
        words.append(f"holdword {mask:03x} {duration}")
        cursor = start + duration
    if cursor < frames:
        words.append(f"holdword 000 {frames - cursor}")
    return "\n".join(words) + "\n"


def earned_tour_script(output: Path) -> str:
    # Same pinned, independently anchored Dragster source movie used by
    # the existing Modern results-navigation earned shard. Rebase on the
    # actual Baldosa GO barrier, not an assumed absolute host frame.
    from extract_historical_smv_scene_window import ARCHIVE, METADATA, read_movie, window
    if sha256(ARCHIVE) != "06dce29e9d36997fc2a1fac4bab72180ab6c8096366cfcf05780c1b2dea4b442":
        raise ValueError("Unexpected archived source movie")
    data, _ = read_movie(ARCHIVE)
    meta = json.loads(METADATA.read_text(encoding="utf-8"))
    race = window(data, meta, 794, 2080)
    confirm = window(data, meta, 2874, 21)
    (output / "source-input-receipt.json").write_text(
        json.dumps({"race_window": race["movie_frame_range"],
                    "race_controller_sha256": race["raw_controller_window_sha256"],
                    "confirm_window": confirm["movie_frame_range"],
                    "confirm_controller_sha256": confirm["raw_controller_window_sha256"],
                    "target_anchor": "first observed native GO ticker"}, indent=2) + "\n",
        encoding="utf-8")
    from baldosa_windows_native_pause_route import native_modern_race_entry_script
    base = native_modern_race_entry_script(1)
    if not base.endswith("dump go\nquit\n"):
        raise ValueError("Native source route changed")
    return (base[:-len("quit\n")] +
            exact_movie_words(race["relative_input_segments"], 2080) +
            "until 009F == 99\nwait 110\ndump pre-qualification\n" +
            exact_movie_words(confirm["relative_input_segments"], 21) +
            "wait 180\ndump post-qualification\nquit\n")


def tour_snapshot(raw: bytes, typed: bytes, log: str) -> dict[str, object]:
    if len(raw) != 8192:
        raise ValueError("Expected exact 8 KiB native SRAM")
    fields = dict(line.split("=", 1) for line in typed.decode("ascii").splitlines()
                  if "=" in line)
    return {
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
        "typed_sha256": hashlib.sha256(typed).hexdigest(),
        "raw_typed_match": bytes.fromhex(fields["stock_sram"]) == raw,
        "profile": fields["profile"],
        "rider": raw[0x0748],
        "medal": raw[0x069c],
        "flags": list(raw[0x1075:0x107a]),
        # All 16 riders' medals across nine tours, and the other eight
        # qualification rows. Independently compare the persisted bytes.
        "medal_table_sha256": hashlib.sha256(raw[0x069c:0x072c]).hexdigest(),
        "other_flags_sha256": hashlib.sha256(raw[0x107a:0x10a2]).hexdigest(),
        "play_mode": raw[0x10ad],
        "generation": int(fields["generation"]),
        "continuation": fields.get("tour_resume", ""),
        "p1_cs": int.from_bytes(raw[0x0769:0x076b], "little"),
        "cpu_cs": int.from_bytes(raw[0x07d3:0x07d5], "little"),
        "live_tour_saves": re.findall(r"(?m)^UR_BALDOSA_LIVE_TOUR_SAVE .*?$", log),
        "live_circuit_saves": re.findall(r"(?m)^UR_BALDOSA_LIVE_CIRCUIT_SAVE .*?$", log),
    }


def earned_tour_shutdown_log(log: str) -> str:
    """Distinguish the earned live publication from the final shutdown save."""
    quit_markers = list(re.finditer(r"(?m)^script f=[0-9]+ quit$", log))
    if len(quit_markers) != 1:
        raise ValueError("Expected one native script quit boundary")
    boundary = quit_markers[0].start()
    before, after = log[:boundary], log[boundary:]
    prefix = "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT "
    checkpoints = lambda part: re.findall(
        rf"(?m)^{re.escape(prefix)}.*$", part)
    live = re.findall(r"(?m)^UR_BALDOSA_LIVE_TOUR_SAVE .*$", log)
    live_before = re.findall(r"(?m)^UR_BALDOSA_LIVE_TOUR_SAVE .*$", before)
    committed = prefix + f"profile={P1} status=committed"
    unchanged = prefix + f"profile={P1} status=unchanged"
    if (checkpoints(before) != [committed]
            or checkpoints(after) not in ([committed], [unchanged])
            or len(live) != 1 or live != live_before
            or not re.fullmatch(
                r"UR_BALDOSA_LIVE_TOUR_SAVE status=committed rider=0 tour=0 host_frame=[1-9][0-9]*",
                live[0])
            or before.index(committed) > before.index(live[0])):
        raise ValueError("Expected distinct acknowledged live tour and shutdown publications")
    return after


def verify_earned_tour(seed: dict, played: dict, cold: dict) -> None:
    expected = "0:0:0:10000"
    if (seed["flags"] != [0] * 5 or seed["medal"] != 0
            or seed["continuation"]):
        raise ValueError("Fresh source rider already has tour progress")
    if not 0 < played["p1_cs"] < played["cpu_cs"]:
        raise ValueError("Source input did not earn a winning P1 result")
    for stage in (played, cold):
        if (stage["profile"] != P1 or stage["rider"] != 0
                or stage["medal"] != 0 or stage["flags"] != [1, 0, 0, 0, 0]
                or not stage["raw_typed_match"]
                or stage["continuation"] != expected):
            raise ValueError("Source-qualified row or canonical continuation absent: " + repr(stage))
    if (played["generation"] <= seed["generation"]
            or cold["generation"] < played["generation"]
            or len(played["live_tour_saves"]) != 1
            or not re.fullmatch(
                r"UR_BALDOSA_LIVE_TOUR_SAVE status=committed rider=0 tour=0 host_frame=[1-9][0-9]*",
                played["live_tour_saves"][0])
            or cold["live_tour_saves"]):
        raise ValueError("Missing unique live earned checkpoint or invalid cold generation")


def verify_tour_action(log: str, action: str, before: dict, after: dict) -> None:
    """Require ordinary Play admission, real settlement and durable source state."""
    prefix = "UR_BALDOSA_NATIVE_TOUR "
    opened = prefix + "play_actions_opened=1"
    quit_line = list(re.finditer(r"(?m)^script f=[0-9]+ quit$", log))
    if log.count(opened) != 1 or len(quit_line) != 1:
        raise ValueError("Missing explicit Play admission or native quit boundary")
    prequit = log[:quit_line[0].start()]
    if (not after["raw_typed_match"] or after["profile"] != before["profile"]
            or after["rider"] != before["rider"] or after["medal"] != before["medal"]
            or after["generation"] < before["generation"]
            or after["medal_table_sha256"] != before["medal_table_sha256"]
            or after["other_flags_sha256"] != before["other_flags_sha256"]):
        raise ValueError(f"{action}: Tour action lost source ownership or canonical storage: {before!r} -> {after!r}")
    if action in ("resume", "restart"):
        requested = prefix + f"route_requested={action} rider=0 row=0"
        settled = prefix + f"route_settled={action} menu=f6 rider=0 row=0"
        if (prequit.count(requested) != 1 or prequit.count(settled) != 1
                or not prequit.index(opened) < prequit.index(requested) < prequit.index(settled)
                or prefix + "route_rejected=" in log):
            raise ValueError("Native tour did not settle the requested source route")
    elif action == "decline":
        if ("UR_BALDOSA_TOUR_WITNESS mode=45 edge=5 panel=0" not in prequit
                or prefix + "route_requested=" in log or prefix + "route_settled=" in log):
            raise ValueError("Declined Restart reached stock routing")
    elif action in ("interrupt", "interrupt_restart"):
        requested = prefix + ("route_requested=restart rider=0 row=0" if action == "interrupt_restart"
                              else "route_requested=resume rider=0 row=0")
        rejected = prefix + "route_rejected=cancelled snapshot_retained=1"
        if (prequit.count(requested) != 1
                or prequit.count(rejected) != 1
                or not prequit.index(opened) < prequit.index(requested) < prequit.index(rejected)
                or (action == "interrupt_restart" and
                    ("UR_BALDOSA_TOUR_WITNESS mode=47 edge=5" not in prequit or
                     "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT profile=mike status=committed" in prequit))
                or log.count(prefix + "shutdown_snapshot_restored=1") != 1
                or prefix + "route_settled=" in log):
            raise ValueError("Interrupted source route did not restore its snapshot")
    else:
        raise ValueError("Unknown native tour action")
    if action == "restart":
        live = "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT profile=mike status=committed"
        if (prequit.count(live) != 1 or prequit.index(live) > prequit.index(settled)
                or after["flags"] != [0] * 5 or after["continuation"]
                or after["generation"] <= before["generation"]):
            raise ValueError("Restart did not retire earned continuation before handoff")
    elif (after["flags"] != before["flags"] or
          after["continuation"] != before["continuation"]):
        raise ValueError("Non-Restart action destroyed earned progression")
    if action in ("decline", "interrupt", "interrupt_restart"):
        if (after["raw_sha256"] != before["raw_sha256"]
                or after["typed_sha256"] != before["typed_sha256"]
                or after["generation"] != before["generation"]
                or "UR_BALDOSA_NATIVE_TOUR frontend_baseline_preserved=1" not in log[quit_line[0].end():]
                or "raw_write_skipped=1" not in log[quit_line[0].end():]):
            raise ValueError(f"{action}: Unadmitted frontend changed durable career")
    if "UR_BALDOSA_NATIVE_RUN CAPTURED=1" in log:
        raise ValueError("Menu-only action minted a played run")


def verify_profile_switch_isolation(before: dict, after: dict,
                                    *, inactive: bool) -> None:
    """An inactive owner must retain exact bytes; an active fresh B may save
    ordinary frontend state, but may never acquire A's career."""
    keys = ("profile", "rider", "medal", "flags", "continuation",
            "medal_table_sha256", "other_flags_sha256")
    if inactive:
        keys += ("raw_sha256", "typed_sha256", "generation")
    if (not before["raw_typed_match"] or not after["raw_typed_match"]
            or any(before[key] != after[key] for key in keys)
            or after["generation"] < before["generation"]):
        raise ValueError(f"Profile switch crossed durable ownership: {before!r} -> {after!r}")


def records_tree(user: Path, profile: str) -> dict[str, str]:
    root = user / "runs" / profile
    if root.is_symlink():
        raise ValueError("Redirected Records owner")
    if not root.exists():
        return {}
    if not root.is_dir():
        raise ValueError("Invalid Records owner")
    result = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("Redirected Records artifact")
        if path.is_file():
            result[path.relative_to(root).as_posix()] = sha256(path)
    return result


def exercise_profile_switch(exe: Path, rom: Path, fixture: Path, user: Path,
                            output: Path, *, video: str, timeout: int) -> None:
    """Switch away from genuinely earned A, visit fresh B, then resume A."""
    selector = user / "host-state-v1.txt"
    catalog = user / "profiles-v1.txt"
    original_selector = require_regular_file(selector, "A selector")
    original_catalog = require_regular_file(catalog, "single-racer catalog")
    records_a = records_tree(user, P1)
    if not records_a or records_tree(user, "andrew"):
        raise ValueError("Expected earned A Records and absent B Records")
    evidence = {}

    def pair(name: str) -> tuple[bytes, bytes]:
        root = user / "saves" / ("profile-" + name)
        return (require_regular_file(root / "save.srm", name + " SRAM"),
                require_regular_file(root / "host-profile.txt", name + " typed"))

    def stage(label: str, log: str, *, has_b: bool = True) -> dict:
        snapshots = {name: tour_snapshot(*pair(name), log)
                     for name in ((P1, "andrew") if has_b else (P1,))}
        evidence[label] = {
            "profiles": snapshots,
            "selector_sha256": sha256(selector),
            "catalog_sha256": sha256(catalog),
            "records": {name: records_tree(user, name) for name in (P1, "andrew")},
        }
        (output / "profile-switch-snapshots.json").write_text(
            json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if records_tree(user, P1) != records_a or records_tree(user, "andrew"):
            raise ValueError("Menu-only profile journey changed isolated Records")
        for name in snapshots:
            verify_native_save_codec(fixture, user, timeout, profile=name)
        return snapshots

    def game(label: str, mode: str, frames: int) -> str:
        return run_game(exe, rom, user, output / label, mode,
                        f"turbo on\nwait {frames}\nquit\n", video, timeout)

    baseline = stage("earned_a", "", has_b=False)[P1]
    if baseline["profile"] != P1 or baseline["continuation"] != "0:0:0:10000":
        raise ValueError("Cross-profile journey lacks genuine unfinished A")
    before = pair(P1)[0]
    added = game("earned_a_adds_b", "5", 900)
    a_b = stage("added_b", added)
    require_p2_creation(added)
    verify_named_profile_boot_bytes(added, before, profile_id=P1)
    verify_profile_switch_isolation(baseline, a_b[P1], inactive=True)
    b = a_b["andrew"]
    if (b["profile"] != "andrew" or b["rider"] != 1 or b["continuation"]
            or b["flags"] != [0] * 5 or b["medal"] != 0 or not b["raw_typed_match"]):
        raise ValueError("New B inherited A's unfinished career")
    two_catalog = require_regular_file(catalog, "two-racer catalog")
    if two_catalog == original_catalog or selector.read_bytes() != original_selector:
        raise ValueError("Add B unexpectedly selected it or failed catalog publication")

    before = pair(P1)[0]
    switched = game("earned_a_selects_b", "6", 900)
    at_b = stage("selected_b", switched)
    require_switch(switched, P1, "andrew")
    verify_named_profile_boot_bytes(switched, before, profile_id=P1)
    verify_profile_switch_isolation(baseline, at_b[P1], inactive=True)
    verify_profile_switch_isolation(b, at_b["andrew"], inactive=True)
    b_selector = require_regular_file(selector, "B selector")
    if b_selector == original_selector or catalog.read_bytes() != two_catalog:
        raise ValueError("Switch to B failed canonical selector-only publication")

    before = pair("andrew")[0]
    b_log = game("cold_b_opens_empty_records", "1", 1800)
    b_cold = stage("cold_b", b_log)
    verify_boot_sram(b_log, before, profile="andrew")
    if (b_log.count("UR_BALDOSA_MODERN_ROOT records_opened=1 "
                    "profile=selected validated=0 unavailable=0") != 1
            or "UR_BALDOSA_NATIVE_TOUR play_actions_opened=1" in b_log
            or "UR_BALDOSA_NATIVE_RUN CAPTURED=1" in b_log
            or "UR_BALDOSA_NATIVE_MATCH CAPTURED=1" in b_log
            or "UR_BALDOSA_NATIVE_RESULT observed=1" in b_log):
        raise ValueError("Fresh B exposed A's Records/continuation or minted an event")
    verify_profile_switch_isolation(baseline, b_cold[P1], inactive=True)
    verify_profile_switch_isolation(b, b_cold["andrew"], inactive=False)
    if selector.read_bytes() != b_selector or catalog.read_bytes() != two_catalog:
        raise ValueError("B Records altered selected profile authority")

    before = pair("andrew")[0]
    back = game("b_selects_earned_a", "6", 900)
    at_a = stage("selected_a", back)
    require_switch(back, "andrew", P1)
    verify_boot_sram(back, before, profile="andrew")
    verify_profile_switch_isolation(baseline, at_a[P1], inactive=True)
    verify_profile_switch_isolation(b_cold["andrew"], at_a["andrew"], inactive=False)
    a_selector = require_regular_file(selector, "returned A selector")
    if a_selector == b_selector or catalog.read_bytes() != two_catalog:
        raise ValueError("Switch back to A failed canonical selector-only publication")

    before = pair(P1)[0]
    fresh = game("returned_a_opens_earned_records", "1", 1800)
    cold_a = stage("cold_returned_a", fresh)
    verify_named_profile_boot_bytes(fresh, before, profile_id=P1)
    native_records_reopened(fresh, profile=P1)
    verify_profile_switch_isolation(baseline, cold_a[P1], inactive=True)
    verify_profile_switch_isolation(at_a["andrew"], cold_a["andrew"], inactive=True)

    before = pair(P1)[0]
    resumed = game("returned_a_resumes_earned_tour", "43", 4800)
    final = stage("resumed_a", resumed)
    verify_named_profile_boot_bytes(resumed, before, profile_id=P1)
    verify_tour_action(resumed, "resume", cold_a[P1], final[P1])
    verify_profile_switch_isolation(at_a["andrew"], final["andrew"], inactive=True)
    if selector.read_bytes() != a_selector or catalog.read_bytes() != two_catalog:
        raise ValueError("Returned A Records/Resume altered selected profile authority")



def second_event_script(output: Path) -> str:
    """Resume through the ordinary UI, select Zoo, then play archived input."""
    from extract_historical_smv_scene_window import ARCHIVE, METADATA, read_movie, window
    from baldosa_2014_zoo_scene_route import FIRST, RESULT_ONSET, INPUT_SHA_1810
    if sha256(ARCHIVE) != "06dce29e9d36997fc2a1fac4bab72180ab6c8096366cfcf05780c1b2dea4b442":
        raise ValueError("Unexpected archived Zoo source movie")
    data, _ = read_movie(ARCHIVE)
    meta = json.loads(METADATA.read_text(encoding="utf-8"))
    if window(data, meta, FIRST, 1810)["raw_controller_window_sha256"] != INPUT_SHA_1810:
        raise ValueError("Unexpected Zoo source anchor")
    race = window(data, meta, FIRST, RESULT_ONSET - FIRST)
    follow = window(data, meta, RESULT_ONSET, 80)
    (output / "zoo-source-input-receipt.json").write_text(
        json.dumps({"race_window": race["movie_frame_range"],
                    "race_controller_sha256": race["raw_controller_window_sha256"],
                    "followthrough_window": follow["movie_frame_range"],
                    "followthrough_controller_sha256": follow["raw_controller_window_sha256"],
                    "target_anchor": "observed active native Zoo after Resume"}, indent=2) + "\n",
        encoding="utf-8")
    return ("turbo on\nuntil 009F == F6\nwait 300\n"
            "press down 2\nwait 30\npress start 2\nwait 200\npress start 2\n"
            "until 0313 == 01\nuntil 00CE == 01\ndump zoo-active\n" +
            exact_movie_words(race["relative_input_segments"], RESULT_ONSET - FIRST) +
            "until 009F == BC\ndump zoo-result\n" +
            exact_movie_words(follow["relative_input_segments"], 80) +
            "wait 100\ndump zoo-post-result\nquit\n")


def circuit_rank_snapshot(raw: bytes) -> dict:
    if len(raw) != 8192:
        raise ValueError("Invalid circuit SRAM")
    words = [int.from_bytes(raw[0x422 + 2*i:0x424 + 2*i], "little")
             for i in range(150)]
    holders = list(raw[0x550:0x5e6])
    other = [(words[i], holders[i]) for i in range(150) if i % 50 != 1]
    return {"zoo_ranks": [[words[i], holders[i]] for i in (1, 51, 101)],
            "unrelated_rank_sha256": hashlib.sha256(json.dumps(other).encode()).hexdigest(),
            "checksum_valid": sum(words) & 0xffff == int.from_bytes(raw[0x54e:0x550], "little")}


def verify_second_event(log: str, before: dict, played: dict, cold: dict,
                        rank_before: dict, rank_played: dict, rank_cold: dict) -> None:
    # The stock Circuit observer owns ranked lap records; it must not
    # manufacture an ordinary Race .urrun for Zoo.
    prefix = "UR_BALDOSA_NATIVE_TOUR "
    markers = [prefix + "play_actions_opened=1",
               prefix + "route_requested=resume rider=0 row=0",
               prefix + "route_settled=resume menu=f6 rider=0 row=0"]
    if (any(log.count(m) != 1 for m in markers)
            or [log.index(m) for m in markers] != sorted(log.index(m) for m in markers)
            or prefix + "route_rejected=" in log
            or "UR_BALDOSA_NATIVE_RUN CAPTURED=1" in log):
        raise ValueError("Zoo did not follow the actual admitted Resume route")
    quit_lines = list(re.finditer(r"(?m)^script f=[0-9]+ quit$", log))
    if len(quit_lines) != 1:
        raise ValueError("Missing unique Zoo process boundary")
    prequit = log[:quit_lines[0].start()]
    tour = re.findall(r"(?m)^UR_BALDOSA_LIVE_TOUR_SAVE status=committed rider=0 tour=0 host_frame=[1-9][0-9]*$", prequit)
    circuit = re.findall(r"(?m)^UR_BALDOSA_LIVE_CIRCUIT_SAVE .*status=committed.*$", prequit)
    # Some circuit logs place status immediately after the prefix.
    if len(tour) != 1 or len(circuit) != 1:
        raise ValueError("Missing distinct live Zoo rank and tour publication")
    if before["flags"] != [1, 0, 0, 0, 0] or before["continuation"] != "0:0:0:10000":
        raise ValueError("Zoo prerequisite was not earned Dragster")
    for stage in (played, cold):
        if (not stage["raw_typed_match"]
                or stage["flags"] != [1, 1, 0, 0, 0]
                or stage["continuation"] != "0:0:0:11000"
                or any(stage[key] != before[key] for key in
                       ("profile", "rider", "medal", "medal_table_sha256", "other_flags_sha256"))):
            raise ValueError("Zoo qualification lost unrelated progression")
    if (played["generation"] <= before["generation"]
            or cold["generation"] < played["generation"]
            or cold["live_tour_saves"] or cold["live_circuit_saves"]):
        raise ValueError("Zoo continuation was not durably reopened")
    if (not all(r["checksum_valid"] for r in (rank_before, rank_played, rank_cold))
            or rank_played != rank_cold
            or rank_before["unrelated_rank_sha256"] != rank_played["unrelated_rank_sha256"]
            or rank_before["zoo_ranks"] == rank_played["zoo_ranks"]
            or not any(0 < time < 60000 and holder == 0
                       and [time, holder] not in rank_before["zoo_ranks"]
                       for time, holder in rank_played["zoo_ranks"])):
        raise ValueError("Zoo did not earn and preserve a stock ranked lap")


def exercise_second_event(exe: Path, rom: Path, fixture: Path, user: Path,
                          output: Path, *, video: str, timeout: int) -> None:
    profile = user / "saves" / f"profile-{P1}"
    raw_path, typed_path = profile / "save.srm", profile / "host-profile.txt"
    def snapshot(log: str):
        raw = require_regular_file(raw_path, "Zoo raw SRAM")
        return raw, tour_snapshot(raw, require_regular_file(typed_path, "Zoo typed SRAM"), log)
    initial_records = records_tree(user, P1)
    initial_selector = {p: sha256(user / p) for p in ("host-state-v1.txt", "profiles-v1.txt")}
    before_raw, before = snapshot("")
    played_log = run_game(exe, rom, user, output / "resume_and_play_zoo", "43",
                          second_event_script(output), video, timeout)
    played_raw, played = snapshot(played_log)
    rank_before, rank_played = map(circuit_rank_snapshot, (before_raw, played_raw))
    receipt = {"before": before, "played": played,
               "rank_before": rank_before, "rank_played": rank_played}
    path = output / "zoo-snapshots.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    verify_named_profile_boot_bytes(played_log, before_raw, profile_id=P1)
    verify_native_save_codec(fixture, user, timeout)
    cold_log = run_game(exe, rom, user, output / "cold_after_zoo", "1",
                        "turbo on\nwait 1800\nquit\n", video, timeout)
    cold_raw, cold = snapshot(cold_log)
    rank_cold = circuit_rank_snapshot(cold_raw)
    receipt.update(cold=cold, rank_cold=rank_cold)
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    verify_named_profile_boot_bytes(cold_log, played_raw, profile_id=P1)
    native_records_reopened(cold_log, profile=P1)
    verify_native_save_codec(fixture, user, timeout)
    verify_second_event(played_log, before, played, cold, rank_before, rank_played, rank_cold)
    if (records_tree(user, P1) != initial_records
            or any(sha256(user / p) != digest for p, digest in initial_selector.items())):
        raise ValueError("Zoo changed the prior Race Records or profile authority")


def third_event_script(output: Path) -> str:
    """Resume through the ordinary UI, select Bowl, then play archived input."""
    from extract_historical_smv_scene_window import ARCHIVE, METADATA, read_movie, window
    from qa01_bowl_cold_record import ENTRY as FIRST, RESULT as RESULT_ONSET
    if sha256(ARCHIVE) != "06dce29e9d36997fc2a1fac4bab72180ab6c8096366cfcf05780c1b2dea4b442":
        raise ValueError("Unexpected archived Bowl source movie")
    data, _ = read_movie(ARCHIVE)
    meta = json.loads(METADATA.read_text(encoding="utf-8"))
    race = window(data, meta, FIRST, RESULT_ONSET - FIRST)
    follow = window(data, meta, RESULT_ONSET, 80)
    (output / "bowl-source-input-receipt.json").write_text(
        json.dumps({"race_window": race["movie_frame_range"],
                    "race_controller_sha256": race["raw_controller_window_sha256"],
                    "followthrough_window": follow["movie_frame_range"],
                    "followthrough_controller_sha256": follow["raw_controller_window_sha256"],
                    "target_anchor": "observed active native Bowl after Resume"}, indent=2) + "\n",
        encoding="utf-8")
    return ("turbo on\nuntil 009F == F6\nwait 300\n"
            "press down 2\nwait 30\npress down 2\nwait 30\n"
            "until 009B == 02\npress start 2\nwait 200\npress start 2\n"
            "until 0313 == 01\nuntil 00CE == 02\ndump bowl-active\n" +
            exact_movie_words(race["relative_input_segments"], RESULT_ONSET - FIRST) +
            "until 009F == 18\ndump bowl-result\n" +
            exact_movie_words(follow["relative_input_segments"], 80) +
            "wait 100\ndump bowl-post-result\nquit\n")


def bowl_rank_snapshot(raw: bytes) -> dict:
    if len(raw) != 8192:
        raise ValueError("Invalid Bowl SRAM")
    words = [int.from_bytes(raw[0x422 + 2*i:0x424 + 2*i], "little")
             for i in range(150)]
    holders = list(raw[0x550:0x5e6])
    other = [(words[i], holders[i]) for i in range(150) if i % 50 != 2]
    return {"bowl_ranks": [[words[i], holders[i]] for i in (2, 52, 102)],
            "unrelated_rank_sha256": hashlib.sha256(json.dumps(other).encode()).hexdigest(),
            "checksum_valid": sum(words) & 0xffff == int.from_bytes(raw[0x54e:0x550], "little")}


def verify_third_event(log: str, before: dict, played: dict, cold: dict,
                        rank_before: dict, rank_played: dict, rank_cold: dict) -> None:
    # The stock Stunt result owns ranked score records; it must not
    # manufacture an ordinary Race .urrun for Bowl.
    prefix = "UR_BALDOSA_NATIVE_TOUR "
    markers = [prefix + "play_actions_opened=1",
               prefix + "route_requested=resume rider=0 row=0",
               prefix + "route_settled=resume menu=f6 rider=0 row=0"]
    if (any(log.count(m) != 1 for m in markers)
            or [log.index(m) for m in markers] != sorted(log.index(m) for m in markers)
            or prefix + "route_rejected=" in log
            or "UR_BALDOSA_NATIVE_RUN CAPTURED=1" in log):
        raise ValueError("Bowl did not follow the actual admitted Resume route")
    quit_lines = list(re.finditer(r"(?m)^script f=[0-9]+ quit$", log))
    if len(quit_lines) != 1:
        raise ValueError("Missing unique Bowl process boundary")
    prequit = log[:quit_lines[0].start()]
    tour = re.findall(r"(?m)^UR_BALDOSA_LIVE_TOUR_SAVE status=committed rider=0 tour=0 host_frame=[1-9][0-9]*$", prequit)
    circuit = re.findall(r"(?m)^UR_BALDOSA_LIVE_CIRCUIT_SAVE .*status=committed.*$", prequit)
    if len(tour) != 1 or circuit:
        raise ValueError("Missing distinct live Bowl tour publication")
    if before["flags"] != [1, 1, 0, 0, 0] or before["continuation"] != "0:0:0:11000":
        raise ValueError("Bowl prerequisites were not earned Dragster and Zoo")
    for stage in (played, cold):
        if (not stage["raw_typed_match"]
                or stage["flags"] != [1, 1, 1, 0, 0]
                or stage["continuation"] != "0:0:0:11100"
                or any(stage[key] != before[key] for key in
                       ("profile", "rider", "medal", "medal_table_sha256", "other_flags_sha256"))):
            raise ValueError("Bowl qualification lost unrelated progression")
    if (played["generation"] <= before["generation"]
            or cold["generation"] < played["generation"]
            or cold["live_tour_saves"] or cold["live_circuit_saves"]):
        raise ValueError("Bowl continuation was not durably reopened")
    if (not all(r["checksum_valid"] for r in (rank_before, rank_played, rank_cold))
            or rank_played != rank_cold
            or rank_before["unrelated_rank_sha256"] != rank_played["unrelated_rank_sha256"]
            or rank_before["bowl_ranks"] == rank_played["bowl_ranks"]
            or not any(time > 0 and holder == 0
                       and [time, holder] not in rank_before["bowl_ranks"]
                       for time, holder in rank_played["bowl_ranks"])):
        raise ValueError("Bowl did not earn and preserve a stock ranked score")


def exercise_third_event(exe: Path, rom: Path, fixture: Path, user: Path,
                          output: Path, *, video: str, timeout: int) -> None:
    profile = user / "saves" / f"profile-{P1}"
    raw_path, typed_path = profile / "save.srm", profile / "host-profile.txt"
    def snapshot(log: str):
        raw = require_regular_file(raw_path, "Bowl raw SRAM")
        return raw, tour_snapshot(raw, require_regular_file(typed_path, "Bowl typed SRAM"), log)
    initial_records = records_tree(user, P1)
    initial_selector = {p: sha256(user / p) for p in ("host-state-v1.txt", "profiles-v1.txt")}
    before_raw, before = snapshot("")
    played_log = run_game(exe, rom, user, output / "resume_and_play_bowl", "43",
                          third_event_script(output), video, timeout)
    played_raw, played = snapshot(played_log)
    rank_before, rank_played = map(bowl_rank_snapshot, (before_raw, played_raw))
    receipt = {"before": before, "played": played,
               "rank_before": rank_before, "rank_played": rank_played}
    path = output / "bowl-snapshots.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    verify_named_profile_boot_bytes(played_log, before_raw, profile_id=P1)
    verify_native_save_codec(fixture, user, timeout)
    cold_log = run_game(exe, rom, user, output / "cold_after_bowl", "1",
                        "turbo on\nwait 1800\nquit\n", video, timeout)
    cold_raw, cold = snapshot(cold_log)
    rank_cold = bowl_rank_snapshot(cold_raw)
    receipt.update(cold=cold, rank_cold=rank_cold)
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    verify_named_profile_boot_bytes(cold_log, played_raw, profile_id=P1)
    native_records_reopened(cold_log, profile=P1)
    verify_native_save_codec(fixture, user, timeout)
    verify_third_event(played_log, before, played, cold, rank_before, rank_played, rank_cold)
    if (records_tree(user, P1) != initial_records
            or any(sha256(user / p) != digest for p, digest in initial_selector.items())):
        raise ValueError("Bowl changed the prior Race Records or profile authority")


def fourth_event_script(output: Path) -> str:
    """Archived Switcher Race B, anchored to real stock fourth-slot entry."""
    from extract_historical_smv_scene_window import ARCHIVE, METADATA, read_movie, window
    from qa01_bowl_switcher_handoff import SOURCE_SWITCHER_ENTRY as first
    # Archived movie duration is 4703, not the independently booted
    # reference/native durations of 4704/4702. See ORIGINAL-COURSE-EVENT-CENSUS.
    result = 17030
    if sha256(ARCHIVE) != "06dce29e9d36997fc2a1fac4bab72180ab6c8096366cfcf05780c1b2dea4b442":
        raise ValueError("Unexpected archived Switcher source movie")
    data, _ = read_movie(ARCHIVE)
    meta = json.loads(METADATA.read_text(encoding="utf-8"))
    race = window(data, meta, first, result - first)
    follow = window(data, meta, result, 80)
    (output / "switcher-source-input-receipt.json").write_text(
        json.dumps({"race_window": race["movie_frame_range"],
                    "race_controller_sha256": race["raw_controller_window_sha256"],
                    "followthrough_window": follow["movie_frame_range"],
                    "followthrough_controller_sha256": follow["raw_controller_window_sha256"],
                    "target_anchor": "observed active native Switcher after Resume"}, indent=2) + "\n",
        encoding="utf-8")
    return ("turbo on\nuntil 009F == F6\nwait 300\n"
            "press down 2\nwait 30\npress down 2\nwait 30\n"
            "press down 2\nwait 30\nuntil 009B == 03\n"
            "press start 2\nwait 200\npress start 2\n"
            "until 0313 == 01\nuntil 00CE == 03\ndump switcher-active\n" +
            exact_movie_words(race["relative_input_segments"], result - first) +
            "until 009F == 99\ndump switcher-result\nwait 110\n" +
            exact_movie_words(follow["relative_input_segments"], 80) +
            "wait 180\ndump switcher-post-result\nquit\n")


def switcher_rank_snapshot(raw: bytes) -> dict:
    if len(raw) != 8192:
        raise ValueError("Invalid Switcher SRAM")
    words = [int.from_bytes(raw[0x422 + 2*i:0x424 + 2*i], "little")
             for i in range(150)]
    holders = list(raw[0x550:0x5e6])
    other = [(words[i], holders[i]) for i in range(150) if i % 50 != 3]
    return {"switcher_ranks": [[words[i], holders[i]] for i in (3, 53, 103)],
            "unrelated_rank_sha256": hashlib.sha256(json.dumps(other).encode()).hexdigest(),
            "checksum_valid": sum(words) & 0xffff == int.from_bytes(raw[0x54e:0x550], "little")}


def verify_fourth_event(log: str, before: dict, played: dict, cold: dict,
                        rank_before: dict, rank_played: dict, rank_cold: dict) -> None:
    prefix = "UR_BALDOSA_NATIVE_TOUR "
    markers = [prefix + "play_actions_opened=1",
               prefix + "route_requested=resume rider=0 row=0",
               prefix + "route_settled=resume menu=f6 rider=0 row=0"]
    if (any(log.count(m) != 1 for m in markers)
            or [log.index(m) for m in markers] != sorted(log.index(m) for m in markers)
            or prefix + "route_rejected=" in log):
        raise ValueError("Switcher did not follow the admitted Resume route")
    quits = list(re.finditer(r"(?m)^script f=[0-9]+ quit$", log))
    if len(quits) != 1:
        raise ValueError("Missing unique Switcher process boundary")
    prequit = log[:quits[0].start()]
    tour = re.findall(r"(?m)^UR_BALDOSA_LIVE_TOUR_SAVE status=committed rider=0 tour=0 host_frame=[1-9][0-9]*$", prequit)
    captures = re.findall(r"(?m)^UR_BALDOSA_NATIVE_RUN CAPTURED=1 .*$", log)
    result = re.findall(r"(?m)^UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-1p race_host=(\d+) result_host=(\d+) finish_ticks60=(\d+) input_frames=(\d+) input_runs=(\d+) published=(\d+)$", prequit)
    if (len(tour) != 1 or "UR_BALDOSA_LIVE_CIRCUIT_SAVE" in prequit
            or len(captures) != 1 or captures[0] not in prequit
            or not captures[0].startswith(f"UR_BALDOSA_NATIVE_RUN CAPTURED=1 mode=race-1p profile={P1} course=course:04 ")
            or len(result) != 1 or prequit.count("UR_BALDOSA_NATIVE_RESULT observed=1") != 1
            or "UR_BALDOSA_NATIVE_RUN SAVE_PENDING=1" in log
            or "UR_BALDOSA_NATIVE_RUN NOT_SAVED=1" in log):
        raise ValueError("Missing distinct live Switcher run and tour publication")
    race_host, result_host, ticks, frames, runs, published = map(int, result[0])
    if not (race_host < result_host and min(ticks, frames, runs) > 0 and published == 1):
        raise ValueError("Switcher did not publish a positive real race result")
    if before["flags"] != [1,1,1,0,0] or before["continuation"] != "0:0:0:11100":
        raise ValueError("Switcher prerequisites were not earned Dragster, Zoo and Bowl")
    if not 0 < played["p1_cs"] < played["cpu_cs"]:
        raise ValueError("Switcher did not earn a winning P1 result")
    for stage in (played, cold):
        if (not stage["raw_typed_match"] or stage["flags"] != [1,1,1,1,0]
                or stage["continuation"] != "0:0:0:11110"
                or any(stage[k] != before[k] for k in
                       ("profile", "rider", "medal", "medal_table_sha256", "other_flags_sha256"))):
            raise ValueError("Switcher qualification lost unrelated progression")
    if (played["generation"] <= before["generation"]
            or cold["generation"] < played["generation"]
            or cold["live_tour_saves"] or cold["live_circuit_saves"]):
        raise ValueError("Switcher continuation was not durably reopened")
    if (not all(r["checksum_valid"] for r in (rank_before, rank_played, rank_cold))
            or rank_played != rank_cold
            or rank_before["unrelated_rank_sha256"] != rank_played["unrelated_rank_sha256"]):
        raise ValueError("Switcher changed unrelated stock ranks or lost cold rank state")


def verify_switcher_records(before: dict, played: dict, cold: dict) -> None:
    if (sum(name.endswith(".urrun") for name in before) != 1
            or any(played.get(name) != digest for name, digest in before.items())
            or sum(name.endswith(".urrun") for name in played) != 2
            or played != cold):
        raise ValueError("Switcher failed to add exactly one durable run while preserving prior Records")


def exercise_fourth_event(exe: Path, rom: Path, fixture: Path, user: Path,
                          output: Path, *, video: str, timeout: int) -> None:
    profile = user / "saves" / f"profile-{P1}"
    raw_path, typed_path = profile / "save.srm", profile / "host-profile.txt"
    def snapshot(log: str):
        raw = require_regular_file(raw_path, "Switcher raw SRAM")
        return raw, tour_snapshot(raw, require_regular_file(typed_path, "Switcher typed SRAM"), log)
    initial_records = records_tree(user, P1)
    initial_selector = {p: sha256(user / p) for p in ("host-state-v1.txt", "profiles-v1.txt")}
    before_raw, before = snapshot("")
    played_log = run_game(exe, rom, user, output / "resume_and_play_switcher", "43",
                          fourth_event_script(output), video, timeout)
    played_raw, played = snapshot(played_log)
    rank_before, rank_played = map(switcher_rank_snapshot, (before_raw, played_raw))
    played_records = records_tree(user, P1)
    receipt = {"before": before, "played": played, "rank_before": rank_before,
               "rank_played": rank_played, "records_before": initial_records,
               "records_played": played_records}
    path = output / "switcher-snapshots.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    verify_named_profile_boot_bytes(played_log, before_raw, profile_id=P1)
    verify_native_save_codec(fixture, user, timeout)
    cold_log = run_game(exe, rom, user, output / "cold_after_switcher", "1",
                        "turbo on\nwait 1800\nquit\n", video, timeout)
    cold_raw, cold = snapshot(cold_log)
    rank_cold = switcher_rank_snapshot(cold_raw)
    cold_records = records_tree(user, P1)
    receipt.update(cold=cold, rank_cold=rank_cold, records_cold=cold_records)
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    verify_named_profile_boot_bytes(cold_log, played_raw, profile_id=P1)
    if (cold_log.count(f"UR_BALDOSA_NATIVE_PROFILE APPLIED profile={P1} ") != 1
            or cold_log.count("UR_BALDOSA_MODERN_ROOT records_opened=1 profile=selected validated=2 unavailable=0") != 1
            or "UR_BALDOSA_NATIVE_RUN CAPTURED=1" in cold_log
            or "UR_BALDOSA_NATIVE_RESULT observed=1" in cold_log):
        raise ValueError("Cold Records did not reopen both validated runs read-only")
    verify_native_save_codec(fixture, user, timeout)
    verify_fourth_event(played_log, before, played, cold, rank_before, rank_played, rank_cold)
    verify_switcher_records(initial_records, played_records, cold_records)
    if any(sha256(user / p) != digest for p, digest in initial_selector.items()):
        raise ValueError("Switcher changed profile authority")


def monster_attempt_script() -> str:
    """Controlled direction trials at the observed course reversals.

    Preserve both demonstrated Left windows (1925–2045, 2185–2305).
    P1 and CPU reached the lower eastbound segment together at 2405
    (7040, 2374) and (7104, 2384). At 2465 P1 was already reversing
    at (7779, 2727), but continued Right trapped it at the east edge.
    Left from 2445 successfully reaches checkpoint 3 and x=2451 at
    2825 (CPU x=2510). At 2885 the CPU is returning east but P1
    continued Left, later stalling near x=2894. Preserve the verified
    prefix; try Right 2845–2925, Left 2925–3155, then Right for the
    estimated westernmost reversal. These times remain exploratory.
    The lower trial completed a circuit and reduced remaining laps to 2.
    At f3365 P1 x=3309, at f3665 x=7528; the next approach to x=5144
    (first f1745) is approximately f3495. Repeat the proven directional
    sequence with an estimated 1750-frame period, sampling each repeat.
    The second flying lap reached checkpoint 3 but was still at x=3758
    (vx=-72) when the earlier switchback approached; the premature Right
    window drove it back east. Allow 100 additional Left frames before
    the second-lap switchback and sample the extension.
    This is an estimated input route, not original parity or a physics fix.
    """
    drive_blocks = {
        5: "holdword 040 60\n",
        6: "holdword 040 60\n",
        9: "holdword 080 20\nholdword 040 40\n",
        10: "holdword 040 60\n",
        11: "holdword 040 20\nholdword 080 40\n",
    }
    lower_blocks = {
        1: "holdword 080 40\nholdword 040 20\n",
        **{i: "holdword 040 60\n" for i in range(2, 8)},
        8: "holdword 040 20\nholdword 080 40\n",
        9: "holdword 080 40\nholdword 040 20\n",
        **{i: "holdword 040 60\n" for i in range(10, 13)},
        13: "holdword 040 30\nholdword 080 30\n",
    }
    def repeat_circuit(lap: int) -> str:
        # 1680 frames of verified first-circuit input plus 70 to align
        # the next flying approach with its first-circuit phase.
        return ("holdword 080 70\n" + f"dump monster-lap{lap}-start\n" +
                "".join(drive_blocks.get(i, "holdword 080 60\n") +
                        f"dump monster-lap{lap}-drive-{i:02d}\n"
                        for i in range(1, 13)) +
                "".join(lower_blocks.get(i, "holdword 080 60\n") +
                        f"dump monster-lap{lap}-lower-{i:02d}\n" +
                        ("holdword 040 60\ndump monster-lap2-west-extension-01\n"
                         "holdword 040 40\ndump monster-lap2-west-extension-02\n"
                         if lap == 2 and i == 7 else "")
                        for i in range(1, 17)))

    return ("turbo on\nuntil 009F == F6 1800\nwait 300\n" +
            "press down 2\nwait 30\n" * 4 +
            "until 009B == 04 1200\npress start 2\nwait 200\npress start 2\n"
            "until 0313 == 01 1800\nuntil 00CE == 04 1200\ndump monster-active\n"
            "holdword 080 180\ndump monster-drive-00\n" +
            "".join(drive_blocks.get(i, "holdword 080 60\n") +
                    f"dump monster-drive-{i:02d}\n" for i in range(1, 13)) +
            "".join(lower_blocks.get(i, "holdword 080 60\n") +
                    f"dump monster-lower-{i:02d}\n" for i in range(1, 17)) +
            repeat_circuit(2) + repeat_circuit(3) +
            "".join(f"holdword 080 {frames}\ndump monster-tail-{i:02d}\n"
                    for i, frames in enumerate((300, 300, 200), 1)) +
            "holdword 080 40\ndump monster-tail-04\n" +
            "dump monster-terminal\nuntil 009F == BC 1200\ndump monster-result\n"
            "wait 110\npress a 2\nwait 600\ndump monster-post-result\nquit\n")


def monster_local_contact_summary(wram: bytes, xy: list[int], identity: dict) -> dict:
    """Summarize a bounded neighborhood without retaining its course cells."""
    from probe_live_course_world_cells import query_rect, read_world_shape
    if not identity.get("full_payload_verified") or identity.get("stream_index") != 5:
        raise ValueError("Monster geometry requires verified stream 5")
    width, height = read_world_shape(wram)
    x, y = xy
    if not (0 <= x < width * 64 and 0 <= y < height * 64):
        raise ValueError("Rider coordinate outside verified Monster world")
    rect = (max(0, x-32), max(0, y-32),
            min(width*64-1, x+32), min(height*64-1, y+32))
    cells = query_rect(wram, rect, stream_identity=identity, max_cells=25)["cells"]
    cx, cy = x // 16 * 16, y // 16 * 16
    center = next(c for c in cells if c["world_rect"][:2] == [cx, cy])
    occupied = [c for c in cells if c["c000_slot"] is not None]
    return {
        "cell_count": len(cells),
        "selector_present_count": len(occupied),
        "center_behavior_code": center["c000_behavior_code"],
        "selector_present_west": sum(c["world_rect"][0] < cx for c in occupied),
        "selector_present_east": sum(c["world_rect"][0] > cx for c in occupied),
        "selector_present_north": sum(c["world_rect"][1] < cy for c in occupied),
        "selector_present_south": sum(c["world_rect"][1] > cy for c in occupied),
    }


def monster_motion_summary(dumps: Path, *, rom: Path | None = None) -> dict:
    """Export gameplay scalars and bounded contact aggregates, never raw WRAM."""
    from baldosa_2014_zoo_scene_report import snapshot
    from probe_live_course_world_cells import decoded_course_identity
    observations = {}
    rom_bytes = rom.read_bytes() if rom is not None else None
    # Preserve both successful turn samples and authenticate the new reversals.
    geometry_samples = ({f"monster-drive-{i:02d}" for i in range(3, 13)} |
                        {f"monster-lower-{i:02d}" for i in range(1, 17)})
    for path in sorted(dumps.glob("monster-*.wram.bin")):
        sample = snapshot(path)
        w = path.read_bytes()
        sample.update(p1_velocity_xy=[
            int.from_bytes(w[a:a+2], "little", signed=True)
            for a in (0x04B7, 0x04BB)],
            p1_air=w[0x0545], p1_pitch=w[0x04C7] & 0x3f)
        label = path.name.removesuffix(".wram.bin")
        if rom_bytes is not None and label in geometry_samples:
            try:
                identity = decoded_course_identity(w, rom_bytes, 5)
                sample["local_contact_geometry"] = {
                    "stream_index": identity["stream_index"],
                    "full_payload_verified": identity["full_payload_verified"],
                    "p1": monster_local_contact_summary(w, sample["p1_world_xy"], identity),
                    "p2": monster_local_contact_summary(w, sample["p2_world_xy"], identity),
                    "semantic_limit": "Selector presence is not collision or checkpoint authority",
                }
            except ValueError as exc:
                # Preserve the gameplay failure even if the geometry decoder
                # cannot authenticate the loaded course. Never report it as verified.
                sample["local_contact_geometry"] = {"error": str(exc)}
        observations[label] = sample
    return {"samples": observations, "raw_dumps_retained": False}


def monster_snapshot(raw: bytes, typed: bytes, log: str) -> dict:
    stage = tour_snapshot(raw, typed, log)
    stage["other_medals_sha256"] = hashlib.sha256(raw[0x069d:0x072c]).hexdigest()
    stage["medal_checksum_valid"] = (
        sum(int.from_bytes(raw[i:i+2], "little")
            for i in range(0x05e8, 0x073c, 2)) & 0xffff
        == int.from_bytes(raw[0x073c:0x073e], "little"))
    stage["live_tour_completions"] = re.findall(
        r"(?m)^UR_BALDOSA_LIVE_TOUR_COMPLETION .*?$", log)
    words = [int.from_bytes(raw[0x422 + 2*i:0x424 + 2*i], "little")
             for i in range(150)]
    holders = list(raw[0x550:0x5e6])
    stage["monster_ranks"] = [[words[i], holders[i]] for i in (4, 54, 104)]
    stage["other_ranks_sha256"] = hashlib.sha256(
        json.dumps([(words[i], holders[i]) for i in range(150)
                    if i % 50 != 4]).encode()).hexdigest()
    stage["rank_checksum_valid"] = (
        sum(words) & 0xffff == int.from_bytes(raw[0x54e:0x550], "little"))
    return stage


def verify_monster_completion(log: str, before: dict, played: dict, cold: dict) -> None:
    """Require a genuine earned bronze, not a selected course or shutdown alone.

    Require the owned live completion transaction introduced by #3535,
    not merely a shutdown save that happens to contain the award. A live
    Circuit publication alone is insufficient.
    """
    prefix = "UR_BALDOSA_NATIVE_TOUR "
    markers = [prefix + "play_actions_opened=1",
               prefix + "route_requested=resume rider=0 row=0",
               prefix + "route_settled=resume menu=f6 rider=0 row=0"]
    quits = list(re.finditer(r"(?m)^script f=[0-9]+ quit$", log))
    if (len(quits) != 1 or any(log.count(m) != 1 for m in markers)
            or [log.index(m) for m in markers] != sorted(log.index(m) for m in markers)
            or prefix + "route_rejected=" in log
            or "UR_BALDOSA_NATIVE_RUN CAPTURED=1" in log):
        raise ValueError("Monster did not follow genuine admitted Resume")
    prequit = log[:quits[0].start()]
    for marker in ("monster-active", "monster-result", "monster-post-result"):
        if len(re.findall(r"(?m)^script f=[0-9]+ dump " + marker + r"(?:\s|$)",
                          prequit)) != 1:
            raise ValueError("Missing unique executed Monster boundary: " + marker)
    completion = re.findall(r"(?m)^UR_BALDOSA_LIVE_TOUR_COMPLETION .*$", log)
    if (len(completion) != 1 or completion[0] not in prequit
            or not re.fullmatch(
                r"UR_BALDOSA_LIVE_TOUR_COMPLETION status=committed rider=0 tour=0 host_frame=[1-9][0-9]*",
                completion[0])
            or prequit.index(completion[0]) < prequit.index(" dump monster-active")):
        raise ValueError("Monster did not commit an owned live Tour completion")
    if (len(re.findall(r"(?m)^UR_BALDOSA_LIVE_CIRCUIT_SAVE .*status=committed.*$",
                       prequit)) != 1
            or "UR_BALDOSA_LIVE_CIRCUIT_SAVE status=refused" in log):
        raise ValueError("Monster did not publish a live circuit record")
    if (before["flags"] != [1, 1, 1, 1, 0] or before["medal"] != 0
            or before["continuation"] != "0:0:0:11110"):
        raise ValueError("Monster prerequisites are not four earned qualifications")
    for stage in (before, played, cold):
        if (not stage["raw_typed_match"] or not stage["rank_checksum_valid"]
                or not stage["medal_checksum_valid"]):
            raise ValueError("Monster canonical save, rank or medal checksum invalid")
    for stage in (played, cold):
        if (stage["flags"] != [0] * 5 or stage["medal"] != 1
                or stage["continuation"]
                or any(stage[key] != before[key] for key in
                       ("profile", "rider", "other_medals_sha256",
                        "other_flags_sha256", "other_ranks_sha256"))):
            raise ValueError("Monster did not durably earn bronze and retire continuation")
    if (played["generation"] <= before["generation"]
            or cold["generation"] < played["generation"]
            or cold["live_tour_saves"] or cold["live_circuit_saves"]
            or cold["live_tour_completions"]
            or played["monster_ranks"] != cold["monster_ranks"]
            or not any(0 < time < 60000 and holder == 0
                       and [time, holder] not in before["monster_ranks"]
                       for time, holder in played["monster_ranks"])):
        raise ValueError("Monster did not durably reopen a new ranked lap")


def exercise_monster_attempt(exe: Path, rom: Path, fixture: Path, user: Path,
                             output: Path, *, video: str, timeout: int) -> None:
    profile = user / "saves" / f"profile-{P1}"
    raw_path, typed_path = profile / "save.srm", profile / "host-profile.txt"
    def snapshot(log: str):
        raw = require_regular_file(raw_path, "Monster raw SRAM")
        return raw, monster_snapshot(raw, require_regular_file(typed_path, "Monster typed SRAM"), log)
    initial_records = records_tree(user, P1)
    initial_selector = {p: sha256(user / p) for p in ("host-state-v1.txt", "profiles-v1.txt")}
    before_raw, before = snapshot("")
    script = monster_attempt_script()
    path = output / "monster-snapshots.json"
    receipt = {"before": before, "route_kind": "exploratory_controller_policy",
               "route_sha256": hashlib.sha256(script.encode("ascii")).hexdigest(),
               "source_qualified_monster_input": False}
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    # The script runner writes dumps to a dedicated disposable directory.
    # Even if it fails, retain the small decoded motion trace, not WRAM.
    import os
    dumps = output / "monster-private-dumps"
    dumps.mkdir()
    prior_dump_dir = os.environ.get("SNESRECOMP_DUMP_DIR")
    os.environ["SNESRECOMP_DUMP_DIR"] = str(dumps.resolve())
    try:
        played_log = run_game(exe, rom, user, output / "resume_and_play_monster", "43",
                              script, video, timeout)
    finally:
        if prior_dump_dir is None:
            os.environ.pop("SNESRECOMP_DUMP_DIR", None)
        else:
            os.environ["SNESRECOMP_DUMP_DIR"] = prior_dump_dir
        (output / "monster-motion.json").write_text(
            json.dumps(monster_motion_summary(dumps, rom=rom), indent=2) + "\n", encoding="utf-8")
    played_raw, played = snapshot(played_log)
    receipt.update(played=played, records_before=initial_records,
                   records_played=records_tree(user, P1))
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    verify_named_profile_boot_bytes(played_log, before_raw, profile_id=P1)
    verify_native_save_codec(fixture, user, timeout)
    cold_log = run_game(exe, rom, user, output / "cold_after_monster", "1",
                        "turbo on\nwait 1800\nquit\n", video, timeout)
    _, cold = snapshot(cold_log)
    receipt.update(cold=cold, records_cold=records_tree(user, P1))
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    verify_named_profile_boot_bytes(cold_log, played_raw, profile_id=P1)
    if cold_log.count("UR_BALDOSA_MODERN_ROOT records_opened=1 profile=selected validated=2 unavailable=0") != 1:
        raise ValueError("Cold Monster Records did not reopen both prior runs")
    verify_native_save_codec(fixture, user, timeout)
    verify_monster_completion(played_log, before, played, cold)
    if (receipt["records_played"] != initial_records or
            receipt["records_cold"] != initial_records or
            any(sha256(user / p) != digest for p, digest in initial_selector.items())):
        raise ValueError("Monster changed previous Race Records or profile authority")


def run(exe: Path, rom: Path, fixture: Path, output: Path,
        *, video: str, timeout: int, earned_tour: bool = False,
        tour_actions: bool = False, profile_switch: bool = False,
        second_event: bool = False, third_event: bool = False,
        fourth_event: bool = False, monster_attempt: bool = False) -> dict[str, object]:
    if (tour_actions or profile_switch or second_event or third_event or fourth_event or monster_attempt) and not earned_tour:
        raise ValueError("Tour actions require an actually earned continuation")
    if sum((tour_actions, profile_switch, second_event, third_event, fourth_event, monster_attempt)) > 1:
        raise ValueError("Choose one earned-tour extension per run")
    for candidate in (exe, rom, fixture):
        if not candidate.is_file() or candidate.is_symlink():
            raise ValueError("Missing verified native executable/ROM/codec fixture")
    if sha256(rom) != USA_SHA256:
        raise ValueError("This test requires exact retail USA source ROM")
    output.mkdir(parents=True, exist_ok=False)
    user = output / "Brand New Player With Spaces"
    user.mkdir()

    # Game one: the REAL Modern root creates a named stock rider. The
    # cartridge continues anonymously until it exits. Source result credit
    # is forbidden before the next native process activates the new profile.
    created = run_game(
        exe, rom, user, output / "new_user_creates_first_racer", "4",
        "turbo on\nwait 900\nquit\n", video, timeout)
    verify_creation(created)
    profile = user / "saves" / f"profile-{P1}"
    raw_path = profile / "save.srm"
    typed_path = profile / "host-profile.txt"
    selector_path = user / "host-state-v1.txt"
    catalog_path = user / "profiles-v1.txt"
    seed = require_regular_file(raw_path, "first racer raw SRAM")
    if len(seed) != 8192:
        raise ValueError("First racer did not seed exact 8192-byte SRAM")
    for path in (typed_path, selector_path, catalog_path):
        require_regular_file(path, path.name)
    selectors = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (selector_path, catalog_path)
    }
    verify_native_save_codec(fixture, user, timeout)
    old_anonymous = user / "saves" / "save.srm"
    anonymous_digest = (
        hashlib.sha256(old_anonymous.read_bytes()).hexdigest()
        if old_anonymous.is_file() and not old_anonymous.is_symlink() else None
    )

    snapshots = {}
    def retain_tour_snapshot(stage: str, log: str) -> None:
        if not earned_tour:
            return
        snapshots[stage] = tour_snapshot(
            require_regular_file(raw_path, "tour SRAM"),
            require_regular_file(typed_path, "tour typed state"), log)
        (output / "tour-snapshots.json").write_text(
            json.dumps(snapshots, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    retain_tour_snapshot("seed", created)

    # Game two: fresh native after_config must preflight the existing named
    # profile and load the original 8 KiB snapshot BEFORE a single source
    # guest frame. Drive actual source 1P Race controls past GO to settled
    # results. A script-only entry or a synthetic result cannot pass.
    race = run_game(
        exe, rom, user, output / "fresh_named_player_completes_race", "1",
        earned_tour_script(output) if earned_tour else source_finish_script(),
        video, timeout)
    retain_tour_snapshot("played", race)
    verify_reboot(race)
    verify_boot_sram(race, seed)
    source_result_published(race, profile=P1)
    if earned_tour:
        verify_native_profile_checkpoint(
            fixture, user, P1, earned_tour_shutdown_log(race), timeout)
    else:
        verify_native_profile_checkpoint(fixture, user, P1, race, timeout)
    run_path, run_digest = assert_exact_one_named_run(user, P1)
    saved_after_race = require_regular_file(raw_path, "post-race named SRAM")
    if len(saved_after_race) != 8192:
        raise ValueError("Guest checkpoint truncated new named save")
    if old_anonymous.exists() and (
        old_anonymous.is_symlink() or
        hashlib.sha256(old_anonymous.read_bytes()).hexdigest() != anonymous_digest
    ):
        raise ValueError("Played named event overwrote anonymous SRAM")

    # Game three: the SAME game executable opens Records in a truly new
    # process, with exact source-saved SRAM at boot. Records must display
    # exactly the ONE run earned by the game-two guest and never mint another.
    fresh = run_game(
        exe, rom, user, output / "new_game_reopens_earned_records", "1",
        "turbo on\nwait 1800\nquit\n", video, timeout)
    retain_tour_snapshot("cold", fresh)
    verify_named_profile_boot_bytes(fresh, saved_after_race, profile_id=P1)
    native_records_reopened(fresh, profile=P1)
    verify_native_profile_checkpoint(fixture, user, P1, fresh, timeout)
    newest_path, newest_digest = assert_exact_one_named_run(user, P1)
    if newest_path != run_path or newest_digest != run_digest:
        raise ValueError("Fresh-game Records mutated, replaced or duplicated run")
    for path in (selector_path, catalog_path):
        if (path.is_symlink() or
                hashlib.sha256(require_regular_file(path, path.name)).hexdigest() !=
                selectors[path.name]):
            raise ValueError("Played race or Records mutated selected profile authority")
    if not typed_path.is_file() or typed_path.is_symlink():
        raise ValueError("Native typed save no longer has canonical owner")
    if old_anonymous.exists() and (
        old_anonymous.is_symlink() or
        hashlib.sha256(old_anonymous.read_bytes()).hexdigest() != anonymous_digest
    ):
        raise ValueError("Fresh-game Records overwrote anonymous SRAM")
    if earned_tour:
        verify_earned_tour(snapshots["seed"], snapshots["played"], snapshots["cold"])
    if tour_actions:
        # Reuse the same genuine profile, never seed or edit its save. Each
        # action boots in a separate process from the preceding durable bytes.
        previous = "cold"
        for action, mode in (("decline", "45"), ("interrupt", "46"),
                             ("interrupt_restart", "47"), ("resume", "43"), ("restart", "44")):
            before = require_regular_file(raw_path, "prior earned SRAM")
            log = run_game(exe, rom, user, output / action, mode,
                           "turbo on\nwait 4800\nquit\n", video, timeout)
            retain_tour_snapshot(action, log)
            verify_named_profile_boot_bytes(log, before, profile_id=P1)
            verify_tour_action(log, action, snapshots[previous], snapshots[action])
            verify_native_save_codec(fixture, user, timeout)
            previous = action
        before = require_regular_file(raw_path, "retired SRAM")
        reopened = run_game(exe, rom, user, output / "cold_after_restart", "1",
                            "turbo on\nwait 1800\nquit\n", video, timeout)
        retain_tour_snapshot("cold_after_restart", reopened)
        verify_named_profile_boot_bytes(reopened, before, profile_id=P1)
        native_records_reopened(reopened, profile=P1)
        verify_native_save_codec(fixture, user, timeout)
        final = snapshots["cold_after_restart"]
        if (final["flags"] != [0] * 5 or final["continuation"]
                or not final["raw_typed_match"] or final["profile"] != P1
                or final["medal_table_sha256"] != snapshots["restart"]["medal_table_sha256"]
                or final["other_flags_sha256"] != snapshots["restart"]["other_flags_sha256"]
                or "UR_BALDOSA_NATIVE_TOUR play_actions_opened=1" in reopened):
            raise ValueError("Cold restart resurrected retired continuation")
        if assert_exact_one_named_run(user, P1) != (run_path, run_digest):
            raise ValueError("Tour action mutated earned Records")
        for path in (selector_path, catalog_path):
            if hashlib.sha256(require_regular_file(path, path.name)).hexdigest() != selectors[path.name]:
                raise ValueError("Tour action changed selected profile authority")
        if old_anonymous.exists() and (
                old_anonymous.is_symlink() or sha256(old_anonymous) != anonymous_digest):
            raise ValueError("Tour action overwrote anonymous SRAM")
    if profile_switch:
        exercise_profile_switch(exe, rom, fixture, user, output,
                                video=video, timeout=timeout)
        if old_anonymous.exists() and (
                old_anonymous.is_symlink() or sha256(old_anonymous) != anonymous_digest):
            raise ValueError("Profile switch overwrote anonymous SRAM")
    if second_event or third_event or fourth_event or monster_attempt:
        exercise_second_event(exe, rom, fixture, user, output, video=video, timeout=timeout)
        if old_anonymous.exists() and (old_anonymous.is_symlink() or sha256(old_anonymous) != anonymous_digest):
            raise ValueError("Zoo overwrote anonymous SRAM")
    if third_event or fourth_event or monster_attempt:
        exercise_third_event(exe, rom, fixture, user, output, video=video, timeout=timeout)
        if old_anonymous.exists() and (old_anonymous.is_symlink() or sha256(old_anonymous) != anonymous_digest):
            raise ValueError("Bowl overwrote anonymous SRAM")
    if fourth_event or monster_attempt:
        exercise_fourth_event(exe, rom, fixture, user, output, video=video, timeout=timeout)
        if old_anonymous.exists() and (old_anonymous.is_symlink() or sha256(old_anonymous) != anonymous_digest):
            raise ValueError("Switcher overwrote anonymous SRAM")
    if monster_attempt:
        exercise_monster_attempt(exe, rom, fixture, user, output, video=video, timeout=timeout)
        if old_anonymous.exists() and (old_anonymous.is_symlink() or sha256(old_anonymous) != anonymous_digest):
            raise ValueError("Monster overwrote anonymous SRAM")
    return {
        "native_monster_earned_bronze_and_cold_retirement_verified": monster_attempt,
        "native_monster_live_medal_retirement_verified": False,
        "native_fourth_event_earned_and_cold_reopened": fourth_event or monster_attempt,
        "native_third_event_earned_and_cold_reopened": third_event or fourth_event or monster_attempt,
        "native_second_event_earned_and_cold_reopened": second_event or third_event or fourth_event or monster_attempt,
        "scope": "actual-native-windows-first-racer-to-earned-one-player-records",
        "native_earned_tour_cross_profile_switch_verified": profile_switch,
        "genuine_tour_qualification_and_cold_continuation_verified": earned_tour,
        "native_play_resume_restart_and_cancellation_verified": tour_actions,
        "native_confirmed_restart_interruption_verified": tour_actions,
        "first_game_created_first_named_racer": True,
        "second_game_loaded_named_sram_and_finished_real_source_race": True,
        "one_canonical_run_sha256": run_digest,
        "third_game_reopened_exact_earned_run_read_only": True,
        "active_selector_and_catalog_preserved": True,
        "anonymous_sram_preserved": True,
        "physical_gamepad_verified": False,
        "strict_original_native_event_pass": False,
        "release_gate_credit": 0,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("exe", "rom", "fixture", "out"):
        ap.add_argument("--" + name, type=Path, required=True)
    ap.add_argument("--video", default="windows")
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--earned-tour", action="store_true")
    ap.add_argument("--tour-actions", action="store_true")
    ap.add_argument("--profile-switch", action="store_true")
    ap.add_argument("--second-event", action="store_true")
    ap.add_argument("--third-event", action="store_true")
    ap.add_argument("--fourth-event", action="store_true")
    ap.add_argument("--monster-attempt", action="store_true")
    args = ap.parse_args()
    args_list = [getattr(args, key).resolve()
                 for key in ("exe", "rom", "fixture", "out")]
    result = run(*args_list, video=args.video, timeout=args.timeout,
                 earned_tour=args.earned_tour, tour_actions=args.tour_actions,
                 profile_switch=args.profile_switch, second_event=args.second_event,
                 third_event=args.third_event, fourth_event=args.fourth_event,
                 monster_attempt=args.monster_attempt)
    (args_list[-1] / "report.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("PASS: empty native first-user root -> named rider -> real played "
          "1P finish -> canonical .urrun -> third game Records readback; "
          "no original/native parity or physical-pad release credit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
