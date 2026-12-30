"""Exercise native result-strip rendering and the shipping receipt callback lifetime.

ROM-free host fixture: coordinator outcomes are injected, not real storage
failures. Existing native Windows journeys exercise actual receipt persistence.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
HOST = ROOT / "tools/baldosa_native_modern_root.cpp"


class BaldosaNativeRunSaveFeedbackTests(unittest.TestCase):
    def compile_and_run(self, path):
        compiler = shutil.which("g++") or shutil.which("clang++")
        self.assertIsNotNone(compiler, "C++17 compiler required")
        with tempfile.TemporaryDirectory() as work:
            binary = Path(work) / "feedback"
            subprocess.run(
                [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror",
                 "-pedantic", "-I", str(ROOT / "native/product"),
                 "-I", str(ROOT / "native/title"), str(path), "-o", str(binary)],
                check=True, cwd=ROOT)
            subprocess.run([str(binary)], check=True, cwd=ROOT)

    def test_rendered_labels_and_both_source_widths(self):
        self.compile_and_run(ROOT / "tests/native/baldosa_native_run_save_feedback_test.cpp")

    def test_shipping_callback_and_result_lifetime(self):
        host = HOST.read_text(encoding="utf-8")
        start = host.index('extern "C" void ur_baldosa_modern_root_tournament_pair_published(')
        end = host.index('extern "C" void ur_baldosa_modern_root_abandon_tournament_attempt(', start)
        callback = host[start:end]
        start = host.index('extern "C" void ur_baldosa_modern_root_set_run_save_feedback(')
        end = host.index('extern "C" void ur_baldosa_modern_root_set_racer_name(', start)
        record_callback = host[start:end]
        start = host.index("    const bool stock_result_still_visible =")
        end = host.index("    // The original guest can return to stock setup", start)
        lifetime = host[start:end]
        source = r'''
#include "baldosa_native_run_save_feedback.hpp"
#include "local_tournament_session_coordinator.hpp"
#include "uniracers_two_player_result.hpp"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <optional>
#include <string>
using namespace ur::product;
using Feedback = BaldosaNativeRunSaveFeedback;
using Status = LocalTournamentCoordinatorStatus;
Feedback g_run_save_feedback = Feedback::None;
Feedback g_tournament_save_feedback = Feedback::None;
unsigned g_handed_off_players = 2;
bool g_handed_off_vs = false;
bool g_visible = false, g_stock_handed_off = true;
std::uint8_t g_ram[0x20000]{};
struct FakeHost {
    Status outcome = Status::Committed;
    unsigned calls = 0;
    Status published(const std::optional<std::string>& token,
                     const std::string& path) {
        assert(token && *token == "fixture" && path == "pair");
        ++calls;
        return outcome;
    }
} g_tournament_host;
void SDL_Delay(unsigned) { std::abort(); }
''' + callback + record_callback + r'''
void frame() {
''' + lifetime + r'''
}
Feedback displayed() {
    return baldosa_native_result_feedback(g_run_save_feedback,
        g_tournament_save_feedback, g_handed_off_players);
}
int main() {
    std::optional<std::string> token{"fixture"};
    std::optional<std::string> empty_token;
    std::string path{"pair"}, empty_path;
    g_ram[0x009f] = ur::title::kOrdinaryTwoPlayerRaceResultMenu;
    for (auto status : {Status::Committed, Status::StorageFailed,
                        Status::EvidenceRejected, Status::InvalidRequest}) {
        g_tournament_host.outcome = status;
        auto expected = status == Status::Committed ? Feedback::FixtureCredited :
            status == Status::StorageFailed ? Feedback::FixturePending : Feedback::FixtureRejected;
        ur_baldosa_modern_root_set_run_save_feedback(2);
        ur_baldosa_modern_root_tournament_pair_published(&token, &path);
        assert(displayed() == expected);
        ur_baldosa_modern_root_set_run_save_feedback(2);
        frame();
        assert(displayed() == expected);
        g_ram[0x009f] = 0xd7;
        frame();
        assert(displayed() == Feedback::None);
        g_ram[0x009f] = ur::title::kOrdinaryTwoPlayerRaceResultMenu;
        ur_baldosa_modern_root_set_run_save_feedback(2);
        assert(displayed() == Feedback::Saved);
    }
    const auto calls = g_tournament_host.calls;
    ur_baldosa_modern_root_tournament_pair_published(&empty_token, &path);
    ur_baldosa_modern_root_tournament_pair_published(&token, &empty_path);
    ur_baldosa_modern_root_tournament_pair_published(nullptr, &path);
    assert(g_tournament_host.calls == calls && displayed() == Feedback::Saved);
    for (unsigned cut = 0; cut < 5; ++cut) {
        g_tournament_host.outcome = Status::Committed;
        ur_baldosa_modern_root_tournament_pair_published(&token, &path);
        assert(displayed() == Feedback::FixtureCredited);
        if (cut == 0) g_visible = true;
        if (cut == 1) g_stock_handed_off = false;
        if (cut == 2) g_ram[0x0313] = 1;
        if (cut == 3) {
            g_handed_off_players = 1;
            g_ram[0x009f] = 0x99;
            ur_baldosa_modern_root_set_run_save_feedback(2);
            assert(displayed() == Feedback::Saved);
        }
        if (cut == 4) g_handed_off_vs = true;
        frame();
        assert(g_tournament_save_feedback == Feedback::None);
        if (cut == 4) assert(g_run_save_feedback == Feedback::None);
        g_visible = false;
        g_stock_handed_off = true;
        g_ram[0x0313] = 0;
        g_handed_off_players = 2;
        g_handed_off_vs = false;
        g_ram[0x009f] = ur::title::kOrdinaryTwoPlayerRaceResultMenu;
    }
}
'''
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "host_feedback.cpp"
            path.write_text(source, encoding="utf-8")
            self.compile_and_run(path)
