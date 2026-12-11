#!/usr/bin/env python3
"""Cold Records compatibility of an independently retained, genuinely earned pair.

Only the older disposable CI pair is migrated; no ROM, career, or selector
is transferred. The newer packaged guest creates its own named profiles.
This is archive compatibility, not a newly scored guest race or gate credit.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import zipfile

from assemble_baldosa_windows_candidate import EXE, PREFIX
from baldosa_native_first_racer_probe import (
    run_game, verify_creation, verify_boot_sram, verify_native_save_codec,
)
from baldosa_native_second_racer_probe import require_p2_creation
from baldosa_native_existing_p1_ui_probe import require_switch
from baldosa_native_2p_records_probe import source_paired_records_reopened
from baldosa_windows_native_pause_route import USA_SHA256
from run_baldosa_packaged_j20 import (
    digest, snapshot, immutable, records, paired_records_freeze, read_checkpoint,
)

OLD_SOURCE = "223a25cbbb65ce9949fd406f3e660546591ec955"
OLD_RUN = 48581994077
OLD_ARTIFACT = 16423009846
RUN = "multiplayer-runs/run-0001796917631256-0000.urrun"
EXPECTED = {
    RUN: {"bytes": 433, "sha256": "d54ade82fdeb213db2c48bd7e4338c5bcae0f2af981fd70c27a467366acbc487"},
    RUN + ".urmatch": {"bytes": 241, "sha256": "d16eb5d8ce868c8df6ef59169cd5b83ff5b1ed93235c4ad58624de30f8050749"},
}
QUIET = "turbo on\nwait 900\nquit\n"
VIEW = "turbo on\nwait 1800\nquit\n"


def load_pair(root: Path) -> dict[str, bytes]:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if (manifest["schema"] != "baldosa-native-pre-records-pair-v1" or
            manifest["stage"] != "after-real-play-before-first-records-viewer" or
            manifest["source_profiles"] != ["mike", "martin"] or
            manifest["includes_rom"] is not False or
            manifest["includes_executable"] is not False or
            manifest["members"] != EXPECTED):
        raise ValueError("Wrong retained source-earned pair manifest")
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    if actual != set(EXPECTED) | {"manifest.json"} or any(p.is_symlink() for p in root.rglob("*")):
        raise ValueError("Unexpected source artifact members")
    result = {}
    for rel, expected in EXPECTED.items():
        data = (root / rel).read_bytes()
        if len(data) != expected["bytes"] or digest(data) != expected["sha256"]:
            raise ValueError("Retained source pair hash mismatch")
        result[rel] = data
    return result


def import_pair(user: Path, pair: dict[str, bytes]) -> None:
    before = snapshot(user)
    for rel, data in pair.items():
        dest = user / rel
        dest.parent.mkdir(exist_ok=True)
        with dest.open("xb") as f:
            f.write(data)
    after = snapshot(user)
    if after != {**before, **{rel: digest(data) for rel, data in pair.items()}}:
        raise ValueError("Import modified prior canonical state")


def check_view(log: str, profile: str) -> None:
    records(log, 0)
    paired_records_freeze(log)
    expected = {"mike": "LAST 01 LOSS 00:27.61", "martin": "LAST 01 WIN 00:27.57"}
    if profile in expected:
        source_paired_records_reopened(log, selected_profile=profile)
        details = re.findall(r"(?m)^UR_BALDOSA_MODERN_ROOT records_last_2p=([^\r\n]+) source=historical_paired_archive\r?$", log)
        if details != [expected[profile]]:
            raise ValueError("Migrated source result changed: " + repr(details))
    elif profile == "andrew":
        if (log.count("UR_BALDOSA_MODERN_ROOT matches_readonly=1 paired=1 unavailable=0 selected=0") != 1 or
                "records_last_2p=" in log or "UR_BALDOSA_NATIVE_MATCH CAPTURED=1" in log or
                log.count("UR_BALDOSA_MODERN_ROOT records_page=2p") != 1):
            raise ValueError("Foreign archive granted unrelated profile authority")
    else:
        raise ValueError("Unknown test profile")


def run(args) -> None:
    pair = load_pair(args.old_pair)
    binding = json.loads(args.binding.read_text(encoding="utf-8"))
    if (binding["source_revision"] != os.environ["GITHUB_SHA"] or
            binding["source_revision"] == OLD_SOURCE or
            binding["zip_sha256"] != digest(args.zip.read_bytes()) or
            digest(args.rom.read_bytes()) != USA_SHA256 or not args.fixture.is_file()):
        raise ValueError("Source/package/ROM binding mismatch")
    args.out.mkdir(parents=True, exist_ok=False)
    evidence = args.out / "evidence"
    evidence.mkdir()
    exe = args.out / EXE
    with zipfile.ZipFile(args.zip) as z:
        image = z.read(PREFIX + EXE)
    if digest(image) != binding["journey_and_packaged_executable_sha256"]:
        raise ValueError("Packaged PE binding mismatch")
    exe.write_bytes(image)
    report = {"scope": "cross-source earned paired archive cold Records",
              "old_source": OLD_SOURCE, "old_run": OLD_RUN, "old_artifact": OLD_ARTIFACT,
              "old_pair": EXPECTED, "new_source": binding["source_revision"],
              "new_zip_sha256": binding["zip_sha256"], "new_exe_sha256": digest(image),
              "actions": [], "physical": False, "new_race_scored": False, "release_gate_credit": 0}
    def save():
        (evidence / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    def play(user, name, mode, route=QUIET, preset=0):
        work = args.out / name
        try:
            return run_game(exe, args.rom, user, work, mode, route, "windows", 180, preset=preset)
        finally:
            path = work / "log.txt"
            if path.is_file():
                data = path.read_bytes()
                (evidence / (name + ".log")).write_bytes(data)
                report["actions"].append({"action": name, "log_sha256": digest(data)})
                save()
    def view(user, profile):
        before = snapshot(user)
        boot = read_checkpoint(user, profile)
        verify_native_save_codec(args.fixture, user, 180, profile=profile)
        log = play(user, "cold-" + profile, "1", VIEW)
        verify_boot_sram(log, boot, profile=profile)
        check_view(log, profile)
        verify_native_save_codec(args.fixture, user, 180, profile=profile)
        after = snapshot(user)
        if immutable(before, profile) != immutable(after, profile) or before.get("host-state-v1.txt") != after.get("host-state-v1.txt") or set(before) != set(after):
            raise ValueError("Cold migrated view altered immutable state")
        report["actions"][-1].update({"before": before, "after": after, "verified": True})
        save()
    save()
    user = args.out / "New Mike Martin root"
    user.mkdir()
    verify_creation(play(user, "create-mike", "4"))
    require_p2_creation(play(user, "create-martin", "5", preset=2), preset=2)
    for profile, rider in (("mike", 0), ("martin", 2)):
        if read_checkpoint(user, profile)[0x0748] != rider:
            raise ValueError("Wrong new named profile")
        verify_native_save_codec(args.fixture, user, 180, profile=profile)
    import_pair(user, pair)
    view(user, "mike")
    before = snapshot(user)
    boot = read_checkpoint(user, "mike")
    log = play(user, "switch-martin", "7")
    verify_boot_sram(log, boot, profile="mike")
    require_switch(log, "mike", "martin")
    after = snapshot(user)
    if immutable(before, "mike") != immutable(after, "mike") or before["host-state-v1.txt"] == after["host-state-v1.txt"]:
        raise ValueError("Selection mutated inactive career or source pair")
    report["actions"][-1].update({"before": before, "after": after, "verified": True})
    save()
    view(user, "martin")
    foreign = args.out / "New unrelated Andrew root"
    foreign.mkdir()
    verify_creation(play(foreign, "create-andrew", "4", preset=1), preset=1)
    verify_native_save_codec(args.fixture, foreign, 180, profile="andrew")
    import_pair(foreign, pair)
    view(foreign, "andrew")
    for root in (user, foreign):
        if {k: v for k, v in snapshot(root).items() if k.startswith("multiplayer-runs/")} != {k: v["sha256"] for k, v in EXPECTED.items()}:
            raise ValueError("Migrated archive no longer byte-identical")
    report["passed"] = True
    save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("zip", "binding", "rom", "fixture", "old-pair", "out"):
        parser.add_argument("--" + key, required=True, type=lambda p: Path(p).resolve())
    run(parser.parse_args())
