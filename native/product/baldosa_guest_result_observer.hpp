#pragma once

// Read-only, source-backed result admission for one actual Baldosa guest.
// This bridges established title observers to the existing Modern record
// authority. It is NOT a new Records store or permission to grant trophies.
//
// Called exactly once AFTER a real guest frame; the native root supplies
// its already-acknowledged stock one-/two-player handoff.
#include "uniracers_run_data.h"
#include "uniracers_course_identity.h"
#include "uniracers_two_player_result.hpp"
#include "completed_run_record.hpp"
#include "completed_run_ghost_world_sample.hpp"

#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace ur::product {

enum class BaldosaSettledResultKind : std::uint8_t {
    TimedOnePlayerRace,
    OrdinaryTwoPlayerRace,
};

// Distinguish ordinary unarmed play from a refused explicitly armed fixture.
// The refusal is presentation evidence only and cannot authorize a receipt.
struct BaldosaTournamentCaptureBinding {
    std::optional<std::string> token{};
    bool refused = false;
};

struct BaldosaSettledResult {
    BaldosaSettledResultKind kind = BaldosaSettledResultKind::TimedOnePlayerRace;
    std::uint64_t first_race_host_frame = 0;
    std::uint64_t observed_result_host_frame = 0;
    // The official P1 finish line, not the clock at the results screen.
    std::uint64_t p1_finish_ticks60 = 0;
    // Source-verified decoded USA retail Race course ordinal, 1..45.
    int course_index = 0;
    // Populated only for ordinary 2P Race, from genuine result SRAM.
    std::optional<ur::title::OrdinaryTwoPlayerRaceResult> two_player;
    // Exact guest-frame resolved controller samples from the SAME existing
    // CompletedRunRecorder. Not a saved .urrun or replay certificate.
    std::uint64_t captured_input_frames = 0;
    std::vector<RunRecordInputRun> mapped_inputs;
    // Optional read-only samples from the same guest-frame timeline. Never
    // part of the result or input-replay authority.
    std::vector<CompletedRunGhostWorldSample> ghost_samples{};
    // Host coordinator token retained from the first eligible 2P frame only.
    // Never derive a fixture identity from the terminal result or Records.
    std::optional<std::string> tournament_capture_attempt{};
    bool tournament_capture_refused = false;
};

// The active frame on the exact completed-run input timeline. The first
// active frame is deliberately skipped, just as in the durable recording.
struct BaldosaGhostFrameCursor {
    int course_index;
    std::uint64_t first_race_host_frame;
    std::uint64_t race_frame;
};

class BaldosaGuestResultObserver {
public:
    using GhostSampleReader = decltype(&read_completed_run_ghost_world_sample);
    // The host supplies the already-armed coordinator and confirmed seats.
    // Called once at source-identified 2P Race entry. An unarmed race
    // and a refused armed attempt both carry no token, but differ in feedback.
    using TwoPlayerAttemptBinder = BaldosaTournamentCaptureBinding (*)(int course_index);
    explicit BaldosaGuestResultObserver(GhostSampleReader reader = nullptr)
        : ghost_reader_(reader) {}
    void reset() noexcept;

    // Zero players revokes all state. 1/2 must come from a source-observed
    // title handoff, not from an arbitrary transient menu state.
    std::optional<BaldosaSettledResult> observe(
        unsigned players, const std::uint8_t* wram, std::size_t wram_size,
        const std::uint8_t* sram, std::size_t sram_size,
        std::uint64_t host_frame,
        std::uint32_t mapped_controller_word = 0,
        TwoPlayerAttemptBinder bind_attempt = nullptr);

    bool race_seen() const noexcept { return saw_race_; }

    // Read only after observe(); absent on inactive frames, unsupported
    // courses, unowned frames, or 2P. No host-pump/frame-clock inference.
    std::optional<BaldosaGhostFrameCursor> ghost_frame_cursor() const noexcept {
        return ghost_frame_cursor_;
    }

private:
    unsigned players_ = 0;
    bool saw_race_ = false;
    bool emitted_ = false;
    bool saw_two_player_result_menu_ = false;
    std::uint64_t first_race_frame_ = 0;
    int race_course_index_ = 0;
    UrUniracersLineSnapshot previous_line_{};
    std::optional<std::uint64_t> p1_finish_ticks60_;
    BaldosaTournamentCaptureBinding tournament_capture_{};
    CompletedRunRecorder resolved_inputs_;
    std::uint64_t captured_input_frames_ = 0;
    std::optional<BaldosaGhostFrameCursor> ghost_frame_cursor_;
    GhostSampleReader ghost_reader_ = nullptr;
    bool ghost_capture_valid_ = false;
    std::vector<CompletedRunGhostWorldSample> ghost_samples_;
};

} // namespace ur::product
