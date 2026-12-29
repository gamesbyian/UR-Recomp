#!/usr/bin/env python3
"""Focus-loss / disconnect pause in the integrated Baldosa product."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import run_baldosa_lifecycle_pause_acceptance as runner

LIFECYCLE = ROOT / "tools" / "baldosa_native_pause_lifecycle.cpp"


def body(source: str, start: str, end: str) -> str:
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


def smoke_log(mode: str, *, result="pass", detail="paused_frozen_resumed",
              reason=None, seat=1, notice=None, ticks=40, after=10,
              pause=True) -> str:
    reason = reason or runner.REASON[mode]
    if notice is None:
        notice = f"P{seat} CONTROLLER DISCONNECTED" if mode == "disconnect" else "-"
    lines = []
    if pause:
        lines.append(f"UR_BALDOSA_LIFECYCLE_PAUSE reason={reason} seat={seat} "
                     f"applied=1 notice={notice}")
    lines.append(f"UR_BALDOSA_LIFECYCLE_PAUSE_SMOKE mode={mode} result={result} "
                 f"detail={detail} race_frames=31 paused_ticks={ticks} "
                 f"frames_after_resume={after}")
    return "\n".join(lines) + "\n"


class BaldosaHostLifecyclePauseTests(unittest.TestCase):
    def test_native_policy_contract(self):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "lifecycle-pause-test"
            subprocess.run(
                ["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic",
                 "-I", str(ROOT / "native" / "product"),
                 str(ROOT / "tests" / "native" / "baldosa_host_lifecycle_pause_test.cpp"),
                 "-o", str(exe)],
                check=True)
            subprocess.run([str(exe)], check=True)

    def test_pause_options_use_native_unicode_root(self):
        source = LIFECYCLE.read_text(encoding="utf-8")
        self.assertIn('#include "baldosa_native_options_user_root.hpp"', source)
        self.assertEqual(source.count("baldosa_native_options_user_path_utf8()"), 3)
        # The third use is the isolated Off smoke transaction, not a new
        # production settings authority. Check its path and CAS explicitly.
        continuation = body(source, 'const char* off = std::getenv("UR_BALDOSA_FOCUS_OFF_CONTINUATION");',
                            "g_lps_stage = 9;")
        self.assertIn("const auto path = baldosa_native_options_user_path_utf8();", continuation)
        self.assertIn("baldosa_options_detail::read_state(path, current)", continuation)
        self.assertIn("next.settings.pause_on_focus_loss = false;", continuation)
        self.assertIn("save_host_product_state_file_if_current(path, current, next)", continuation)
        self.assertNotIn('std::getenv("SNESRECOMP_USER_DATA_DIR")', source)
        focus = body(source, "bool load_focus_pause_setting() {", "\n}\n")
        self.assertIn("load_host_product_state_file(options_path)", focus)
        self.assertIn("if (options_path.empty())", focus)
        adoption = body(source, "void adopt_live_display_change() {", "\n}\n")
        self.assertIn("baldosa_options_adopt_live_display(", adoption)
        self.assertIn("options_path, fullscreen, vsync", adoption)

    def test_unicode_user_root_reads_and_updates_real_host_state(self):
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler:
            self.skipTest("C++17 compiler unavailable")
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / ("pause-user-root.exe" if os.name == "nt"
                                      else "pause-user-root")
            files = [
                ROOT / "tests/native/baldosa_native_pause_user_root_test.cpp",
                *[ROOT / "native/product" / name for name in (
                    "output_resolution_policy.cpp",
                    "host_product_state.cpp",
                    "host_product_store.cpp",
                )],
            ]
            built = subprocess.run(
                [compiler, "-std=c++17", "-O0", "-Wall", "-Wextra",
                 "-Werror", "-pedantic", "-pthread",
                 "-I", str(ROOT / "native/product"),
                 *map(str, files), "-o", str(exe)],
                capture_output=True, text=True, timeout=180)
            self.assertEqual(built.returncode, 0, built.stderr + built.stdout)
            env = os.environ.copy()
            env["SNESRECOMP_USER_DATA_DIR"] = str(
                Path(directory) / "測試_日本語_Ω")
            run = subprocess.run(
                [str(exe)], env=env, capture_output=True,
                text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr + run.stdout)
            self.assertIn("PASS: Unicode user root", run.stdout)

    def test_pause_is_decided_at_the_completed_frame_boundary(self):
        source = LIFECYCLE.read_text(encoding="utf-8")
        frame = body(source, 'extern "C" void ur_baldosa_product_after_run_frame(',
                     "\n}\n")
        observe = frame.index("ur_modern_session_observe_race_active(")
        self.assertLess(observe, frame.index("apply_host_lifecycle_pause();"))

    def test_pause_uses_the_ordinary_session_command_only(self):
        source = LIFECYCLE.read_text(encoding="utf-8")
        glue = body(source, "void apply_host_lifecycle_pause() {", "\n}\n")
        self.assertIn("ur_modern_session_pause(g_modern_session)", glue)
        self.assertIn("reset_native_pause_menu_on_open();", glue)
        self.assertIn("in.pause_surface = g_modern_session && g_native_live_race;", glue)
        # Authentic is never Modern, so the shared policies never pause it.
        self.assertIn("physical_modern_enabled() ? ur::product::ExecutionMode::Modern", glue)
        self.assertIn("snesrecomp_desktop_product_seat_source(seat)", glue)
        # Scripted automation has no player to resume a focus pause.
        self.assertIn("!snesrecomp_desktop_product_input_scripted()", glue)
        for forbidden in ("g_ram[", "g_sram", "keybinds_", "RtlRunFrame",
                          "snesrecomp_desktop_product_set_paused"):
            self.assertNotIn(forbidden, glue, forbidden)

    def test_smoke_is_inert_unless_requested(self):
        source = LIFECYCLE.read_text(encoding="utf-8")
        self.assertIn('std::getenv("UR_BALDOSA_LIFECYCLE_PAUSE_SMOKE")', source)
        self.assertIn("if (!lifecycle_smoke_mode() || g_lps_stage == 5) return;", source)
        # Controller-only Resume has one additional, bounded paused stage
        # while SDL dispatches the Confirm edge. Disabled smoke must still
        # return before any state observation, and legacy modes must bypass it.
        smoke_tick = body(source, "void lifecycle_pause_smoke_tick() {", "\n}\n")
        self.assertEqual(smoke_tick.splitlines()[1:3], [
            "#if SNESRECOMP_SDL3",
            "    if (!lifecycle_smoke_mode()) return;",
        ])
        pending = body(smoke_tick,
                       "if (g_lps_mode >= 4 && g_lps_stage == 4 &&",
                       "    if (g_lps_stage != 3) return;")
        self.assertIn("snesrecomp_desktop_product_is_paused()) {", pending)
        self.assertIn("if (std::memcmp(g_ram, g_lps_frozen, sizeof(g_lps_frozen)) != 0)", pending)
        self.assertIn('return lifecycle_smoke_finish("fail", "guest_advanced_while_confirm_pending");', pending)
        self.assertIn("if (++g_lps_resume_wait >= 20)", pending)
        self.assertIn('return lifecycle_smoke_finish("fail", "return_controller_resume_timeout");', pending)
        self.assertLess(smoke_tick.index("if (g_lps_stage != 3) return;"),
                        smoke_tick.index("++g_lps_ticks;"))
        tick = body(source, 'extern "C" void ur_baldosa_product_host_tick(void) {', "\n}\n")
        # Production lifecycle observations must refresh before the smoke
        # samples notices, even when no guest frame completes. The only
        # permitted pre-smoke work is the root modal tick and the session-guarded policy call.
        prefix = tick.split("    lifecycle_pause_smoke_tick();", 1)[0]
        self.assertEqual(
            [line.strip() for line in prefix.splitlines()[1:]
             if line.strip() and not line.lstrip().startswith("//")],
            [
                "ur_baldosa_modern_root_host_tick();",
                "if (g_modern_session && ur_modern_session_is_paused(g_modern_session))",
                "apply_host_lifecycle_pause();",
            ],
        )
        self.assertEqual(tick.count("ur_baldosa_modern_root_host_tick();"), 1)
        root = (ROOT / "tools" / "baldosa_native_modern_root.cpp").read_text(encoding="utf-8")
        modal = body(root, 'extern "C" void ur_baldosa_modern_root_host_tick(void) {', "\n}\n")
        self.assertIn("configured() && g_visible && g_records_open", modal)
        self.assertIn("if (!wanted || !g_records_backdrop_width ||", modal)
        self.assertLess(modal.index("snesrecomp_desktop_product_set_paused(1)"),
                        modal.index("g_records_modal_paused = true;"))
        self.assertIn("std::memcmp(g_ram, g_records_frozen_ram.data()", modal)
        self.assertEqual(tick.count("apply_host_lifecycle_pause();"), 1)
        self.assertEqual(tick.count("lifecycle_pause_smoke_tick();"), 1)
        self.assertLess(tick.index("lifecycle_pause_smoke_tick();"),
                        tick.index("if (!smoke_enabled()"))

    def test_runner_accepts_only_the_matching_pause(self):
        for mode in ("disconnect", "focus"):
            self.assertEqual(runner.verify_log(smoke_log(mode), mode)["result"], "pass")
        with self.assertRaisesRegex(ValueError, "failed"):
            runner.verify_log(smoke_log("disconnect", result="fail",
                                        detail="no_pause_within_60_frames",
                                        pause=False), "disconnect")
        with self.assertRaisesRegex(ValueError, "wrong"):
            runner.verify_log(smoke_log("focus", reason="controller_disconnect"), "focus")
        with self.assertRaisesRegex(ValueError, "name its seat"):
            runner.verify_log(smoke_log("disconnect", notice="-"), "disconnect")
        with self.assertRaisesRegex(ValueError, "frozen"):
            runner.verify_log(smoke_log("focus", ticks=3), "focus")
        with self.assertRaisesRegex(ValueError, "exactly one"):
            runner.verify_log(smoke_log("focus") + smoke_log("focus").splitlines()[0] + "\n",
                              "focus")
        with self.assertRaisesRegex(ValueError, "expected one"):
            runner.verify_log(smoke_log("focus"), "disconnect")

    def test_focus_driver_requires_off_continuation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            exe, rom, script = (root / name for name in ("game", "rom", "script"))
            for file in (exe, rom, script):
                file.write_bytes(b"fixture")
            for i, (mode, detail, accepted) in enumerate((
                ("focus", "paused_frozen_resumed", False),
                ("focus", "paused_frozen_resumed_off_advanced", True),
                ("disconnect", "paused_frozen_resumed", True),
            )):
                with self.subTest(mode=mode, detail=detail):
                    result = subprocess.CompletedProcess([], 0, smoke_log(mode, detail=detail), "")
                    with patch.object(runner.subprocess, "run", return_value=result) as launch:
                        args = (exe, rom, script, root / str(i), mode, "windows", 5, False)
                        if accepted:
                            receipt = runner.run(*args)
                            if mode == "focus":
                                self.assertEqual(receipt["focus_off_unfocused_race_frames"], 10)
                            else:
                                self.assertNotIn("focus_off_unfocused_race_frames", receipt)
                        else:
                            with self.assertRaisesRegex(ValueError, "missing persisted Focus Pause Off"):
                                runner.run(*args)
                        self.assertEqual(launch.call_args.kwargs["env"]["UR_BALDOSA_FOCUS_OFF_CONTINUATION"],
                                         "1" if mode == "focus" else "0")

    def test_not_exercised_focus_is_explicit_and_opt_in(self):
        log = smoke_log("focus", result="not_exercised",
                        detail="window_never_focused", pause=False)
        with self.assertRaisesRegex(ValueError, "not exercised"):
            runner.verify_log(log, "focus")
        self.assertEqual(runner.verify_log(log, "focus", True)["result"], "not_exercised")
        # Disconnect never has a not-exercised escape hatch.
        dlog = smoke_log("disconnect", result="not_exercised", detail="x", pause=False)
        with self.assertRaisesRegex(ValueError, "not exercised"):
            runner.verify_log(dlog, "disconnect", True)


if __name__ == "__main__":
    unittest.main()
