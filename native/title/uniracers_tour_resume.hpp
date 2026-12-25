#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace ur::title {

constexpr std::size_t kTourTrackCount = 5;

struct TourProgress {
    std::uint8_t rider_index = 0;
    std::uint8_t tour_row = 0;
    std::uint8_t medal_value = 0;
    std::array<std::uint8_t, kTourTrackCount> qualified{};

    bool operator==(const TourProgress& other) const noexcept {
        return rider_index == other.rider_index &&
               tour_row == other.tour_row &&
               medal_value == other.medal_value &&
               qualified == other.qualified;
    }
};

enum class TourResumeApplyStatus : std::uint8_t {
    Applied = 0,
    AlreadyPresent = 1,
    InvalidState = 2,
    ContextMismatch = 3,
    MedalMismatch = 4,
    ExistingProgress = 5,
};

namespace tour_resume_detail {

inline constexpr std::size_t kWramTourRow = 0x00D0;
inline constexpr std::size_t kSramRiderIndex = 0x0748;
inline constexpr std::size_t kSramMedalBase = 0x069C;
inline constexpr std::size_t kSramTourFlagsBase = 0x1075;
inline constexpr std::size_t kSramPlayMode = 0x10AD;
inline constexpr std::uint8_t kTourPlayMode = 1;
inline constexpr std::size_t kRiderCount = 16;
inline constexpr std::size_t kTourCount = 9;

inline std::size_t medal_offset(std::uint8_t rider, std::uint8_t tour) noexcept {
    return kSramMedalBase +
           static_cast<std::size_t>(tour) * kRiderCount +
           static_cast<std::size_t>(rider);
}

inline std::size_t flags_offset(std::uint8_t tour) noexcept {
    return kSramTourFlagsBase +
           static_cast<std::size_t>(tour) * kTourTrackCount;
}

inline unsigned qualified_count(
    const std::array<std::uint8_t, kTourTrackCount>& flags) noexcept {
    unsigned count = 0;
    for (const auto flag : flags) {
        if (flag > 1) return kTourTrackCount + 1;
        count += flag;
    }
    return count;
}

}  // namespace tour_resume_detail

inline bool valid_unfinished_tour_progress(const TourProgress& value) noexcept {
    using namespace tour_resume_detail;
    if (value.rider_index >= kRiderCount ||
        value.tour_row >= kTourCount ||
        value.medal_value > 3) {
        return false;
    }
    const unsigned count = qualified_count(value.qualified);
    return count > 0 && count < kTourTrackCount;
}

namespace tour_resume_detail {

inline bool tour_resume_identity_matches_sram(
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

}  // namespace tour_resume_detail

inline bool tour_resume_source_matches_sram(
    const TourProgress& continuation,
    const std::uint8_t* sram,
    std::size_t sram_size) noexcept {
    using namespace tour_resume_detail;
    return tour_resume_identity_matches_sram(
               continuation, sram, sram_size) &&
           sram[kSramPlayMode] == kTourPlayMode;
}

inline bool tour_resume_frontend_source_matches_sram(
    const TourProgress& continuation,
    const std::uint8_t* sram,
    std::size_t sram_size) noexcept {
    using namespace tour_resume_detail;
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

// Restart requires the same saved rider and medal generation and a
// stock-empty qualification row in Tour mode. The caller must also prove
// settled TRACK_SELECT and the selected WRAM row; SRAM alone cannot.
inline bool tour_restart_source_matches_sram(
    const TourProgress& continuation,
    const std::uint8_t* sram,
    std::size_t sram_size) noexcept {
    using namespace tour_resume_detail;
    if (!valid_unfinished_tour_progress(continuation) || !sram ||
        sram_size <= kSramPlayMode ||
        sram[kSramRiderIndex] != continuation.rider_index ||
        sram[kSramPlayMode] != kTourPlayMode) return false;
    const auto medal = medal_offset(continuation.rider_index, continuation.tour_row);
    const auto flags = flags_offset(continuation.tour_row);
    if (medal >= sram_size || flags + kTourTrackCount > sram_size ||
        sram[medal] != continuation.medal_value) return false;
    for (std::size_t i = 0; i < kTourTrackCount; ++i) {
        if (sram[flags + i] != 0) return false;
    }
    return true;
}

// During a host-owned source route, the original game may wipe the selected
// unfinished row. Never silently accept a change to another tour's flags or
// any rider's earned medal generation while navigating the menus.
inline bool tour_route_preserves_other_progression(
    const TourProgress& continuation,
    const std::uint8_t* before, const std::uint8_t* after,
    std::size_t size) noexcept {
    using namespace tour_resume_detail;
    if (!valid_unfinished_tour_progress(continuation) || !before || !after ||
        size <= kSramPlayMode) return false;
    for (std::size_t i = kSramMedalBase;
         i < kSramMedalBase + kRiderCount * kTourCount; ++i) {
        if (before[i] != after[i]) return false;
    }
    const auto selected = flags_offset(continuation.tour_row);
    for (std::size_t i = kSramTourFlagsBase;
         i < kSramTourFlagsBase + kTourCount * kTourTrackCount; ++i) {
        if (i >= selected && i < selected + kTourTrackCount) continue;
        if (before[i] != after[i]) return false;
    }
    return true;
}

bool tour_qualification_row_empty(
    std::uint8_t tour_row,
    const std::uint8_t* sram,
    std::size_t sram_size) noexcept;

std::optional<TourProgress> observe_tour_progress(
    const std::uint8_t* wram,
    std::size_t wram_size,
    const std::uint8_t* sram,
    std::size_t sram_size) noexcept;

TourResumeApplyStatus apply_tour_resume(
    const TourProgress& continuation,
    const std::uint8_t* wram,
    std::size_t wram_size,
    std::uint8_t* sram,
    std::size_t sram_size) noexcept;

// Read-only earned-progress admission from consecutive actual guest frames.
// The caller supplies the decoded USA course ordinal only for the active
// event; this observer neither awards flags nor writes SRAM.
class EarnedTourProgressObserver {
public:
    void reset() noexcept { *this = {}; }
    std::optional<TourProgress> observe(
        bool owned, unsigned frame, int course_index,
        const std::uint8_t* wram, std::size_t wram_size,
        const std::uint8_t* sram, std::size_t sram_size) noexcept;
private:
    enum class Stage { Idle, Track, TrackConfirm, Intro, Active, AwaitResult, Result, Done };
    Stage stage_ = Stage::Idle;
    bool have_frame_ = false;
    unsigned frame_ = 0;
    unsigned wait_ = 0;
    int course_ = 0;
    TourProgress before_{};
    bool candidate_ = false;
    bool intro_loader_seen_ = false;
    bool intro_track_sample_ = false;
    int intro_frontend_sample_course_ = 0;
};

}  // namespace ur::title
