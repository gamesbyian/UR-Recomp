#include "uniracers_tour_resume.hpp"

namespace ur::title {
using namespace tour_resume_detail;

bool tour_qualification_row_empty(
    std::uint8_t tour_row,
    const std::uint8_t* sram,
    std::size_t sram_size) noexcept {
    if (tour_row >= kTourCount || !sram) return false;
    const auto flags = flags_offset(tour_row);
    if (flags + kTourTrackCount > sram_size) return false;
    for (std::size_t i = 0; i < kTourTrackCount; ++i) {
        if (sram[flags + i] != 0) return false;
    }
    return true;
}

std::optional<TourProgress> observe_tour_progress(
    const std::uint8_t* wram,
    std::size_t wram_size,
    const std::uint8_t* sram,
    std::size_t sram_size) noexcept {
    if (!wram || !sram ||
        wram_size <= kWramTourRow ||
        sram_size <= kSramPlayMode) {
        return std::nullopt;
    }
    if (sram[kSramPlayMode] != kTourPlayMode) {
        return std::nullopt;
    }

    TourProgress out;
    out.rider_index = sram[kSramRiderIndex];
    out.tour_row = wram[kWramTourRow];
    if (out.rider_index >= kRiderCount || out.tour_row >= kTourCount) {
        return std::nullopt;
    }

    const auto medal = medal_offset(out.rider_index, out.tour_row);
    const auto flags = flags_offset(out.tour_row);
    if (medal >= sram_size || flags + kTourTrackCount > sram_size) {
        return std::nullopt;
    }

    out.medal_value = sram[medal];
    for (std::size_t i = 0; i < kTourTrackCount; ++i) {
        out.qualified[i] = sram[flags + i];
        if (out.qualified[i] > 1) return std::nullopt;
    }
    if (out.medal_value > 3) return std::nullopt;
    return out;
}

TourResumeApplyStatus apply_tour_resume(
    const TourProgress& continuation,
    const std::uint8_t* wram,
    std::size_t wram_size,
    std::uint8_t* sram,
    std::size_t sram_size) noexcept {
    if (!valid_unfinished_tour_progress(continuation)) {
        return TourResumeApplyStatus::InvalidState;
    }

    const auto current =
        observe_tour_progress(wram, wram_size, sram, sram_size);
    if (!current) return TourResumeApplyStatus::InvalidState;

    if (current->rider_index != continuation.rider_index ||
        current->tour_row != continuation.tour_row) {
        return TourResumeApplyStatus::ContextMismatch;
    }
    if (current->medal_value != continuation.medal_value) {
        return TourResumeApplyStatus::MedalMismatch;
    }
    if (current->qualified == continuation.qualified) {
        return TourResumeApplyStatus::AlreadyPresent;
    }
    if (qualified_count(current->qualified) != 0) {
        return TourResumeApplyStatus::ExistingProgress;
    }

    const auto flags = flags_offset(continuation.tour_row);
    for (std::size_t i = 0; i < kTourTrackCount; ++i) {
        sram[flags + i] = continuation.qualified[i];
    }
    return TourResumeApplyStatus::Applied;
}

std::optional<TourProgress> EarnedTourProgressObserver::observe(
    bool owned, unsigned frame, int course_index,
    const std::uint8_t* wram, std::size_t wram_size,
    const std::uint8_t* sram, std::size_t sram_size,
    std::optional<TourProgress>* completed) noexcept {
    if (completed) completed->reset();
    completion_pending_ = false;
    if (!owned || !wram || !sram || wram_size < 0x20000u || sram_size != 8192u) {
        reset();
        return std::nullopt;
    }
    if (have_frame_ && frame != frame_ + 1u) reset();
    have_frame_ = true;
    frame_ = frame;
    const bool active = wram[0x0313u] == 1u;
    const auto menu = wram[0x009fu];
    const auto progress = observe_tour_progress(wram, wram_size, sram, sram_size);
    // On a fresh stock Tour, Track Select and the intro can precede
    // settlement of the battery-backed rider index. In the actual first-Zoo
    // journey, the index is out of range until the inactive menu-00 loader
    // frame. Remember the owned menu route, not an invalid rider identity.
    // Require a valid baseline before GO; active/result alone never arms.
    const bool pending_rider = !active && course_index == 0 &&
        sram[kSramPlayMode] == kTourPlayMode &&
        wram[kWramTourRow] < kTourCount;
    const bool unsettled_rider = pending_rider &&
        sram[kSramRiderIndex] >= kRiderCount;
    if (stage_ == Stage::TrackAwaitRider ||
        stage_ == Stage::IntroAwaitRider) {
        const bool same_row = wram[kWramTourRow] == before_.tour_row;
        if (pending_rider && same_row) {
            if (stage_ == Stage::TrackAwaitRider && menu == 0xf6u) {
                if (unsettled_rider) return std::nullopt;
                // A real settled Track Select can use the ordinary route.
            } else if (stage_ == Stage::TrackAwaitRider &&
                       menu == 0x16u && unsettled_rider) {
                stage_ = Stage::IntroAwaitRider;
                wait_ = 0;
                return std::nullopt;
            } else if (stage_ == Stage::IntroAwaitRider &&
                       ++wait_ <= 1800u) {
                if (unsettled_rider && (menu == 0x16u || menu == 0u))
                    return std::nullopt;
                if (progress && menu == 0u) {
                    before_ = *progress;
                    stage_ = Stage::Intro;
                    wait_ = 0;
                    intro_loader_seen_ = true;
                    intro_track_sample_ = false;
                    intro_frontend_sample_course_ = 0;
                    return std::nullopt;
                }
            }
        }
        // Abandon the deferred route on any other transition, loss of
        // mode/row, or an invalid baseline that persists into GO.
        stage_ = Stage::Idle;
        candidate_ = false;
    }
    if (!progress && stage_ == Stage::Idle && unsettled_rider &&
        menu == 0xf6u) {
        before_.tour_row = wram[kWramTourRow];
        stage_ = Stage::TrackAwaitRider;
        return std::nullopt;
    }
    if (!progress) {
        stage_ = Stage::Idle;
        candidate_ = false;
        return std::nullopt;
    }
    const auto same_context = [&] {
        return progress->rider_index == before_.rider_index &&
               progress->tour_row == before_.tour_row &&
               progress->medal_value == before_.medal_value;
    };
    const bool result = menu == 0x99u || menu == 0xbcu || menu == 0x18u;
    if (stage_ == Stage::AwaitAwardChecksum) {
        // Native Bowl run 52342426062: the award is visible on QUALIFY,
        // but stock writes its medal checksum only on acknowledgement,
        // at TOUR_SELECT (0x6d), before the host relinquishes ownership.
        // Keep the already proven award only on that contiguous owned
        // result/acknowledgement route, with unchanged rider/row/award.
        // A player may leave the result visible for any length of time.
        if (!completed || active || (!result && menu != 0x6du) ||
            progress->rider_index != before_.rider_index ||
            progress->tour_row != before_.tour_row ||
            !tour_completion_source_matches_sram(before_, sram, sram_size)) {
            stage_ = Stage::Idle;
            candidate_ = false;
            return std::nullopt;
        }
        completion_pending_ = true;
        if (tour_medal_checksum_valid(sram, sram_size)) {
            stage_ = Stage::Done;
            completion_pending_ = false;
            *completed = before_;
        }
        return std::nullopt;
    }
    if (stage_ == Stage::Active || stage_ == Stage::AwaitResult ||
        stage_ == Stage::Result) {
        // The only admissible medal change is the actual missing event
        // of a four-qualified row, on the inactive stock result surface.
        const auto slot = static_cast<std::size_t>((course_ - 1) % 5);
        const bool award = !active && result && completed &&
            before_.qualified[slot] == 0u &&
            progress->rider_index == before_.rider_index &&
            progress->tour_row == before_.tour_row &&
            tour_completion_source_matches_sram(before_, sram, sram_size);
        completion_pending_ = award;
        if ((!same_context() && !award) ||
            (active && (stage_ != Stage::Active || course_index != course_))) {
            stage_ = Stage::Idle;
            candidate_ = false;
            return std::nullopt;
        }
        if (active) return std::nullopt;
        if (stage_ == Stage::Active) {
            stage_ = Stage::AwaitResult;
            wait_ = 0;
        }
        if (stage_ == Stage::AwaitResult) {
            if (result) stage_ = Stage::Result;
            else if (menu == 0xf6u || menu == 0xd7u ||
                     menu == 0x3cu || menu == 0x6du || ++wait_ > 1800u)
                stage_ = Stage::Idle;
            return std::nullopt;
        }
        if (stage_ == Stage::Result) {
            if (!result && menu != 0xf6u) {
                // Stunt tally and intermediate scenes may precede final
                // QUALIFY. Never carry a candidate across another surface.
                candidate_ = false;
                if (menu == 0xd7u || menu == 0x3cu || menu == 0x6du ||
                    menu == 0x16u || ++wait_ > 1800u)
                    stage_ = Stage::Idle;
                return std::nullopt;
            }
            auto expected = before_;
            const auto slot = static_cast<std::size_t>((course_ - 1) % 5);
            const bool new_flag = expected.qualified[slot] == 0u;
            expected.qualified[slot] = 1;
            if (award) {
                if (candidate_) {
                    candidate_ = false;
                    if (tour_medal_checksum_valid(sram, sram_size)) {
                        stage_ = Stage::Done;
                        completion_pending_ = false;
                        *completed = before_;
                    } else {
                        // The award is real, but its guest-owned checksum
                        // has not settled. Do not consume the witness yet.
                        stage_ = Stage::AwaitAwardChecksum;
                    }
                } else {
                    candidate_ = true;
                }
                return std::nullopt;
            }
            if (new_flag && valid_unfinished_tour_progress(expected) &&
                *progress == expected) {
                if (candidate_) {
                    stage_ = Stage::Done;
                    candidate_ = false;
                    return progress;
                }
                candidate_ = true;
            } else {
                candidate_ = false;
                if (menu == 0xf6u) stage_ = Stage::Track;
            }
            return std::nullopt;
        }
    }
    if (stage_ == Stage::Intro) {
        // Native stock course loading releases the intro menu byte before
        // GO (0x16 -> 0x00, transient loader values, then active). Do not
        // confuse those consecutive inactive frames with an abandoned tour.
        // Retain only an unchanged qualification context, with a bounded
        // interval and explicit frontend/result cancellation.
        if (!(*progress == before_) || ++wait_ > 1800u) {
            stage_ = Stage::Idle;
        } else if (intro_frontend_sample_course_ != 0 &&
                   (active || course_index != intro_frontend_sample_course_ ||
                    menu == 0xf6u || menu == 0xd7u || menu == 0x3cu ||
                    menu == 0x6du || menu == 0x84u || result)) {
            // A scratch collision must be followed by another inactive
            // loader frame for the same course, not a frontend or GO.
            stage_ = Stage::Idle;
        } else if (active) {
            if (course_index >= 1 && course_index <= 45 &&
                (course_index - 1) / 5 == progress->tour_row) {
                course_ = course_index;
                stage_ = Stage::Active;
                candidate_ = false;
            } else {
                stage_ = Stage::Idle;
            }
        } else if (menu == 0xf6u) {
            // Zoo's actual loader reuses the menu byte as scratch, including
            // one F6 sample after the course has been identified. A settled
            // Track Select (or F6 before the loader) still abandons the intro.
            const bool loader_course = intro_loader_seen_ &&
                course_index >= 1 && course_index <= 45 &&
                (course_index - 1) / 5 == progress->tour_row;
            if (!loader_course || intro_track_sample_) stage_ = Stage::Track;
            intro_track_sample_ = true;
        } else if (menu == 0xd7u || menu == 0x3cu) {
            // Switcher's actual loader transiently reuses both frontend
            // values after leaving the intro and identifying the course.
            // A real frontend return before loader entry, a held value,
            // or a changed course must still abandon this admission.
            const bool loader_course = intro_loader_seen_ &&
                course_index >= 1 && course_index <= 45 &&
                (course_index - 1) / 5 == progress->tour_row;
            if (!loader_course) stage_ = Stage::Idle;
            else intro_frontend_sample_course_ = course_index;
        } else if (menu == 0x6du || menu == 0x84u || result) {
            stage_ = Stage::Idle;
        } else {
            intro_frontend_sample_course_ = 0;
            intro_track_sample_ = false;
            if (menu == 0u) intro_loader_seen_ = true;
        }
        return std::nullopt;
    }
    if (!active && menu == 0xf6u) {
        stage_ = Stage::Track;
        return std::nullopt;
    }
    // Bowl's ordinary track confirmation passes through 0x10 for one
    // frame before the intro (0x16). Admit only that consecutive edge,
    // retaining the exact qualification context; an abandoned edge
    // cannot arm a later active course.
    if (!active && menu == 0x10u && stage_ == Stage::Track) {
        before_ = *progress;
        stage_ = Stage::TrackConfirm;
        return std::nullopt;
    }
    if (!active && menu == 0x16u &&
        (stage_ == Stage::Track ||
         (stage_ == Stage::TrackConfirm && *progress == before_))) {
        stage_ = Stage::Intro;
        before_ = *progress;
        wait_ = 0;
        intro_loader_seen_ = false;
        intro_track_sample_ = false;
        intro_frontend_sample_course_ = 0;
        return std::nullopt;
    }
    if (stage_ == Stage::TrackConfirm ||
        (stage_ == Stage::Track && !active && menu != 0xf6u)) {
        stage_ = Stage::Idle;
    }
    return std::nullopt;
}

}  // namespace ur::title
