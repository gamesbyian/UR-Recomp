#pragma once
// Conservative byte-preserving edit of the framework's existing GamepadMap.
// Caller must check the live map, exclude local overrides, and atomically
// publish/reload the result. This is not a second runtime mapping authority.
#include "local_tournament_atomic_replace.hpp"
#include "local_tournament_launch_path_lock.hpp"

#include <array>
#include <fstream>
#include <utility>
#include <cstddef>
#include <optional>
#include <string>
#include <string_view>

namespace ur::product {

// Keep the current editable physical button visible even when it is outside
// the first six inspection rows. The caller supplies the live command reader;
// this is presentation only, with no independent mapping state.
template <std::size_t N, typename ReadCommand>
inline std::array<std::string, 6> baldosa_pad_selected_rows(
    const char* const (&names)[N], int selected, ReadCommand read_command) {
    std::array<std::string, 6> rows{};
    if (selected < 0 || static_cast<std::size_t>(selected) >= N) return rows;
    const auto start = static_cast<std::size_t>(selected) / rows.size() * rows.size();
    for (std::size_t i = 0; i < rows.size() && start + i < N; ++i) {
        const auto button = start + i;
        rows[i] = std::string(button == static_cast<std::size_t>(selected) ? "> " : "  ") +
            names[button] + ": " + read_command(static_cast<int>(button));
    }
    return rows;
}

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

// Expected commands are offsets within the seat's 12 SNES commands, as read
// from FindCmdForGamepadButton. Only explicit unique simple rows are editable.
// expected_east == -1 explicitly requests a move to an unused physical button.
// Unsupported spellings, chords, ambiguous rows and stale mappings are refused.
inline std::optional<std::string> baldosa_swap_face_buttons_ini(
    std::string_view source, int seat, int expected_south, int expected_east,
    int first_button = 0, int second_button = 1) {
    using namespace pad_swap_detail;
    if (seat < 0 || seat > 1 || expected_south < 0 || expected_south >= 12 ||
        expected_east < -1 || expected_east >= 12 || expected_south == expected_east ||
        source.find('\0') != std::string_view::npos)
        return std::nullopt;
    constexpr std::array<std::string_view, 17> names{
        "A", "B", "X", "Y", "Back", "Guide", "Start", "L3", "R3",
        "L1", "R1", "DpadUp", "DpadDown", "DpadLeft", "DpadRight", "L2", "R2"};
    if (first_button < 0 || second_button < 0 || first_button == second_button ||
        first_button >= static_cast<int>(names.size()) ||
        second_button >= static_cast<int>(names.size())) return std::nullopt;
    const std::string_view key = seat == 0 ? "Controls" : "ControlsP2";
    bool in_map = false, seen_map = false, seen_row = false;
    std::size_t south_pos = 0, east_pos = 0, south_len = 0, east_len = 0;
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
            // The pinned generated default uses Lb/Rb for L1/R1.
            if (equal(token, "Lb")) index = 9;
            if (equal(token, "Rb")) index = 10;
            if (index == names.size() || (used & (1u << index))) return std::nullopt;
            used |= 1u << index;
            if (index == static_cast<std::size_t>(first_button)) {
                if (cmd != expected_south) return std::nullopt;
                south_pos = static_cast<std::size_t>(token.data() - source.data());
                south_len = token.size();
            } else if (index == static_cast<std::size_t>(second_button)) {
                if (cmd != expected_east) return std::nullopt;
                east_pos = static_cast<std::size_t>(token.data() - source.data());
                east_len = token.size();
            }
            if (comma != std::string_view::npos) rest.remove_prefix(comma + 1);
        }
        if (!south_len || (expected_east >= 0 && !east_len)) return std::nullopt;
    }
    if (!seen_row) return std::nullopt;
    std::string result(source);
    if (expected_east == -1) {
        // The target was absent from the complete unique row.
        result.replace(south_pos, south_len, names[second_button]);
        return result;
    }
    const std::string south(source.substr(south_pos, south_len));
    const std::string east(source.substr(east_pos, east_len));
    // Replace the later token first so differing token lengths never shift
    // the earlier offset. Preserve whitespace and the exact token spellings.
    if (south_pos < east_pos) {
        result.replace(east_pos, east_len, south);
        result.replace(south_pos, south_len, east);
    } else {
        result.replace(south_pos, south_len, east);
        result.replace(east_pos, east_len, south);
    }
    return result;
}

// Persistence deliberately uses the existing product staged writer and
// nonblocking per-path lock. The lock protects cooperating remap operations;
// a foreign editor does not honor it, so also check exact bytes before
// publishing and before any compensating rollback.
enum class BaldosaPadSwapResult {
    Saved, Unsupported, Busy, ChangedElsewhere, WriteFailed,
    ReloadFailedRestored, Uncertain
};

namespace pad_swap_detail {
inline bool no_local_override(const std::filesystem::path& local) {
    if (local.empty()) return false;
    std::error_code ec;
    const auto status = std::filesystem::symlink_status(local, ec);
    return status.type() == std::filesystem::file_type::not_found &&
        (!ec || ec == std::errc::no_such_file_or_directory);
}

inline std::optional<std::string> read_config(const std::filesystem::path& path) {
    constexpr std::size_t limit = 256 * 1024;
    std::error_code ec;
    const auto status = std::filesystem::symlink_status(path, ec);
    if (ec || !std::filesystem::is_regular_file(status)) return std::nullopt;
    std::ifstream file(path, std::ios::binary);
    if (!file) return std::nullopt;
    std::string bytes(limit + 1, '\0');
    file.read(bytes.data(), static_cast<std::streamsize>(bytes.size()));
    const auto length = file.gcount();
    if (file.bad() || !file.eof() || length <= 0 ||
        static_cast<std::size_t>(length) > limit) return std::nullopt;
    bytes.resize(static_cast<std::size_t>(length));
    return bytes;
}
} // namespace pad_swap_detail

// The snapshot returns the framework's raw command for each physical button
// (both seats, single-button masks). The reload callback invokes its actual
// parser. No alternate mapping state is retained by the product.
template <std::size_t Buttons, typename Snapshot, typename Reload>
BaldosaPadSwapResult baldosa_publish_face_button_swap(
    const std::filesystem::path& path,
    const std::filesystem::path& local_override,
    int seat, int first_command,
    const std::array<int, 2 * Buttons>& expected_live,
    Snapshot snapshot, Reload reload, int first_button = 0, int second_button = 1,
    std::optional<int> vacant_command = std::nullopt) {
    using Result = BaldosaPadSwapResult;
    static_assert(Buttons >= 2);
    if (path.empty() || seat < 0 || seat > 1 || first_button < 0 ||
        second_button < 0 || first_button == second_button ||
        static_cast<std::size_t>(first_button) >= Buttons ||
        static_cast<std::size_t>(second_button) >= Buttons ||
        !pad_swap_detail::no_local_override(local_override))
        return Result::Unsupported;
    TournamentLaunchPathLock lock(path, true);
    if (!lock.acquired()) return lock.busy() ? Result::Busy : Result::WriteFailed;
    if (snapshot() != expected_live) return Result::ChangedElsewhere;
    const auto source = pad_swap_detail::read_config(path);
    if (!source) return Result::Unsupported;
    const auto south = static_cast<std::size_t>(seat) * Buttons + first_button;
    const auto east = static_cast<std::size_t>(seat) * Buttons + second_button;
    const bool move = vacant_command && expected_live[east] == *vacant_command;
    if (!move && expected_live[east] - first_command == -1)
        return Result::Unsupported;
    const auto updated = baldosa_swap_face_buttons_ini(
        *source, seat, expected_live[south] - first_command,
        move ? -1 : expected_live[east] - first_command, first_button, second_button);
    if (!updated) return Result::Unsupported;
    auto wanted = expected_live;
    std::swap(wanted[south], wanted[east]);
    if (!pad_swap_detail::no_local_override(local_override) ||
        pad_swap_detail::read_config(path) != source ||
        snapshot() != expected_live) return Result::ChangedElsewhere;
    if (!write_host_replace_staged(path, *updated, "urpad"))
        return Result::WriteFailed;
    reload();
    if (pad_swap_detail::read_config(path) == updated &&
        pad_swap_detail::no_local_override(local_override) &&
        snapshot() == wanted) return Result::Saved;

    // Never erase a newer foreign edit. If our exact bytes still own the
    // file, restore the previous config then reload and verify every single
    // button. Uncertain is deliberately not reported as a successful change.
    if (!pad_swap_detail::no_local_override(local_override) ||
        pad_swap_detail::read_config(path) != updated ||
        !write_host_replace_staged(path, *source, "urpad"))
        return Result::Uncertain;
    reload();
    return pad_swap_detail::read_config(path) == source &&
        pad_swap_detail::no_local_override(local_override) &&
        snapshot() == expected_live
        ? Result::ReloadFailedRestored : Result::Uncertain;
}

} // namespace ur::product
