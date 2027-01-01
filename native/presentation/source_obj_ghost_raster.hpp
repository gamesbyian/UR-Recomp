#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <optional>
#include <utility>

namespace ur::presentation {

// Each entry is a source-authenticated 32-byte SNES 4bpp cell at its
// logical OBJ grid position. Absent cells must be zero initialized by
// the composition provider. No art substitution or guest write access.
using SourceObjTiles = std::array<std::array<std::uint8_t, 32>, 64>;
using SourceObjIndices = std::array<std::uint8_t, 4096>;
using SourceObjPalette = std::array<std::uint32_t, 16>; // logical AARRGGBB

inline SourceObjIndices decode_source_obj(
    const SourceObjTiles& cells, bool hflip, bool vflip) noexcept {
    SourceObjIndices pixels{};
    for (unsigned gy = 0; gy < 8; ++gy) {
        for (unsigned gx = 0; gx < 8; ++gx) {
            const auto& tile = cells[gy * 8 + gx];
            for (unsigned y = 0; y < 8; ++y) {
                for (unsigned x = 0; x < 8; ++x) {
                    const unsigned bit = 7 - x;
                    const auto index = ((tile[2*y] >> bit) & 1u) |
                        (((tile[2*y+1] >> bit) & 1u) << 1) |
                        (((tile[16+2*y] >> bit) & 1u) << 2) |
                        (((tile[17+2*y] >> bit) & 1u) << 3);
                    const unsigned sx = gx*8+x, sy = gy*8+y;
                    pixels[(vflip ? 63-sy : sy)*64+(hflip ? 63-sx : sx)] =
                        static_cast<std::uint8_t>(index);
                }
            }
        }
    }
    return pixels;
}

// Host-owned surface only; the caller must supply the correct historical
// source composition/phase, live projection and authoritative palette.
// This is not a PPU priority/window model. Index zero never draws.
inline bool blend_source_obj_ghost(
    std::uint32_t* dst, std::size_t count, std::size_t pitch,
    int width, int height, int x, int y, unsigned scale,
    const SourceObjIndices& pixels, const SourceObjPalette& palette,
    std::uint8_t opacity = 128) noexcept {
    if (!dst || width <= 0 || height <= 0 || !opacity ||
        scale == 0 || scale > 16 || pitch < static_cast<std::size_t>(width) ||
        static_cast<std::size_t>(height) > count / pitch)
        return false;
    for (auto index : pixels)
        if (index >= palette.size()) return false;
    bool drew = false;
    for (unsigned sy = 0; sy < 64; ++sy) {
        for (unsigned sx = 0; sx < 64; ++sx) {
            const auto index = pixels[sy*64+sx];
            if (index == 0) continue;
            const auto src = palette[index];
            const unsigned a = (((src >> 24) & 255u)*opacity+127u)/255u;
            if (!a) continue;
            for (unsigned oy = 0; oy < scale; ++oy) {
                const auto dy = static_cast<std::int64_t>(y) + sy*scale + oy;
                if (dy < 0 || dy >= height) continue;
                for (unsigned ox = 0; ox < scale; ++ox) {
                    const auto dx = static_cast<std::int64_t>(x) + sx*scale + ox;
                    if (dx < 0 || dx >= width) continue;
                    auto& dest = dst[static_cast<std::size_t>(dy)*pitch+
                                     static_cast<std::size_t>(dx)];
                    const auto old = dest;
                    std::uint32_t blended = (a+(((old>>24)&255u)*(255u-a)+127u)/255u)<<24;
                    for (unsigned shift : {0u,8u,16u}) {
                        blended |= ((((src>>shift)&255u)*a+
                            ((old>>shift)&255u)*(255u-a)+127u)/255u)<<shift;
                    }
                    dest = blended;
                    drew = true;
                }
            }
        }
    }
    return drew;
}

// The stock camera projects into the center 256 columns. The calibrated
// 342-column PPU exposes 43 additional columns on either side, not a
// stretched or rescaled camera. Keep all other geometry fail-closed.
inline constexpr int source_obj_ghost_view_offset(int width, int height) noexcept {
    if (height != 224) return -1;
    return width == 256 ? 0 : width == 342 ? 43 : -1;
}

// Stock projection is unchanged for admitted poses. For an ordinary unscaled
// unwrapped camera, a stock-rejected OBJ grid wholly outside the stock field
// can still intersect the prepared wide margins. Do not relax rejection for
// alternate/scaled/masked projections or grids intersecting the stock field.
inline constexpr std::optional<std::pair<int,int>> project_source_obj_ghost(
    std::uint16_t x, std::uint16_t y, unsigned shifts, unsigned lower,
    unsigned upper, unsigned mask, bool alternate, int width) noexcept {
    const auto neg = [](unsigned a, unsigned b) { return ((a-b)&0x8000u)!=0; };
    if (shifts > 15 || alternate || neg(y,0xffd7) || !neg(y,0xe1))
        return std::nullopt;
    const unsigned scaled = (unsigned(x) << shifts)&0xffffu;
    const int sy = int(y)-(y&0x8000u?65536:0);
    if (!neg(scaled,lower) && neg(scaled,upper))
        return std::pair<int,int>{int(x&mask&255u)-(scaled&0x8000u?256:0),sy};
    if (width != 342 || shifts != 0 || (mask&255u) != 255u)
        return std::nullopt;
    const int sx = int(x)-(x&0x8000u?65536:0);
    if ((sx >= -106 && sx <= -64) || (sx >= 256 && sx <= 298))
        return std::pair<int,int>{sx,sy};
    return std::nullopt;
}

// Native source presentation (logical 1x pixels). The caller
// retains scene, projection, source and palette admission.
inline bool compose_centered_source_obj_ghost(
    std::uint8_t* dst, std::size_t pitch, const std::uint8_t* field,
    int width, int height, int stock_x, int stock_y,
    const SourceObjIndices& pixels, const SourceObjPalette& palette) noexcept {
    const int offset = source_obj_ghost_view_offset(width, height);
    if (offset < 0 || !dst || !field ||
        pitch < static_cast<std::size_t>(width) * 4 || pitch % 4 ||
        pitch > SIZE_MAX / 224u || stock_x > INT32_MAX - offset)
        return false;
    const auto row_bytes = static_cast<std::size_t>(width) * 4;
    for (int y = 0; y < height; ++y)
        std::memcpy(dst + static_cast<std::size_t>(y) * pitch,
                    field + static_cast<std::size_t>(y) * row_bytes, row_bytes);
    return blend_source_obj_ghost(reinterpret_cast<std::uint32_t*>(dst),
        (pitch / 4) * 224, pitch / 4, width, height,
        stock_x + offset, stock_y, 1, pixels, palette);
}

} // namespace ur::presentation
