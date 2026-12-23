#include "uniracers_tour_resume.hpp"

namespace ur::title {
namespace {

constexpr std::size_t kWramTourRow = 0x00D0;
constexpr std::size_t kSramRiderIndex = 0x0748;
constexpr std::size_t kSramMedalBase = 0x069C;
constexpr std::size_t kSramTourFlagsBase = 0x1075;
constexpr std::size_t kSramPlayMode = 0x10AD;
constexpr std::uint8_t kTourPlayMode = 1;
constexpr std::size_t kRiderCount = 16;
constexpr std::size_t kTourCount = 9;

std::size_t medal_offset(std::uint8_t rider, std::uint8_t tour) noexcept {
    return kSramMedalBase +
           static_cast<std::size_t>(tour) * kRiderCount +
           static_cast<std::size_t>(rider);
}

std::size_t flags_offset(std::uint8_t tour) noexcept {
    return kSramTourFlagsBase +
           static_cast<std::size_t>(tour) * kTourTrackCount;
}

unsigned qualified_count(
    const std::array<std::uint8_t, kTourTrackCount>& flags) noexcept {
    unsigned count = 0;
    for (const auto flag : flags) {
        if (flag > 1) return kTourTrackCount + 1;
        count += flag;
    }
    return count;
}

}  // namespace

bool valid_unfinished_tour_progress(const TourProgress& value) noexcept {
    if (value.rider_index >= kRiderCount ||
        value.tour_row >= kTourCount ||
        value.medal_value > 3) {
        return false;
    }
    const unsigned count = qualified_count(value.qualified);
    return count > 0 && count < kTourTrackCount;
}

namespace {

bool tour_resume_identity_matches_sram(
    const TourProgress& continuation,
    const std::uint8_t* sram,
    std::size_t sram_size) noexcept {
    if (!valid_unfinished_tour_progress(continuation) || !sram ||
        sram_size <= kSramPlayMode ||
        sram[kSramRiderIndex] != continuation.rider_index) {
        return false;
    }

    const auto medal =
        medal_offset(continuation.rider_index, continuation.tour_row);
    const auto flags = flags_offset(continuation.tour_row);
    if (medal >= sram_size || flags + kTourTrackCount > sram_size ||
        sram[medal] != continuation.medal_value) {
        return false;
    }
    for (std::size_t i = 0; i < kTourTrackCount; ++i) {
        if (sram[flags + i] != continuation.qualified[i]) return false;
    }
    return true;
}

}  // namespace

bool tour_resume_source_matches_sram(
    const TourProgress& continuation,
    const std::uint8_t* sram,
    std::size_t sram_size) noexcept {
    return tour_resume_identity_matches_sram(
               continuation, sram, sram_size) &&
           sram[kSramPlayMode] == kTourPlayMode;
}

bool tour_resume_frontend_source_matches_sram(
    const TourProgress& continuation,
    const std::uint8_t* sram,
    std::size_t sram_size) noexcept {
    if (!tour_resume_identity_matches_sram(
            continuation, sram, sram_size)) {
        return false;
    }

    // Stock clears the in-tour play-mode byte when returning to settled main,
    // while leaving rider, medal generation and qualification flags intact.
    // Accept either the persisted in-tour marker or the proven frontend reset;
    // reject every other mode.
    return sram[kSramPlayMode] == 0 ||
           sram[kSramPlayMode] == kTourPlayMode;
}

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
    const std::uint8_t* sram, std::size_t sram_size) noexcept {
    if (!owned || !wram || wram_size < 0x20000u || sram_size != 8192u) {
        reset();
        return std::nullopt;
    }
    if (have_frame_ && frame != frame_ + 1u) reset();
    have_frame_ = true;
    frame_ = frame;
    const bool active = wram[0x0313u] == 1u;
    const auto menu = wram[0x009fu];
    const auto progress = observe_tour_progress(wram, wram_size, sram, sram_size);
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
    if (stage_ == Stage::Active || stage_ == Stage::AwaitResult ||
        stage_ == Stage::Result) {
        if (!same_context() ||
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
    if (!active && menu == 0xf6u) {
        stage_ = Stage::Track;
        return std::nullopt;
    }
    if (!active && menu == 0x16u && stage_ == Stage::Track) {
        stage_ = Stage::Intro;
        return std::nullopt;
    }
    if (stage_ == Stage::Intro && active && course_index >= 1 &&
        course_index <= 45 &&
        (course_index - 1) / 5 == progress->tour_row) {
        before_ = *progress;
        course_ = course_index;
        stage_ = Stage::Active;
        candidate_ = false;
    } else if (stage_ == Stage::Intro && !active && menu != 0x16u) {
        stage_ = Stage::Idle;
    } else if (stage_ == Stage::Track && !active && menu != 0xf6u) {
        stage_ = Stage::Idle;
    }
    return std::nullopt;
}

}  // namespace ur::title
