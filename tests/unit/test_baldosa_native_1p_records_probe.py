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
