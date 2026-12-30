#include "baldosa_guest_result_observer.hpp"
#include "completed_run_ghost_trace.hpp"

#include <utility>

namespace ur::product {

void BaldosaGuestResultObserver::reset() noexcept {
    players_ = 0;
    saw_race_ = false;
    emitted_ = false;
    saw_two_player_result_menu_ = false;
    first_race_frame_ = 0;
    race_course_index_ = 0;
    previous_line_ = {};
    p1_finish_ticks60_.reset();
    tournament_capture_ = {};
    resolved_inputs_.reset();
    captured_input_frames_ = 0;
    ghost_frame_cursor_.reset();
    ghost_capture_valid_ = false;
    ghost_samples_.clear();
}

std::optional<BaldosaSettledResult> BaldosaGuestResultObserver::observe(
    unsigned players, const std::uint8_t* wram, std::size_t wram_size,
    const std::uint8_t* sram, std::size_t sram_size,
    std::uint64_t host_frame,
    std::uint32_t mapped_controller_word,
    TwoPlayerAttemptBinder bind_attempt) {
    // Revoke presentation authority on every observation, before checking
    // ownership or any phase. Only a real eligible active frame renews it.
    ghost_frame_cursor_.reset();
    // A real stock-menu handoff and full guest memory are mandatory. A
    // preloaded result screen or scripted bare guest startup cannot mint one.
    if ((players != 1u && players != 2u) || !wram ||
        wram_size < 0x20000u || !sram || sram_size < 8192u) {
        reset();
        return std::nullopt;
    }
    if (players_ != players) {
        reset();
        players_ = players;
    }

    const bool active = wram[0x0313u] == 0x01u;
    const std::uint8_t menu = wram[0x009fu];
    if (active) {
        saw_two_player_result_menu_ = false;
        if (!saw_race_ || emitted_) {
            saw_race_ = true;
            emitted_ = false;
            first_race_frame_ = host_frame;
            const auto course = ur_uniracers_identify_course(
                wram + 0x10000u, 0x10000u);
            const int tour_slot = course.valid
                ? (course.course_index - 1) % 5 + 1 : 0;
            race_course_index_ = (tour_slot == 1 || tour_slot == 4)
                ? course.course_index : 0;
            // A denied/missing binding is final for this race. Do not retry
            // at subsequent active frames or after seeing the winner.
            tournament_capture_ = {};
            if (players == 2u && race_course_index_ != 0 && bind_attempt)
                tournament_capture_ = bind_attempt(race_course_index_);
            p1_finish_ticks60_.reset();
            resolved_inputs_.reset();
            captured_input_frames_ = 0;
            ghost_samples_.clear();
            ghost_capture_valid_ = ghost_reader_ && players == 1u &&
                race_course_index_ != 0;
            previous_line_ = ur_uniracers_read_line_snapshot(
                wram, wram_size, 0);
            return std::nullopt;
        }
        // Circuit, Stunt and unidentified guest courses cannot publish an
        // ordinary Race record; do not retain their unbounded input trace.
        if (race_course_index_ == 0) return std::nullopt;
        if (players == 1u) {
            ghost_frame_cursor_ = BaldosaGhostFrameCursor{
                race_course_index_, first_race_frame_, captured_input_frames_};
        }
        // Sample after the actual guest frame, with the same index used by
        // the recorded input that produced it. Never sample result menus or
        // host-only pause pumps. Oversize/incomplete capture is optional.
        if (ghost_capture_valid_) {
            const auto sample = ghost_reader_(wram, wram_size, captured_input_frames_);
            if (!sample || sample->race_frame != captured_input_frames_ ||
                ghost_samples_.size() >= kCompletedRunGhostTraceMaxSamples) {
                ghost_capture_valid_ = false;
                ghost_samples_.clear();
            } else {
                ghost_samples_.push_back(*sample);
            }
        }
        resolved_inputs_.observe_input_frame(
            captured_input_frames_++,
            static_cast<std::uint16_t>(mapped_controller_word & 0x0fffu),
            static_cast<std::uint16_t>((mapped_controller_word >> 12) & 0x0fffu));
        if (players == 1u && !p1_finish_ticks60_) {
            const auto line = ur_uniracers_read_line_snapshot(
                wram, wram_size, 0);
            const bool newly_written = !ur_uniracers_line_snapshot_equal(
                previous_line_, line);
            previous_line_ = line;
            if (newly_written && line.valid &&
                ur_uniracers_read_laps_remaining(wram, wram_size, 0) == 0) {
                const auto ticks = ur_uniracers_line_snapshot_ticks60(
                    ur_uniracers_read_run_data(wram, wram_size), line);
                if (ticks > 0)
                    p1_finish_ticks60_ = static_cast<std::uint64_t>(ticks);
            }
        }
        return std::nullopt;
    }

    if (!saw_race_ || emitted_ || race_course_index_ == 0)
        return std::nullopt;
    // Actual guest frames after entry, including the transitional frame:
    // this is the shipping Modern input timeline, not host-only pause pumps.
    resolved_inputs_.observe_input_frame(
        captured_input_frames_++,
        static_cast<std::uint16_t>(mapped_controller_word & 0x0fffu),
        static_cast<std::uint16_t>((mapped_controller_word >> 12) & 0x0fffu));
    if (players == 1u && menu == 0x99u && p1_finish_ticks60_) {
        emitted_ = true;
        return BaldosaSettledResult{
            BaldosaSettledResultKind::TimedOnePlayerRace,
            first_race_frame_, host_frame, *p1_finish_ticks60_,
            race_course_index_, std::nullopt,
            captured_input_frames_, resolved_inputs_.inputs(),
            std::move(ghost_samples_),
        };
    }
    if (players == 2u &&
        menu == ur::title::kOrdinaryTwoPlayerRaceResultMenu) {
        // In the stock guest, the first inactive F9 frame still contains
        // the previous race's SRAM pair. The next actual guest frame writes
        // both words (observed on Dragster/Switcher). Do not require a change
        // in values: an identical finish or NO TIME can be legitimate.
        if (!saw_two_player_result_menu_) {
            saw_two_player_result_menu_ = true;
            return std::nullopt;
        }
        auto result = ur::title::observe_ordinary_two_player_race_result(
            true, wram, wram_size, sram, sram_size);
        if (result && result->player1_hundredths != 0u &&
            result->player2_hundredths != 0u) {
            emitted_ = true;
            return BaldosaSettledResult{
                BaldosaSettledResultKind::OrdinaryTwoPlayerRace,
                first_race_frame_, host_frame, 0u,
                race_course_index_, result,
                captured_input_frames_, resolved_inputs_.inputs(),
                {}, std::move(tournament_capture_.token),
                tournament_capture_.refused,
            };
        }
    } else {
        saw_two_player_result_menu_ = false;
    }
    // Interstitial phases are not terminal results. The stock 2P result
    // surface can also precede settled result words in SRAM: keep waiting.
    return std::nullopt;
}

} // namespace ur::product
