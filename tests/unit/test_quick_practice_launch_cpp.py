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
        self.assertIn("g_practice_launch, source_menu", gap)
        observer = root.split("void observe_practice_guest() {", 1)[1].split(
            "\n// A restart save", 1)[0]
        self.assertIn("practice_source_menu(\n"
                      "        g_ram[0x009f], g_ram[0x0053], g_ram[0x0054]);", observer)
        self.assertIn("source_menu, g_ram[0x009b], in_race,", observer)
        self.assertLess(gap.index("quick_practice_launch_observe_source_menu("),
                        gap.index("--g_practice_input_gap;"))
        # Requiring the pure state-machine helper in the real Windows root
        # prevents a model-only fix that misses transitions inside the gap.

    def test_native_practice_rejects_unowned_main_and_rider_aliases(self):
        root = (ROOT / "tools" / "baldosa_native_modern_root.cpp").read_text(
            encoding="utf-8")
        helper = "constexpr std::uint8_t practice_source_menu(" + root.split(
            "constexpr std::uint8_t practice_source_menu(", 1)[1].split(
            "\nvoid observe_practice_guest()", 1)[0]
        source = (
            '#include "quick_practice_launch.hpp"\n'
            '#include "widescreen_output_composition.hpp"\n'
            '#include <cassert>\n' + helper + r"""
using namespace ur::product;
int main() {
    for (auto stage : {QuickPracticeLaunchStage::AwaitMain,
                       QuickPracticeLaunchStage::AwaitRider}) {
        auto state = begin_quick_practice_launch(quick_practice_target_for_track(0));
        state.stage = stage;
        const auto menu = quick_practice_expected_source_menu(stage);
        const auto owned = practice_source_menu(menu, 0x0c, 0xf6);
        const auto alias = practice_source_menu(menu, 0x10, 0x86);
        assert(owned == menu && alias == 0);
        for (unsigned i = 0; i < 59; ++i) {
            auto step = advance_quick_practice_launch(state, {owned, 0, false, -1});
            assert(step.input == QuickPracticeLaunchInput::None);
            state = step.state;
        }
        assert(state.menu_settle_observations == 59);
        // A single alias at the gate cannot emit a menu edge.
        auto step = advance_quick_practice_launch(state, {alias, 0, false, -1});
        assert(step.input == QuickPracticeLaunchInput::None);
        assert(step.state.menu_settle_observations == 0);
        state = step.state;
        for (unsigned i = 0; i < 60; ++i) {
            step = advance_quick_practice_launch(state, {alias, 0, false, -1});
            assert(step.input == QuickPracticeLaunchInput::None);
            state = step.state;
        }
        for (unsigned i = 0; i < 60; ++i) {
            step = advance_quick_practice_launch(state, {owned, 0, false, -1});
            assert(step.input == (i == 59 ? QuickPracticeLaunchInput::Accept
                                          : QuickPracticeLaunchInput::None));
            state = step.state;
        }
    }
    auto state = begin_quick_practice_launch(quick_practice_target_for_track(0));
    state.menu_settled = true;
    state.menu_settle_observations = 60;
    state.waiting_for_selection_change = true;
    state = quick_practice_launch_observe_source_menu(
        state, practice_source_menu(0xd7, 0x10, 0x86));
    assert(!state.menu_settled && !state.waiting_for_selection_change);
    assert(state.menu_settle_observations == 0);
    // Other route stages retain their existing source observation contract.
    for (auto menu : {0x6d, 0xf6, 0x16})
        assert(practice_source_menu(menu, 0x10, 0x86) == menu);
}
""")
        with tempfile.TemporaryDirectory() as tmp:
            cpp = pathlib.Path(tmp) / "practice-ownership.cpp"
            exe = pathlib.Path(tmp) / "practice-ownership"
            cpp.write_text(source, encoding="utf-8")
            subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                            "-I", str(ROOT / "native/product"), str(cpp),
                            "-o", str(exe)], cwd=ROOT, check=True)
            subprocess.run([str(exe)], cwd=ROOT, check=True)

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
