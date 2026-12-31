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
        start = host.index("ur::product::BaldosaTournamentCaptureBinding\nur_baldosa_modern_root_bind_tournament_attempt(")
        end = host.index('extern "C" void ur_baldosa_modern_root_tournament_pair_published(', start)
        binder = host[start:end]
        start = end
        end = host.index('extern "C" void ur_baldosa_modern_root_abandon_tournament_attempt(', start)
        callback = host[start:end]
        start = host.index('extern "C" void ur_baldosa_modern_root_set_run_save_feedback(')
        end = host.index('extern "C" void ur_baldosa_modern_root_set_racer_name(', start)
        record_callback = host[start:end]
        start = host.index("    const bool stock_result_still_visible =")
        end = host.index("    // The original guest can return to stock setup", start)
        lifetime = host[start:end]
        start = host.index("    } else if (phase == NativeReplayPhase::Diverged || g_visible ||")
        end = host.index("    const auto result = g_private_replay_observer.observe(", start)
        divergence = host[start:end]
        source = r'''
#include "baldosa_native_run_save_feedback.hpp"
#include "baldosa_guest_result_observer.hpp"
#include "completed_run_replay.hpp"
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
Feedback g_replay_result_feedback = Feedback::None;
bool g_practice_session_active = false;
unsigned g_handed_off_players = 2;
bool g_handed_off_vs = false;
bool g_visible = false, g_stock_handed_off = true;
std::uint8_t g_ram[0x20000]{};
std::string g_root_notice;
unsigned replay_cancellations = 0;
void cancel_private_replay(const char* reason) {
    assert(std::strcmp(reason, "guest_diverged_or_left_route") == 0);
    ++replay_cancellations;
    g_replay_result_feedback = Feedback::None;
}
struct FakeHost {
    Status outcome = Status::Committed;
    unsigned calls = 0;
    bool armed = false;
    unsigned abandoned = 0;
    bool awaiting_capture() const { return armed; }
    void abandon_unsettled() { armed = false; ++abandoned; }
    std::optional<std::string> bind(const std::string& p1,
                                   const std::string& p2, int course) {
        assert(p1 == "p1" && p2 == "p2");
        armed = false;
        return course == 1 ? std::optional<std::string>{"fixture"} : std::nullopt;
    }
    Status published(const std::optional<std::string>& token,
                     const std::string& path) {
        assert(token && *token == "fixture" && path == "pair");
        ++calls;
        return outcome;
    }
} g_tournament_host;
bool profiles_admitted = true;
bool ur_baldosa_modern_root_source_bound_2p_profiles(
    HostProfileCatalogEntry* p1, HostProfileCatalogEntry* p2) {
    p1->profile_id = "p1";
    p2->profile_id = "p2";
    return profiles_admitted;
}
bool confirmed_join_still_admissible() { return profiles_admitted; }
void SDL_Delay(unsigned) { std::abort(); }
''' + binder + callback + record_callback + r'''
void frame() {
''' + lifetime + r'''
}
void replay_divergence(NativeReplayPhase phase) {
    if (false) {
''' + divergence + r'''
}
Feedback displayed() {
    return baldosa_native_result_feedback(g_run_save_feedback,
        g_tournament_save_feedback, g_handed_off_players,
        g_replay_result_feedback, g_practice_session_active);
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
        ur_baldosa_modern_root_tournament_pair_published(&token, &path, false);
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
    ur_baldosa_modern_root_tournament_pair_published(&empty_token, &path, false);
    ur_baldosa_modern_root_tournament_pair_published(&token, &empty_path, false);
    ur_baldosa_modern_root_tournament_pair_published(nullptr, &path, false);
    assert(g_tournament_host.calls == calls && displayed() == Feedback::Saved);
    // Exact entry disposition: ordinary play is not a refusal, an armed
    // wrong course (or revoked pair) is. Neither may call the receipt writer.
    auto ordinary = ur_baldosa_modern_root_bind_tournament_attempt(4);
    assert(!ordinary.token && !ordinary.refused);
    g_tournament_host.armed = true;
    auto accepted = ur_baldosa_modern_root_bind_tournament_attempt(1);
    assert(accepted.token == token && !accepted.refused);
    g_tournament_host.armed = true;
    auto refused = ur_baldosa_modern_root_bind_tournament_attempt(4);
    assert(!refused.token && refused.refused);
    g_tournament_host.armed = true;
    profiles_admitted = false;
    auto revoked = ur_baldosa_modern_root_bind_tournament_attempt(1);
    assert(!revoked.token && revoked.refused && g_tournament_host.abandoned == 1);
    profiles_admitted = true;
    // No feedback is published for malformed paths, even when refused.
    ur_baldosa_modern_root_tournament_pair_published(&refused.token, &empty_path, refused.refused);
    assert(displayed() == Feedback::Saved);
    ur_baldosa_modern_root_tournament_pair_published(&refused.token, &path, refused.refused);
    ur_baldosa_modern_root_set_run_save_feedback(2);
    frame();
    assert(displayed() == Feedback::FixtureRejected && g_tournament_host.calls == calls);
    g_ram[0x009f] = 0xd7;
    frame();
    assert(displayed() == Feedback::None);
    g_ram[0x009f] = ur::title::kOrdinaryTwoPlayerRaceResultMenu;
    ur_baldosa_modern_root_tournament_pair_published(&ordinary.token, &path, ordinary.refused);
    ur_baldosa_modern_root_set_run_save_feedback(2);
    assert(displayed() == Feedback::Saved && g_tournament_host.calls == calls);
    for (unsigned cut = 0; cut < 5; ++cut) {
        g_tournament_host.outcome = Status::Committed;
        ur_baldosa_modern_root_tournament_pair_published(&token, &path, false);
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
    // The shipping per-frame lifetime retains the settled private result
    // only on the same owned one-player scratch result surface.
    g_practice_session_active = true;
    g_handed_off_players = 1;
    g_ram[0x009f] = 0x99;
    for (auto replay : {Feedback::ReplayComplete, Feedback::ReplayMismatch}) {
        for (unsigned cut = 0; cut < 5; ++cut) {
            g_replay_result_feedback = replay;
            frame();
            assert(displayed() == replay);
            if (cut == 0) g_visible = true;
            if (cut == 1) g_stock_handed_off = false;
            if (cut == 2) g_ram[0x0313] = 1;
            if (cut == 3) g_ram[0x009f] = 0xd7;
            if (cut == 4) g_practice_session_active = false;
            frame();
            assert(g_replay_result_feedback == Feedback::None);
            g_visible = false;
            g_stock_handed_off = true;
            g_ram[0x0313] = 0;
            g_ram[0x009f] = 0x99;
            g_practice_session_active = true;
            assert(displayed() == Feedback::None);
        }
    }
    // An exhausted replay returns live control, not a verified result.
    // Hold the warning while the same scratch race remains active; if a
    // terminal result follows, show mismatch instead of completion.
    g_ram[0x009f] = 0;
    g_ram[0x0313] = 1;
    replay_divergence(NativeReplayPhase::Diverged);
    assert(replay_cancellations == 1 && g_root_notice == "REPLAY DID NOT MATCH");
    frame(); frame();
    assert(displayed() == Feedback::ReplayStopped);
    g_ram[0x0313] = 0;
    g_ram[0x009f] = 0x99;
    frame();
    assert(displayed() == Feedback::ReplayMismatch);
    g_ram[0x0313] = 1;
    frame();
    assert(displayed() == Feedback::None);
    g_ram[0x0313] = 0;
    replay_divergence(NativeReplayPhase::Diverged);
    assert(displayed() == Feedback::ReplayMismatch);
    g_ram[0x0313] = 1;
    g_visible = true;
    g_root_notice.clear();
    replay_divergence(NativeReplayPhase::Diverged);
    assert(g_root_notice.empty() && displayed() == Feedback::None);
    g_visible = false;
    g_ram[0x009f] = 0;
    for (unsigned cut = 0; cut < 5; ++cut) {
        g_replay_result_feedback = Feedback::ReplayStopped;
        if (cut == 0) g_visible = true;
        if (cut == 1) g_stock_handed_off = false;
        if (cut == 2) g_handed_off_players = 2;
        if (cut == 3) g_practice_session_active = false;
        if (cut == 4) { g_ram[0x0313] = 0; g_ram[0x009f] = 0xd7; }
        frame();
        assert(g_replay_result_feedback == Feedback::None);
        g_visible = false;
        g_stock_handed_off = true;
        g_handed_off_players = 1;
        g_practice_session_active = true;
        g_ram[0x0313] = 1;
        g_ram[0x009f] = 0;
    }
}
'''
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "host_feedback.cpp"
            path.write_text(source, encoding="utf-8")
            self.compile_and_run(path)
