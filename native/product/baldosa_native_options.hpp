#pragma once

// Native Windows Modern OPTIONS for the pinned Baldosa host.
//
// A pure, host-injected model: it owns no SDL, painter, guest memory or
// controller edge. Every row is a control the shipping host genuinely
// applies (window mode, swap interval, mixer level) -- there are no
// functional-looking toggles that do nothing. Anything the pinned host does
// not honour (rumble, render scale) is deliberately absent rather than disabled.
//
// Persistence reuses the existing Modern HostSettings model and the existing
// typed HostProductState codec/CAS store, but in its OWN file
// (options-v1.txt) so a settings write can never interfere with the
// create-only active-racer selector in host-state-v1.txt, and a damaged
// settings file can never stop the game or a first-racer creation.
//
// Volume stays the framework's own [Sound] Volume in config.ini, exactly as
// the legacy Modern host treats it; the host seam rewrites it immediately.

#include "host_product_state.hpp"
#include "host_product_store.hpp"
#include "local_tournament_utf8_path.hpp"

#include <algorithm>
#include <array>
#include <vector>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <optional>
#include <string>
#include <system_error>

namespace ur::product {

enum class BaldosaOptionsRow : std::uint8_t {
    Display = 0,
    VSync = 1,
    Volume = 2,
    Controls = 3,
    Reset = 4,
    Motion = 5,
    FocusPause = 6,
    Ghost = 7,
    Output = 8,
    Widescreen = 9,
};
inline constexpr std::size_t kBaldosaOptionsRowCount = 10;
inline constexpr int kBaldosaOptionsVolumeStep = 10;
inline constexpr int kBaldosaOptionsDefaultVolume = 100;

enum class BaldosaOptionsStatus : std::uint8_t {
    None = 0,
    Saved,
    DefaultsRestored,
    ApplyFailed,        // live host refused; nothing changed
    SaveFailed,         // could not persist; live change was rolled back
    ChangedElsewhere,   // another process rewrote the file; rolled back
    DamagedQuarantined, // damaged file preserved aside, fresh file written
    RollbackFailed,     // persistence failed and host refused display restoration
    VolumeRollbackFailed, // reset failed and volume could not be restored
    ResetRollbackFailed,  // neither display nor volume could be restored
};

// The live host seam. Plain function pointers keep the model unit-testable
// without SDL or the pinned framework.
struct BaldosaOptionsHost {
    void* ctx = nullptr;
    // 0 windowed / 1 borderless / 2 exclusive ; 0 off / 1 on / 2 adaptive.
    bool (*get_display)(void*, int* fullscreen, int* vsync) = nullptr;
    bool (*apply_display)(void*, int fullscreen, int vsync) = nullptr;
    int (*get_volume)(void*) = nullptr;
    // Returns the applied percent, or -1 when rejected.
    int (*set_volume)(void*, int percent) = nullptr;

    int (*get_ghost)(void*) = nullptr;
    bool (*set_ghost)(void*, int) = nullptr;

    // Boot staging is separate from actual live readback.
    void (*stage_boot_output)(void*, int width, int height) = nullptr;
    bool (*get_output)(void*, int* width, int* height) = nullptr;
    void (*forget_windowed_output)(void*) = nullptr;
    std::vector<HostOutputMode> (*output_modes)(void*) = nullptr;
    // 1 applied, 0 refused with prior output intact, -1 rollback failed.
    int (*apply_output)(void*, int width, int height) = nullptr;
    // The native renderer consumes this model's saved preference directly.
    bool widescreen_supported = false;

    bool valid() const noexcept {
        return get_display && apply_display && get_volume && set_volume;
    }
};

enum class BaldosaOptionsLoad : std::uint8_t {
    Missing,   // no file: the framework's own config is authoritative
    Loaded,
    Damaged,   // present but rejected; defaults are NOT forced onto the host
    IoError,
};

struct BaldosaNativeOptions {
    bool open = false;
    bool controls_help = false;
    // 0 = fixed menu help; 1–6 = live pad maps; 7–10 = live keyboard maps.
    unsigned controls_page = 0;
    BaldosaOptionsRow selected = BaldosaOptionsRow::Display;
    BaldosaOptionsStatus status = BaldosaOptionsStatus::None;
    HostDisplayMode display = HostDisplayMode::Windowed;
    HostVSyncMode vsync = HostVSyncMode::On;
    bool live_display_known = false;
    int volume = kBaldosaOptionsDefaultVolume;
    int ghost = -1; // no active named profile
    std::optional<bool> motion; // absent = system preference
    int motion_override = -1; // explicit environment override, if any
    BaldosaOptionsLoad load = BaldosaOptionsLoad::Missing;
    // Exact complete state last read from / written to disk: the CAS token.
    std::optional<HostProductState> persisted;
    std::string path;
    BaldosaOptionsHost host;
};

inline std::filesystem::path baldosa_options_path(
    const std::filesystem::path& user_root) {
    return user_root / "options-v1.txt";
}

constexpr int baldosa_options_display_value(HostDisplayMode mode) noexcept {
    return static_cast<int>(mode);
}
constexpr int baldosa_options_vsync_value(HostVSyncMode mode) noexcept {
    return static_cast<int>(mode);
}

constexpr const char* baldosa_options_display_label(
    HostDisplayMode mode) noexcept {
    switch (mode) {
    case HostDisplayMode::Windowed: return "WINDOWED";
    case HostDisplayMode::BorderlessFullscreen: return "BORDERLESS";
    case HostDisplayMode::Fullscreen: return "FULLSCREEN";
    }
    return "WINDOWED";
}
constexpr const char* baldosa_options_vsync_label(
    HostVSyncMode mode) noexcept {
    switch (mode) {
    case HostVSyncMode::Off: return "OFF";
    case HostVSyncMode::On: return "ON";
    case HostVSyncMode::Adaptive: return "ADAPTIVE";
    }
    return "ON";
}
constexpr const char* baldosa_options_row_label(
    BaldosaOptionsRow row) noexcept {
    switch (row) {
    case BaldosaOptionsRow::Display: return "DISPLAY";
    case BaldosaOptionsRow::VSync: return "VSYNC";
    case BaldosaOptionsRow::Volume: return "VOLUME";
    case BaldosaOptionsRow::Controls: return "CONTROLS";
    case BaldosaOptionsRow::Reset: return "DEFAULTS";
    case BaldosaOptionsRow::Ghost: return "GHOST";
    case BaldosaOptionsRow::Motion: return "MOTION";
    case BaldosaOptionsRow::FocusPause: return "FOCUS PAUSE";
    case BaldosaOptionsRow::Output: return "OUTPUT";
    case BaldosaOptionsRow::Widescreen: return "WIDESCREEN";
    }
    return "";
}
constexpr const char* baldosa_options_status_text(
    BaldosaOptionsStatus status) noexcept {
    switch (status) {
    case BaldosaOptionsStatus::None: return "";
    case BaldosaOptionsStatus::Saved: return "SAVED";
    case BaldosaOptionsStatus::DefaultsRestored: return "DEFAULTS RESTORED";
    case BaldosaOptionsStatus::ApplyFailed: return "NOT APPLIED";
    case BaldosaOptionsStatus::SaveFailed: return "NOT SAVED - CHECK DATA";
    case BaldosaOptionsStatus::ChangedElsewhere:
        return "CHANGED ELSEWHERE - RETRY";
    case BaldosaOptionsStatus::DamagedQuarantined:
        return "OLD FILE KEPT .damaged";
    case BaldosaOptionsStatus::RollbackFailed:
        return "DISPLAY NOT RESTORED";
    case BaldosaOptionsStatus::VolumeRollbackFailed:
        return "VOLUME NOT RESTORED";
    case BaldosaOptionsStatus::ResetRollbackFailed:
        return "OPTIONS NOT RESTORED";
    }
    return "";
}

constexpr HostDisplayMode baldosa_options_cycle_display(
    HostDisplayMode mode, int delta) noexcept {
    int value = static_cast<int>(mode) + (delta >= 0 ? 1 : -1);
    if (value < 0) value = 2;
    if (value > 2) value = 0;
    return static_cast<HostDisplayMode>(value);
}
constexpr HostVSyncMode baldosa_options_cycle_vsync(
    HostVSyncMode mode, int delta) noexcept {
    int value = static_cast<int>(mode) + (delta >= 0 ? 1 : -1);
    if (value < 0) value = 2;
    if (value > 2) value = 0;
    return static_cast<HostVSyncMode>(value);
}

inline const char* baldosa_options_ghost_label(int value) noexcept {
    switch (value) {
    case 0: return "OFF";
    case 1: return "PREVIOUS";
    case 2: return "PERSONAL BEST";
    default: return "";
    }
}
inline bool baldosa_options_output_visible(const BaldosaNativeOptions& model) noexcept {
    return model.live_display_known && model.display == HostDisplayMode::Fullscreen &&
           model.host.output_modes && model.host.apply_output && model.host.get_output;
}
inline HostWidescreenMode baldosa_options_widescreen(
    const BaldosaNativeOptions& model) noexcept {
    return model.host.widescreen_supported && model.persisted
        ? model.persisted->settings.widescreen_mode : HostWidescreenMode::Original;
}
inline std::size_t baldosa_options_visible_row_count(const BaldosaNativeOptions& model) noexcept {
    return 7u + (model.host.widescreen_supported ? 1u : 0u) +
           (model.ghost >= 0 ? 1u : 0u) +
           (baldosa_options_output_visible(model) ? 1u : 0u);
}
inline std::size_t baldosa_options_selected_index(const BaldosaNativeOptions& model) noexcept {
    if (model.selected == BaldosaOptionsRow::Widescreen) return 7u;
    if (model.selected == BaldosaOptionsRow::Ghost)
        return 7u + (model.host.widescreen_supported ? 1u : 0u);
    if (model.selected == BaldosaOptionsRow::Output)
        return 7u + (model.host.widescreen_supported ? 1u : 0u) +
            (model.ghost >= 0 ? 1u : 0u);
    return static_cast<std::size_t>(model.selected);
}
inline BaldosaOptionsRow baldosa_options_row_at(
    const BaldosaNativeOptions& model, std::size_t index) noexcept {
    if (index < 7) return static_cast<BaldosaOptionsRow>(index);
    if (model.host.widescreen_supported) {
        if (index == 7) return BaldosaOptionsRow::Widescreen;
        --index;
    }
    if (index == 7 && model.ghost >= 0) return BaldosaOptionsRow::Ghost;
    return BaldosaOptionsRow::Output;
}
inline std::optional<HostOutputResolution> baldosa_options_live_output(
    const BaldosaNativeOptions& model) {
    int w = 0, h = 0;
    if (!model.host.get_output || !model.host.get_output(model.host.ctx, &w, &h))
        return std::nullopt;
    const auto value = w == 0 && h == 0 ? HostOutputResolution::native()
                                      : HostOutputResolution::explicit_size(w, h);
    if (!valid_output_resolution(value)) return std::nullopt;
    return value;
}

// The native race lifecycle reads this same typed store at the focus edge.
// Missing or damaged settings retain the existing enabled default.
inline bool baldosa_options_focus_pause(const BaldosaNativeOptions& model) noexcept {
    return model.persisted ? model.persisted->settings.pause_on_focus_loss
                           : HostSettings{}.pause_on_focus_loss;
}

namespace baldosa_options_detail {

inline bool display_in_range(int value) noexcept {
    return value >= 0 && value <= 2;
}

// Loads the persisted file; never throws, never modifies anything.
inline BaldosaOptionsLoad read_state(
    const std::string& path, std::optional<HostProductState>& out) {
    out.reset();
    if (path.empty()) return BaldosaOptionsLoad::IoError;
    const auto loaded = load_host_product_state_file(path);
    switch (loaded.status) {
    case HostProductLoadStatus::Loaded:
        out = loaded.state;
        return BaldosaOptionsLoad::Loaded;
    case HostProductLoadStatus::Missing:
        return BaldosaOptionsLoad::Missing;
    case HostProductLoadStatus::Rejected:
        return BaldosaOptionsLoad::Damaged;
    case HostProductLoadStatus::IoError:
        break;
    }
    return BaldosaOptionsLoad::IoError;
}

inline void pull_live(BaldosaNativeOptions& model) {
    const int ghost = model.host.get_ghost && model.host.set_ghost
        ? model.host.get_ghost(model.host.ctx) : -1;
    model.ghost = ghost >= 0 && ghost <= 2 ? ghost : -1;
    int fullscreen = 0;
    int vsync = 1;
    model.live_display_known = model.host.valid() &&
        model.host.get_display(model.host.ctx, &fullscreen, &vsync) &&
        display_in_range(fullscreen) && display_in_range(vsync);
    if (model.live_display_known) {
        model.display = static_cast<HostDisplayMode>(fullscreen);
        model.vsync = static_cast<HostVSyncMode>(vsync);
    }
    if (model.host.valid()) {
        const int volume = model.host.get_volume(model.host.ctx);
        if (volume >= 0 && volume <= 100) model.volume = volume;
    }
}

// Rename a rejected file aside, keeping the player's bytes. Never overwrites
// or deletes an earlier quarantined copy: the first free name among
// <file>.damaged, .damaged.1 ... .damaged.15 is used, and when all are taken
// the change fails closed (SaveFailed) until the player frees one.
inline bool quarantine_damaged(const std::string& path) {
    namespace fs = std::filesystem;
    // The options store path is UTF-8; Windows narrow path construction
    // interprets it in the active ANSI code page and can lose user data.
    const fs::path source = host_native_path_from_utf8(path);
    for (int index = 0; index < 16; ++index) {
        fs::path aside = source;
        aside += index == 0 ? std::string(".damaged")
                            : ".damaged." + std::to_string(index);
        std::error_code ec;
        const auto status = fs::symlink_status(aside, ec);
        if (status.type() != fs::file_type::not_found) continue;
        ec.clear();
        fs::rename(source, aside, ec);
        return !ec;  // a failed rename leaves every earlier copy intact
    }
    return false;
}

// Persist display/vsync through the existing typed store. `expected` is the
// exact state last observed; nullopt means create-only.
inline BaldosaOptionsStatus persist(
    BaldosaNativeOptions& model, HostDisplayMode display, HostVSyncMode vsync,
    bool quarantine_first, std::optional<bool> motion,
    std::optional<bool> focus_pause = std::nullopt, bool reset_output = false,
    std::optional<HostOutputResolution> output = std::nullopt,
    std::optional<HostWidescreenMode> widescreen = std::nullopt) {
    HostProductState next = model.persisted.value_or(HostProductState{});
    next.settings.display_mode = display;
    next.settings.vsync_mode = vsync;
    next.settings.reduced_motion = motion;
    if (focus_pause) next.settings.pause_on_focus_loss = *focus_pause;
    if (reset_output) next.settings.output_resolution = HostOutputResolution::native();
    else if (output) next.settings.output_resolution = *output;
    if (reset_output && model.host.widescreen_supported)
        next.settings.widescreen_mode = HostWidescreenMode::Original;
    else if (widescreen) next.settings.widescreen_mode = *widescreen;
    std::optional<HostProductState> expected = model.persisted;
    BaldosaOptionsStatus damaged_note = BaldosaOptionsStatus::None;
    if (quarantine_first) {
        if (!quarantine_damaged(model.path))
            return BaldosaOptionsStatus::SaveFailed;
        expected.reset();
        damaged_note = BaldosaOptionsStatus::DamagedQuarantined;
    }
    switch (save_host_product_state_file_if_current(
        model.path, expected, next)) {
    case HostProductSaveStatus::Saved:
        model.persisted = next;
        model.motion = next.settings.reduced_motion;
        model.load = BaldosaOptionsLoad::Loaded;
        return damaged_note != BaldosaOptionsStatus::None
            ? damaged_note : BaldosaOptionsStatus::Saved;
    case HostProductSaveStatus::Conflict: {
        // Learn what is on disk now so the next attempt is a clean CAS.
        std::optional<HostProductState> current;
        const auto load = read_state(model.path, current);
        model.persisted = current;
        model.motion = current ? current->settings.reduced_motion : std::nullopt;
        model.load = load;
        return BaldosaOptionsStatus::ChangedElsewhere;
    }
    case HostProductSaveStatus::Rejected:
    case HostProductSaveStatus::IoError:
        break;
    }
    return BaldosaOptionsStatus::SaveFailed;
}

}  // namespace baldosa_options_detail

// Boot: restore the persisted display/vsync BEFORE the window exists. A
// missing file leaves the framework's own config.ini authoritative; a
// damaged one is reported through the model and defaults are not forced.
inline void baldosa_options_boot(
    BaldosaNativeOptions& model, const std::string& path,
    const BaldosaOptionsHost& host) {
    model = BaldosaNativeOptions{};
    model.path = path;
    model.host = host;
    model.load = baldosa_options_detail::read_state(path, model.persisted);
    model.motion = model.persisted ? model.persisted->settings.reduced_motion : std::nullopt;
    if (model.load == BaldosaOptionsLoad::Loaded && host.valid()) {
        const auto& settings = model.persisted->settings;
        (void)host.apply_display(
            host.ctx, baldosa_options_display_value(settings.display_mode),
            baldosa_options_vsync_value(settings.vsync_mode));
        if (host.stage_boot_output && settings.display_mode == HostDisplayMode::Fullscreen)
            host.stage_boot_output(host.ctx, settings.output_resolution.width,
                                   settings.output_resolution.height);
    }
    baldosa_options_detail::pull_live(model);
}

enum class BaldosaOptionsAdopt : std::uint8_t {
    NoStore,    // no readable typed store: config.ini stays authoritative
    Unchanged,  // the store already records the live display
    Saved,      // the live display was written to the store
    Conflict,   // another writer changed the store between read and write
    Failed,     // out-of-range values or the write failed
};

// A display change made outside Options (the framework's Alt+Enter, the
// in-game launcher) reaches only config.ini. Boot restores the typed store
// over config.ini, so once a store exists such a change would be lost on the
// next launch. Record the live display/vsync into an EXISTING store with a
// compare-and-swap against what was just read; never create one (a missing
// store keeps config.ini authoritative) and never rewrite a damaged one.
inline BaldosaOptionsAdopt baldosa_options_adopt_live_display(
    const std::string& path, int fullscreen, int vsync) {
    if (!baldosa_options_detail::display_in_range(fullscreen) ||
        !baldosa_options_detail::display_in_range(vsync))
        return BaldosaOptionsAdopt::Failed;
    std::optional<HostProductState> current;
    if (baldosa_options_detail::read_state(path, current) !=
            BaldosaOptionsLoad::Loaded || !current)
        return BaldosaOptionsAdopt::NoStore;
    const auto display = static_cast<HostDisplayMode>(fullscreen);
    const auto sync = static_cast<HostVSyncMode>(vsync);
    if (current->settings.display_mode == display &&
        current->settings.vsync_mode == sync)
        return BaldosaOptionsAdopt::Unchanged;
    HostProductState next = *current;
    next.settings.display_mode = display;
    next.settings.vsync_mode = sync;
    switch (save_host_product_state_file_if_current(path, current, next)) {
    case HostProductSaveStatus::Saved: return BaldosaOptionsAdopt::Saved;
    case HostProductSaveStatus::Conflict: return BaldosaOptionsAdopt::Conflict;
    case HostProductSaveStatus::Rejected:
    case HostProductSaveStatus::IoError: break;
    }
    return BaldosaOptionsAdopt::Failed;
}

inline void baldosa_options_open(BaldosaNativeOptions& model) {
    // Re-read both the live host and the file so the panel is truthful about
    // window-key changes and edits made by another process.
    baldosa_options_detail::pull_live(model);
    model.load = baldosa_options_detail::read_state(
        model.path, model.persisted);
    model.motion = model.persisted ? model.persisted->settings.reduced_motion : std::nullopt;
    model.open = true;
    model.controls_help = false;
    model.controls_page = 0;
    model.selected = BaldosaOptionsRow::Display;
    model.status = BaldosaOptionsStatus::None;
}

inline void baldosa_options_close(BaldosaNativeOptions& model) {
    if (model.controls_help) {
        model.controls_help = false;
        return;
    }
    model.open = false;
    model.status = BaldosaOptionsStatus::None;
}

// Framework window commands can run while either Options panel is open.
// Refresh the cheap live display seam without reloading the CAS token or
// touching any settings file. If Output disappeared, consume the triggering
// action rather than applying it to a different row.
inline bool baldosa_options_refresh_live_display(BaldosaNativeOptions& model) {
    if (!model.open) return false;
    int fullscreen = 0, vsync = 1;
    const bool known = model.host.valid() &&
        model.host.get_display(model.host.ctx, &fullscreen, &vsync) &&
        baldosa_options_detail::display_in_range(fullscreen) &&
        baldosa_options_detail::display_in_range(vsync);
    const bool changed = known != model.live_display_known ||
        (known && (fullscreen != baldosa_options_display_value(model.display) ||
                   vsync != baldosa_options_vsync_value(model.vsync)));
    model.live_display_known = known;
    if (known) {
        model.display = static_cast<HostDisplayMode>(fullscreen);
        model.vsync = static_cast<HostVSyncMode>(vsync);
    }
    if (changed && (model.status == BaldosaOptionsStatus::Saved ||
                    model.status == BaldosaOptionsStatus::DefaultsRestored))
        model.status = BaldosaOptionsStatus::None;
    if (model.selected == BaldosaOptionsRow::Output &&
        !baldosa_options_output_visible(model)) {
        model.selected = BaldosaOptionsRow::Display;
        return true;
    }
    return false;
}

// The framework adopts its own external display changes into an existing
// typed store. An open panel can still hold the earlier CAS token even after
// its live labels have refreshed. Before a player edit, recognize only the
// exact display-only successor matching the live host. All unrelated edits
// still conflict normally; the final save remains a compare-and-swap.
// No file access is added to the per-frame refresh path.
inline void baldosa_options_sync_adopted_display(BaldosaNativeOptions& model) {
    if (!model.open || !model.live_display_known || !model.persisted) return;
    if (model.persisted->settings.display_mode == model.display &&
        model.persisted->settings.vsync_mode == model.vsync) return;
    auto expected = *model.persisted;
    expected.settings.display_mode = model.display;
    expected.settings.vsync_mode = model.vsync;
    std::optional<HostProductState> current;
    if (baldosa_options_detail::read_state(model.path, current) ==
            BaldosaOptionsLoad::Loaded && current && *current == expected)
        model.persisted = current;
}

inline void baldosa_options_move(BaldosaNativeOptions& model, int delta) {
    if (baldosa_options_refresh_live_display(model)) return;
    if (model.controls_help || delta == 0) return;
    const int count = static_cast<int>(baldosa_options_visible_row_count(model));
    int index = static_cast<int>(baldosa_options_selected_index(model));
    if (index >= count) index = 0;
    index = (index + (delta > 0 ? 1 : -1) + count) % count;
    model.selected = baldosa_options_row_at(model, static_cast<std::size_t>(index));
    model.status = BaldosaOptionsStatus::None;
}

namespace baldosa_options_detail {

// Apply -> persist, rolling the live host back if persistence fails so what
// the player sees can never silently diverge from what will be restored.
inline void change_display_vsync(
    BaldosaNativeOptions& model, HostDisplayMode display,
    HostVSyncMode vsync, BaldosaOptionsStatus success_status) {
    const HostDisplayMode old_display = model.display;
    const HostVSyncMode old_vsync = model.vsync;
    const auto old_output = baldosa_options_live_output(model);
    const bool entering = old_display != HostDisplayMode::Fullscreen &&
                          display == HostDisplayMode::Fullscreen;
    // Re-enter through Native rather than an obsolete retained monitor mode.
    // The saved preference remains authoritative and is attempted afterward.
    if (entering && model.host.apply_output && model.host.forget_windowed_output)
        model.host.forget_windowed_output(model.host.ctx);
    if (!model.host.valid() ||
        !model.host.apply_display(
            model.host.ctx, baldosa_options_display_value(display),
            baldosa_options_vsync_value(vsync))) {
        model.status = BaldosaOptionsStatus::ApplyFailed;
        return;
    }
    if (entering && model.host.apply_output && model.persisted) {
        const auto requested = model.persisted->settings.output_resolution;
        if (requested.kind == HostOutputResolutionKind::Explicit) {
            const int result = model.host.apply_output(
                model.host.ctx, requested.width, requested.height);
            if (result < 0 && model.host.apply_output(model.host.ctx, 0, 0) != 1) {
                (void)model.host.apply_display(model.host.ctx,
                    baldosa_options_display_value(old_display),
                    baldosa_options_vsync_value(old_vsync));
                pull_live(model);
                model.status = BaldosaOptionsStatus::RollbackFailed;
                return;
            }
        }
    }
    const bool quarantine = model.load == BaldosaOptionsLoad::Damaged;
    auto status = persist(model, display, vsync, quarantine,
        success_status == BaldosaOptionsStatus::DefaultsRestored
            ? std::nullopt : model.motion,
        success_status == BaldosaOptionsStatus::DefaultsRestored
            ? std::optional<bool>(HostSettings{}.pause_on_focus_loss) : std::nullopt,
        success_status == BaldosaOptionsStatus::DefaultsRestored);
    if (status == BaldosaOptionsStatus::Saved ||
        status == BaldosaOptionsStatus::DamagedQuarantined) {
        model.display = display;
        model.vsync = vsync;
        model.live_display_known = true;
        if (success_status == BaldosaOptionsStatus::DefaultsRestored &&
            model.host.forget_windowed_output)
            model.host.forget_windowed_output(model.host.ctx);
        model.status = status == BaldosaOptionsStatus::Saved
            ? success_status : status;
        return;
    }
    HostDisplayMode restore_display = old_display;
    HostVSyncMode restore_vsync = old_vsync;
    if (status == BaldosaOptionsStatus::ChangedElsewhere &&
        model.load == BaldosaOptionsLoad::Loaded && model.persisted) {
        // The file is the newer authority: adopt what it now says so the
        // retry builds on it rather than silently overwriting it.
        restore_display = model.persisted->settings.display_mode;
        restore_vsync = model.persisted->settings.vsync_mode;
    }
    if (model.host.apply_display(
            model.host.ctx, baldosa_options_display_value(restore_display),
            baldosa_options_vsync_value(restore_vsync))) {
        model.display = restore_display;
        model.vsync = restore_vsync;
        model.live_display_known = true;
        // A failed save must not leave a previous exclusive output changed.
        if (restore_display == HostDisplayMode::Fullscreen && old_output &&
            model.host.apply_output) {
            const auto current = baldosa_options_live_output(model);
            if ((!current || !(*current == *old_output)) &&
                model.host.apply_output(model.host.ctx, old_output->width,
                                        old_output->height) != 1) {
                pull_live(model);
                model.status = BaldosaOptionsStatus::RollbackFailed;
                return;
            }
        }
    } else {
        // A second OS refusal leaves the live mode different from the saved
        // state. Re-read the actual host instead of displaying the stale
        // prechange values, and tell the player restoration also failed.
        pull_live(model);
        model.status = BaldosaOptionsStatus::RollbackFailed;
        return;
    }
    model.status = status;
}

inline void change_output(BaldosaNativeOptions& model, int delta) {
    if (!baldosa_options_output_visible(model)) return;
    const auto previous = baldosa_options_live_output(model);
    if (!previous) {
        model.status = BaldosaOptionsStatus::ApplyFailed;
        return;
    }
    const auto modes = model.host.output_modes(model.host.ctx);
    if (modes.empty()) {
        model.status = BaldosaOptionsStatus::ApplyFailed;
        return;
    }
    const auto choices = build_output_resolution_choices(modes);
    const auto requested = cycle_output_resolution(*previous, choices, delta);
    // Even when the only supported choice is Native, allow replacing a stale
    // saved request with the actual Native selection.
    if (requested == *previous && (!model.persisted ||
        model.persisted->settings.output_resolution == requested)) return;
    const int applied = model.host.apply_output(
        model.host.ctx, requested.width, requested.height);
    if (applied != 1) {
        model.status = applied < 0 ? BaldosaOptionsStatus::RollbackFailed
                                  : BaldosaOptionsStatus::ApplyFailed;
        return;
    }
    const auto status = persist(model, model.display, model.vsync,
        model.load == BaldosaOptionsLoad::Damaged, model.motion,
        std::nullopt, false, requested);
    if (status == BaldosaOptionsStatus::Saved ||
        status == BaldosaOptionsStatus::DamagedQuarantined) {
        model.status = status;
        return;
    }
    model.status = model.host.apply_output(model.host.ctx, previous->width,
                                          previous->height) == 1
        ? status : BaldosaOptionsStatus::RollbackFailed;
}

inline void change_volume(BaldosaNativeOptions& model, int percent) {
    if (percent < 0) percent = 0;
    if (percent > 100) percent = 100;
    if (!model.host.valid()) {
        model.status = BaldosaOptionsStatus::ApplyFailed;
        return;
    }
    const int applied = model.host.set_volume(model.host.ctx, percent);
    if (applied < 0 || applied > 100) {
        model.status = BaldosaOptionsStatus::ApplyFailed;
        return;
    }
    model.volume = applied;
    model.status = BaldosaOptionsStatus::Saved;
}

}  // namespace baldosa_options_detail

// LEFT / RIGHT on the selected row. Enumerations cycle; volume steps and
// clamps (no surprising jump from silent back to full).
inline void baldosa_options_adjust(BaldosaNativeOptions& model, int delta) {
    if (baldosa_options_refresh_live_display(model) || delta == 0) return;
    baldosa_options_sync_adopted_display(model);
    if (model.controls_help) {
        model.controls_page = (model.controls_page + (delta > 0 ? 1u : 10u)) % 11u;
        return;
    }
    using namespace baldosa_options_detail;
    switch (model.selected) {
    case BaldosaOptionsRow::Display:
        change_display_vsync(
            model, baldosa_options_cycle_display(model.display, delta),
            model.vsync, BaldosaOptionsStatus::Saved);
        break;
    case BaldosaOptionsRow::VSync:
        change_display_vsync(
            model, model.display,
            baldosa_options_cycle_vsync(model.vsync, delta),
            BaldosaOptionsStatus::Saved);
        break;
    case BaldosaOptionsRow::Output:
        change_output(model, delta);
        break;
    case BaldosaOptionsRow::Volume:
        change_volume(model,
            model.volume + (delta > 0 ? kBaldosaOptionsVolumeStep
                                      : -kBaldosaOptionsVolumeStep));
        break;
    case BaldosaOptionsRow::Ghost: {
        if (model.ghost < 0 || !model.host.set_ghost) break;
        const int next = (model.ghost + (delta > 0 ? 1 : 2)) % 3;
        if (model.host.set_ghost(model.host.ctx, next)) {
            model.ghost = next;
            model.status = BaldosaOptionsStatus::Saved;
        } else {
            pull_live(model);
            if (model.ghost < 0) model.selected = BaldosaOptionsRow::Display;
            model.status = BaldosaOptionsStatus::SaveFailed;
        }
        break;
    }
    case BaldosaOptionsRow::Motion: {
        if (model.motion_override >= 0) break;
        const int index = !model.motion ? 0 : *model.motion ? 1 : 2;
        const int next = (index + (delta > 0 ? 1 : 2)) % 3;
        const std::optional<bool> motion = next == 0 ? std::nullopt : std::optional<bool>(next == 1);
        // Preserve the stored display settings if the host refused them.
        model.status = persist(model,
            model.persisted ? model.persisted->settings.display_mode : model.display,
            model.persisted ? model.persisted->settings.vsync_mode : model.vsync,
            model.load == BaldosaOptionsLoad::Damaged, motion);
        break;
    }
    case BaldosaOptionsRow::FocusPause:
        model.status = persist(model,
            model.persisted ? model.persisted->settings.display_mode : model.display,
            model.persisted ? model.persisted->settings.vsync_mode : model.vsync,
            model.load == BaldosaOptionsLoad::Damaged, model.motion,
            !baldosa_options_focus_pause(model));
        break;
    case BaldosaOptionsRow::Widescreen:
        if (!model.host.widescreen_supported) break;
        model.status = persist(model,
            model.persisted ? model.persisted->settings.display_mode : model.display,
            model.persisted ? model.persisted->settings.vsync_mode : model.vsync,
            model.load == BaldosaOptionsLoad::Damaged, model.motion,
            std::nullopt, false, std::nullopt,
            baldosa_options_widescreen(model) == HostWidescreenMode::Original
                ? HostWidescreenMode::Authentic16x9 : HostWidescreenMode::Original);
        break;
    case BaldosaOptionsRow::Controls:
    case BaldosaOptionsRow::Reset:
        break;
    }
}

// A / ENTER. Cycles enumerations forward (volume steps up and wraps from
// full to silent, so one button reaches every level), opens the controls
// help, or restores the three defaults. LEFT/RIGHT never wrap volume.
inline void baldosa_options_activate(BaldosaNativeOptions& model) {
    if (baldosa_options_refresh_live_display(model)) return;
    baldosa_options_sync_adopted_display(model);
    using namespace baldosa_options_detail;
    if (model.controls_help) {
        model.controls_help = false;
        return;
    }
    switch (model.selected) {
    case BaldosaOptionsRow::Display:
    case BaldosaOptionsRow::VSync:
    case BaldosaOptionsRow::Ghost:
    case BaldosaOptionsRow::Motion:
    case BaldosaOptionsRow::FocusPause:
    case BaldosaOptionsRow::Output:
    case BaldosaOptionsRow::Widescreen:
        baldosa_options_adjust(model, 1);
        break;
    case BaldosaOptionsRow::Volume:
        change_volume(model, model.volume >= 100
            ? 0 : model.volume + kBaldosaOptionsVolumeStep);
        break;
    case BaldosaOptionsRow::Controls:
        model.controls_help = true;
        model.controls_page = 0;
        model.status = BaldosaOptionsStatus::None;
        break;
    case BaldosaOptionsRow::Reset: {
        // Volume goes first. If display/vsync then fails, attempt to restore
        // the previous volume. The host can refuse that restoration too;
        // report the actual live settings and distinguish incomplete rollback.
        const HostSettings defaults{};
        const int previous_volume = model.volume;
        if (previous_volume != kBaldosaOptionsDefaultVolume) {
            change_volume(model, kBaldosaOptionsDefaultVolume);
            if (model.status != BaldosaOptionsStatus::Saved) break;
        }
        change_display_vsync(
            model, defaults.display_mode, defaults.vsync_mode,
            BaldosaOptionsStatus::DefaultsRestored);
        if (model.status != BaldosaOptionsStatus::DefaultsRestored &&
            model.status != BaldosaOptionsStatus::DamagedQuarantined) {
            const auto failure = model.status;
            if (previous_volume != kBaldosaOptionsDefaultVolume) {
                const int back = model.host.set_volume(
                    model.host.ctx, previous_volume);
                if (back == previous_volume) {
                    model.volume = back;
                } else {
                    pull_live(model);
                    model.status = failure == BaldosaOptionsStatus::RollbackFailed
                        ? BaldosaOptionsStatus::ResetRollbackFailed
                        : BaldosaOptionsStatus::VolumeRollbackFailed;
                    break;
                }
            }
            model.status = failure;
        }
        break;
    }
    }
}

// Display strings for the shared presenter (fixed width cells, ASCII only).
struct BaldosaOptionsRowText {
    std::string label;
    std::string value;
    bool adjustable = false;
};

inline std::string baldosa_options_volume_text(int percent) {
    char buffer[16];
    std::snprintf(buffer, sizeof(buffer), "%d%%", percent);
    return buffer;
}

inline std::array<BaldosaOptionsRowText, kBaldosaOptionsRowCount>
baldosa_options_row_texts(const BaldosaNativeOptions& model) {
    std::array<BaldosaOptionsRowText, kBaldosaOptionsRowCount> rows{};
    rows[0] = {baldosa_options_row_label(BaldosaOptionsRow::Display),
               baldosa_options_display_label(model.display), true};
    rows[1] = {baldosa_options_row_label(BaldosaOptionsRow::VSync),
               baldosa_options_vsync_label(model.vsync), true};
    rows[2] = {baldosa_options_row_label(BaldosaOptionsRow::Volume),
               baldosa_options_volume_text(model.volume), true};
    rows[3] = {baldosa_options_row_label(BaldosaOptionsRow::Controls),
               "SHOW", false};
    rows[4] = {baldosa_options_row_label(BaldosaOptionsRow::Reset),
               "RESTORE", false};
    rows[5] = {"MOTION", model.motion_override == 1 ? "ENV REDUCED" :
        model.motion_override == 0 ? "ENV FULL" : !model.motion ? "SYSTEM" :
        *model.motion ? "REDUCED" : "FULL", model.motion_override < 0};
    rows[6] = {"FOCUS PAUSE", baldosa_options_focus_pause(model) ? "ON" : "OFF", true};
    std::size_t next = 7;
    if (model.host.widescreen_supported)
        rows[next++] = {"WIDESCREEN", baldosa_options_widescreen(model) ==
            HostWidescreenMode::Original ? "ORIGINAL" : "16:9", true};
    if (model.ghost >= 0)
        rows[next++] = {"GHOST", baldosa_options_ghost_label(model.ghost), true};
    if (baldosa_options_output_visible(model)) {
        const auto current = baldosa_options_live_output(model);
        std::string value = "UNAVAILABLE";
        if (current)
            value = current->kind == HostOutputResolutionKind::Native ? "NATIVE" :
                std::to_string(current->width) + "x" + std::to_string(current->height);
        rows[next] = {"OUTPUT", value, current.has_value()};
    }
    return rows;
}

// A damaged file is surfaced even before any change is attempted, so the
// player is told why their saved choices are not in effect.
inline const char* baldosa_options_standing_notice(
    const BaldosaNativeOptions& model) noexcept {
    switch (model.load) {
    case BaldosaOptionsLoad::Damaged:
        return "SAVED OPTIONS DAMAGED";
    case BaldosaOptionsLoad::IoError:
        return "OPTIONS FILE UNREADABLE";
    case BaldosaOptionsLoad::Loaded:
        // A valid file is not proof that its settings were applied. A host
        // refusal at startup or an external edit can leave the live values
        // different. Keep the warning across panel opens and other actions.
        if (model.live_display_known && model.persisted &&
            (model.display != model.persisted->settings.display_mode ||
             model.vsync != model.persisted->settings.vsync_mode))
            return "SAVED DISPLAY DIFFERS";
        if (model.live_display_known && model.persisted &&
            model.display == HostDisplayMode::Fullscreen && model.host.get_output) {
            int w = 0, h = 0;
            const auto& requested = model.persisted->settings.output_resolution;
            if (!model.host.get_output(model.host.ctx, &w, &h) ||
                w != requested.width || h != requested.height)
                return "SAVED OUTPUT DIFFERS";
        }
        break;
    case BaldosaOptionsLoad::Missing:
        break;
    }
    return "";
}

}  // namespace ur::product
