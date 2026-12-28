#pragma once
// Transactional editing of explicit keybinds.ini controller assignments.
// The framework still owns the live scancode table; no parallel gameplay map.
#include "baldosa_face_button_swap.hpp"

namespace ur::product {

using BaldosaKeyboardSnapshot = std::array<int, 24>;

namespace keyboard_edit_detail {
constexpr std::array<std::string_view, 12> names{
    "a", "b", "x", "y", "l", "r", "start", "select", "up", "down", "left", "right"};

inline std::string_view trim(std::string_view s) {
    const auto ws = [](char c) {
        return c == ' ' || c == '\t' || c == '\r' || c == '\v' || c == '\f';
    };
    while (!s.empty() && ws(s.front())) s.remove_prefix(1);
    while (!s.empty() && ws(s.back())) s.remove_suffix(1);
    return s;
}

struct Parsed {
    BaldosaKeyboardSnapshot bindings{};
    std::array<std::size_t, 24> offset{}, length{};
};

// Accept only unambiguous explicit assignments. The pinned framework reads
// with fgets(256), case-sensitive section names, case-insensitive keys and
// no inline comments. Refuse long lines and partial/duplicate maps instead
// of guessing the meaning of legacy or manually edited files.
// Decode must return nullopt for unsupported names, not silently unbind.
template <typename Decode>
std::optional<Parsed> parse(std::string_view bytes, Decode decode) {
    if (bytes.find('\0') != std::string_view::npos ||
        bytes.substr(0, 3) == "\xef\xbb\xbf") return std::nullopt;
    Parsed parsed;
    std::array<bool, 24> seen{};
    std::array<bool, 2> sections{};
    int player = -1;
    for (std::size_t pos = 0; pos < bytes.size();) {
        const auto nl = bytes.find('\n', pos);
        const auto end = nl == std::string_view::npos ? bytes.size() : nl;
        if (end - pos >= 254) return std::nullopt;
        const auto line = trim(bytes.substr(pos, end - pos));
        pos = nl == std::string_view::npos ? bytes.size() : nl + 1;
        if (line.empty() || line.front() == '#' || line.front() == ';') continue;
        if (line.front() == '[') {
            if (line.find(']') != line.size() - 1) return std::nullopt;
            player = line == "[player1]" ? 0 : line == "[player2]" ? 1 : -1;
            if (player >= 0) {
                if (sections[player]) return std::nullopt;
                sections[player] = true;
            }
            continue;
        }
        if (player < 0) continue;
        const auto eq = line.find('=');
        if (eq == std::string_view::npos) return std::nullopt;
        const auto key = trim(line.substr(0, eq));
        const auto value = trim(line.substr(eq + 1));
        for (std::size_t i = 0; i < names.size(); ++i) {
            if (!pad_swap_detail::equal(key, names[i])) continue;
            const auto index = static_cast<std::size_t>(player) * names.size() + i;
            if (seen[index]) return std::nullopt;
            const auto code = decode(value);
            if (!code) return std::nullopt;
            seen[index] = true;
            parsed.bindings[index] = *code;
            parsed.offset[index] = static_cast<std::size_t>(value.data() - bytes.data());
            parsed.length[index] = value.size();
            break;
        }
    }
    for (const bool present : seen) if (!present) return std::nullopt;
    return parsed;
}
} // namespace keyboard_edit_detail

enum class BaldosaKeyboardEditResult {
    Saved, Unsupported, Busy, Held, ChangedElsewhere, WriteFailed,
    ApplyFailedRestored, Uncertain
};

// expected_bytes and expected_live are the confirmation snapshot, not a
// fresh read taken after the player confirms. The host supplies the actual
// framework path, strict SDL name decoder, live reader/setter and held-key
// guard. The setter must only change the selected live assignment and must
// not write the file. Never call keybinds_save or keybinds_init here.
template <typename Decode, typename Snapshot, typename Apply, typename Ready>
BaldosaKeyboardEditResult baldosa_publish_keyboard_binding(
    const std::filesystem::path& path, int player, int button, int replacement,
    std::string_view replacement_name, const std::string& expected_bytes,
    const BaldosaKeyboardSnapshot& expected_live, Decode decode,
    Snapshot snapshot, Apply apply, Ready ready) {
    using Result = BaldosaKeyboardEditResult;
    using namespace keyboard_edit_detail;
    if (path.empty() || player < 1 || player > 2 || button < 0 || button >= 12 ||
        replacement_name.empty() || trim(replacement_name) != replacement_name ||
        replacement_name.find_first_of("\r\n") != std::string_view::npos ||
        replacement_name.find('\0') != std::string_view::npos ||
        decode(replacement_name) != std::optional<int>(replacement))
        return Result::Unsupported;
    const auto index = static_cast<std::size_t>((player - 1) * 12 + button);
    if (expected_live[index] == replacement) return Result::Unsupported;

    TournamentLaunchPathLock lock(path, true);
    if (!lock.acquired()) return lock.busy() ? Result::Busy : Result::WriteFailed;
    const auto bytes = pad_swap_detail::read_config(path);
    if (!bytes) return Result::Unsupported;
    if (*bytes != expected_bytes || snapshot() != expected_live)
        return Result::ChangedElsewhere;
    const auto parsed = parse(*bytes, decode);
    if (!parsed || parsed->bindings != expected_live) return Result::Unsupported;
    auto wanted = expected_live;
    wanted[index] = replacement;
    std::string updated(*bytes);
    updated.replace(parsed->offset[index], parsed->length[index], replacement_name);
    const auto proposed = parse(updated, decode);
    if (!proposed || proposed->bindings != wanted) return Result::Unsupported;
    if (!ready()) return Result::Held;
    if (pad_swap_detail::read_config(path) != bytes || snapshot() != expected_live)
        return Result::ChangedElsewhere;
    if (!write_host_replace_staged(path, updated, "urkeys")) return Result::WriteFailed;

    // Do not apply to live state if publication cannot be confirmed, if
    // the input guard changed, or if another live assignment has changed.
    bool applied = false;
    if (pad_swap_detail::read_config(path) == std::optional<std::string>(updated) &&
        snapshot() == expected_live && ready()) {
        apply(player, button, replacement);
        applied = true;
        if (snapshot() == wanted &&
            pad_swap_detail::read_config(path) == std::optional<std::string>(updated))
            return Result::Saved;
    }

    // Do not overwrite a foreign edit or unrelated live state. Restore
    // only our exact bytes and our selected assignment; verify both.
    if (pad_swap_detail::read_config(path) != std::optional<std::string>(updated) ||
        !write_host_replace_staged(path, *bytes, "urkeys"))
        return Result::Uncertain;
    if (applied) {
        auto current = snapshot();
        current[index] = expected_live[index];
        if (current != expected_live) return Result::Uncertain;
        apply(player, button, expected_live[index]);
    }
    return pad_swap_detail::read_config(path) == bytes && snapshot() == expected_live
        ? Result::ApplyFailedRestored : Result::Uncertain;
}

} // namespace ur::product
