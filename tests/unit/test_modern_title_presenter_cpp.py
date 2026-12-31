#!/usr/bin/env python3
"""Compile the production Modern title painter and verify native geometry/input."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEST = ROOT / "tests/native/modern_title_presenter_test.cpp"
TITLE = ROOT / "native/product/modern_title_presenter.hpp"
HOST = ROOT / "tools/baldosa_native_modern_root.cpp"
ADAPTER = ROOT / "tools/baldosa_modern_profile_activation_spike.py"


class NativeModernTitleTest(unittest.TestCase):
    def test_real_cpp_renderer_state_and_bounds(self):
        compiler = shutil.which("g++") or shutil.which("clang++")
        if compiler is None:
            self.skipTest("C++17 toolchain unavailable")
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "modern-title-native"
            command = [
                compiler, "-std=c++17", "-O1", "-Wall", "-Wextra",
                "-Werror", "-pedantic", "-I", str(ROOT),
                str(TEST), "-o", str(binary),
            ]
            proc = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            proc = subprocess.run([str(binary)], text=True, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_host_owns_mode_and_source_native_raster(self):
        source = HOST.read_text(encoding="utf-8")
        presenter = TITLE.read_text(encoding="utf-8")
        adapter = ADAPTER.read_text(encoding="utf-8")
        self.assertIn('std::strcmp(mode, "authentic") == 0', source)
        self.assertIn("modern_title_boot(", source)
        self.assertIn('std::strcmp(fixture, "24") != 0', source)
        self.assertIn('std::strcmp(fixture, "25") != 0', source)
        self.assertIn('std::strcmp(fixture, "26") != 0', source)
        self.assertIn('std::strcmp(fixture, "27") != 0', source)
        self.assertIn('std::strcmp(opt, "27") == 0', source)
        self.assertIn('std::strcmp(fixture, "28") != 0', source)
        # Modes 35-37 are bounded real P1 Start demo-exit journeys, not
        # ordinary title controls or generic smoke routes.
        self.assertIn('std::strcmp(fixture, "35") != 0', source)
        self.assertIn('std::strcmp(fixture, "36") != 0', source)
        self.assertIn('std::strcmp(fixture, "37") != 0', source)
        # Tournament routes must start on the same actual title and use the
        # same SDL seats; only the live race route may drive stock handoff.
        for mode in (39, 40):
            self.assertIn(f'std::strcmp(fixture, "{mode}") != 0', source)
            self.assertIn(f'std::strcmp(opt, "{mode}") == 0', source)
        # Additional-racer routes must also pass the bounded root dispatcher.
        for mode in (41, 42):
            self.assertIn(f'std::strcmp(opt, "{mode}") == 0', source)
        # The new earned-tour witnesses must remain within the bounded
        # dispatcher and use only the ordinary desktop key entry point.
        self.assertIn("mode < 1 || mode > 55", source)
        for stale_limit in (40, 42, 47, 48, 49, 50, 51, 52, 53, 54):
            self.assertNotIn(f"mode < 1 || mode > {stale_limit}", source)
        # Anonymous VS uses ordinary semantic pad edges, never a direct
        # stock request or guest-state mutation.
        vs = source.split("// 54: anonymous Modern VS", 1)[1].split(
            "// 50: select contextual Next Event", 1)[0]
        for marker in ('std::strcmp(opt, "54") == 0',
                       "kGamepadBtn_DpadDown", "kGamepadBtn_DpadLeft",
                       "kGamepadBtn_A", "g_unbound_two_player_warning_open",
                       "ur_baldosa_modern_root_gamepad(0, button, 1)",
                       "ur_baldosa_modern_root_gamepad(0, button, 0)"):
            self.assertIn(marker, vs)
        for bypass in ("request_stock_route(", "queue_stock_menu_input(",
                       "g_ram[", "g_sram"):
            self.assertNotIn(bypass, vs)
        self.assertIn('const bool pad_pages_probe = std::strcmp(opt, "48") == 0', source)
        self.assertIn('if (std::strcmp(opt, "12") == 0 || pad_pages_probe)', source)
        tour = source.split("// CI-only earned-tour routes.", 1)[1].split(
            "// CI selects the visible Records action", 1)[0]
        for mode in range(43, 48):
            self.assertIn(f'std::strcmp(opt, "{mode}") == 0', tour)
        for key in ("SDLK_RETURN", "SDLK_DOWN", "SDLK_ESCAPE"):
            self.assertIn(key, tour)
        self.assertIn("ur_baldosa_modern_root_key(key, 1)", tour)
        self.assertIn("ur_baldosa_modern_root_key(key, 0)", tour)
        for bypass in ("begin_native_tour_route(", "queue_stock_menu_input(",
                       "g_sram", "apply_tour_resume(", "checkpoint_live_tour_restart("):
            self.assertNotIn(bypass, tour)
        # Next Event entry and cancellation also use ordinary key edges.
        next_event = source.split("// 50: select contextual Next Event", 1)[1].split(
            "// CI-only earned-tour routes.", 1)[0]
        for mode in (50, 51):
            self.assertIn(f'std::strcmp(opt, "{mode}") == 0', next_event)
        for key in ("SDLK_RETURN", "SDLK_UP", "SDLK_ESCAPE"):
            self.assertIn(key, next_event)
        self.assertIn("SelectNextEvent", next_event)
        self.assertIn("ur_baldosa_modern_root_key(key, 1)", next_event)
        self.assertIn("ur_baldosa_modern_root_key(key, 0)", next_event)
        for bypass in ("begin_native_tour_route(", "queue_stock_menu_input(",
                       "g_sram", "apply_tour_resume(", "checkpoint_live_tour_restart("):
            self.assertNotIn(bypass, next_event)
        self.assertIn("mode == 34 || mode == 39", source)
        self.assertNotIn("mode == 39 || mode == 40", source)
        # Mode 38 adds only ordinary UI edges to the existing bounded CI route.
        replay = source.split('if (std::strcmp(opt, "38") == 0) {', 1)[1].split('// Controlled host-root edge', 1)[0]
        for key in ('SDLK_DOWN', 'SDLK_RETURN', 'SDLK_RIGHT', 'SDL_KEYDOWN', 'SDL_KEYUP'):
            self.assertIn(key, replay)
        self.assertNotIn('g_ram[', replay)
        self.assertNotIn('g_private_replay', replay)
        self.assertNotIn('queue_stock_menu_input', replay)
        # The integrated native SDL journeys 29-34 must start on the
        # real title; legacy controller modes 15-19 remain root-only.
        for mode in range(29, 35):
            self.assertIn(f'std::strcmp(fixture, "{mode}") != 0', source)
        self.assertIn('std::strcmp(opt, "29") == 0', source)
        self.assertIn('std::strcmp(opt, "30") == 0', source)
        self.assertIn("source_return_probe", source)
        # Controller 15-19 must not be admitted as title-only smoke modes.
        for mode in range(15, 20):
            self.assertNotIn(f'std::strcmp(fixture, "{mode}") != 0', source)
        self.assertIn("native_p1_held_filtered=1", source)
        self.assertIn("native_p1_held_isolated=1", source)
        self.assertIn('std::strcmp(opt, "25") == 0', source)
        self.assertIn("native_keyboard_enter=1", source)
        self.assertIn('std::strcmp(opt, "26") == 0', source)
        self.assertIn("kGamepadBtn_Start, 1", source)
        self.assertIn("kGamepadBtn_Start, 0", source)
        self.assertIn("native_p1_start_button=1", source)
        self.assertIn("modern_title_confirm(g_title)", source)
        self.assertIn("modern_title_advance(g_title)", source)
        self.assertIn("g_navigation_edges.p1_gamepad(physical, pressed != 0)", source)
        self.assertIn("modern_title_active(g_title)", source)
        self.assertIn("ur_baldosa_modern_root_prepare_frame(", source)
        self.assertIn("modern_title_logical_width(", source)
        self.assertIn("ur_baldosa_modern_root_window_base_width(int)", source)
        self.assertIn("return configured() ? 428 : 320;", source)
        self.assertIn('UR_BALDOSA_MODERN_TITLE_CAPTURE_DIR', source)
        self.assertIn("rgba_fnv1a64=", source)
        self.assertIn("render_modern_title(", source)
        self.assertIn("ModernRootOverlayPainter", presenter)
        self.assertIn("kModernStockMenuPalette", presenter)
        self.assertNotIn("g_ram[", presenter)
        self.assertNotIn("SDL_", presenter)
        self.assertIn(".native_widescreen   = 1", adapter)
        self.assertIn(".window_base_width  = &ur_baldosa_modern_root_window_base_width", adapter)
        self.assertIn(".prepare_frame       = &ur_baldosa_modern_root_prepare_frame", adapter)
        self.assertIn(".compute_viewport    = &ur_baldosa_modern_root_viewport", adapter)
        self.assertIn("SnesDisplayViewport* out", adapter)
        self.assertIn("iw != 342 || ih != 224", adapter)
        self.assertIn('std::strcmp(opt, "24") == 0', source)
        self.assertIn("native_p1_start=1", source)


    def test_unknown_original_attract_wake_release_is_host_owned(self):
        # Source contract for the native input boundary. Full guest/SDL
        # execution and physical input remain distinct evidence classes.
        source = HOST.read_text(encoding="utf-8")
        keyboard = source.split(
            'extern "C" int ur_baldosa_modern_root_key(', 1
        )[1].split('extern "C" int ur_baldosa_modern_root_gamepad(', 1)[0]
        pad = source.split(
            'extern "C" int ur_baldosa_modern_root_gamepad(', 1
        )[1].split('extern "C" int ur_baldosa_modern_root_window_base_width(', 1)[0]
        self.assertIn("g_original_attract_unknown_key_releases.count(key)", keyboard)
        self.assertIn("if (!pressed) g_original_attract_unknown_key_releases.erase(key)", keyboard)
        self.assertIn("g_original_attract_unknown_key_releases.insert(key)", keyboard)
        self.assertLess(
            keyboard.index("g_original_attract_unknown_key_releases.count(key)"),
            keyboard.index("switch (key)"),
        )
        self.assertIn("g_original_attract_unknown_pad_releases.count(button)", pad)
        self.assertIn("if (!pressed) g_original_attract_unknown_pad_releases.erase(button)", pad)
        self.assertIn("g_original_attract_unknown_pad_releases.insert(button)", pad)
        self.assertLess(
            pad.index("g_original_attract_unknown_pad_releases.count(button)"),
            pad.index("switch (button)", pad.index("if (player != 0) return 0;")),
        )
        self.assertIn(
            "if (g_original_attract_visible) {\n"
            "            if (pressed) {\n"
            "                g_original_attract_unknown_pad_releases.insert(button);",
            pad,
        )
        self.assertIn("g_original_attract_unknown_key_releases.clear();", source)
        self.assertIn("g_original_attract_unknown_pad_releases.clear();", source)


if __name__ == "__main__":
    unittest.main()
