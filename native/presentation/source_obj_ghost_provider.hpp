#pragma once

#include "source_obj_ghost_raster.hpp"
#include <optional>

namespace ur::presentation {

// Read-only original source callback. The runtime adapter must resolve this
// through the generated game's immutable source mapping, not a guest bus
// operation, externally supplied ROM, or mutable VRAM. Return false on any
// unmapped byte. No storage or ownership transfer is implied.
using SourceObjRead = bool (*)(const void*, std::uint8_t, std::uint16_t,
                               std::uint8_t*, std::size_t) noexcept;

struct SourceObjComposition {
    std::uint16_t primary;
    std::uint16_t companion;
    std::uint16_t selector;
    bool companion_enabled;
};

// Shipping ghost admission: only selector/gate combinations established by
// original-source composition evidence and observed completed runs. Other
// combinations remain inert until independently verified.
inline constexpr bool source_obj_ghost_pose_supported(
    std::uint16_t selector, std::uint16_t gate) noexcept {
    return (selector == 0u && gate == 0u) ||
           (gate == 1u && (selector == 0u || selector == 2u));
}

namespace source_obj_detail {
struct FramePointer {
    std::uint8_t bank;
    std::uint16_t addr;
};
struct FrameCells {
    std::array<std::optional<std::uint16_t>,30> words{};
};

inline std::optional<FramePointer> pointer(
    SourceObjRead read, const void* ctx, unsigned id) noexcept {
    if (id > (0x7fffu-2u)/3u) return std::nullopt;
    std::array<std::uint8_t,3> entry{};
    const auto addr=static_cast<std::uint16_t>(0x8000u+3u*id);
    if (!read(ctx,0x20,addr,entry.data(),entry.size())) return std::nullopt;
    const unsigned bank=0x23u+entry[2];
    const unsigned offset=entry[0] | (static_cast<unsigned>(entry[1])<<8);
    if (bank>=0x80u || offset<0x8000u) return std::nullopt;
    return FramePointer{static_cast<std::uint8_t>(bank),
                        static_cast<std::uint16_t>(offset)};
}

inline std::optional<FrameCells> frame(
    SourceObjRead read, const void* ctx, std::uint16_t id,
    std::uint16_t selector) noexcept {
    const auto a=pointer(read,ctx,id);
    const auto b=pointer(read,ctx,static_cast<unsigned>(id)+1u);
    // The source oracle only admits monotonically packed same-bank records.
    if (!a || !b || a->bank!=b->bank || b->addr<=a->addr) return std::nullopt;
    const unsigned size=static_cast<unsigned>(b->addr-a->addr);
    if (size<4u || size>64u || (size&1u)) return std::nullopt;
    std::array<std::uint8_t,64> raw{};
    if (!read(ctx,a->bank,a->addr,raw.data(),size)) return std::nullopt;
    FrameCells result;
    unsigned cursor=4;
    for (unsigned cell=0;cell<30;++cell) {
        if (!(raw[cell/8] & (0x80u>>(cell%8)))) continue;
        if (cursor+2>size) return std::nullopt;
        const auto word=static_cast<std::uint16_t>(
            raw[cursor] | (static_cast<unsigned>(raw[cursor+1])<<8));
        cursor+=2;
        const auto row=cell/6;
        if ((selector==1 && row==0) || (selector==2 && row==4)) continue;
        result.words[cell]=word;
    }
    if (cursor!=size) return std::nullopt;
    return result;
}
} // namespace source_obj_detail

// Original P1 83:F0BB..F295 composition: primary and companion share a
// 5x6 lattice, companion wins an enabled occupied cell, and the hidden
// primary word is still consumed. Output is the isolated 64x64 OBJ grid
// with the source-proven one-cell horizontal offset. No HD fallback.
inline std::optional<SourceObjTiles> resolve_source_obj_tiles(
    SourceObjRead read, const void* ctx, SourceObjComposition pose) noexcept {
    if (!read) return std::nullopt;
    using namespace source_obj_detail;
    const auto primary=frame(read,ctx,pose.primary,pose.selector);
    if (!primary) return std::nullopt;
    FrameCells companion{};
    if (pose.companion_enabled) {
        const auto c=frame(read,ctx,pose.companion,pose.selector);
        if (!c) return std::nullopt;
        companion=*c;
    }
    SourceObjTiles out{};
    for (unsigned i=0;i<30;++i) {
        const auto word=companion.words[i] ? companion.words[i] : primary->words[i];
        if (!word) continue;
        const auto value=static_cast<unsigned>(*word);
        const auto bank=static_cast<std::uint8_t>(0x27u+((value&0xfcu)>>2));
        const auto addr=static_cast<std::uint16_t>(
            0x8000u | ((value>>8)<<5) | ((value&3u)<<13));
        auto& tile=out[(i/6)*8+1+(i%6)];
        if (!read(ctx,bank,addr,tile.data(),tile.size())) return std::nullopt;
    }
    return out;
}

} // namespace ur::presentation
