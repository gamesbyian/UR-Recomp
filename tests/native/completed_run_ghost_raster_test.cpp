#include "completed_run_ghost_raster.hpp"

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <vector>

using namespace ur::presentation;

namespace {

ur::product::CompletedRunGhostPresentationFrame baseline_frame() {
    ur::product::CompletedRunGhostPresentationFrame frame;
    frame.semantic_frame_id = 0x0541;
    frame.composition = {
        0x0541, 0x0540, 0x0D0D, 0x0000, 0, 0, 0x0001, 0x0000};
    frame.screen_x = 80;
    frame.screen_y = 40;
    frame.hflip = false;
    frame.vflip = false;
    return frame;
}

}  // namespace

int main() {
    const auto frame = baseline_frame();
    const auto selected =
        select_completed_run_ghost_racer_presentation(
            GraphicsPack::Remastered, frame);
    assert(selected.uses_replacement());
    assert(selected.registration);

    constexpr int width = 256;
    constexpr int height = 224;
    std::vector<std::uint32_t> pixels(
        static_cast<std::size_t>(width) * height,
        0xff203040u);
    const auto before = pixels;
    std::array<std::uint8_t, 16> guest_state{};
    for (std::size_t i = 0; i < guest_state.size(); ++i) {
        guest_state[i] = static_cast<std::uint8_t>(i * 7u);
    }
    const auto guest_before = guest_state;

    assert(draw_completed_run_ghost_racer(
        reinterpret_cast<std::uint8_t*>(pixels.data()),
        static_cast<std::size_t>(width) * 4,
        width,
        height,
        1,
        frame,
        *selected.registration,
        CompletedRunGhostRenderStyle{128}));

    std::size_t changed = 0;
    for (std::size_t i = 0; i < pixels.size(); ++i) {
        if (pixels[i] != before[i]) ++changed;
    }
    assert(changed > 0);

    // The compositor has no guest-state input or output. Keep an explicit
    // sentinel around the draw call so presentation remains host-only.
    assert(guest_state == guest_before);

    // Independent channel contract: the authored asset is an ARGB word.
    // Full opacity over an opaque field must reproduce its asymmetric RGB
    // channels in BOTH host layouts, including a padded native row pitch.
    int sample_x = -1, sample_y = -1;
    std::uint32_t authored = 0;
    for (int y = 0; y < kRacerHdLogicalSize && sample_x < 0; ++y) {
        for (int x = 0; x < kRacerHdLogicalSize; ++x) {
            const auto p = sample_racer_hd_scaled_asset(*selected.registration,
                x, y, 1, false, false);
            if ((p >> 24) == 255u && ((p >> 16) & 255u) != (p & 255u)) {
                sample_x = x; sample_y = y; authored = p; break;
            }
        }
    }
    assert(sample_x >= 0);
    const auto swap_rb = [](std::uint32_t p) {
        return (p & 0xff00ff00u) | ((p & 0x00ff0000u) >> 16) |
               ((p & 0xffu) << 16);
    };
    const int x = frame.screen_x + sample_x, y = frame.screen_y + sample_y;
    constexpr int stride = width + 3;
    std::vector<std::uint32_t> native(stride * height, 0xff102030u);
    auto rgba = native;
    assert(draw_completed_run_ghost_racer(reinterpret_cast<std::uint8_t*>(native.data()),
        stride * 4u, width, height, 1, frame, *selected.registration,
        {255, CompletedRunGhostPixelFormat::Argb32Word}));
    assert(draw_completed_run_ghost_racer(reinterpret_cast<std::uint8_t*>(rgba.data()),
        stride * 4u, width, height, 1, frame, *selected.registration, {255}));
    assert(native[y * stride + x] == authored);
    assert(rgba[y * stride + x] == swap_rb(authored));
    for (int row = 0; row < height; ++row)
        for (int pad = width; pad < stride; ++pad) {
            assert(native[row * stride + pad] == 0xff102030u);
            assert(rgba[row * stride + pad] == 0xff102030u);
        }

    // Zero opacity is deliberately inert.
    const auto after_draw = pixels;
    assert(!draw_completed_run_ghost_racer(
        reinterpret_cast<std::uint8_t*>(pixels.data()),
        static_cast<std::size_t>(width) * 4,
        width,
        height,
        1,
        frame,
        *selected.registration,
        CompletedRunGhostRenderStyle{0}));
    assert(pixels == after_draw);

    // Semantic mismatch fails closed instead of drawing the wrong asset.
    auto wrong = frame;
    wrong.semantic_frame_id = 0x057D;
    assert(!draw_completed_run_ghost_racer(
        reinterpret_cast<std::uint8_t*>(pixels.data()),
        static_cast<std::size_t>(width) * 4,
        width,
        height,
        1,
        wrong,
        *selected.registration,
        CompletedRunGhostRenderStyle{128}));

    // Offscreen clipping remains safe and can still draw the visible slice.
    auto clipped = frame;
    clipped.screen_x = -30;
    clipped.screen_y = -20;
    std::fill(pixels.begin(), pixels.end(), 0xff203040u);
    assert(draw_completed_run_ghost_racer(
        reinterpret_cast<std::uint8_t*>(pixels.data()),
        static_cast<std::size_t>(width) * 4,
        width,
        height,
        1,
        clipped,
        *selected.registration,
        CompletedRunGhostRenderStyle{128}));

    assert(!draw_completed_run_ghost_racer(
        nullptr,
        static_cast<std::size_t>(width) * 4,
        width,
        height,
        1,
        frame,
        *selected.registration,
        CompletedRunGhostRenderStyle{128}));

    return 0;
}
