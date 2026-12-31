#!/usr/bin/env python3
"""The native Options probe parses real root log lines strictly."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import baldosa_native_options_probe as probe

LOG = (
    "UR_BALDOSA_MODERN_ROOT options_boot row=DISPLAY display=WINDOWED "
    "vsync=ON volume=100 status=NONE help=0 load=missing\n"
    "UR_BALDOSA_MODERN_ROOT options_adjusted row=VOLUME display=WINDOWED "
    "vsync=ON volume=90 status=DEFAULTS RESTORED help=0 load=loaded\n"
    "UR_BALDOSA_MODERN_ROOT options_gamepad frame=60 button=12\n")


class OptionsProbeTests(unittest.TestCase):
    def test_wide_pause_requires_frozen_pixels_viewport_and_guest_resume(self):
        lines = [
            "UR_BALDOSA_WIDE_PAUSE_VIEWPORT source=342x224 drawable=1000x700 rect=0,69,1000,562",
            "UR_BALDOSA_NATIVE_PAUSE ARMED guest=2000 live_race=1 modern_session=1 physical_sdl=1",
            "UR_BALDOSA_NATIVE_PAUSE PANEL_RENDERED=1 pixels=684x448 renderer=shared guest_steps=0",
            "UR_BALDOSA_WIDE_PAUSE_VIEWPORT source=684x448 drawable=1000x700 rect=0,69,1000,562",
            "UR_BALDOSA_WIDE_PAUSE_RGB raster=684x448 paints=23 four_nonflat_bands=1 overlay_unchanged=1 frozen_unchanged=1",
            "UR_BALDOSA_NATIVE_PAUSE FROZEN_PRESENT guest=2000 present_count=23 no_guest_steps=1",
            "UR_BALDOSA_NATIVE_PAUSE RELEASED guest=2000 frozen_pumps=24 physical_sdl=1",
            "UR_BALDOSA_NATIVE_PAUSE RESUMED previous_guest=2000 new_guest=2001 frozen_pumps=24",
        ]
        log = "\n".join(lines)
        probe.verify_wide_pause(log)
        for i in range(len(lines)):
            with self.subTest(missing=i), self.assertRaises(ValueError):
                probe.verify_wide_pause("\n".join(lines[:i] + lines[i+1:]))
        for changed in (
            log + "\n" + lines[4],
            log.replace("source=684x448 drawable=1000x700 rect=0,69,1000,562",
                        "source=684x448 drawable=1000x700 rect=0,68,1000,562"),
            log.replace("new_guest=2001", "new_guest=2002"),
            log.replace("overlay_unchanged=1", "overlay_unchanged=0"),
            log.replace("present_count=23", "present_count=22"),
        ):
            with self.assertRaises(ValueError):
                probe.verify_wide_pause(changed)

    def test_wide_practice_requires_actual_admitted_draw(self):
        source = (
            "UR_BALDOSA_NATIVE_PROFILE DEFAULT no_host_state=1\n"
            "UR_BALDOSA_MODERN_ROOT opened=1\n"
            "UR_BALDOSA_MODERN_ROOT practice_gamepad=DOWN\n"
            "UR_BALDOSA_MODERN_ROOT practice_opened=1 available=20 course=0 source_menu_required=1\n"
            "UR_BALDOSA_MODERN_ROOT practice_gamepad=A\n"
            "UR_BALDOSA_MODERN_ROOT practice_gamepad=A\n"
            "UR_BALDOSA_MODERN_ROOT practice_requested=1 course=0 name=DRAGSTER source_route=stock\n"
            "UR_BALDOSA_MODERN_ROOT practice_entered=1 course=0 original_course=1 race=1 source_identity=verified\n")
        fixed = "UR_BALDOSA_WIDE_DRAW mode=1 raster=256x224 prepared=0\n"
        wide = "UR_BALDOSA_WIDE_DRAW mode=1 raster=342x224 prepared=1\n"
        probe.verify_practice_wide_draw(source + fixed, wide=False)
        probe.verify_practice_wide_draw(source + fixed + wide, wide=True)
        for log, enabled in ((source, True), (source + fixed, True),
                             (source + wide, False), (wide, True),
                             (source + wide.replace("mode=1", "mode=2"), True),
                             (source + wide.replace("prepared=1", "prepared=0"), True)):
            with self.assertRaises(ValueError):
                probe.verify_practice_wide_draw(log, wide=enabled)

    def test_two_player_wide_draw_requires_actual_stock_route_and_mode(self):
        handoff = (
            "UR_BALDOSA_MODERN_ROOT opened=1\n"
            "UR_BALDOSA_MODERN_ROOT painted=1 destinations=5 renderer=shared\n"
            "UR_BALDOSA_MODERN_ROOT selected=2\n"
            "UR_BALDOSA_MODERN_ROOT stock_requested players=2\n"
            "UR_BALDOSA_MODERN_ROOT stock_entered players=2 menu=3d\n")
        fixed = "UR_BALDOSA_WIDE_DRAW mode=2 raster=256x224 prepared=0\n"
        wide = "UR_BALDOSA_WIDE_DRAW mode=2 raster=342x224 prepared=1\n"
        probe.verify_two_player_wide_draw(handoff + fixed, wide=False)
        probe.verify_two_player_wide_draw(handoff + fixed + wide, wide=True)
        for log, enabled in (
                (handoff, True), (handoff + fixed, True),
                (handoff + wide, False), (wide + handoff, True),
                (handoff.replace("menu=3d", "menu=3c") + wide, True),
                (handoff + wide.replace("mode=2", "mode=1"), True),
                (handoff + wide.replace("prepared=1", "prepared=0"), True),
                (handoff + wide + wide.replace("mode=2", "mode=3"), True)):
            with self.assertRaises(ValueError):
                probe.verify_two_player_wide_draw(log, wide=enabled)

    def test_vs_wide_draw_requires_consent_distinct_route_and_actual_pixels(self):
        prefix = "UR_BALDOSA_MODERN_ROOT "
        handoff = "".join(prefix + stage + "\n" for stage in (
            "opened=1",
            "painted=1 destinations=5 renderer=shared",
            "selected=2",
            "unbound_2p_warning_open=1",
            "unbound_2p_consented=1",
            "stock_requested players=2",
            "vs_requested=1",
            "stock_entered players=2 menu=3e",
        ))
        fixed = "UR_BALDOSA_WIDE_DRAW mode=3 raster=256x224 prepared=0\n"
        wide = "UR_BALDOSA_WIDE_DRAW mode=3 raster=342x224 prepared=1\n"
        margins = ("UR_BALDOSA_WIDE_MARGIN_RGB mode=3 top_left=13 top_right=25 "
                   "bottom_left=7 bottom_right=9\n")
        probe.verify_vs_wide_draw(handoff + fixed, wide=False)
        probe.verify_vs_wide_draw(handoff + fixed + wide + margins, wide=True)
        for log, enabled in (
                (handoff + wide, True),
                (handoff + fixed + margins, False),
                (wide + margins + handoff, True),
                (handoff.replace("menu=3e", "menu=3d") + wide + margins, True),
                (handoff.replace(prefix + "vs_requested=1\n", "") + wide + margins, True),
                (handoff.replace(prefix + "unbound_2p_consented=1\n", "") + wide + margins, True),
                (handoff + prefix + "stock_entered players=2 menu=3d\n" + wide + margins, True),
                (handoff + prefix + "stock_rejected=fixture\n" + wide + margins, True),
                (handoff + wide.replace("mode=3", "mode=2") + margins, True),
                (handoff + wide + margins.replace("bottom_left=7", "bottom_left=0"), True)):
            with self.assertRaises(ValueError):
                probe.verify_vs_wide_draw(log, wide=enabled)

    def test_wide_margin_rgb_requires_real_variation_in_each_required_band(self):
        two = ("UR_BALDOSA_WIDE_MARGIN_RGB mode=2 top_left=13 top_right=25 "
               "bottom_left=7 bottom_right=9\n")
        one = ("UR_BALDOSA_WIDE_MARGIN_RGB mode=1 top_left=0 top_right=0 "
               "bottom_left=7 bottom_right=9\n")
        probe.verify_wide_margin_rgb(two, mode=2, wide=True)
        probe.verify_wide_margin_rgb(one, mode=1, wide=True)
        probe.verify_wide_margin_rgb("", mode=1, wide=False)
        for log, mode, enabled in (
                ("", 2, True), (two, 2, False), (two + two, 2, True),
                (two, 1, True), (two.replace("top_right=25", "top_right=0"), 2, True),
                (one.replace("bottom_left=7", "bottom_left=0"), 1, True),
                (two.replace("bottom_right=9", "bottom_right=4705"), 2, True),
                (two.replace("top_left=13", "top_left=-1"), 2, True)):
            with self.assertRaises(ValueError):
                probe.verify_wide_margin_rgb(log, mode=mode, wide=enabled)

    def test_events_and_requirements(self):
        self.assertEqual(len(probe.events(LOG)), 2)
        probe.require(LOG, "options_boot", load="missing", volume="100")
        probe.require(LOG, "options_adjusted", status="DEFAULTS RESTORED")
        with self.assertRaises(ValueError):
            probe.require(LOG, "options_adjusted", volume="80")
        with self.assertRaises(ValueError):
            probe.require("", "options_boot")
        self.assertEqual(probe.gamepad_count(LOG), 1)

    def test_distinct_live_pad_pages(self):
        log = ("UR_BALDOSA_OPTIONS_PAD page=1 seat=1 first=SOUTH:SNES A\n"
               "UR_BALDOSA_OPTIONS_PAD page=2 seat=1 first=START:START\n"
               "UR_BALDOSA_OPTIONS_PAD page=3 seat=1 first=D-DOWN:DOWN\n"
               "UR_BALDOSA_OPTIONS_PAD page=4 seat=2 first=SOUTH:SNES X\n")
        probe.verify_pad_pages(log)
        for broken in (log.replace("SOUTH:SNES X", "SOUTH:SNES A"),
                       log.replace("page=4 seat=2", "page=4 seat=1"),
                       log.replace("page=2", "page=1"),
                       log.splitlines()[0]):
            with self.assertRaises(ValueError):
                probe.verify_pad_pages(broken)

    def test_keyboard_readback_pages(self):
        log = (
            "UR_BALDOSA_OPTIONS_KEYS page=7 seat=1 first=A: X last=R: V\n"
            "UR_BALDOSA_OPTIONS_KEYS page=8 seat=1 first=START: RETURN last=RIGHT: RIGHT\n"
            "UR_BALDOSA_OPTIONS_KEYS page=9 seat=2 first=A: NONE last=R: K\n"
            "UR_BALDOSA_OPTIONS_KEYS page=10 seat=2 first=START: TAB last=RIGHT: L\n")
        probe.verify_keyboard_pages(log)
        for broken in (log.replace("page=9 seat=2", "page=9 seat=1"),
                       log.replace("first=A: NONE", "first=A: "),
                       log.replace("last=RIGHT: L", "last=DOWN: L"),
                       log.splitlines()[0], log + log):
            with self.assertRaises(ValueError):
                probe.verify_keyboard_pages(broken)

    def test_pad_swap_and_cold_readback_are_both_required(self):
        swap = (
            "UR_BALDOSA_OPTIONS_PAD_SWAP_CANCELLED\n"
            "UR_BALDOSA_OPTIONS_PAD_SWAP seat=1 result=MAPPING SAVED south=SNES B east=SNES A\n"
            "UR_BALDOSA_OPTIONS_PAD_SWAP seat=2 result=MAPPING SAVED south=SNES A east=SNES X\n")
        cold = ("UR_BALDOSA_OPTIONS_PAD page=1 seat=1 first=SOUTH:SNES B\n"
                "UR_BALDOSA_OPTIONS_PAD page=2 seat=1 first=START:START\n"
                "UR_BALDOSA_OPTIONS_PAD page=3 seat=1 first=D-DOWN:DOWN\n"
                "UR_BALDOSA_OPTIONS_PAD page=4 seat=2 first=SOUTH:SNES A\n")
        probe.verify_pad_swap(swap, cold)
        for a, b in ((swap.replace("MAPPING SAVED", "SAVE FAILED", 1), cold),
                     (swap.replace("PAD_SWAP_CANCELLED", "OTHER"), cold),
                     (swap, cold.replace("SOUTH:SNES B", "SOUTH:SNES A")),
                     (swap, cold + swap)):
            with self.assertRaises(ValueError):
                probe.verify_pad_swap(a, b)

    def test_implicit_default_swap_requires_both_seats_and_cold_readback(self):
        def pages(p1, p2):
            return (
                f"UR_BALDOSA_OPTIONS_PAD page=1 seat=1 first=SOUTH:SNES {p1}\n"
                "UR_BALDOSA_OPTIONS_PAD page=2 seat=1 first=START:START\n"
                "UR_BALDOSA_OPTIONS_PAD page=3 seat=1 first=D-DOWN:DOWN\n"
                f"UR_BALDOSA_OPTIONS_PAD page=4 seat=2 first=SOUTH:SNES {p2}\n")
        before, cold = pages("B", "B"), pages("A", "A")
        swap = (
            "UR_BALDOSA_OPTIONS_PAD_SWAP_CANCELLED\n"
            "UR_BALDOSA_OPTIONS_PAD_SWAP seat=1 result=MAPPING SAVED south=SNES A east=SNES B\n"
            "UR_BALDOSA_OPTIONS_PAD_SWAP seat=2 result=MAPPING SAVED south=SNES A east=SNES B\n")
        probe.verify_default_pad_swap(before, swap, cold)
        for a, b, c in ((before, swap, before),
                        (before, swap.replace("seat=2", "seat=1"), cold),
                        (before, swap.replace("MAPPING SAVED", "SAVE FAILED", 1), cold),
                        (pages("X", "B"), swap, cold)):
            with self.assertRaises(ValueError):
                probe.verify_default_pad_swap(a, b, c)

    def test_claims_no_hardware_or_release_credit(self):
        text = Path(probe.__file__).read_text()
        self.assertIn('"physical_gamepad_certified": False', text)
        self.assertIn('"release_gate_credit": 0', text)


    def test_native_root_keeps_non_acp_user_paths_for_options_and_practice(self):
        # Source seam only: actual Win32 quarantine and cold-reopen still need
        # execution against the combined Options fix on an integrated PE.
        root = (Path(__file__).resolve().parents[2] /
                "tools/baldosa_native_modern_root.cpp").read_text(
                    encoding="utf-8")
        self.assertIn('_wgetenv(L"SNESRECOMP_USER_DATA_DIR")', root)
        self.assertIn("const fs::path user_root = modern_user_data_root();", root)
        self.assertIn("const auto user_root = modern_user_data_root();", root)
        self.assertIn("baldosa_options_path(user_root).u8string()", root)
        self.assertNotIn("baldosa_options_path(user_root).string()", root)
        self.assertNotIn('const fs::path user_root(configured_root)', root)


    def test_non_acp_options_root_and_byte_exact_cold_reopen(self):
        with tempfile.TemporaryDirectory() as td:
            root = probe.options_probe_user_root(Path(td))
            self.assertTrue(any(ord(ch) > 255 for ch in root.name))
            root.mkdir()
            options = root / "options-v1.txt"
            saved = b"UR-HOST-STATE/6\ndisplay_mode=borderless\nvsync=adaptive\n"
            damaged = b"UR-HOST-STATE/6\ninvalid options\n"
            options.write_bytes(saved)
            quarantine = Path(str(options) + ".damaged")
            quarantine.write_bytes(damaged)
            log = ("UR_BALDOSA_MODERN_ROOT options_boot row=DISPLAY "
                   "display=BORDERLESS vsync=ADAPTIVE volume=100 "
                   "status=NONE help=0 load=loaded\n")
            probe.verify_post_quarantine_cold_reopen(
                log, options, saved, damaged)
            with self.assertRaisesRegex(ValueError, "Missing native Options"):
                probe.verify_post_quarantine_cold_reopen(
                    log.replace("vsync=ADAPTIVE", "vsync=ON"),
                    options, saved, damaged)
            options.write_bytes(saved + b"changed")
            with self.assertRaisesRegex(ValueError, "fresh saved bytes"):
                probe.verify_post_quarantine_cold_reopen(
                    log, options, saved, damaged)
            options.write_bytes(saved)
            quarantine.write_bytes(damaged + b"changed")
            with self.assertRaisesRegex(ValueError, "quarantined bytes"):
                probe.verify_post_quarantine_cold_reopen(
                    log, options, saved, damaged)
            quarantine.unlink()
            with self.assertRaisesRegex(ValueError, "quarantined bytes"):
                probe.verify_post_quarantine_cold_reopen(
                    log, options, saved, damaged)
            with self.assertRaisesRegex(ValueError, "Missing native Options"):
                probe.verify_post_quarantine_cold_reopen(
                    log.replace("load=loaded", "load=missing"),
                    options, saved, damaged)


if __name__ == "__main__":
    unittest.main()
