import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


class QuickPracticeLaunchCppTests(unittest.TestCase):
    def test_windows_host_observes_menu_during_release_gap(self):
        root = (ROOT / "tools" / "baldosa_native_modern_root.cpp").read_text(
            encoding="utf-8")
        gap = root.split("    if (g_practice_input_gap > 0 && !in_race) {", 1)[1].split(
            "    const QuickPracticeLaunchObservation observation{", 1)[0]
        self.assertIn("quick_practice_launch_observe_source_menu(", gap)
        self.assertIn("g_ram[0x009f]", gap)
        self.assertLess(gap.index("quick_practice_launch_observe_source_menu("),
                        gap.index("--g_practice_input_gap;"))
        # Requiring the pure state-machine helper in the real Windows root
        # prevents a model-only fix that misses transitions inside the gap.

    def test_replay_does_not_arm_sandbox_during_idle_demo(self):
        root = (ROOT / "tools" / "baldosa_native_modern_root.cpp").read_text(
            encoding="utf-8")
        action = root.split("void adjust(int delta) {", 1)[1].split(
            "if (g_practice_picker.visible", 1)[0]
        self.assertIn("g_records_replay_pending = true;", action)
        self.assertIn("g_records_open = false;", action)
        self.assertNotIn("g_private_replay.arm_profile_record(", action)
        self.assertNotIn("begin_practice_session()", action)
        pending = root.split("void start_pending_records_replay() {", 1)[1].split("\nvoid back()", 1)[0]
        arm = pending.index("g_private_replay.arm_profile_record(")
        self.assertLess(pending.index("if (!g_records_replay_pending || g_records_modal_paused) return;"), arm)
        self.assertLess(pending.index("if (!replay_source_main_ready() || !original_stock_attract_source_ready())"), arm)
        self.assertLess(arm, pending.index("begin_practice_session()"))
        guard = root.split("bool replay_source_main_ready() noexcept {", 1)[1].split("}", 1)[0]
        self.assertIn("kQuickPracticeMenuSettleObservations", guard)
        self.assertIn("source_main_observed()", guard)
        observed = root.split("bool source_main_observed() noexcept {", 1)[1].split("}", 1)[0]
        self.assertIn("g_ram[0x0313u] != 1u", observed)
        self.assertIn("ur::product::qualified_stock_frontend_menu(", observed)
        self.assertIn("g_ram[0x009fu], g_ram[0x0053u], g_ram[0x0054u]) == 0xd7u", observed)
        abort = root.split("void practice_route_abort(const char* reason) {", 1)[1].split(
            "practice_rejected=", 1)[0]
        self.assertIn("cancel_private_replay(reason);", abort)

    def test_arbitrary_course_launch_machine(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = pathlib.Path(tmp) / "quick-practice-launch-test"
            subprocess.run(
                [
                    "g++",
                    "-std=c++17",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-pedantic",
                    "-I",
                    str(ROOT / "native/product"),
                    str(ROOT / "tests/native/quick_practice_launch_test.cpp"),
                    "-o",
                    str(exe),
                ],
                cwd=ROOT,
                check=True,
            )
            subprocess.run([str(exe)], cwd=ROOT, check=True)


if __name__ == "__main__":
    unittest.main()
