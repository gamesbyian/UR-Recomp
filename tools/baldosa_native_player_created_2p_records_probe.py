#!/usr/bin/env python3
"""Real Win32 new-user P1+P2 creation, earned guest match and both Records.

The two player profiles MUST come from actual native Modern root SDL events.
The fixture may read canonical codecs or select an EXISTING next-boot
profile, but must never create a profile, result, or archival pair here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

from baldosa_native_first_racer_probe import (
    run_game, verify_creation, verify_boot_sram, verify_native_save_codec,
)
from baldosa_native_second_racer_probe import require_p2_creation
from baldosa_native_existing_p1_ui_probe import require_switch
from baldosa_native_ci_paired_evidence_export import (
    EVIDENCE_FOLDER, PRE_RECORDS_FOLDER,
    export_ci_created_pair, export_ci_pre_records_pair,
)
from baldosa_native_2p_records_probe import (
    source_match_script, run_guest,
    source_match_published, source_paired_records_reopened,
)
from baldosa_windows_native_pause_route import (
    USA_SHA256, sha256,
    verify_native_modern_root_log, native_modern_race_entry_script,
)

P1 = "mike"
P2 = "martin"


def source_martin_match_script() -> str:
    """The EXACT existing original stock 2P route, picker and scored drive.

    P2 must have been selected via the real Modern stock-racer modal to
    canonical Martin index 2, which the unchanged original picker chooses.
    No guessed script modifications or guest memory writes are permitted.
    """
    return source_match_script()

def source_named_vs_quit_script() -> str:
    """Adapt the existing original VS challenger/QUIT route after Modern GO.

    The original emulator fixture tests/input/vs-challenger-route.input
    drives P1 alone (180 right, then alternating 24-frame right+B/right).
    Its branch_input(..., 4) in tools/probe_vs_challenger.py reaches MAIN
    via P2 selecting QUIT on the real track-choice menu.  Relative timing
    and menu barriers here still require native execution; no guest writes.
    """
    base = native_modern_race_entry_script(2)
    if not base.endswith("dump go\nquit\n"):
        raise ValueError("Existing stock route changed")
    steps = [
        "turbo off", "press right 180",  # genuine live Back denial
        "turbo on",
        # Exact native trace: drive starts at 2534, race exits at 4781,
        # F9 first appears at 4820. The pinned script host inserts one
        # neutral frame per press, so 45 pairs consume 2250 frames.
        # Stop at 4784, before the result: the old 51 pairs pressed B
        # through F9/D3 into 3F and then waited for an already-passed F9.
        *[step for _ in range(45)
          for step in ("press right+b 24", "press right 24")],
        "until 009F == F9 600", "wait 120", "press a 2",
        "until 009F == D3 600", "wait 120", "press a 2",
        "until 009F == 3F 600", "wait 120",
        "press p2:right 2", "wait 60", "press p2:a 2",
        "until 009F == 5A 600", "wait 120",
        *[step for _ in range(4)
          for step in ("press p2:down 2", "wait 28")],
        "turbo off", "press p2:a 2",
        "wait 300", "dump after-stock-quit", "quit",
    ]
    return base[:-len("quit\n")] + "\n".join(steps) + "\n"


def verify_named_vs_join(log: str) -> None:
    prefix = "UR_BALDOSA_MODERN_ROOT "
    stages = [
        prefix + "join_opened=1 players=2",
        prefix + "join_confirmed seat=1",
        prefix + "join_closed=1",
        "UR_BALDOSA_NAMED_VS cancelled=1",
        prefix + "join_opened=1 players=2",
        "UR_BALDOSA_NAMED_VS reopened_match=1 fresh_seats=1",
        prefix + "join_confirmed seat=1",
        "UR_BALDOSA_NAMED_VS distinct_seats=1 p1_only=1",
        prefix + "join_confirmed seat=2",
        prefix + "stock_requested players=2",
        prefix + "vs_requested=1",
        prefix + "stock_entered players=2 menu=3e",
        "UR_BALDOSA_NAMED_VS live_back_pressed=1",
        "UR_BALDOSA_NAMED_VS live_back_dispatched=1 reopened=0",
        "UR_BALDOSA_NAMED_VS live_back_released=1",
        "UR_BALDOSA_NAMED_VS live_back_denied=1 still_vs=1",
        "UR_BALDOSA_NAMED_VS stock_main_settled=1 authority_revoked=1",
        prefix + "reopened=1 menu=d7 guest_writes=0",
        prefix + "reopened_painted=1 renderer=shared",
        prefix + "join_opened=1 players=2",
        "UR_BALDOSA_NAMED_VS fresh_join_after_stock_quit=1",
        prefix + "join_closed=1",
        "UR_BALDOSA_NAMED_VS fresh_join_closed=1",
    ]
    relevant = ("join_opened", "join_confirmed", "join_closed",
                "stock_requested", "stock_entered", "vs_requested",
                "reopened=", "reopened_painted=")
    observed = [line for line in log.splitlines()
                if line.startswith("UR_BALDOSA_NAMED_VS ") or
                line.startswith(tuple(prefix + name for name in relevant))]
    if observed != stages or any(token in log for token in (
            prefix + "stock_rejected=", prefix + "join_rejected",
            prefix + "unbound_2p_",
            "UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed=",
            "UR_BALDOSA_NATIVE_MATCH CAPTURED=1")):
        trace = [line for line in log.splitlines()
                 if line.startswith("UR_BALDOSA_VS_BACK_TRACE ")]
        raise ValueError(
            f"Named VS join cancelled, substituted or out of order: {observed}; "
            f"source trace: {trace[-24:]}")


def exact_pair_digest(archive: Path) -> dict[str, str]:
    if archive.is_symlink() or not archive.is_dir():
        raise ValueError("Canonical source-backed 2P archive absent")
    entries = sorted(archive.iterdir())
    runs = [p for p in entries if p.name.endswith(".urrun")]
    if (len(entries) != 2 or len(runs) != 1 or
            {p.name for p in entries} !=
            {runs[0].name, runs[0].name + ".urmatch"} or
            any(p.is_symlink() or not p.is_file() or p.stat().st_size == 0
                for p in entries)):
        raise ValueError("Expected exactly one published .urrun/.urmatch pair")
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in entries}


def profile_sram(user: Path, name: str) -> bytes:
    if name not in (P1, P2):
        raise ValueError("Unexpected stock racer")
    file = user / "saves" / ("profile-" + name) / "save.srm"
    if file.is_symlink() or not file.is_file():
        raise ValueError("Missing separately created profile SRAM: " + name)
    data = file.read_bytes()
    if len(data) != 8192 or data[0x0748] != (0 if name == P1 else 2):
        raise ValueError("Incorrect guest racer byte / length: " + name)
    return data


def require_native_profile_gamepad(log: str, *, mode: str) -> None:
    """Require genuine P1 root button-handler edges for BOTH create stages.

    Strict test-observer logs are never result authority; creation, catalog,
    typed/raw 8KiB SRAM and authentic guest source observations are checked
    independently elsewhere in the same integration journey.
    """
    expected = {
        "8": [("8", "X"), ("8", "A")],
        "9": [("9", "X"), ("9", "DPAD_DOWN"), ("9", "A")],
    }
    if mode not in expected:
        raise ValueError("Unsupported real-handler creation test mode")
    observed = re.findall(
        r"(?m)^UR_BALDOSA_MODERN_ROOT "
        r"synthetic_profile_gamepad mode=(\d+) button=([A-Z_]+)\r?$",
        log)
    if observed != expected[mode] or (
            log.count("UR_BALDOSA_MODERN_ROOT synthetic_profile_gamepad ")
            != len(expected[mode])):
        raise ValueError("Missing, reordered, foreign or duplicate native P1 gamepad create edges")


def anonymous_bootstrap_sram(user: Path) -> bytes | None:
    """Observe the legacy anonymous save from process 1, never authorize it.

    The unprofiled guest may checkpoint an 8KiB default SRAM on its first
    exit, even after the user created a NEW profile for NEXT process. This
    is historical fallback data, never a source of named racer authority.
    Every subsequent named game must leave these exact bytes unchanged.
    """
    file = user / "saves" / "save.srm"
    if file.is_symlink():
        raise ValueError("Anonymous stock SRAM redirected by a symlink")
    if not file.exists():
        return None
    if not file.is_file():
        raise ValueError("Anonymous stock save replaced with non-file")
    raw = file.read_bytes()
    if len(raw) != 8192:
        raise ValueError("Anonymous bootstrap SRAM is not 8192 bytes")
    return raw


def require_legacy_untouched(user: Path, initial: bytes | None) -> None:
    if anonymous_bootstrap_sram(user) != initial:
        raise ValueError(
            "Named game wrote or created shared anonymous SRAM after bootstrap")


def run(exe: Path, rom: Path, fixture: Path, out: Path,
        *, timeout: int, video: str) -> dict[str, object]:
    for file in (exe, rom, fixture):
        if file.is_symlink() or not file.is_file():
            raise ValueError("Source ROM or exact native executable unavailable")
    if sha256(rom) != USA_SHA256:
        raise ValueError("Source must be the exact retail USA ROM")
    out.mkdir(parents=True, exist_ok=False)
    user = out / "New Player-Created Named Racers"
    user.mkdir()

    # Game 1: an anonymous user explicitly creates Mike P1 via X/A.
    first = run_game(exe, rom, user, out / "first_P1_mike", "8",
                     "turbo on\nwait 900\nquit\n", video, timeout)
    verify_creation(first, preset=0)
    require_native_profile_gamepad(first, mode="8")
    # Anonymous first-boot source guest may have written its fallback SRAM.
    # Preserve that exact image, but never let named games change or use it.
    legacy_bootstrap = anonymous_bootstrap_sram(user)
    verify_native_save_codec(fixture, user, timeout, profile=P1)
    catalog = user / "profiles-v1.txt"
    selector = user / "host-state-v1.txt"
    before_selector = selector.read_bytes()
    # This first-game image may receive a legitimate native checkpoint
    # when game 2 boots P1 to create P2. Compare the LAST committed image.

    # Game 2: named P1 explicitly creates Martin P2 via the SAME native root.
    second = run_game(exe, rom, user, out / "named_P1_adds_P2", "9",
                      "turbo on\nwait 900\nquit\n", video, timeout,
                      preset=2)
    require_p2_creation(second, preset=2)
    require_native_profile_gamepad(second, mode="9")
    require_legacy_untouched(user, legacy_bootstrap)
    if selector.read_bytes() != before_selector:
        raise ValueError("P2 publication illegally switched active P1")
    original_p2 = profile_sram(user, P2)
    verify_native_save_codec(fixture, user, timeout, profile=P1)
    verify_native_save_codec(fixture, user, timeout, profile=P2)
    # Native game 2 writes Mike's own post-boot checkpoint at exit.
    # Exact guest BOOT_SRAM must match THIS pre-game-3 canonical image,
    # not game 1's obsolete snapshot. Verify full typed/raw identity first.
    original_p1 = profile_sram(user, P1)
    before_catalog = catalog.read_bytes()

    # Use an isolated copy of the real UI-created profiles to check named
    # VS without changing the established source-backed ordinary Match test.
    vs_user = out / "Named VS User Data"
    shutil.copytree(user, vs_user)
    vs_script = source_named_vs_quit_script()
    vs_log = run_guest(exe, rom, out / "named_vs_cancel_reopen", vs_user,
                       script=vs_script, smoke="55", timeout=timeout, video=video)
    verify_boot_sram(vs_log, original_p1, profile=P1)
    verify_named_vs_join(vs_log)
    require_legacy_untouched(vs_user, legacy_bootstrap)
    if ((vs_user / catalog.name).read_bytes() != before_catalog or
            (vs_user / selector.name).read_bytes() != before_selector or
            profile_sram(vs_user, P2) != original_p2):
        raise ValueError("Named VS changed profile authority or opponent SRAM")
    archive = vs_user / "multiplayer-runs"
    if archive.exists() and any(archive.iterdir()):
        raise ValueError("Named VS incorrectly published ordinary Match history")
    verify_native_save_codec(fixture, vs_user, timeout, profile=P1)
    verify_native_save_codec(fixture, vs_user, timeout, profile=P2)

    # Game 3: genuine separately confirmed root seats, real stock source
    # menus and a settled 2P Race, not a synthetic GO/result or seeded data.
    played = run_guest(
        exe, rom, out / "played_native_2p", user,
        script=source_martin_match_script(), smoke="3",
        timeout=timeout, video=video)
    verify_boot_sram(played, original_p1, profile=P1)
    require_legacy_untouched(user, legacy_bootstrap)
    verify_native_modern_root_log(played, 2)
    source_result = source_match_published(
        played, p1_profile=P1, p2_profile=P2, p1_rider=0, p2_rider=2)
    if catalog.read_bytes() != before_catalog or selector.read_bytes() != before_selector:
        raise ValueError("Played game changed verified profile authority")
    if profile_sram(user, P2) != original_p2:
        raise ValueError("P1 guest leaked into independently initialized P2 SRAM")
    verify_native_save_codec(fixture, user, timeout, profile=P1)
    verify_native_save_codec(fixture, user, timeout, profile=P2)
    paired = exact_pair_digest(user / "multiplayer-runs")
    # Preserve the real original-played pair before any Records process.
    # The post-view exporter runs after both separately authenticated viewers.
    before_records = export_ci_pre_records_pair(user, out)
    before_pair = {
        name.rsplit("/", 1)[-1]: detail["sha256"]
        for name, detail in before_records["members"].items()
    }
    if before_pair != paired:
        raise ValueError("Pre-Records CI bytes differ from source-published pair")

    # Game 4: P1 views the source-earned pair in an independent fresh
    # game process without publishing, mutating or duplicating that pair.
    next_mike_bytes = profile_sram(user, P1)
    mike_view = run_guest(
        exe, rom, out / "fresh_mike_records", user,
        script="turbo on\nwait 1800\nquit\n", smoke="1",
        timeout=timeout, video=video)
    verify_boot_sram(mike_view, next_mike_bytes, profile=P1)
    source_paired_records_reopened(mike_view, selected_profile=P1)
    require_legacy_untouched(user, legacy_bootstrap)
    if exact_pair_digest(user / "multiplayer-runs") != paired:
        raise ValueError("P1 viewing Records mutated the committed match")
    verify_native_save_codec(fixture, user, timeout, profile=P1)
    verify_native_save_codec(fixture, user, timeout, profile=P2)

    # Game 5: actual native controller root X/A chooses the already-created
    # Martin P1 identity. This goes through production selector/CAS and the
    # same sticky guest-safety barrier as standalone native #1513. The
    # fixture does NOT create a player, select a profile or seed Records.
    old_selector = selector.read_bytes()
    old_catalog = catalog.read_bytes()
    old_p1 = profile_sram(user, P1)
    old_p2 = profile_sram(user, P2)
    ui_switch = run_game(
        exe, rom, user, out / "mike_ui_selects_martin", "7",
        "turbo on\nwait 900\nquit\n", video, timeout)
    verify_boot_sram(ui_switch, old_p1, profile=P1)
    require_switch(ui_switch, P1, P2)
    require_legacy_untouched(user, legacy_bootstrap)
    if (ui_switch.count("UR_BALDOSA_MODERN_ROOT synthetic_p1_switch_gamepad=")
            != 4):
        raise ValueError("P1 X/A/B/A controller-dispatch sequence not executed")
    if selector.read_bytes() == old_selector:
        raise ValueError("Controller X/A failed to change next-boot P1 selector")
    if (catalog.read_bytes() != old_catalog or
            profile_sram(user, P2) != old_p2 or
            exact_pair_digest(user / "multiplayer-runs") != paired):
        raise ValueError("Real UI profile selection mutated match or other P2")
    verify_native_save_codec(fixture, user, timeout, profile=P1)
    verify_native_save_codec(fixture, user, timeout, profile=P2)
    # P1's real game may checkpoint its own SRAM during shutdown even if it
    # never enters the guest race; all later checks use the last canonical
    # verified bytes instead of a prior-process stale snapshot.
    after_ui_p1 = profile_sram(user, P1)

    # Game 6: native guest *boots* Martin's own bytes and its Records
    # includes the same one original-played match as Mike's did.
    martin_view = run_guest(
        exe, rom, out / "fresh_martin_records", user,
        script="turbo on\nwait 1800\nquit\n", smoke="1",
        timeout=timeout, video=video)
    verify_boot_sram(martin_view, old_p2, profile=P2)
    source_paired_records_reopened(martin_view, selected_profile=P2)
    require_legacy_untouched(user, legacy_bootstrap)
    if (exact_pair_digest(user / "multiplayer-runs") != paired or
            catalog.read_bytes() != old_catalog or
            profile_sram(user, P1) != after_ui_p1):
        raise ValueError("P2 viewing Records mutated the match or Mike")
    verify_native_save_codec(fixture, user, timeout, profile=P1)
    verify_native_save_codec(fixture, user, timeout, profile=P2)
    require_legacy_untouched(user, legacy_bootstrap)

    # Export only whitelisted bytes generated by THIS disposable Windows
    # user root, after both native Records viewers and all codec checks pass.
    # An independent QA consumer can now validate original committed
    # .urrun/.urmatch bytes and typed/raw profile state, not just logs.
    ci_evidence = export_ci_created_pair(user, out)
    actual_pair = {
        name.rsplit("/", 1)[-1]: detail["sha256"]
        for name, detail in ci_evidence["members"].items()
        if name.startswith("multiplayer-runs/")
    }
    if actual_pair != paired:
        raise ValueError("Exported real CI match bytes do not match played pair")
    for name in paired:
        relative = Path("multiplayer-runs") / name
        first = (out / PRE_RECORDS_FOLDER / relative).read_bytes()
        last = (out / EVIDENCE_FOLDER / relative).read_bytes()
        if first != last:
            raise ValueError("Records processes changed archived source pair bytes")

    return {
        "scope": "two-native-ui-created-players-played-source-2p-and-both-ui-selected-records",
        "actual_frontend_created_profiles": [P1, P2],
        "named_vs_cancel_reopen_distinct_sdl_seats": True,
        "named_vs_live_back_denied": True,
        "named_vs_stock_quit_reentry_fresh_join": True,
        "p1_p2_created_through_native_gamepad_handler": True,
        "observed_stock_riders": [0, 2],
        "observed_source_guest_result": source_result,
        "canonical_one_pair_sha256": paired,
        "exact_ci_owned_raw_pair_and_profile_bytes": ci_evidence,
        "anonymous_first_boot_sram_present": legacy_bootstrap is not None,
        "anonymous_bootstrap_bytes_unchanged_by_all_named_games": True,
        "fresh_native_records_for_each": True,
        "p2_existing_profile_select_via_fixture_not_player_UI": False,
        "native_existing_p1_profile_selector_UI_proved": True,
        "physical_pad_hardware_accepted": False,
        "original_native_strict_event_accepted": False,
        "release_gate_credit": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("exe", "rom", "fixture", "out"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--video", default="windows")
    parser.add_argument("--timeout", type=int, default=220)
    args = parser.parse_args()
    paths = [getattr(args, arg).resolve()
             for arg in ("exe", "rom", "fixture", "out")]
    report = run(*paths, timeout=args.timeout, video=args.video)
    (paths[-1] / "report.json").write_text(
        json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print("PASS: native-created Mike/Martin -> played original 2P source match "
          "-> exactly one paired record -> both fresh native Records views. "
          "No independent original parity or physical pad claim.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
