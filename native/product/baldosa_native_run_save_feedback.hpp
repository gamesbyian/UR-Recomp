#pragma once

// Host-only status strip on an already-settled native stock result, or
// an interrupted private replay that has returned control to the player.
// It describes the canonical Records append or the separate tournament
// receipt acknowledgement, never guest medals or gameplay completion.
// Draws into an existing copied host raster.
#include "modern_root_overlay_presenter.hpp"

#include <cstdint>

namespace ur::product {

enum class BaldosaNativeRunSaveFeedback : std::uint8_t {
    None = 0,
    Pending = 1,
    Saved = 2,
    NotSaved = 3,
    FixtureCredited = 4,
    FixturePending = 5,
    FixtureRejected = 6,
    ReplayComplete = 7,
    ReplayMismatch = 8,
    ReplayStopped = 9,
};

inline const char* baldosa_native_run_save_label(
    BaldosaNativeRunSaveFeedback feedback) noexcept {
    switch (feedback) {
    case BaldosaNativeRunSaveFeedback::Pending:
        return "RECORD SAVE PENDING";
    case BaldosaNativeRunSaveFeedback::Saved:
        return "RECORD SAVED";
    case BaldosaNativeRunSaveFeedback::NotSaved:
        return "RECORD NOT SAVED";
    case BaldosaNativeRunSaveFeedback::FixtureCredited:
        return "FIXTURE CREDITED";
    case BaldosaNativeRunSaveFeedback::FixturePending:
        return "FIXTURE SAVE PENDING";
    case BaldosaNativeRunSaveFeedback::FixtureRejected:
        return "FIXTURE NOT CREDITED";
    case BaldosaNativeRunSaveFeedback::ReplayComplete:
        return "REPLAY COMPLETE";
    case BaldosaNativeRunSaveFeedback::ReplayMismatch:
        return "REPLAY DID NOT MATCH";
    case BaldosaNativeRunSaveFeedback::ReplayStopped:
        return "REPLAY STOPPED: LIVE";
    case BaldosaNativeRunSaveFeedback::None:
        return nullptr;
    }
    return nullptr;
}

// A tournament receipt is a separate acknowledgement of an already
// published ordinary Records pair. It must take precedence regardless of
// callback ordering, and must never be shown on a one-player result.
inline BaldosaNativeRunSaveFeedback baldosa_native_result_feedback(
    BaldosaNativeRunSaveFeedback record, BaldosaNativeRunSaveFeedback fixture,
    unsigned players, BaldosaNativeRunSaveFeedback replay =
        BaldosaNativeRunSaveFeedback::None, bool practice = false) noexcept {
    // Private playback has no career or fixture publication authority.
    // Never present a stale ordinary save acknowledgement in its sandbox.
    if (practice) {
        if (players == 1u &&
            (replay == BaldosaNativeRunSaveFeedback::ReplayComplete ||
             replay == BaldosaNativeRunSaveFeedback::ReplayMismatch ||
             replay == BaldosaNativeRunSaveFeedback::ReplayStopped))
            return replay;
        return BaldosaNativeRunSaveFeedback::None;
    }
    if (players == 2u && (fixture == BaldosaNativeRunSaveFeedback::FixtureCredited ||
                        fixture == BaldosaNativeRunSaveFeedback::FixturePending ||
                        fixture == BaldosaNativeRunSaveFeedback::FixtureRejected))
        return fixture;
    return record;
}

inline bool render_baldosa_native_run_save_feedback(
    const ModernRootOverlayPainter& paint,
    std::uint32_t* pixels, int stride, int height,
    BaldosaNativeRunSaveFeedback feedback, int source_width = 256) {
    const char* label = baldosa_native_run_save_label(feedback);
    if (!label || !paint.valid() || !pixels ||
        (source_width != 256 && source_width != 342) ||
        stride < source_width || height < 224) return false;
    const auto& pal = kModernStockMenuPalette;
    constexpr int y = 193, width = 192, band_height = 21;
    const int x = (source_width - width) / 2;
    paint.fill_rect(pixels, stride, height, x, y,
                    width, band_height, pal.background);
    paint.stroke_rect(pixels, stride, height, x, y,
                      width, band_height,
                      (feedback == BaldosaNativeRunSaveFeedback::NotSaved ||
                       feedback == BaldosaNativeRunSaveFeedback::FixtureRejected ||
                       feedback == BaldosaNativeRunSaveFeedback::ReplayMismatch ||
                       feedback == BaldosaNativeRunSaveFeedback::ReplayStopped)
                          ? pal.secondary_grey : pal.title_yellow);
    paint.draw_text(pixels, stride, height, x + 13, y + 6, label,
                    (feedback == BaldosaNativeRunSaveFeedback::Saved ||
                     feedback == BaldosaNativeRunSaveFeedback::FixtureCredited ||
                     feedback == BaldosaNativeRunSaveFeedback::ReplayComplete)
                        ? pal.title_yellow : 0xFFFFFFFFu, 1);
    return true;
}

} // namespace ur::product
