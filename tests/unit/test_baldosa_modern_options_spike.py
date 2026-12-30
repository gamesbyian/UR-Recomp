#!/usr/bin/env python3
"""The native Options host seam is narrow, guarded, atomic and idempotent."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import baldosa_modern_options_spike as seam

ROOT = Path(__file__).resolve().parents[2]

HOST_STUB = (
    "static bool g_volume_changed;\n"
    "static bool g_fullscreen_changed;\n"
    "static const char *g_active_config_file;\n"
    "static int VSyncInterval(void) { return 1; }\n"
    "static void ApplyLiveSettings(const Config *before) {\n}\n\n"
    + seam.ANCHOR + "static void Next(void) {}\n"
    + 'static void Boot(void) {\n      ParseConfigFile("config.local.ini");\n}\n'
)


class BaldosaModernOptionsSpikeTests(unittest.TestCase):
    def test_seam_is_idempotent_and_exports_bounded_functions(self):
        staged = seam.patch_host_main(HOST_STUB)
        self.assertEqual(seam.patch_host_main(staged), staged)
        self.assertEqual(staged.count(seam.MARK), 1)
        for name in ("snesrecomp_desktop_product_get_display",
                     "snesrecomp_desktop_product_apply_display",
                     "snesrecomp_desktop_product_get_volume",
                     "snesrecomp_desktop_product_set_volume"):
            self.assertEqual(staged.count("int " + name + "("), 1, name)
        # Out-of-range requests are refused, never clamped silently.
        self.assertIn("fullscreen < 0 || fullscreen > 2", staged)
        self.assertIn("vsync < 0 || vsync > 2", staged)
        self.assertIn("percent < 0 || percent > 100", staged)
        # The seam sits AFTER the statics it uses and before the next code.
        self.assertLess(staged.index("static void ApplyLiveSettings"),
                        staged.index("snesrecomp_desktop_product_apply_display"))
        # A refused window transition is reported, never counted as applied,
        # and restores the previous settings without touching the window.
        self.assertIn("fullscreen_applied", staged)
        self.assertIn("if (!fullscreen_applied)", staged)
        self.assertIn("g_config.fullscreen = before_fullscreen;", staged)
        # A config write that did not land is read back and rolled back.
        self.assertIn("ProductConfigRecordsVolume(percent)", staged)
        self.assertIn("g_config.volume = previous;", staged)
        # Volume is made durable at once, so a hard kill keeps what was heard.
        self.assertIn("WriteConfigFile(g_active_config_file)", staged)
        # Reload is scoped to the framework mapping authority. Boot-time local
        # overrides remain an exclusion even if the file is removed later.
        self.assertIn("g_product_local_override_loaded = true;", staged)
        self.assertIn("if (g_product_local_override_loaded) return NULL;", staged)
        self.assertIn('g_active_config_file ? g_active_config_file : "config.ini"', staged)
        self.assertIn("ConfigReloadGamepadMap(path);", staged)
        self.assertIn("const GamepadInfo *gi = &g_gamepad[seat];", staged)
        self.assertIn("gi->joystick_id == -1", staged)
        for button in ("first", "second"):
            self.assertIn(f"(gi->modifiers & (1u << {button})) && gi->last_cmd[{button}]", staged)
        self.assertIn("snesrecomp_desktop_product_pad_pair_ready(seat, kGamepadBtn_A, kGamepadBtn_B)", staged)
        self.assertEqual(staged.count("int snesrecomp_desktop_product_pad_swap_ready("), 1)
        self.assertEqual(staged.count("const char *snesrecomp_desktop_product_pad_config("), 1)
        self.assertEqual(staged.count("void snesrecomp_desktop_product_reload_pad_config("), 1)
        # No guest, simulation or save code is reachable from here.
        for forbidden in ("RtlRunFrame", "g_ram", "g_sram", "SetPadButton",
                          "RtlWriteSram", "keybinds_init"):
            self.assertNotIn(forbidden, staged.split(seam.MARK, 1)[1]
                             .split(seam.ANCHOR)[0], forbidden)

    def test_a_moved_pinned_host_is_rejected_without_partial_change(self):
        for needed in ("static bool g_volume_changed;\n",
                       "static int VSyncInterval(void) { return 1; }\n",
                       seam.ANCHOR):
            with self.assertRaisesRegex(ValueError, "diverged"):
                seam.patch_host_main(HOST_STUB.replace(needed, ""))
        with self.assertRaisesRegex(ValueError, "diverged"):
            seam.patch_host_main(HOST_STUB + seam.ANCHOR)  # ambiguous anchor
        header = "int snesrecomp_desktop_frame_width(void);\n"
        staged = seam.patch_host_header(header)
        self.assertEqual(seam.patch_host_header(staged), staged)
        self.assertIn("snesrecomp_desktop_product_set_volume", staged)
        with self.assertRaisesRegex(ValueError, "diverged"):
            seam.patch_host_header("")

    def test_keyboard_seam_uses_framework_path_parser_and_polling(self):
        source = (
            "static char s_ini_path[512] = {0};\n"
            "static SDL_Scancode name_to_scancode(const char *name) { return 0; }\n"
            "void keybinds_init(const char *exe_path) {}\n"
            + seam.KEY_ANCHOR + "return 0;\n}\n")
        staged = seam.patch_keybinds(source)
        self.assertEqual(seam.patch_keybinds(staged), staged)
        self.assertEqual(staged.count(seam.KEY_MARK), 1)
        self.assertIn("return s_ini_path[0] ? s_ini_path : NULL;", staged)
        self.assertIn("SDL_Scancode sc = name_to_scancode(name);", staged)
        self.assertIn('if (len && strcmp(lower, "none")) return 0;', staged)
        self.assertIn("if (!SDL_GetKeyboardFocus()) return 0;", staged)
        self.assertIn("before >= count || after >= count", staged)
        self.assertIn("(!before || !keys[before]) && (!after || !keys[after])", staged)
        added = staged.split(seam.KEY_MARK, 1)[1].split(seam.KEY_ANCHOR, 1)[0]
        for forbidden in ("keybinds_save(", "keybinds_init(", "write_defaults(", "fopen("):
            self.assertNotIn(forbidden, added)
        header = seam.patch_keybinds_header(seam.KEY_HEADER_ANCHOR)
        self.assertEqual(seam.patch_keybinds_header(header), header)
        for name in ("keybinds_product_config_path", "keybinds_product_decode",
                     "keybinds_product_pair_released"):
            self.assertEqual(header.count(name), 1)
        with self.assertRaisesRegex(ValueError, "diverged"):
            seam.patch_keybinds(source.replace(seam.KEY_ANCHOR, ""))
        with self.assertRaisesRegex(ValueError, "diverged"):
            seam.patch_keybinds_header("")

    def test_capture_uses_raw_event_and_masks_only_copied_poll(self):
        source = (seam.ANCHOR + seam.CAPTURE_DOWN + seam.CAPTURE_UP +
                  seam.CAPTURE_POLL)
        staged = seam.patch_keyboard_capture(source)
        self.assertEqual(seam.patch_keyboard_capture(staged), staged)
        self.assertIn("((event).key.scancode)", staged)
        self.assertIn("((event).key.keysym.scancode)", staged)
        self.assertEqual(staged.count("if (ur_baldosa_product_keyboard_capture("), 2)
        self.assertIn("memcpy(product_keys, keys, n);", staged)
        self.assertIn("PollKeyboardControls(product_keys);", staged)
        self.assertIn("SDL_GetKeyboardState(&key_count);", staged)
        self.assertIn("g_netplay_exit_requested = 1;", staged)
        self.assertIn("ur_baldosa_product_keyboard_filter(product_keys", staged)
        self.assertNotIn("SDL_GetScancodeFromKey", staged)
        for anchor in (seam.CAPTURE_DOWN, seam.CAPTURE_UP, seam.CAPTURE_POLL):
            with self.assertRaisesRegex(ValueError, "diverged"):
                seam.patch_keyboard_capture(source.replace(anchor, ""))

    def test_plan_changes_nothing_when_any_file_is_missing(self):
        with tempfile.TemporaryDirectory() as d:
            game = Path(d)
            host = game / "snesrecomp/runner/src/desktop/host_main.c"
            host.parent.mkdir(parents=True)
            host.write_text(HOST_STUB + seam.CAPTURE_DOWN + seam.CAPTURE_UP + seam.CAPTURE_POLL, encoding="utf-8")
            with self.assertRaises(FileNotFoundError):
                seam.plan(game)
            self.assertEqual(host.read_text(encoding="utf-8"),
                             HOST_STUB + seam.CAPTURE_DOWN + seam.CAPTURE_UP + seam.CAPTURE_POLL)

    def test_native_root_binds_the_seam_and_hides_nothing_it_cannot_do(self):
        root = (ROOT / "tools/baldosa_native_modern_root.cpp").read_text()
        for name in ("snesrecomp_desktop_product_get_display",
                     "snesrecomp_desktop_product_apply_display",
                     "snesrecomp_desktop_product_get_volume",
                     "snesrecomp_desktop_product_set_volume"):
            self.assertIn(name, root)
        activation = root.split("void native_options_activate()", 1)[1].split("void ", 1)[0]
        self.assertLess(activation.index("snesrecomp_desktop_product_pad_pair_ready(seat, g_pad_swap_first, g_pad_swap_second)"),
                        activation.index("baldosa_publish_face_button_swap"))
        self.assertIn("RELEASE SELECTED BUTTONS", activation)
        self.assertIn("ModernRootDestination::Options", root.split(
            "kNativeRootAvailable", 1)[1].split(";", 1)[0])
        model = (ROOT / "native/product/baldosa_native_options.hpp").read_text()
        # Truthfulness: controls the pinned host does not honour are absent.
        for absent in ("vibration", "pause_on_focus",
                       "render_scale", "output_resolution", "presentation_fps"):
            self.assertNotIn("BaldosaOptionsRow::" + absent.title(), model)
        # Widescreen now has a real native materializer and a capable-host
        # visibility guard; a stored preference alone must not expose a row.
        self.assertIn("bool widescreen_supported = false", model)
        self.assertIn("if (model.host.widescreen_supported)", model)
        self.assertIn("if (!model.host.widescreen_supported) break;", model)
        self.assertIn("host.widescreen_supported = true;", root)
        self.assertIn("baldosa_options_widescreen(g_options)", root)
        self.assertIn("ur_ws_margins_prepare_frame(try_wide ? 1 : 0", root)
        self.assertIn("try_wide && ur_ws_margins_frame_ready()", root)
        # Ghost now has a real profile-local bridge; retain the truthfulness
        # requirement for anonymous/unsupported hosts and require actual CAS.
        self.assertIn("BaldosaOptionsRow::Ghost", model)
        self.assertIn("model.host.get_ghost && model.host.set_ghost", model)
        self.assertIn("if (model.ghost >= 0)", model)
        self.assertIn("model.host.set_ghost(model.host.ctx, next)", model)
        self.assertIn("ur_baldosa_modern_profile_get_ghost_target()", root)
        self.assertIn("ur_baldosa_modern_profile_set_ghost_target(target)", root)
        profile = (ROOT / "tools/baldosa_modern_profile_activation.cpp").read_text()
        self.assertIn("set_baldosa_native_profile_ghost_target(", profile)
        self.assertIn("options-v1.txt", model)
        # The active-racer selector file is never touched by a settings write.
        self.assertNotIn("host-state-v1.txt",
                         model.split("namespace ur::product {", 1)[1])


if __name__ == "__main__":
    unittest.main()
