#!/usr/bin/env python3
"""Adversarial native two-SDL-pad source GO and earned 2P result admission.

All fixtures are synthetic verifier controls, not a substitute for the
actual Windows AOT executable and its retained source-scored guest log.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from run_baldosa_keyboard_pad_join_acceptance import (
    verify_controller_only_two_pad_race,
    retain_two_pad_ci_pair,
    verify_cold_tournament_pages,
    verify_completed_tournament,
    verify_tournament_freeze,
    verify_tournament_p2_modal_input,
    verify_tournament_p2_hotplug,
    verify_live_lease_busy,
    verify_j08_denied,
    verify_j08_records,
    verify_c14_cut,
    C14_CUT,
    C15_CUT,
    verify_c15_cut,
    STAGE_CUT,
    verify_stage_cut,
)
# Self-contained source fixtures: unittest discovery does not require
# tests/ to be an importable package on every runner.
HOST = [
    "[Gamepad] UR_CONTROLLER_SEAT assign instance=101 seat=0 reason=added",
    "[Gamepad] UR_CONTROLLER_SEAT assign instance=202 seat=1 reason=added",
]
STAGES = [
    "UR_BALDOSA_MODERN_TITLE painted=1 raster=342x224 host=modern",
    "UR_BALDOSA_MODERN_TITLE entered_root=1 frame=75 input_owned=1",
    "UR_BALDOSA_MODERN_ROOT painted=1 destinations=5 renderer=shared",
    "UR_BALDOSA_MODERN_ROOT selected=1",
    "UR_BALDOSA_MODERN_ROOT practice_opened=1 available=3 course=0 source_menu_required=1",
    "UR_BALDOSA_MODERN_DESTINATION stage=practice-picker raster=342x224 root=11,10,320,204 source=modern_product_view",
    "UR_BALDOSA_MODERN_ROOT practice_closed=1",
    "UR_BALDOSA_MODERN_ROOT selected=2",
    "UR_BALDOSA_MODERN_ROOT join_opened=1 players=2",
    "UR_BALDOSA_MODERN_DESTINATION stage=multiplayer-join raster=342x224 root=11,10,320,204 source=modern_product_view",
    "UR_BALDOSA_MODERN_ROOT join_confirmed seat=1",
    "UR_BALDOSA_MODERN_ROOT join_confirmed seat=2",
    "UR_BALDOSA_MODERN_ROOT stock_requested players=2",
    "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d",
]


SOURCE = [
    "UR_BALDOSA_NATIVE_PROFILE APPLIED profile=mike source=real_guest",
    *STAGES,
    "UR_BALDOSA_MODERN_TWO_PAD_RACE source_stock_setup=1 menu=3d phase=f60c",
    "UR_BALDOSA_MODERN_TWO_PAD_RACE source_p2_picker=right seat=2",
    "UR_BALDOSA_MODERN_TWO_PAD_RACE source_start_pulses=5 seats=1,2",
    "UR_BALDOSA_MODERN_TWO_PAD_RACE source_go=1 phase=8610 ticker=1",
    "UR_BALDOSA_MODERN_TWO_PAD_RACE source_input_completed=1 frames=3190",
    "UR_BALDOSA_NATIVE_MATCH CAPTURED=1 profile1=mike profile2=andrew course=course:01 source=guest",
    "UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-2p race_host=3000 result_host=6000 riders=0,1 hundredths=900,920 winner=1 input_frames=3190 input_runs=7 published=1",
]


class TwoPadSourceRaceAcceptance(unittest.TestCase):
    def test_j08_requires_visible_denial_and_preserves_healthy_records(self):
        denial = [
            "UR_BALDOSA_MODERN_ROOT join_confirmed seat=1",
            "UR_BALDOSA_MODERN_ROOT join_confirmed seat=2",
            "UR_BALDOSA_MODERN_ROOT stock_rejected=tournament_evidence_rejected",
            "UR_BALDOSA_TOURNAMENT_J08 invalid_pair_denied=1 root_notice=EVENT DATA - RESTORE BACKUP",
        ]
        verify_j08_denied("\n".join(denial))
        for bad in (denial[:-1], denial + [denial[-1]],
                    [*denial[:2], denial[2].replace("evidence_rejected", "open_failed"), denial[3]],
                    [*denial[:3], denial[3].replace("EVENT DATA - RESTORE BACKUP", "COULD NOT START - TRY AGAIN")],
                    denial + ["UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1"],
                    denial + ["UR_BALDOSA_MODERN_ROOT stock_requested players=2"]):
            with self.assertRaises(ValueError):
                verify_j08_denied("\n".join(bad))
        records = [
            "UR_BALDOSA_MODERN_ROOT matches_readonly=1 paired=2 unavailable=1 selected=2",
            "UR_BALDOSA_MODERN_ROOT records_page=2p",
            "UR_BALDOSA_MODERN_ROOT records_last_2p=LAST 01 LOSS 00:27.61 source=historical_paired_archive",
            "UR_BALDOSA_MODERN_ROOT records_closed=1",
        ]
        verify_j08_records("\n".join(records), 2, 1)
        for bad in (records[:2] + records[3:], records + [records[2]],
                    records + ["UR_BALDOSA_NATIVE_MATCH CAPTURED=1"],
                    [records[0].replace("unavailable=1", "unavailable=0"), *records[1:]]):
            with self.assertRaises(ValueError):
                verify_j08_records("\n".join(bad), 2, 1)

    def test_live_lease_busy_requires_ordered_visible_denial(self):
        stages = [
            "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
            "UR_BALDOSA_TOURNAMENT_FREEZE opened=1 frame=232",
            "UR_BALDOSA_TOURNAMENT_LEASE busy_visible=1 stock_denied=1",
            "UR_BALDOSA_TOURNAMENT_FREEZE closed=1 frame=232 ticks=248 paints=248 pages=3 wram_equal=1",
            "UR_BALDOSA_TOURNAMENT_LEASE closed_root=1",
        ]
        verify_live_lease_busy("\n".join(stages))
        for bad in (stages[:2] + stages[3:],
                    stages + ["UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed=0"],
                    stages + ["UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d"],
                    stages[:2] + [stages[4], stages[3], stages[2]]):
            with self.assertRaises(ValueError):
                verify_live_lease_busy("\n".join(bad))

    def test_c14_requires_real_pair_before_cut_and_no_receipt(self):
        stages = [
            "UR_BALDOSA_TOURNAMENT_FREEZE opened=1 frame=232",
            "UR_BALDOSA_TOURNAMENT_FREEZE closed=1 frame=232 ticks=208 paints=208 pages=3 wram_equal=1",
            "UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed=0",
            "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d",
            "UR_BALDOSA_MODERN_TWO_PAD_RACE source_go=1 phase=8610 ticker=1",
            "UR_BALDOSA_NATIVE_MATCH CAPTURED=1 profile1=mike profile2=andrew course=course:01 source=guest",
            C14_CUT,
        ]
        verify_c14_cut("\n".join(stages))
        c15 = stages[:-1] + [C15_CUT]
        verify_c15_cut("\n".join(c15))
        stage = stages[:-1] + [STAGE_CUT]
        verify_stage_cut("\n".join(stage))
        for bad in (stages, c15, stage[:-1], stage + [STAGE_CUT],
                    stage + [C14_CUT], stage + [C15_CUT],
                    stage + ["UR_BALDOSA_NATIVE_TOURNAMENT receipt=committed"]):
            with self.assertRaises(ValueError):
                verify_stage_cut("\n".join(bad))
        for verify, trace in ((verify_c14_cut, stages), (verify_c15_cut, c15)):
            with self.assertRaises(ValueError):
                verify("\n".join(trace + [STAGE_CUT]))
        for bad in (stages, c15 + [C14_CUT], c15[:-1], c15 + [C15_CUT],
                    c15 + ["UR_BALDOSA_NATIVE_TOURNAMENT receipt=committed"]):
            with self.assertRaises(ValueError):
                verify_c15_cut("\n".join(bad))
        for bad in (stages[:5] + stages[6:], stages[:-1],
                    stages[:5] + [stages[6], stages[5]],
                    stages + ["UR_BALDOSA_NATIVE_TOURNAMENT receipt=committed"],
                    stages + [C14_CUT]):
            with self.assertRaises(ValueError):
                verify_c14_cut("\n".join(bad))

    def test_native_mode_and_ci_route_are_real_sdl_pads(self):
        source = (ROOT / "tools/baldosa_native_modern_root.cpp").read_text(encoding="utf-8")
        mode = source.split('if (std::strcmp(opt, "33") == 0 || std::strcmp(opt, "34") == 0 ||\n        std::strcmp(opt, "39") == 0 || std::strcmp(opt, "40") == 0) {', 1)[1].split(
            "    // CI-only mode 19:", 1
        )[0]
        runner = (ROOT / "tools/run_baldosa_keyboard_pad_join_acceptance.py").read_text(encoding="utf-8")
        workflow = (ROOT / ".github/workflows/baldosa-windows-native-bridge.yml").read_text(encoding="utf-8")
        self.assertIn('std::strcmp(fixture, "34") != 0', source)
        self.assertIn("SDL_AttachVirtualJoystick(&desc)", mode)
        self.assertIn("SDL_SetJoystickVirtualButton(", mode)
        self.assertIn("source_phase == 0x8610u", mode)
        self.assertIn("SDL_GAMEPAD_BUTTON_DPAD_RIGHT", mode)
        self.assertIn("SDL_GAMEPAD_BUTTON_DPAD_DOWN", mode)
        self.assertIn("source_p2_picker=%s seat=2", mode)
        self.assertIn('score_reversed ? "left" : (score_martin || score_andrew_martin) ? "down" : "right"', mode)
        self.assertIn("(score_martin || score_andrew_martin) ? SDL_GAMEPAD_BUTTON_DPAD_DOWN", mode)
        self.assertLess(mode.index("source_p2_picker=%s seat=2"),
                        mode.index("source_start_pulses=5 seats=1,2"))
        self.assertIn("source_input_completed=1 frames=%u", mode)
        self.assertIn("score_switcher ? 6000u : 3190u", mode)
        self.assertNotIn("SDL_KEYDOWN", mode)
        self.assertNotIn("ur_baldosa_modern_root_gamepad(", mode)
        self.assertIn('"controller_only_two_pad_race", "34"', runner)
        self.assertIn("verify_controller_only_two_pad_race(log)", runner)
        self.assertIn("controller_only_two_pad_race/log.txt", workflow)
        self.assertIn("controller_only_two_pad_race/earned_pair/source.urrun", workflow)
        self.assertIn("controller_only_two_pad_race/earned_pair/source.urrun.urmatch", workflow)
        self.assertIn("controller_only_two_pad_race/earned_pair/manifest.json", workflow)

    def test_tournament_freeze_requires_stable_guest_and_visible_pause(self):
        opened = "UR_BALDOSA_TOURNAMENT_FREEZE opened=1 frame=240"
        closed = ("UR_BALDOSA_TOURNAMENT_FREEZE closed=1 frame=240 "
                  "ticks=200 paints=199 pages=0 wram_equal=1")
        verify_tournament_freeze(opened + "\n" + closed)
        for bad in (
            closed.replace("frame=240", "frame=241"),
            closed.replace("ticks=200", "ticks=63"),
            closed.replace("paints=199", "paints=0"),
            closed.replace("wram_equal=1", "wram_equal=0"),
            closed + "\nUR_BALDOSA_TOURNAMENT_FREEZE fault=guest_callback",
            "",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify_tournament_freeze(opened + "\n" + bad)

    def test_tournament_hotplug_requires_revocation_and_fresh_confirmation(self):
        root = "UR_BALDOSA_MODERN_ROOT "
        hot = "UR_BALDOSA_TOURNAMENT_HOTPLUG "
        freeze = "UR_BALDOSA_TOURNAMENT_FREEZE "
        join = [root + "join_opened=1 players=2", root + "join_confirmed seat=1"]
        confirm = [root + "join_confirmed seat=2",
                   "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1"]
        stages = [
            *join, *confirm, freeze + "opened=1 frame=232",
            hot + "original_frozen=1", hot + "detached=1",
            root + "join_seat_left seat=2 confirmation_cleared=1",
            root + "stock_rejected=join_authority_changed",
            freeze + "closed=1 frame=232 ticks=108 paints=108 pages=0 wram_equal=1",
            hot + "revoked_resumed_root=1", hot + "replacement_unconfirmed=1",
            *join, hot + "fresh_p2_required=1", *confirm,
            freeze + "opened=1 frame=412", hot + "replacement_confirmed_frozen=1",
            freeze + "closed=1 frame=412 ticks=120 paints=120 pages=0 wram_equal=1",
            hot + "closed_root=1",
        ]
        verify_tournament_p2_hotplug("\n".join(stages))
        for bad in (
            stages[:7] + stages[8:],
            [s for s in stages if s != hot + "fresh_p2_required=1"],
            stages[:-1],
            [*stages, root + "stock_requested players=2"],
            [*stages, "UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed=0"],
            [s.replace("ticks=108", "ticks=63") for s in stages],
            [s.replace("wram_equal=1", "wram_equal=0") for s in stages],
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify_tournament_p2_hotplug("\n".join(bad))

    def test_tournament_p2_modal_input_requires_actual_fresh_mapped_start(self):
        prefix = "UR_BALDOSA_TOURNAMENT_P2 "
        stages = [prefix + stage for stage in (
            "modal_back_repress_ignored=1",
            "modal_start_held_ignored=1",
            "resumed_held_mapped=0000",
            "released_mapped=0000",
            "fresh_mapped=0008 final_mapped=0000",
        )]
        multi = "UR_BALDOSA_TOURNAMENT_P2_MULTIBIT "
        extra = [multi + stage for stage in (
            "held_preopen_right_confirmation_south_start=1",
            "resumed_all_held_neutral=1",
            "fresh_south=0001 other_held_neutral=1",
            "right_released_start_held_neutral=1",
            "fresh_right=0080 final_neutral=1",
        )]
        boundary = "UR_BALDOSA_TOURNAMENT_P2_BOUNDARY "
        edges = [boundary + stage for stage in (
            "preopen_right=1 confirmation_south_start=1",
            "last_active frame=231 frozen=232 host_owns=1 p2=0000",
            "first_resumed frame=232 host_owns=1 p2=0000",
            "first_guest_owned frame=559 p2=0000",
        )]
        east = "UR_BALDOSA_TOURNAMENT_P2_EAST "
        modal = [east + stage for stage in (
            "pressed_only_in_modal=1", "resumed_held_neutral=1", "released_neutral=1",
        )]
        filt = "UR_BALDOSA_TOURNAMENT_P2_FILTER "
        race = [filt + f"frame={frame} host_owns=0 incoming={word} filtered={word} accepted={word}"
                for frame, word in ((2659, "080"), (3459, "180"), (3489, "080"))]
        verify_tournament_p2_modal_input("\n".join(stages + extra + edges + modal + race))
        for bad in (
            stages[:-1], stages + [stages[-1]],
            [stages[1], stages[0], *stages[2:]],
            [*stages[:2], prefix + "resumed_held_mapped=1000", *stages[3:]],
            [*stages[:-1], prefix + "fresh_mapped=0000 final_mapped=0000"],
            [*stages[:-1], prefix + "fresh_mapped=1000 final_mapped=0000"],
            [*stages[:-1], prefix + "fresh_mapped=0008 final_mapped=1000"],
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify_tournament_p2_modal_input("\n".join(bad + extra + edges + modal + race))
        for bad in (extra[:-1], [extra[1], extra[0], *extra[2:]],
                    [*extra[:2], multi + "fresh_south=0009 other_held_neutral=1", *extra[3:]],
                    [*extra[:2], multi + "fresh_south=0100 other_held_neutral=1", *extra[3:]],
                    [*extra[:-1], multi + "fresh_right=0000 final_neutral=1"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify_tournament_p2_modal_input("\n".join(stages + bad + edges + modal + race))
        for bad in (edges[:-1], [*edges[:2], boundary + "first_resumed frame=232 host_owns=1 p2=0080", edges[3]],
                    [*edges[:3], boundary + "first_guest_owned frame=559 p2=0008"],
                    [*edges[:2], boundary + "first_resumed frame=230 host_owns=1 p2=0000", edges[3]],
                    [edges[0], boundary + "last_active frame=231 frozen=233 host_owns=1 p2=0000", *edges[2:]]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify_tournament_p2_modal_input("\n".join(stages + extra + bad + modal + race))
        for bad in (modal[:-1], [modal[1], modal[0], modal[2]], modal + [modal[2]]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify_tournament_p2_modal_input("\n".join(stages + extra + edges + bad + race))
        for bad in (race[:-1], [race[0], race[1].replace("180", "181"), race[2]],
                    [race[0], race[1].replace("accepted=180", "accepted=080"), race[2]],
                    [*race[:2], race[2].replace("3489", "3490")]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify_tournament_p2_modal_input("\n".join(stages + extra + edges + modal + bad))

    def test_cold_tournament_requires_exact_return_navigation(self):
        standings, history = "CHAMPION: ANDREW", "ANDREW WON  2 RACERS"
        stages = [
            "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
            "UR_BALDOSA_TOURNAMENT_COLD painted=STANDINGS",
            "UR_BALDOSA_TOURNAMENT_COLD standings=" + standings,
            "UR_BALDOSA_TOURNAMENT_COLD painted=HISTORY",
            "UR_BALDOSA_TOURNAMENT_COLD history=" + history,
            "UR_BALDOSA_TOURNAMENT_COLD painted=STANDINGS",
        ]
        verify_cold_tournament_pages("\n".join(stages), standings, history)
        mutants = {
            "missing return": stages[:-1],
            "extra paint": [*stages, stages[-1]],
            "wrong order": [*stages[:3], stages[4], stages[3], stages[5]],
            "wrong winner": [x.replace("ANDREW", "MIKE") for x in stages],
            "partial marker": [*stages[:5], stages[5] + "_FAKE"],
            "duplicate history": [*stages[:5], stages[4], stages[5]],
        }
        for label, body in mutants.items():
            with self.subTest(label=label), self.assertRaises(ValueError):
                verify_cold_tournament_pages("\n".join(body), standings, history)

    def test_alternate_course_requires_real_result_and_picker(self):
        alternate = [
            line.replace("source_p2_picker=right", "source_p2_picker=down")
                .replace("source_input_completed=1 frames=3190",
                         "source_input_completed=1 frames=6000")
                .replace("profile2=andrew course=course:01",
                         "profile2=martin course=course:04")
                .replace("riders=0,1", "riders=0,2")
            for line in SOURCE
        ]
        good = "\n".join([*HOST, *alternate]) + "\n"
        result = verify_controller_only_two_pad_race(
            good, course="course:04", opponent="martin")
        self.assertEqual(result["winner"], 1)
        for old, new in (
            ("source_p2_picker=down", "source_p2_picker=right"),
            ("source_input_completed=1 frames=6000",
             "source_input_completed=1 frames=3190"),
            ("profile2=martin", "profile2=andrew"),
            ("course=course:04", "course=course:01"),
            ("riders=0,2", "riders=0,1"),
            ("published=1", "published=0"),
        ):
            with self.subTest(old=old), self.assertRaises(ValueError):
                verify_controller_only_two_pad_race(
                    good.replace(old, new), course="course:04", opponent="martin")

    def test_reversed_seats_require_matching_source_riders_and_profiles(self):
        reverse = [
            line.replace("APPLIED profile=mike", "APPLIED profile=andrew")
                .replace("profile1=mike profile2=andrew", "profile1=andrew profile2=mike")
                .replace("source_p2_picker=right", "source_p2_picker=left")
                .replace("riders=0,1", "riders=1,0")
                .replace("course=course:01", "course=course:04")
                .replace("source_input_completed=1 frames=3190",
                         "source_input_completed=1 frames=6000")
            for line in SOURCE
        ]
        good = "\n".join([*HOST, *reverse]) + "\n"
        result = verify_controller_only_two_pad_race(
            good, course="course:04", opponent="mike", p1_profile="andrew")
        self.assertEqual(result["winner"], 1)
        for old, new in (
            ("riders=1,0", "riders=0,1"),
            ("profile1=andrew profile2=mike", "profile1=mike profile2=andrew"),
            ("source_p2_picker=left", "source_p2_picker=right"),
            ("APPLIED profile=andrew", "APPLIED profile=mike"),
        ):
            with self.subTest(old=old), self.assertRaises(ValueError):
                verify_controller_only_two_pad_race(
                    good.replace(old, new), course="course:04",
                    opponent="mike", p1_profile="andrew")

    def test_fourth_fixture_requires_andrew_and_martin(self):
        fourth = [
            line.replace("APPLIED profile=mike", "APPLIED profile=andrew")
                .replace("profile1=mike profile2=andrew", "profile1=andrew profile2=martin")
                .replace("source_p2_picker=right", "source_p2_picker=down")
                .replace("riders=0,1", "riders=1,2")
            for line in SOURCE
        ]
        good = "\n".join([*HOST, *fourth]) + "\n"
        self.assertEqual(verify_controller_only_two_pad_race(
            good, opponent="martin", p1_profile="andrew")["winner"], 1)
        for old, new in (
            ("riders=1,2", "riders=1,0"),
            ("profile2=martin", "profile2=mike"),
            ("APPLIED profile=andrew", "APPLIED profile=mike"),
            ("source_p2_picker=down", "source_p2_picker=left"),
        ):
            with self.subTest(old=old), self.assertRaises(ValueError):
                verify_controller_only_two_pad_race(
                    good.replace(old, new), opponent="martin", p1_profile="andrew")

    def test_fifth_fixture_requires_martin_and_mike(self):
        fifth = [
            line.replace("APPLIED profile=mike", "APPLIED profile=martin")
                .replace("profile1=mike profile2=andrew", "profile1=martin profile2=mike")
                .replace("source_p2_picker=right", "source_p2_picker=up")
                .replace("riders=0,1", "riders=2,0")
            for line in SOURCE
        ]
        good = "\n".join([*HOST, *fifth]) + "\n"
        self.assertEqual(verify_controller_only_two_pad_race(
            good, opponent="mike", p1_profile="martin")["winner"], 1)
        for old, new in (
            ("riders=2,0", "riders=0,2"),
            ("profile2=mike", "profile2=andrew"),
            ("APPLIED profile=martin", "APPLIED profile=mike"),
            ("source_p2_picker=up", "source_p2_picker=left"),
        ):
            with self.subTest(old=old), self.assertRaises(ValueError):
                verify_controller_only_two_pad_race(
                    good.replace(old, new), opponent="mike", p1_profile="martin")

    def test_sixth_fixture_requires_martin_and_andrew(self):
        sixth = [
            line.replace("APPLIED profile=mike", "APPLIED profile=martin")
                .replace("profile1=mike profile2=andrew", "profile1=martin profile2=andrew")
                .replace("riders=0,1", "riders=2,1")
            for line in SOURCE
        ]
        good = "\n".join([*HOST, *sixth]) + "\n"
        self.assertEqual(verify_controller_only_two_pad_race(
            good, opponent="andrew", p1_profile="martin")["winner"], 1)
        for old, new in (
            ("riders=2,1", "riders=1,2"),
            ("profile2=andrew", "profile2=mike"),
            ("APPLIED profile=martin", "APPLIED profile=mike"),
            ("source_p2_picker=right", "source_p2_picker=up"),
        ):
            with self.subTest(old=old), self.assertRaises(ValueError):
                verify_controller_only_two_pad_race(
                    good.replace(old, new), opponent="andrew", p1_profile="martin")

    def test_completed_tournament_requires_all_rows_and_both_history_entries(self):
        races = [(a, b, {"winner": w}) for a, b, w in (
            ("mike", "andrew", 2), ("mike", "martin", 0),
            ("andrew", "mike", 0), ("andrew", "martin", 2),
            ("martin", "mike", 2), ("martin", "andrew", 0),
        )]
        lines = [
            "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1",
            "UR_BALDOSA_TOURNAMENT_COLD painted=STANDINGS",
            "UR_BALDOSA_TOURNAMENT_COLD standings=CHAMPION: MIKE",
            "UR_BALDOSA_TOURNAMENT_FINAL row=1 MIKE       1  2  1  5",
            "UR_BALDOSA_TOURNAMENT_FINAL row=1 ANDREW     1  2  1  5",
            "UR_BALDOSA_TOURNAMENT_FINAL row=1 MARTIN     1  2  1  5",
            "UR_BALDOSA_TOURNAMENT_COLD painted=HISTORY",
            "UR_BALDOSA_TOURNAMENT_COLD history=ANDREW WON  2 RACERS | TIE  3 RACERS",
            "UR_BALDOSA_TOURNAMENT_COLD painted=STANDINGS",
        ]
        lines[2] = "UR_BALDOSA_TOURNAMENT_COLD standings=EVENT TIED ON 5 PTS"
        lines[3], lines[4], lines[5] = lines[4], lines[5], lines[3]
        log = "\n".join(lines)
        prior = "ANDREW WON  2 RACERS"
        self.assertEqual(verify_completed_tournament(log, races, prior)[0],
                         "EVENT TIED ON 5 PTS")
        for bad in (log.replace(" | TIE  3 RACERS", ""),
                    log.replace("  2  1  5", "  2  1  6", 1),
                    log.replace(lines[4] + "\n", "")):
            with self.assertRaises(ValueError):
                verify_completed_tournament(bad, races, prior)
        with self.assertRaises(ValueError):
            verify_completed_tournament(log, races[:-1], prior)

    def test_retained_pair_bytes_match_manifest_and_receipt(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            pair = root / "multiplayer-runs"
            pair.mkdir()
            run = pair / "earned.urrun"
            sidecar = pair / "earned.urrun.urmatch"
            run.write_bytes(b"CI synthetic source run")
            sidecar.write_bytes(b"CI synthetic source match")
            digests = retain_two_pad_ci_pair({run, sidecar}, run, root)
            evidence = root / "controller_only_two_pad_race" / "earned_pair"
            manifest = json.loads((evidence / "manifest.json").read_text())
            self.assertEqual(set(manifest["files"]),
                             {"source.urrun", "source.urrun.urmatch"})
            for retained, details in manifest["files"].items():
                raw = (evidence / retained).read_bytes()
                self.assertEqual(raw, (pair / details["original_name"]).read_bytes())
                self.assertEqual(details["sha256"], hashlib.sha256(raw).hexdigest())
                self.assertEqual(digests[details["original_name"]], details["sha256"])
                self.assertEqual(details["size"], len(raw))

    def test_retention_rejects_missing_or_oversize_source(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            run = root / "earned.urrun"
            sidecar = root / "earned.urrun.urmatch"
            run.write_bytes(b"run")
            with self.assertRaises(ValueError):
                retain_two_pad_ci_pair({run}, run, root)
            sidecar.write_bytes(b"x" * (1024 * 1024 + 1))
            with self.assertRaises(ValueError):
                retain_two_pad_ci_pair({run, sidecar}, run, root)

    def test_result_requires_source_guest_and_distinct_profiles(self):
        good = "\n".join([*HOST, *SOURCE]) + "\n"
        result = verify_controller_only_two_pad_race(good)
        self.assertEqual(result["source_input_frames"], 3190)
        picker_index = next(i for i, line in enumerate(SOURCE)
                            if "source_p2_picker=" in line)
        mutants = {
            "no original GO": [x for x in SOURCE if "source_go=1" not in x],
            "no P2 rider choice": [x for x in SOURCE if "source_p2_picker=" not in x],
            "wrong P2 choice": [x.replace("source_p2_picker=right", "source_p2_picker=down") for x in SOURCE],
            "P2 choice after starts": [*SOURCE[:picker_index],
                                       SOURCE[picker_index + 1], SOURCE[picker_index],
                                       *SOURCE[picker_index + 2:]],
            "no 2P result": [x for x in SOURCE if "NATIVE_RESULT observed" not in x],
            "no source pair": [x for x in SOURCE if "NATIVE_MATCH CAPTURED" not in x],
            "wrong P2 rider": [x.replace("riders=0,1", "riders=0,2") for x in SOURCE],
            "foreign P2 profile": [x.replace("profile2=andrew", "profile2=martin") for x in SOURCE],
            "not published": [x.replace("published=1", "published=0") for x in SOURCE],
            "zero source inputs": [x.replace("input_frames=3190", "input_frames=0") for x in SOURCE],
            "premature result": [*SOURCE[:-5], SOURCE[-1], *SOURCE[-5:-1]],
            "missing P2 seat": SOURCE,
            "duplicate GO": [*SOURCE, SOURCE[-4]],
            "wrong GO phase": [x.replace("phase=8610", "phase=f60c") for x in SOURCE],
            "no drive finish": [x for x in SOURCE if "source_input_completed=1" not in x],
            "wrong driver length": [x.replace("frames=3190", "frames=3191") for x in SOURCE],
            "wrong course": [x.replace("course=course:01", "course=course:02") for x in SOURCE],
        }
        for label, body in mutants.items():
            host = HOST[:1] if label == "missing P2 seat" else HOST
            with self.subTest(label=label), self.assertRaises(ValueError):
                verify_controller_only_two_pad_race("\n".join([*host, *body]) + "\n")


if __name__ == "__main__":
    unittest.main()
