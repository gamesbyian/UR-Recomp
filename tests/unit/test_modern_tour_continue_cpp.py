import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


class ModernTourContinueCppTests(unittest.TestCase):
    def test_continue_route_uses_stock_menu_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = pathlib.Path(tmp) / "modern-tour-continue-test"
            subprocess.run(
                [
                    "g++",
                    "-std=c++17",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-pedantic",
                    "-I",
                    str(ROOT / "native" / "product"),
                    str(ROOT / "tests" / "native" / "modern_tour_continue_test.cpp"),
                    "-o",
                    str(exe),
                ],
                cwd=ROOT,
                check=True,
            )
            subprocess.run([str(exe)], cwd=ROOT, check=True)

    def test_native_career_rejects_unowned_main_and_rider_aliases(self):
        root = (ROOT / "tools" / "baldosa_native_modern_root.cpp").read_text(
            encoding="utf-8")
        begin = root.split("bool begin_native_tour_route(", 1)[1].split(
            "g_tour_route_snapshot.assign", 1)[0]
        self.assertIn("!source_main_observed()", begin)
        observer = root.split("void observe_native_tour_guest() {", 1)[1].split(
            '\nextern "C" void ur_baldosa_modern_root_stock_observe_guest', 1)[0]
        self.assertIn("route_source_menu(\n"
                      "        g_ram[0x009f], g_ram[0x0053], g_ram[0x0054]);",
                      observer)
        self.assertIn("{source_menu, g_ram[0x009b], in_race}", observer)
        helper = "constexpr std::uint8_t route_source_menu(" + root.split(
            "constexpr std::uint8_t route_source_menu(", 1)[1].split(
            "\nvoid observe_practice_guest()", 1)[0]
        source = (
            '#include "modern_tour_continue.hpp"\n'
            '#include "widescreen_output_composition.hpp"\n'
            '#include <cassert>\n' + helper + r"""
using namespace ur::product;
int main() {
    for (auto intent : {ModernTourEntryIntent::Resume,
                        ModernTourEntryIntent::Restart,
                        ModernTourEntryIntent::NextEvent}) {
        for (auto stage : {ModernTourContinueStage::AwaitMain,
                           ModernTourContinueStage::AwaitRider}) {
            auto state = begin_modern_tour_continue(0);
            state.intent = intent;
            state.stage = stage;
            const auto menu = stage == ModernTourContinueStage::AwaitMain
                ? 0xd7 : 0x3c;
            const auto owned = route_source_menu(menu, 0x0c, 0xf6);
            const auto alias = route_source_menu(menu, 0x10, 0x86);
            assert(owned == menu && alias == 0);
            for (unsigned i = 0; i < 59; ++i) {
                auto step = advance_modern_tour_continue(state, {owned, 0, false});
                assert(step.input == QuickPracticeMenuInput::None);
                state = step.state;
            }
            assert(state.menu_settle_observations == 59);
            for (unsigned i = 0; i < 60; ++i) {
                auto step = advance_modern_tour_continue(state, {alias, 0, false});
                assert(step.input == QuickPracticeMenuInput::None);
                assert(step.state.menu_settle_observations == 0);
                assert(!step.track_select_ready);
                state = step.state;
            }
            for (unsigned i = 0; i < 60; ++i) {
                auto step = advance_modern_tour_continue(state, {owned, 0, false});
                assert(step.input == (i == 59 ? QuickPracticeMenuInput::Accept
                                              : QuickPracticeMenuInput::None));
                state = step.state;
            }
        }
    }
    auto state = begin_modern_tour_continue(0);
    state.menu_settled = true;
    state.menu_settle_observations = 60;
    state.waiting_for_selection_change = true;
    state.selection_before_input = 2;
    state.release_observations = 0;
    auto step = advance_modern_tour_continue(state,
        {route_source_menu(0xd7, 0x10, 0x86), 0, false});
    assert(step.input == QuickPracticeMenuInput::None);
    assert(!step.state.menu_settled && !step.state.waiting_for_selection_change);
    assert(step.state.menu_settle_observations == 0);
    for (auto menu : {0x6d, 0xf6, 0x16})
        assert(route_source_menu(menu, 0x10, 0x86) == menu);
}
""")
        with tempfile.TemporaryDirectory() as tmp:
            cpp = pathlib.Path(tmp) / "career-ownership.cpp"
            exe = pathlib.Path(tmp) / "career-ownership"
            cpp.write_text(source, encoding="utf-8")
            subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                            "-I", str(ROOT / "native/product"), str(cpp),
                            "-o", str(exe)], cwd=ROOT, check=True)
            subprocess.run([str(exe)], cwd=ROOT, check=True)

    def test_tour_source_and_native_fixture_trigger_full_unit(self):
        workflow = (
            ROOT / ".github/workflows/tooling-unit-tests.yml"
        ).read_text(encoding="utf-8")
        # A C++-only tour patch must not silently skip the suite that
        # compiles and executes this exact production state machine.
        self.assertIn(
            '- "native/product/modern_tour_continue.hpp"', workflow)
        self.assertIn(
            '- "tests/native/modern_tour_continue_test.cpp"', workflow)
        self.assertIn('      - "tests/unit/**"', workflow)


if __name__ == "__main__":
    unittest.main()
