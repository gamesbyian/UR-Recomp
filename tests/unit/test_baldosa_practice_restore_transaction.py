#!/usr/bin/env python3
"""Compile the actual native Practice restore function against failure-injected save-root hooks.

This is ROM-free transactional source coverage, not a Windows or original-game acceptance.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "tools/baldosa_native_modern_root.cpp"


def production_restore_function(source: str, marker: str = "bool restore_practice_session() {") -> str:
    start = source.index(marker)
    depth = 0
    for i in range(source.index("{", start), len(source)):
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if depth == 0:
                return source[start:i + 1]
    raise AssertionError("Unterminated native Practice restore function")


HARNESS_PREFIX = r'''
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <string_view>
#include <vector>
namespace ur::product { constexpr std::size_t kStockSramBytes = 8192; }
std::vector<std::uint8_t> memory(8192, 0x22);
std::uint8_t* g_sram = memory.data();
int g_sram_size = 8192;
bool g_practice_session_active = true;
int g_practice_repeat_track = 4;
unsigned g_practice_repeat_result_frames = 6;
std::vector<std::uint8_t> g_practice_sram_snapshot(8192, 0x11);
std::string g_practice_previous_save_root = "saves/profile-one";
std::string live_root = "practice-session";
bool refuse_set_root = false;
unsigned set_root_calls = 0;
void RtlSetSaveRoot(const char* requested) {
    ++set_root_calls;
    if (!refuse_set_root) live_root = requested ? requested : "";
}
const char* RtlSaveRoot() { return live_root.c_str(); }
'''

HARNESS_SUFFIX = r'''
int main() {
    // If the host refuses the original root, do not overwrite live guest SRAM
    // with the career snapshot while the scratch root is still selected.
    refuse_set_root = true;
    assert(!restore_practice_session());
    assert(std::all_of(memory.begin(), memory.end(), [](auto b){ return b == 0x22; }));
    assert(live_root == "practice-session");
    assert(g_practice_session_active);
    assert(g_practice_sram_snapshot.size() == 8192);
    assert(g_practice_previous_save_root == "saves/profile-one");
    assert(g_practice_repeat_track == 4 && g_practice_repeat_result_frames == 6);

    // A later acknowledged restoration commits the exact snapshot once.
    refuse_set_root = false;
    assert(restore_practice_session());
    assert(std::all_of(memory.begin(), memory.end(), [](auto b){ return b == 0x11; }));
    assert(live_root == "saves/profile-one");
    assert(!g_practice_session_active);
    assert(g_practice_sram_snapshot.empty());
    assert(g_practice_previous_save_root.empty());
    assert(g_practice_repeat_track == -1 && g_practice_repeat_result_frames == 0);

    // A malformed snapshot must not even attempt a save-root switch.
    g_practice_session_active = true;
    g_practice_previous_save_root = "saves/profile-two";
    g_practice_sram_snapshot.assign(8191, 0x33);
    std::fill(memory.begin(), memory.end(), 0x44);
    live_root = "practice-session";
    const unsigned before = set_root_calls;
    assert(!restore_practice_session());
    assert(set_root_calls == before);
    assert(live_root == "practice-session");
    assert(std::all_of(memory.begin(), memory.end(), [](auto b){ return b == 0x44; }));
    return 0;
}
'''


ABORT_HARNESS = r'''
#include "widescreen_output_composition.hpp"
std::uint8_t g_ram[0x20000]{};
int g_practice_target_track = 0;
int g_practice_launch = 1;
bool g_named_profile_stale = false;
bool g_visible = true;
bool g_stock_handed_off = false;
bool g_ever_entered_stock = false;
unsigned g_handed_off_players = 1;
bool g_handed_off_vs = true;
bool g_handed_off_saw_race = true;
unsigned g_handed_off_invalid_menu = 0xd7u;
unsigned g_handed_off_invalid_streak = 7u;
bool host_focus = true;
unsigned cancel_calls = 0;
unsigned replay_cancel_calls = 0;
void cancel_private_replay(const char*) { ++replay_cancel_calls; }
std::string g_root_notice;
void ur_baldosa_product_cancel_stock_menu_input() { ++cancel_calls; }
void ur_baldosa_product_set_host_focus(int owned) { host_focus = owned != 0; }
'''

ABORT_MAIN = r'''
int main() {
    // The incorrect race must remain on scratch SRAM, never career.
    g_ram[0x0313] = 1;
    g_ram[0x009f] = 0x99;
    practice_route_abort("wrong_source_course");
    assert(g_practice_session_active && live_root == "practice-session");
    assert(set_root_calls == 0 && memory[0] == 0x22);
    assert(!g_visible && g_stock_handed_off && g_ever_entered_stock);
    assert(g_handed_off_players == 0 && !g_handed_off_vs && !g_handed_off_saw_race && !host_focus);
    assert(g_handed_off_invalid_menu == 0x100u && g_handed_off_invalid_streak == 0u);
    assert(g_practice_launch == 0 && g_practice_target_track == -1);
    assert(g_practice_repeat_track == -1 && g_practice_repeat_result_frames == 0);
    assert(cancel_calls == 1 && replay_cancel_calls == 1);
    // A menu-to-race transition is also unsafe even before race=1.
    g_ram[0x0313] = 0;
    g_ram[0x009f] = 0x3c;
    practice_route_abort("cancelled");
    assert(g_practice_session_active && set_root_calls == 0);
    assert(replay_cancel_calls == 2);
    assert(memory[0] == 0x22);
    // A raw D7 alias before GO is not a frontend MAIN observation.
    g_ram[0x009f] = 0xd7;
    g_ram[0x0053] = 0x10;
    g_ram[0x0054] = 0x86;
    practice_route_abort("cancelled");
    assert(g_practice_session_active && live_root == "practice-session");
    assert(set_root_calls == 0 && memory[0] == 0x22);
    assert(!g_visible && g_stock_handed_off && !host_focus);
    assert(g_handed_off_players == 0 && !g_handed_off_saw_race);
    assert(replay_cancel_calls == 3);
    // A genuine frontend MAIN permits the existing transactional restoration.
    g_ram[0x0053] = 0x0c;
    g_ram[0x0054] = 0xf6;
    practice_route_abort("cancelled");
    assert(!g_practice_session_active && live_root == "saves/profile-one");
    assert(set_root_calls == 1 && memory[0] == 0x11);
    assert(replay_cancel_calls == 4);
    return 0;
}
'''


class PracticeRestoreTransactionTests(unittest.TestCase):
    def test_practice_confirmation_refusal_and_retry(self):
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler:
            self.skipTest("No C++17 compiler")
        source = SOURCE.read_text(encoding="utf-8")
        choose = production_restore_function(source, "void choose() {")
        start = choose.index("    if (g_practice_picker.visible) {")
        end = choose.index("    if (g_existing_switch_open)", start)
        harness = r'''
#include <cassert>
#include <cctype>
#include <cstdio>
#include <string>
#include "quick_practice_available_selection.hpp"
#include "quick_practice_launch.hpp"
using namespace ur::product;
QuickPracticeAvailability available = quick_practice_all_tracks();
QuickPracticeSelection g_practice_picker{};
QuickPracticeLaunchState g_practice_launch{};
int g_practice_target_track = -1;
int g_practice_input_gap = 0;
std::string g_root_notice;
bool allow_sandbox = false;
unsigned sandbox_calls = 0;
bool profile_playable = true;
bool named_profile_still_playable() {
    if (!profile_playable) g_root_notice = "RACER CHANGED - RESTART GAME";
    return profile_playable;
}
QuickPracticeAvailability native_practice_availability() { return available; }
bool begin_practice_session() { ++sandbox_calls; return allow_sandbox; }
'''
        main = r'''
int main() {
    // Profile authority can expire while the picker is open. Its modal
    // obscures the root notice, so refusal must return to the root.
    profile_playable = false;
    g_practice_picker = open_available_quick_practice_selection(0, available);
    confirm();
    assert(!g_practice_picker.visible);
    assert(g_root_notice == "RACER CHANGED - RESTART GAME");
    assert(sandbox_calls == 0 && g_practice_target_track == -1);
    assert(g_practice_launch.stage == QuickPracticeLaunchStage::Idle);

    // Model a fresh admitted profile on a later boot, then retain all
    // existing scratch-refusal, retry and availability regressions.
    profile_playable = true;
    g_root_notice.clear();
    g_practice_picker = open_available_quick_practice_selection(0, available);
    confirm();
    assert(sandbox_calls == 1);
    assert(!g_practice_picker.visible);
    assert(g_root_notice == "PRACTICE SAVE UNAVAILABLE");
    assert(g_practice_target_track == -1);
    assert(g_practice_launch.stage == QuickPracticeLaunchStage::Idle);

    // A newly opened picker is usable after the refusal is resolved.
    allow_sandbox = true;
    g_root_notice.clear();
    g_practice_picker = open_available_quick_practice_selection(0, available);
    confirm();
    assert(sandbox_calls == 2 && !g_practice_picker.visible);
    assert(g_practice_target_track == 0);
    assert(g_practice_launch.stage == QuickPracticeLaunchStage::AwaitMain);

    // A changed availability snapshot may normalize, but must not admit
    // another course until a fresh confirmation.
    g_practice_launch = {};
    g_practice_target_track = -1;
    g_practice_picker = open_available_quick_practice_selection(0, available);
    available = quick_practice_set_track_available(quick_practice_no_tracks(), 5, true);
    confirm();
    assert(sandbox_calls == 2 && g_practice_picker.visible);
    assert(g_practice_picker.picker.track_id == 5);
    assert(g_practice_launch.stage == QuickPracticeLaunchStage::Idle);
    available = quick_practice_no_tracks();
    confirm();
    assert(sandbox_calls == 2 && !g_practice_picker.visible);
    assert(g_root_notice == "NO PRACTICE COURSES AVAILABLE");
    assert(g_practice_target_track == -1);
}
'''
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cpp = root / "confirm.cpp"
            binary = root / "confirm"
            cpp.write_text(harness + "\nvoid confirm() {\n" +
                           choose[start:end] + "}\n" + main, encoding="utf-8")
            subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra",
                            "-Werror", "-pedantic", "-I",
                            str(ROOT / "native/product"), str(cpp), "-o", str(binary)],
                           check=True, capture_output=True, text=True)
            subprocess.run([str(binary)], check=True, capture_output=True, text=True)

    def test_failed_root_restore_does_not_commit_sram(self):
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler:
            self.skipTest("No C++17 compiler")
        body = production_restore_function(SOURCE.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cpp = root / "restore.cpp"
            binary = root / "restore"
            cpp.write_text(HARNESS_PREFIX + "\n" + body + "\n" + HARNESS_SUFFIX,
                           encoding="utf-8")
            subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra",
                            "-Werror", "-pedantic", str(cpp), "-o", str(binary)],
                           check=True, capture_output=True, text=True)
            subprocess.run([str(binary)], check=True, capture_output=True, text=True)


    def test_route_abort_retains_scratch_through_live_race_and_transition(self):
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler:
            self.skipTest("No C++17 compiler")
        source = SOURCE.read_text(encoding="utf-8")
        restore = production_restore_function(source)
        abort = production_restore_function(source, "void practice_route_abort(const char* reason) {")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cpp = root / "abort.cpp"
            binary = root / "abort"
            reset = production_restore_function(source, "void reset_handoff_invalid_menu() {")
            cpp.write_text(HARNESS_PREFIX + restore + ABORT_HARNESS + reset + abort + ABORT_MAIN,
                           encoding="utf-8")
            subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra",
                            "-Werror", "-pedantic", "-I",
                            str(ROOT / "native/product"), str(cpp), "-o", str(binary)],
                           check=True, capture_output=True, text=True)
            subprocess.run([str(binary)], check=True, capture_output=True, text=True)


    def test_settled_single_player_handoff_and_immediate_two_player_revocation(self):
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler:
            self.skipTest("No C++17 compiler")
        source = SOURCE.read_text(encoding="utf-8")
        reset = production_restore_function(source, "void reset_handoff_invalid_menu() {")
        start = source.index("    if (g_visible || g_handed_off_players != 1u)")
        # This fixture exercises seat revocation only; the independent MAIN
        # reentry observer has its own runtime and source-contract coverage.
        end = source.index("    if (stock_main_reentry_observed())", start)
        constant = next(line for line in source.splitlines()
                        if line.startswith("constexpr unsigned kSinglePlayerInvalidMenuSettleFrames"))
        harness = r'''
#include <cassert>
#include <cstdint>
#include "widescreen_output_composition.hpp"
std::uint8_t g_ram[0x20000]{};
bool g_visible = false;
unsigned g_handed_off_players = 1u;
bool g_handed_off_vs = false;
bool g_handed_off_saw_race = false;
unsigned g_handed_off_invalid_menu = 0x100u;
unsigned g_handed_off_invalid_streak = 0u;
struct Join { unsigned cancels = 0; void cancel() { ++cancels; } } g_two_seat_join;
struct Tournament { unsigned abandons = 0; void abandon_unsettled() { ++abandons; } } g_tournament_host;
'''
        main = r'''
void sample(unsigned menu, unsigned race, unsigned frames, bool frontend = true) {
    g_ram[0x0053] = frontend ? 0x0c : 0x10;
    g_ram[0x0054] = frontend ? 0xf6 : 0x86;
    g_ram[0x009f] = menu;
    g_ram[0x0313] = race;
    for (unsigned i = 0; i < frames; ++i) observe();
}
void seat(unsigned players, bool versus = false) {
    g_handed_off_players = players;
    g_handed_off_vs = versus;
    g_handed_off_saw_race = false;
    reset_handoff_invalid_menu();
}
int main() {
    // Real Switcher aliases are isolated observations, not new ownership.
    sample(0xd7, 0, 1);
    sample(0x99, 0, 1);
    sample(0x3d, 0, 1);
    sample(0x99, 1, 1);
    assert(g_handed_off_players == 1 && g_handed_off_saw_race);
    assert(g_two_seat_join.cancels == 0);
    // A genuinely settled post-race setup must revoke authority.
    sample(0x3c, 0, 7);
    assert(g_handed_off_players == 1);
    sample(0x3c, 0, 1);
    assert(g_handed_off_players == 0 && g_two_seat_join.cancels == 1);
    assert(!g_handed_off_saw_race && g_handed_off_invalid_streak == 0);
    // Changing aliases, active frames and visible root interrupt the streak.
    seat(1);
    sample(0xd7, 0, 7);
    sample(0x3d, 0, 7);
    sample(0x3d, 1, 1);
    sample(0x3d, 0, 7);
    assert(g_handed_off_players == 1 && g_two_seat_join.cancels == 1);
    g_visible = true;
    observe();
    g_visible = false;
    sample(0x3d, 0, 7);
    assert(g_handed_off_players == 1);
    sample(0x3d, 0, 1);
    assert(g_handed_off_players == 0 && g_two_seat_join.cancels == 2);
    seat(1);
    sample(0xd7, 0, 8);
    assert(g_handed_off_players == 0 && g_two_seat_join.cancels == 3);
    // Scratch aliases before GO cannot revoke either confirmed seat.
    seat(2);
    sample(0x3c, 0, 8, false);
    sample(0xd7, 0, 8, false);
    sample(0x3c, 1, 1);
    assert(g_handed_off_players == 2 && g_two_seat_join.cancels == 3);
    // Real inactive frontend two-seat revocation remains immediate.
    seat(2);
    sample(0x3c, 0, 1);
    assert(g_handed_off_players == 0 && g_two_seat_join.cancels == 4);
    seat(2);
    sample(0xd7, 0, 1);
    assert(g_handed_off_players == 0 && g_two_seat_join.cancels == 5);
    assert(g_tournament_host.abandons == 5);
    // VS setup is not a departure from VS, but ordinary Match is.
    seat(2, true);
    sample(0x3e, 0, 1);
    assert(g_handed_off_players == 2 && g_handed_off_vs);
    sample(0x3d, 0, 1);
    assert(g_handed_off_players == 0 && !g_handed_off_vs);
    assert(g_two_seat_join.cancels == 6);
    // Ordinary Match must not retain authority after entering VS.
    seat(2);
    sample(0x3e, 0, 1);
    assert(g_handed_off_players == 0 && !g_handed_off_vs);
    assert(g_two_seat_join.cancels == 7 && g_tournament_host.abandons == 7);
}
'''
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cpp = root / "handoff.cpp"
            binary = root / "handoff"
            cpp.write_text(harness + constant + "\n" + reset +
                           "\nvoid observe() {\n" + source[start:end] + "}\n" + main,
                           encoding="utf-8")
            subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra",
                            "-Werror", "-pedantic", "-I",
                            str(ROOT / "native/product"), str(cpp), "-o", str(binary)],
                           check=True, capture_output=True, text=True)
            subprocess.run([str(binary)], check=True, capture_output=True, text=True)


if __name__ == "__main__":
    unittest.main()
