#pragma once
// Conservative byte-preserving edit of the framework's existing GamepadMap.
// Caller must check the live map, exclude local overrides, and atomically
// publish/reload the result. This is not a second runtime mapping authority.
#include <array>
#include <cstddef>
#include <optional>
#include <string>
#include <string_view>

namespace ur::product {
namespace pad_swap_detail {
inline std::string_view trim(std::string_view s) {
    while (!s.empty() && (s.front() == ' ' || s.front() == '\t' || s.front() == '\r'))
        s.remove_prefix(1);
    while (!s.empty() && (s.back() == ' ' || s.back() == '\t' || s.back() == '\r'))
        s.remove_suffix(1);
    return s;
}
inline bool equal(std::string_view a, std::string_view b) {
    if (a.size() != b.size()) return false;
    for (std::size_t i = 0; i < a.size(); ++i) {
        auto lower = [](char c) { return c >= 'A' && c <= 'Z' ? c + ('a' - 'A') : c; };
        if (lower(a[i]) != lower(b[i])) return false;
    }
    return true;
}
} // namespace pad_swap_detail

// expected_south/east are offsets within the seat's 12 SNES commands, as read
// from FindCmdForGamepadButton. Only explicit unique simple rows are editable.
// Unsupported spellings, chords, ambiguous rows and stale mappings are refused.
inline std::optional<std::string> baldosa_swap_face_buttons_ini(
    std::string_view source, int seat, int expected_south, int expected_east) {
    using namespace pad_swap_detail;
    if (seat < 0 || seat > 1 || expected_south < 0 || expected_south >= 12 ||
        expected_east < 0 || expected_east >= 12 || expected_south == expected_east ||
        source.find('\0') != std::string_view::npos)
        return std::nullopt;
    constexpr std::array<std::string_view, 17> names{
        "A", "B", "X", "Y", "Back", "Guide", "Start", "L3", "R3",
        "L1", "R1", "DpadUp", "DpadDown", "DpadLeft", "DpadRight", "L2", "R2"};
    const std::string_view key = seat == 0 ? "Controls" : "ControlsP2";
    bool in_map = false, seen_map = false, seen_row = false;
    std::size_t south_pos = 0, east_pos = 0;
    for (std::size_t pos = 0; pos < source.size();) {
        const auto nl = source.find('\n', pos);
        const auto end = nl == std::string_view::npos ? source.size() : nl;
        auto line = trim(source.substr(pos, end - pos));
        pos = nl == std::string_view::npos ? source.size() : nl + 1;
        if (line.empty() || line.front() == ';' || line.front() == '#') continue;
        if (line.front() == '[') {
            in_map = equal(line, "[GamepadMap]");
            if (in_map && seen_map) return std::nullopt;
            seen_map |= in_map;
            if (line.find(']') != line.size() - 1) return std::nullopt;
            continue;
        }
        if (!in_map) continue;
        const auto eq = line.find('=');
        if (eq == std::string_view::npos) return std::nullopt;
        const auto name = trim(line.substr(0, eq));
        const auto value = trim(line.substr(eq + 1));
        if (value.find('+') != std::string_view::npos) return std::nullopt;
        if (!equal(name, key)) {
            if (!equal(name, "Controls") && !equal(name, "ControlsP2") &&
                !equal(name, "EnableGamepad1") && !equal(name, "EnableGamepad2") &&
                !equal(name, "GamepadDeadzone"))
                return std::nullopt;
            continue;
        }
        if (seen_row) return std::nullopt;
        seen_row = true;
        unsigned used = 0;
        auto rest = value;
        for (int cmd = 0; cmd < 12; ++cmd) {
            const auto comma = rest.find(',');
            if ((cmd == 11) != (comma == std::string_view::npos))
                return std::nullopt;
            const auto token = trim(rest.substr(0, comma));
            std::size_t index = 0;
            while (index < names.size() && !equal(token, names[index])) ++index;
            if (index == names.size() || (used & (1u << index))) return std::nullopt;
            used |= 1u << index;
            if (index == 0) {
                if (cmd != expected_south) return std::nullopt;
                south_pos = static_cast<std::size_t>(token.data() - source.data());
            } else if (index == 1) {
                if (cmd != expected_east) return std::nullopt;
                east_pos = static_cast<std::size_t>(token.data() - source.data());
            }
            if (comma != std::string_view::npos) rest.remove_prefix(comma + 1);
        }
        if ((used & 3u) != 3u) return std::nullopt;
    }
    if (!seen_row) return std::nullopt;
    std::string result(source);
    const char south = result[south_pos];
    const char east = result[east_pos];
    result[south_pos] = east;
    result[east_pos] = south;
    return result;
}
} // namespace ur::product
