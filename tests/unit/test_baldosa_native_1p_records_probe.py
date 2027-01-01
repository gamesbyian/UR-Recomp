#!/usr/bin/env python3
"""Pure contract tests for one real Win32 source-event product probe.

These synthetic log strings ONLY test admission, never constitute an event.
"""
from pathlib import Path
import sys
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import baldosa_native_1p_records_probe as probe


class NativeOnePlayerRecordsProbeTests(unittest.TestCase):
    def test_source_route_reuses_existing_guest_stock_entry(self):
        from baldosa_windows_native_pause_route import (
            native_modern_race_entry_script,
        )
        parent = native_modern_race_entry_script(1)
        script = probe.source_finish_script()
        self.assertTrue(script.startswith(parent.removesuffix("dump go\nquit\n")))
        self.assertIn("until16 0053 == 8610", script)
        self.assertIn("until 0E1F != 00", script)
        self.assertNotIn("until 009F == 99 12000", script)
        self.assertEqual(script.count("press right 1200"), 1)
        self.assertTrue(script.endswith("dump after-source-drive\nquit\n"))

    def test_real_result_requires_one_committed_guest_provenance(self):
        complete = (
            "UR_BALDOSA_MODERN_ROOT stock_entered players=1 menu=3c\n"
            "UR_BALDOSA_NATIVE_RUN CAPTURED=1 mode=race-1p "
            "profile=native-ci-rider course=course:01 "
            "input_frames=1300 inputs=2 path=one.urrun\n"
            "UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-1p "
            "race_host=500 result_host=2000 finish_ticks60=740 "
            "input_frames=1500 input_runs=2 published=1\n"
        )
        probe.source_result_published(complete)
        for broken in (
            complete.replace("published=1", "published=0"),
            complete.replace("finish_ticks60=740", "finish_ticks60=0"),
            complete.replace("course=course:01", "course=course:02"),
            complete.replace("race_host=500", "race_host=2500"),
            complete + complete,
            complete + "UR_BALDOSA_NATIVE_RUN SAVE_PENDING=1\n",
            complete.replace("UR_BALDOSA_NATIVE_RUN CAPTURED=1", "MISSING"),
        ):
            with self.subTest(broken=broken[-140:]):
                with self.assertRaises(ValueError):
                    probe.source_result_published(broken)

    def test_replay_raster_requires_border_ink_and_matching_receipt(self):
        for width in (256, 342):
            with self.subTest(width=width), tempfile.TemporaryDirectory() as temp:
                work = Path(temp)
                path = work / f"modern-native-replay-complete-{width}x224.pam"
                header = (f"P7\nWIDTH {width}\nHEIGHT 224\nDEPTH 4\nMAXVAL 255\n"
                          "TUPLTYPE RGB_ALPHA\nENDHDR\n").encode("ascii")
                pixels = bytearray(width * 224 * 4)
                left = (width - 192) // 2
                def paint(x, y):
                    offset = (y * width + x) * 4
                    pixels[offset:offset + 4] = bytes.fromhex("f8f800ff")
                for y in (193, 213):
                    for x in range(left, left + 192):
                        paint(x, y)
                def save():
                    path.write_bytes(header + pixels)
                    fnv = 1469598103934665603
                    for byte in pixels:
                        fnv = ((fnv ^ byte) * 1099511628211) & 0xffffffffffffffff
                    return ("UR_BALDOSA_MODERN_TITLE native_capture=1 stage=replay-complete "
                            f"guest_frame=123 raster={width}x224 rgba_fnv1a64={fnv:016x} "
                            f"path={path}\n")
                with self.assertRaises(ValueError):
                    probe.replay_result_raster(work, save())
                for y in range(199, 204):
                    for x in range(left + 13, left + 50):
                        paint(x, y)
                receipt = save()
                self.assertEqual(probe.replay_result_raster(work, receipt)["source_width"], width)
                with self.assertRaises(ValueError):
                    probe.replay_result_raster(work, receipt + receipt)
                with self.assertRaises(ValueError):
                    probe.replay_result_raster(work, "")

    def test_shortened_replay_preserves_prefix_and_recomputes_checksum(self):
        # Fixed URRUN codec vectors, independent of the helper's checksum loop.
        header = (b"URRUN 1\ngame uniracers-usa\nrom_sha256 " + b"0" * 64 +
                  b"\nbuild_compat native-v1\ncourse course:01\nmode race-1p\n"
                  b"elapsed_ticks60 200\n")
        source = (header + b"frame_count 200\nterminal_digest -\ninput 0 80 10 0\n"
                  b"input 100 50 20 0\ninput 160 40 40 0\nEND\n"
                  b"checksum 97567b978b7ac126\n")
        expected = (header + b"frame_count 120\nterminal_digest -\ninput 0 80 10 0\n"
                    b"input 100 20 20 0\nEND\nchecksum dcc8a54d4d502ecd\n")
        self.assertEqual(probe.shortened_replay_record(source), expected)
        for frames in (0, 200, 201):
            with self.assertRaises(ValueError):
                probe.shortened_replay_record(source, frames)
        with self.assertRaises(ValueError):
            probe.shortened_replay_record(source.replace(b"100 50", b"100 51"))


    def test_replay_and_attract_require_qualified_main_streak(self):
        """Execute the actual MAIN predicates with observed NMI ownership."""
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler:
            self.skipTest("No C++17 compiler")
        source = (ROOT / "tools/baldosa_native_modern_root.cpp").read_text(
            encoding="utf-8")
        start = source.index("bool source_main_observed() noexcept {")
        end = source.index("int g_original_attract_p2_release_button", start)
        attract = source.index("bool original_stock_attract_source_ready() noexcept {")
        attract_end = source.index("// Once A has entered the root", attract)
        harness = r'''
#include <cassert>
#include <cstdint>
#include "quick_practice_route.hpp"
#include "widescreen_output_composition.hpp"
std::uint8_t g_ram[0x400]{};
std::uint16_t g_replay_source_main_stable = 0;
std::uint16_t g_original_attract_main_stable = 0;
bool g_original_attract_woken = true;
'''
        main = r'''
int main() {
    using namespace ur::product;
    g_ram[0x9f] = 0xd7;
    g_ram[0x53] = 0x10;
    g_ram[0x54] = 0x86;
    for (unsigned i = 0; i < 120; ++i) {
        advance_source_main_streak(g_replay_source_main_stable);
        advance_source_main_streak(g_original_attract_main_stable);
    }
    assert(!replay_source_main_ready() && !original_stock_attract_source_ready());
    assert(g_replay_source_main_stable == 0 && g_original_attract_main_stable == 0);
    g_ram[0x53] = 0x0c;
    g_ram[0x54] = 0xf6;
    for (unsigned i = 1; i < kQuickPracticeMenuSettleObservations; ++i) {
        advance_source_main_streak(g_replay_source_main_stable);
        advance_source_main_streak(g_original_attract_main_stable);
        assert(!replay_source_main_ready() && !original_stock_attract_source_ready());
    }
    advance_source_main_streak(g_replay_source_main_stable);
    advance_source_main_streak(g_original_attract_main_stable);
    assert(replay_source_main_ready() && original_stock_attract_source_ready());
    advance_source_main_streak(g_replay_source_main_stable);
    assert(g_replay_source_main_stable == kQuickPracticeMenuSettleObservations);
    // Current ownership can disappear before another observation is counted.
    g_ram[0x54] = 0x86;
    assert(!replay_source_main_ready() && !original_stock_attract_source_ready());
    advance_source_main_streak(g_replay_source_main_stable);
    advance_source_main_streak(g_original_attract_main_stable);
    assert(g_replay_source_main_stable == 0 && g_original_attract_main_stable == 0);
    g_ram[0x54] = 0xf6;
    g_ram[0x313] = 1;
    assert(!source_main_observed());
    g_ram[0x313] = 0;
    g_ram[0x9f] = 0x3c;
    assert(!source_main_observed());
    g_original_attract_woken = false;
    assert(original_stock_attract_source_ready());
}
'''
        self.assertIn("advance_source_main_streak(g_replay_source_main_stable);", source)
        self.assertIn("advance_source_main_streak(g_original_attract_main_stable);", source)
        with tempfile.TemporaryDirectory() as work:
            cpp = Path(work) / "main.cpp"
            binary = Path(work) / "main"
            cpp.write_text(harness + source[start:end] + source[attract:attract_end]
                           + main, encoding="utf-8")
            subprocess.run([compiler, "-std=c++17", "-I", str(ROOT / "native/product"),
                            str(cpp), "-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True)

    def test_pending_replay_admission_refusal_feedback(self):
        """Execute actual queued admission against changed eligibility."""
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler:
            self.skipTest("No C++17 compiler")
        source = (ROOT / "tools/baldosa_native_modern_root.cpp").read_text(
            encoding="utf-8")
        start = source.index("void start_pending_records_replay() {")
        end = source.index("void back() {", start)
        harness = r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <string>
namespace ur::product {
enum class NativeReplayPhase { Idle, Armed };
struct Target { bool valid; };
Target quick_practice_target_for_track(std::uint8_t) { return {true}; }
int begin_quick_practice_launch(Target) { return 1; }
}
using ur::product::NativeReplayPhase;
struct Root { std::string u8string() { return "root"; } };
Root modern_user_data_root() { return {}; }
bool g_records_replay_pending = true, g_records_modal_paused = false;
bool g_records_open = false, source_ready = true, attract_ready = true;
bool profile_playable = true, sandbox_allowed = true, arm_allowed = true;
unsigned g_title_guest_frame = 100, g_records_replay_requested_frame = 100;
unsigned sandbox_calls = 0, arm_calls = 0, cancel_calls = 0;
int course = 1, g_practice_target_track = -1, g_practice_input_gap = 0;
int g_practice_launch = 0;
const char* profile = "racer";
std::string g_root_notice, g_replay_selection_owner;
struct Selection { std::string path, record; } selection;
Selection* g_replay_selection = &selection;
struct Replay {
    NativeReplayPhase state = NativeReplayPhase::Idle;
    NativeReplayPhase phase() const { return state; }
    bool arm_profile_record(const std::string&, const char*,
        const std::string&, const std::string&, const std::string&, int) {
        ++arm_calls;
        if (arm_allowed) state = NativeReplayPhase::Armed;
        return arm_allowed;
    }
} g_private_replay;
struct Observer { void reset() {} } g_private_replay_observer;
bool replay_source_main_ready() { return source_ready; }
bool original_stock_attract_source_ready() { return attract_ready; }
int replay_selection_course() { return course; }
const char* ur_baldosa_modern_profile_selected_id() { return profile; }
bool named_profile_still_playable() {
    if (!profile_playable) g_root_notice = "RACER CHANGED - RESTART GAME";
    return profile_playable;
}
int native_replay_target(int c) { return c; }
bool begin_practice_session() { ++sandbox_calls; return sandbox_allowed; }
void cancel_private_replay(const char*) {
    ++cancel_calls;
    g_private_replay.state = NativeReplayPhase::Idle;
}
'''
        main = r'''
void reset() {
    g_records_replay_pending = true;
    g_records_modal_paused = false;
    source_ready = attract_ready = profile_playable = true;
    sandbox_allowed = arm_allowed = true;
    g_title_guest_frame = g_records_replay_requested_frame = 100;
    sandbox_calls = arm_calls = cancel_calls = 0;
    course = 1;
    profile = "racer";
    g_private_replay.state = NativeReplayPhase::Idle;
    g_practice_target_track = -1;
    g_practice_launch = 0;
    g_root_notice = "PREPARING SOURCE REPLAY - B TO CANCEL";
}
void refused(const char* notice) {
    assert(!g_records_replay_pending && g_root_notice == notice);
    assert(g_practice_target_track == -1 && !g_practice_launch);
    assert(!sandbox_calls && !arm_calls);
    start_pending_records_replay();
    assert(!sandbox_calls && !arm_calls && g_root_notice == notice);
}
int main() {
    reset();
    source_ready = false;
    start_pending_records_replay();
    assert(g_records_replay_pending && !arm_calls && !sandbox_calls);
    assert(g_root_notice == "PREPARING SOURCE REPLAY - B TO CANCEL");
    source_ready = true;
    course = -1;
    start_pending_records_replay();
    refused("REPLAY SELECTION CHANGED - RETRY RECORDS");
    reset();
    profile = nullptr;
    start_pending_records_replay();
    refused("REPLAY SELECTION CHANGED - RETRY RECORDS");
    reset();
    profile = "";
    start_pending_records_replay();
    refused("REPLAY SELECTION CHANGED - RETRY RECORDS");
    reset();
    profile_playable = false;
    start_pending_records_replay();
    refused("RACER CHANGED - RESTART GAME");
    reset();
    g_private_replay.state = NativeReplayPhase::Armed;
    start_pending_records_replay();
    refused("REPLAY BUSY - RETRY RECORDS");
    assert(g_private_replay.state == NativeReplayPhase::Armed);
    reset();
    g_title_guest_frame += 1801;
    start_pending_records_replay();
    refused("SOURCE MENU NOT READY - RETRY RECORDS");
    reset();
    arm_allowed = false;
    start_pending_records_replay();
    assert(!g_records_replay_pending && arm_calls == 1 && !sandbox_calls);
    assert(g_root_notice == "REPLAY SELECTION CHANGED - RETRY RECORDS");
    reset();
    sandbox_allowed = false;
    start_pending_records_replay();
    assert(arm_calls == 1 && sandbox_calls == 1 && cancel_calls == 1);
    assert(g_root_notice == "REPLAY SANDBOX UNAVAILABLE");
    assert(!g_practice_launch);
    reset();
    g_records_modal_paused = true;
    start_pending_records_replay();
    assert(g_records_replay_pending && !arm_calls && !sandbox_calls);
    g_records_modal_paused = false;
    start_pending_records_replay();
    assert(!g_records_replay_pending && arm_calls == 1 && sandbox_calls == 1);
    assert(g_practice_target_track == 0 && g_practice_launch == 1);
    assert(g_root_notice.empty());
}
'''
        with tempfile.TemporaryDirectory() as temp:
            cpp = Path(temp) / "replay.cpp"
            binary = Path(temp) / "replay"
            cpp.write_text(harness + source[start:end] + main, encoding="utf-8")
            subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra",
                            "-Werror", "-pedantic", str(cpp), "-o", str(binary)],
                           check=True, capture_output=True, text=True)
            subprocess.run([str(binary)], check=True, capture_output=True, text=True)

    def test_records_freeze_fault_revokes_pending_replay(self):
        """Execute the shipping host tick with injected freeze failures."""
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler:
            self.skipTest("No C++17 compiler")
        source = (ROOT / "tools/baldosa_native_modern_root.cpp").read_text(
            encoding="utf-8")
        start = source.index('extern "C" void ur_baldosa_modern_root_host_tick(void) {')
        end = source.index("// Redraw the actual Modern view", start)
        harness = r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
bool configured() { return true; }
bool g_visible = true;
struct Options { bool open = false, controls_help = false; } g_options;
bool g_pause_options_open = false, g_records_open = false;
bool g_tournament_panel_open = false, g_records_modal_paused = true;
bool g_tournament_modal_frozen = false, g_options_modal_frozen = false;
bool g_records_replay_pending = true, g_records_two_player = false;
bool g_records_frozen_page = false;
unsigned g_title_guest_frame = 100, g_records_frozen_frame = 100;
unsigned g_records_frozen_ticks = 4, g_records_frozen_paints = 2;
unsigned g_records_frozen_pages = 0, g_records_script_ticks = 0;
int g_records_backdrop_width = 256;
std::array<std::uint8_t, 0x20000> g_records_frozen_ram{};
std::uint8_t g_ram[0x20000]{};
std::string g_root_notice = "PREPARING SOURCE REPLAY - B TO CANCEL";
bool paused = true, allow_resume = true;
const char* root_freeze_log() { return "FREEZE"; }
bool snesrecomp_desktop_product_is_paused() { return paused; }
bool snesrecomp_desktop_product_set_paused(int value) {
    if (!value && !allow_resume) return false;
    paused = value != 0;
    return true;
}
void stock_route_abort(const char*) { assert(false); }
void ur_baldosa_product_j06_freeze_boundary(unsigned) { assert(false); }
void drive_root_smoke(unsigned) {}
'''
        main = r'''
void reset() {
    paused = true;
    allow_resume = true;
    g_records_modal_paused = true;
    g_records_open = false; // Right closed Records and queued a replay.
    g_records_replay_pending = true;
    g_title_guest_frame = g_records_frozen_frame;
    g_ram[0] = 0;
    g_root_notice = "PREPARING SOURCE REPLAY - B TO CANCEL";
}
void assert_revoked() {
    assert(!g_records_modal_paused && !g_records_open);
    assert(!g_records_replay_pending);
    assert(g_root_notice == "RECORDS PAUSE LOST - RETRY");
    // A later intact guest tick cannot resurrect this request.
    ur_baldosa_modern_root_host_tick();
    assert(!g_records_replay_pending);
}
int main() {
    // A real loss of pause, changed frame or changed guest RAM must revoke
    // the queued replay, not just close a modal that is already closed.
    paused = false;
    ur_baldosa_modern_root_host_tick();
    assert_revoked();
    reset();
    ++g_title_guest_frame;
    ur_baldosa_modern_root_host_tick();
    assert_revoked();
    reset();
    g_ram[0] = 1;
    ur_baldosa_modern_root_host_tick();
    assert_revoked();

    // An intact freeze with a temporarily refused resume must not lose the
    // request or release the modal. A subsequent acknowledged resume may
    // proceed through the existing source-route checks.
    reset();
    allow_resume = false;
    ur_baldosa_modern_root_host_tick();
    assert(paused && g_records_modal_paused && g_records_replay_pending);
    allow_resume = true;
    ur_baldosa_modern_root_host_tick();
    assert(!paused && !g_records_modal_paused && g_records_replay_pending);
    assert(g_root_notice == "PREPARING SOURCE REPLAY - B TO CANCEL");
    // A fault during an ordinary Records visit also closes the modal.
    reset();
    g_records_open = true;
    g_records_replay_pending = false;
    paused = false;
    ur_baldosa_modern_root_host_tick();
    assert_revoked();
}
'''
        with tempfile.TemporaryDirectory() as temp:
            cpp = Path(temp) / "freeze.cpp"
            binary = Path(temp) / "freeze"
            cpp.write_text(harness + source[start:end] + main, encoding="utf-8")
            subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra",
                            "-Werror", "-pedantic", str(cpp), "-o", str(binary)],
                           check=True, capture_output=True, text=True)
            subprocess.run([str(binary)], check=True, capture_output=True, text=True)

    def test_fresh_game_records_must_be_read_only_and_exact(self):
        complete = (
            "UR_BALDOSA_NATIVE_PROFILE APPLIED profile=native-ci-rider "
            "root=saves/profile-native-ci-rider\n"
            "UR_BALDOSA_MODERN_ROOT records_opened=1 "
            "profile=selected validated=1 unavailable=0\n"
        )
        probe.native_records_reopened(complete)
        for broken in (
            complete.replace("validated=1", "validated=0"),
            complete.replace("unavailable=0", "unavailable=1"),
            complete + complete,
            complete + "UR_BALDOSA_NATIVE_RUN CAPTURED=1\n",
        ):
            with self.subTest(broken=broken):
                with self.assertRaises(ValueError):
                    probe.native_records_reopened(broken)


if __name__ == "__main__":
    unittest.main()
