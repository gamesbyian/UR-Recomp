/* Real pinned Baldosa host's Modern root, using the already shipping shared
 * Modern painter and model. No guest writes or competing window/SDL loop.
 *
 * This is the first visible native root integration: Play yields the actual
 * existing guest title/menu to the player. It does not claim direct event
 * launch, Records callbacks, or route completeness for other destinations.
 */
#include "modern_root_overlay_presenter.hpp"
#include "modern_native_destination_presenter.hpp"
#include "modern_title_presenter.hpp"
#include "modern_root_physical_edges.hpp"
#include "baldosa_native_records_summary.hpp"
#include "baldosa_native_run_record_admission.hpp"
#include "baldosa_guest_result_observer.hpp"
#include "completed_run_replay.hpp"
#include "baldosa_native_profile_path_guard.hpp"
#include "baldosa_native_multiplayer_records_summary.hpp"
#include "baldosa_native_run_save_feedback.hpp"
#include "uniracers_two_player_result.hpp"
#include "baldosa_native_two_seat_join.hpp"
#include "baldosa_native_tournament_host.hpp"
#include "local_tournament_panel.hpp"
#include "local_tournament_tokens.hpp"
#include "widescreen_output_composition.hpp"
#include "uniracers_ws_margins.h"
#include "baldosa_native_options.hpp"
#include "baldosa_face_button_swap.hpp"
#include "baldosa_keyboard_binding_edit.hpp"
#include "modern_pause_overlay_presenter.hpp"
#include "modern_menu_motion.hpp"
#include "modern_reduced_motion_preference.hpp"
#include "modern_menu_stock_hero.hpp"
// Original art is generated only from a verified USA ROM by
// tools/build_modern_menu_stock_hero.py before the native build. It is absent
// in normal builds: never replace it with vetoed procedural 4x racer art.
#if defined(UR_MODERN_SOURCE_HERO_EXPERIMENTAL_BUILD) && \
    UR_MODERN_SOURCE_HERO_EXPERIMENTAL_BUILD == 1
#if !__has_include("modern_menu_stock_hero_original.generated.hpp")
#error "Opt-in original menu hero build requires canonical ROM-derived generated sprite header"
#endif
#include "modern_menu_stock_hero_original.generated.hpp"
#define UR_NATIVE_ORIGINAL_HERO_EXPERIMENTAL_AVAILABLE 1
#endif
#include "quick_practice_route.hpp"
#include "modern_tour_continue.hpp"
#include "next_event_derivation.hpp"
#include "uniracers_tour_resume.hpp"
#include "quick_practice_input_mask.hpp"
#include "quick_practice_launch.hpp"
#include "quick_practice_available_selection.hpp"
#include "quick_practice_selection_view.hpp"
#include "uniracers_course_identity.h"
#include "uniracers_run_data.h"
#include "uniracers_practice_tour_unlock.hpp"
#include "uniracers_tour_progress_overview.hpp"

extern "C" {
#include "desktop/config.h"
#include "desktop/sdl_compat.h"
#include "keybinds.h"
#include "snes_overlay_draw.h"
void RtlSetSaveRoot(const char*);
const char* RtlSaveRoot(void);
void RtlEnsureSaveDir(void);
extern unsigned char* g_sram;
extern int g_sram_size;
void ur_baldosa_product_set_host_focus(int);
int ur_baldosa_product_system_gamepad(int player, int button, int pressed);
int ur_baldosa_native_practice_repeat_available(void);
int ur_baldosa_native_practice_repeat(void);
int snesrecomp_desktop_product_set_paused(int);
int snesrecomp_desktop_product_is_paused(void);
unsigned snesrecomp_desktop_product_pause_presentations(void);
int ur_baldosa_product_queue_stock_menu_input(std::uint16_t mask);
void ur_baldosa_product_attract_p1_start_event(int pressed);
void ur_baldosa_product_attract_source_demo_observed(int active);
void ur_baldosa_product_cancel_stock_menu_input(void);
void ur_baldosa_product_j06_input_snapshot(unsigned*, unsigned*, unsigned*,
    unsigned*, unsigned*, unsigned*);
void ur_baldosa_product_j06_freeze_boundary(unsigned);
extern std::uint8_t g_ram[0x20000];
const char* ur_baldosa_modern_profile_records_directory(void);
const char* ur_baldosa_modern_profile_multiplayer_records_directory(void);
const char* ur_baldosa_modern_profile_selected_id(void);
const char* ur_baldosa_modern_profile_catalog_path(void);
int ur_baldosa_modern_profile_can_join_opponent(
    const ur::product::HostProfileCatalogEntry* entry);
int ur_baldosa_modern_profile_can_begin_race(void);
int ur_baldosa_modern_profile_frontend_tour(ur::title::TourProgress*);
int ur_baldosa_modern_profile_tour_route_owner(const ur::title::TourProgress*);
int ur_baldosa_modern_profile_checkpoint_live_tour_restart(
    const ur::title::TourProgress*);
int ur_baldosa_modern_profile_get_ghost_target(void);
int ur_baldosa_modern_profile_set_ghost_target(int);
int ur_baldosa_modern_create_first_preset(unsigned index);
int ur_baldosa_modern_create_second_preset(unsigned index);
int ur_baldosa_modern_select_existing_p1_next_boot(const char* profile_id);
// Staged by tools/baldosa_modern_options_spike.py over the framework's own
// fullscreen / swap-interval / mixer machinery.
int snesrecomp_desktop_product_get_display(int* fullscreen, int* vsync);
int snesrecomp_desktop_product_apply_display(int fullscreen, int vsync);
void snesrecomp_desktop_product_stage_boot_output(int width, int height);
int snesrecomp_desktop_product_get_output_resolution(int* width, int* height);
int snesrecomp_desktop_product_output_modes(int* triples, int capacity);
int snesrecomp_desktop_product_apply_output_resolution(int width, int height);
void snesrecomp_desktop_product_forget_windowed_output(void);
int snesrecomp_desktop_product_get_volume(void);
int snesrecomp_desktop_product_set_volume(int percent);
const char* snesrecomp_desktop_product_pad_config(void);
int snesrecomp_desktop_product_pad_swap_ready(int seat);
int snesrecomp_desktop_product_pad_pair_ready(int seat, int first, int second);
void snesrecomp_desktop_product_reload_pad_config(void);
// Staged by tools/baldosa_sdl_controller_lifecycle_spike.py: the SDL
// instance holding a seat (-1 when none), and moving a seated pad to an
// empty enabled seat (0 when refused).
long long snesrecomp_desktop_product_seat_source(int seat);
int snesrecomp_desktop_product_seat_move(int from, int to);
}

#include <algorithm>
#include <cctype>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <string>
#include <system_error>
#include <optional>
#include <unordered_set>
#include <vector>
#include <utility>

namespace {
// Reuse the native wide Windows environment before any filesystem join.
// The narrow CRT getenv/path constructor can corrupt non-ACP user roots.
std::filesystem::path modern_user_data_root() {
#if defined(_WIN32)
    const wchar_t* root = _wgetenv(L"SNESRECOMP_USER_DATA_DIR");
    return root && *root ? std::filesystem::path(root)
                         : std::filesystem::path{};
#else
    const char* root = std::getenv("SNESRECOMP_USER_DATA_DIR");
    return root && *root ? std::filesystem::path(root)
                         : std::filesystem::path{};
#endif
}
using ur::product::ModernRootDestination;
using ur::product::ModernRootMenu;
using ur::product::ModernRootOverlayPainter;
using ur::product::ModernRootOverlayView;
using ur::product::HostOverlayRect;
constexpr std::uint8_t kNativeRootAvailable =
    (1u << static_cast<unsigned>(ModernRootDestination::Play)) |
    (1u << static_cast<unsigned>(ModernRootDestination::Practice)) |
    (1u << static_cast<unsigned>(ModernRootDestination::Multiplayer)) |
    (1u << static_cast<unsigned>(ModernRootDestination::Records)) |
    (1u << static_cast<unsigned>(ModernRootDestination::Options));
// Practice offers exactly the tours the ORIGINAL game's own TOUR_SELECT
// offers this rider (stock per-rider unlock tier in the live cartridge SRAM,
// the same read-only projection the legacy Modern host uses). The secret
// Hunter tour stays closed. A course the stock menus would not reach can
// never be listed, so the source route cannot be stranded by an unlock.
ur::product::QuickPracticeAvailability native_practice_availability() {
    constexpr std::size_t kRiderOffset = 0x0748;
    if (!g_sram || g_sram_size != static_cast<int>(ur::product::kStockSramBytes))
        return ur::product::quick_practice_no_tracks();
    const std::uint8_t saved = g_sram[kRiderOffset];
    const auto mask = ur::title::stock_practice_tour_option_mask(
        g_sram, ur::product::kStockSramBytes, saved < 16 ? saved : 0u);
    return mask
        ? ur::product::quick_practice_availability_from_tour_options(*mask)
        : ur::product::quick_practice_no_tracks();
}
int g_practice_target_track = -1;
// Bound to the source-verified ordinary Practice admission, never a replay.
int g_practice_repeat_track = -1;
unsigned g_practice_repeat_result_frames = 0;
bool g_practice_repeat_key_owned = false;
long long g_practice_repeat_pad_owner = -1;
constexpr unsigned kPracticeRepeatResultSettleFrames = 6;
// One short, player-facing sentence on the root (cleared by the next action).
std::string g_root_notice;
constexpr unsigned kPracticeInputGapFrames = 20;
unsigned g_practice_input_gap = 0;
ur::product::QuickPracticeSelection g_practice_picker{};
ur::product::QuickPracticeLaunchState g_practice_launch{};
// This is the existing Modern Practice contract: source play in a scratch
// save root with a retained exact stock-SRAM snapshot, never career data.
bool g_practice_session_active = false;
std::vector<std::uint8_t> g_practice_sram_snapshot;
std::string g_practice_previous_save_root;
ModernRootMenu g_menu{};
ur::product::ModernTitleState g_title{};
bool g_title_logged = false;
bool g_title_painted_reported = false;
unsigned g_title_guest_frame = 0;
bool g_title_intro_captured = false;
bool g_title_root_captured = false;
// The default idle Modern title reveals the source-observed stock attract.
bool g_original_attract_seen_main = false;
bool g_original_attract_visible = false;
bool g_original_attract_woken = false;
bool g_post_wake_keyboard_start_held = false;
bool g_original_attract_main_recovered = false;
std::uint16_t g_original_attract_main_stable = 0;
// Records may remain open while the guest starts an idle demo. Require
// independent, consecutive real MAIN observations before replay owns saves.
std::uint16_t g_replay_source_main_stable = 0;
// D7 is also a course-load scratch value. Match the stock route's
// frontend NMI ownership before counting or admitting MAIN observations.
bool source_main_observed() noexcept {
    return g_ram[0x0313u] != 1u &&
        ur::product::qualified_stock_frontend_menu(
            g_ram[0x009fu], g_ram[0x0053u], g_ram[0x0054u]) == 0xd7u;
}
void advance_source_main_streak(std::uint16_t& streak) noexcept {
    if (!source_main_observed()) {
        streak = 0;
    } else if (streak < ur::product::kQuickPracticeMenuSettleObservations) {
        ++streak;
    }
}
bool replay_source_main_ready() noexcept {
    return g_replay_source_main_stable >=
        ur::product::kQuickPracticeMenuSettleObservations &&
        source_main_observed();
}
int g_original_attract_p2_release_button = -1;
// Unknown wake buttons are host-owned through their matching release.
// Do not consume unrelated keys/buttons once the settled title is restored.
std::unordered_set<int> g_original_attract_unknown_key_releases;
std::unordered_set<int> g_original_attract_unknown_pad_releases;
// Native OPTIONS: only controls the pinned host genuinely applies.
ur::product::BaldosaNativeOptions g_options{};
bool options_host_get_display(void*, int* fullscreen, int* vsync) {
    return snesrecomp_desktop_product_get_display(fullscreen, vsync) != 0;
}
bool options_host_apply_display(void*, int fullscreen, int vsync) {
    return snesrecomp_desktop_product_apply_display(fullscreen, vsync) != 0;
}
int options_host_get_volume(void*) {
    return snesrecomp_desktop_product_get_volume();
}
int options_host_set_volume(void*, int percent) {
    return snesrecomp_desktop_product_set_volume(percent);
}
int options_host_get_ghost(void*) { return ur_baldosa_modern_profile_get_ghost_target(); }
bool options_host_set_ghost(void*, int target) { return ur_baldosa_modern_profile_set_ghost_target(target) != 0; }
ur::product::BaldosaOptionsHost options_host() {
    ur::product::BaldosaOptionsHost host;
    host.widescreen_supported = true;
    host.get_display = &options_host_get_display;
    host.apply_display = &options_host_apply_display;
    host.get_volume = &options_host_get_volume;
    host.set_volume = &options_host_set_volume;
    host.get_ghost = &options_host_get_ghost;
    host.set_ghost = &options_host_set_ghost;
    host.stage_boot_output = [](void*, int w, int h) {
        snesrecomp_desktop_product_stage_boot_output(w, h);
    };
    host.get_output = [](void*, int* w, int* h) {
        return snesrecomp_desktop_product_get_output_resolution(w, h) != 0;
    };
    host.forget_windowed_output = [](void*) {
        snesrecomp_desktop_product_forget_windowed_output();
    };
    host.output_modes = [](void*) {
        std::vector<ur::product::HostOutputMode> modes;
        const int count = snesrecomp_desktop_product_output_modes(nullptr, 0);
        // Requery each adjustment, refuse a catalog that changed mid-read.
        if (count <= 0 || count > 65536) return modes;
        std::vector<int> triples(static_cast<std::size_t>(count) * 3);
        if (snesrecomp_desktop_product_output_modes(triples.data(), count) != count)
            return modes;
        for (int i = 0; i < count; ++i)
            modes.push_back({triples[3*i], triples[3*i+1], triples[3*i+2]});
        return modes;
    };
    host.apply_output = [](void*, int w, int h) {
        return snesrecomp_desktop_product_apply_output_resolution(w, h);
    };
    return host;
}
const char* options_load_name(ur::product::BaldosaOptionsLoad load) {
    switch (load) {
    case ur::product::BaldosaOptionsLoad::Missing: return "missing";
    case ur::product::BaldosaOptionsLoad::Loaded: return "loaded";
    case ur::product::BaldosaOptionsLoad::Damaged: return "damaged";
    case ur::product::BaldosaOptionsLoad::IoError: return "io_error";
    }
    return "unknown";
}
// Read the actual framework's runtime map, not its default INI or a second
// binding table. The query is exactly the mask for one physical button held;
// combinations are deliberately excluded from these SINGLE pages.
const char* native_pad_single_command(int seat, int button) {
    constexpr const char* names[] = {
        "UP", "DOWN", "LEFT", "RIGHT", "SELECT", "START",
        "SNES A", "SNES B", "SNES X", "SNES Y", "SNES L", "SNES R"
    };
    const int cmd = FindCmdForGamepadButton(
        button + seat * kGamepadBtn_Count, 1u << button);
    const int first = seat == 0 ? kKeys_Controls : kKeys_ControlsP2;
    if (cmd >= first && cmd < first + 12) return names[cmd - first];
    return cmd == kKeys_Null ? "NONE" : "OTHER";
}
constexpr const char* kNativePadNames[] = {
    "SOUTH", "EAST", "WEST", "NORTH", "BACK", "GUIDE", "START", "L3", "R3",
    "L1", "R1", "D-UP", "D-DOWN", "D-LEFT", "D-RIGHT", "L2", "R2"
};
static_assert(sizeof(kNativePadNames) / sizeof(kNativePadNames[0]) == kGamepadBtn_Count);

// Read the same scancode table that the pinned framework polls for gameplay.
// Do not confuse keybinds.ini controller bindings with [KeyMap] system hotkeys.
bool native_keyboard_page() {
    return g_options.controls_help && g_options.controls_page >= 7 &&
        g_options.controls_page <= 10;
}
std::string native_keyboard_binding_row(int player, int binding) {
    const auto sc = keybinds_get_button(player, binding);
    const char* name = SDL_GetScancodeName(sc);
    std::string label = keybinds_button_name(binding);
    label += ": ";
    if (sc == SDL_SCANCODE_UNKNOWN) label += "NONE";
    else if (name && *name) label += name;
    else label += "SCANCODE " + std::to_string(static_cast<int>(sc));
    for (char& c : label) {
        if (c >= 'a' && c <= 'z') c = static_cast<char>(c - 'a' + 'A');
    }
    return label;
}
// Shared root/pause keyboard editor. Only the real framework table is authoritative.
bool g_visible = false;
bool g_pause_options_open = false;
struct NativeKeyEdit {
    int player = 1, button = 0, replacement = -1;
    std::filesystem::path path;
    std::string bytes, name;
    ur::product::BaldosaKeyboardSnapshot live{};
};
std::optional<NativeKeyEdit> g_key_edit;
int g_key_row = 0;
const char* g_key_status = "";
std::unordered_set<int> g_key_down, g_key_owned, g_key_wait;
bool g_key_confirm_release = false;

ur::product::BaldosaKeyboardSnapshot native_key_snapshot() {
    ur::product::BaldosaKeyboardSnapshot live{};
    for (int player = 1; player <= 2; ++player)
        for (int button = 0; button < 12; ++button)
            live[(player - 1) * 12 + button] =
                static_cast<int>(keybinds_get_button(player, button));
    return live;
}
std::optional<int> native_key_decode(std::string_view name) {
    int code = 0;
    const std::string value(name);
    if (!keybinds_product_decode(value.c_str(), &code)) return std::nullopt;
    return code;
}
void reset_key_prompt(bool reset_row = true) {
    g_key_edit.reset();
    g_key_wait.clear();
    g_key_confirm_release = false;
    g_key_status = "";
    if (reset_row) g_key_row = 0;
    // Captured releases remain owned even after editor closure.
}
bool native_key_editor_active() {
    return g_options.open && native_keyboard_page() &&
        (g_visible || (g_pause_options_open && snesrecomp_desktop_product_is_paused()));
}
void native_key_activate() {
    using namespace ur::product;
    if (!g_key_edit) {
        const char* path = keybinds_product_config_path();
        if (!path || !*path) { g_key_status = "CONFIG NOT EDITABLE"; return; }
        NativeKeyEdit edit;
        const unsigned page = g_options.controls_page - 7;
        edit.player = static_cast<int>(page / 2) + 1;
        edit.button = static_cast<int>(page % 2) * 6 + g_key_row;
        edit.path = std::filesystem::path(path);
        const auto bytes = pad_swap_detail::read_config(edit.path);
        if (!bytes) { g_key_status = "CONFIG NOT EDITABLE"; return; }
        edit.live = native_key_snapshot();
        const auto parsed = keyboard_edit_detail::parse(*bytes, native_key_decode);
        if (!parsed || parsed->bindings != edit.live) {
            g_key_status = "CONFIG NOT EDITABLE";
            return;
        }
        edit.bytes = *bytes;
        g_key_edit = std::move(edit);
        g_key_wait = g_key_down;
        g_key_status = "RELEASE KEYS / PICK KEY";
        return;
    }
    auto& edit = *g_key_edit;
    if (edit.replacement < 0) return;
    const int old = edit.live[(edit.player - 1) * 12 + edit.button];
    auto result = BaldosaKeyboardEditResult::Unsupported;
    try {
        result = baldosa_publish_keyboard_binding(
            edit.path, edit.player, edit.button, edit.replacement, edit.name,
            edit.bytes, edit.live, native_key_decode, native_key_snapshot,
            [](int p, int b, int code) {
                keybinds_set_button(p, b, static_cast<SDL_Scancode>(code));
            },
            [&] { return keybinds_product_pair_released(old, edit.replacement) != 0; });
    } catch (const std::filesystem::filesystem_error&) {
        result = BaldosaKeyboardEditResult::Uncertain;
    }
    switch (result) {
    case BaldosaKeyboardEditResult::Saved: g_key_status = "KEY SAVED"; break;
    case BaldosaKeyboardEditResult::Unsupported: g_key_status = "CONFIG NOT EDITABLE"; break;
    case BaldosaKeyboardEditResult::Busy: g_key_status = "CONFIG BUSY / RETRY"; break;
    case BaldosaKeyboardEditResult::Held: g_key_status = "RELEASE KEYS / RETRY"; break;
    case BaldosaKeyboardEditResult::ChangedElsewhere: g_key_status = "MAPPING CHANGED"; break;
    case BaldosaKeyboardEditResult::WriteFailed: g_key_status = "SAVE FAILED"; break;
    case BaldosaKeyboardEditResult::ApplyFailedRestored: g_key_status = "RELOAD FAILED: RESTORED"; break;
    case BaldosaKeyboardEditResult::Uncertain: g_key_status = "CHECK CONFIG / RESTART"; break;
    }
    std::fprintf(stderr, "UR_BALDOSA_OPTIONS_KEY_EDIT seat=%d button=%d result=%s live=%d\n",
        edit.player, edit.button, g_key_status,
        static_cast<int>(keybinds_get_button(edit.player, edit.button)));
    if (result != BaldosaKeyboardEditResult::Busy && result != BaldosaKeyboardEditResult::Held)
        g_key_edit.reset();
}
// Clear is an explicit list action (pad X or Delete), not a reserved
// captured key. Delete remains assignable during ordinary key capture.
void native_key_request_clear() {
    if (g_key_edit) return;
    native_key_activate(); // take the same exact disk and live snapshot
    if (!g_key_edit) return;
    auto& edit = *g_key_edit;
    if (edit.live[(edit.player - 1) * 12 + edit.button] == SDL_SCANCODE_UNKNOWN) {
        reset_key_prompt(false);
        g_key_status = "ALREADY UNBOUND";
        return;
    }
    edit.replacement = SDL_SCANCODE_UNKNOWN;
    edit.name = "None";
    g_key_status = "CONFIRM CLEAR KEY?";
}
bool native_key_capture(int scancode, bool pressed, bool repeat) {
    // Focus loss cannot confirm a captured assignment on a synthetic key-up.
    if (g_key_edit && !SDL_GetKeyboardFocus()) {
        reset_key_prompt(false);
        g_key_status = "FOCUS LOST / EDIT CANCELLED";
    }
    if (!pressed) {
        g_key_down.erase(scancode);
        g_key_wait.erase(scancode);
        const bool owned = g_key_owned.erase(scancode) != 0;
        if (owned && scancode == SDL_SCANCODE_RETURN && g_key_confirm_release) {
            g_key_confirm_release = false;
            if (native_key_editor_active() && g_key_edit && g_key_edit->replacement >= 0)
                native_key_activate();
        }
        return owned;
    }
    if (g_key_owned.count(scancode)) return true;
    const bool fresh = g_key_down.insert(scancode).second && !repeat;
    if (!native_key_editor_active() || !fresh) return false;
    if (!g_key_edit) {
        if (scancode != SDL_SCANCODE_DELETE) return false;
        g_key_owned.insert(scancode);
        native_key_request_clear();
        return true;
    }
    // Escape is reserved as the keyboard-only cancel action, even while armed.
    if (scancode == SDL_SCANCODE_ESCAPE) {
        g_key_owned.insert(scancode);
        reset_key_prompt(false);
        g_key_status = "EDIT CANCELLED";
        return true;
    }
    auto& edit = *g_key_edit;
    // Keyboard confirmation is committed on the fresh Return release, so
    // Return itself can be selected without a permanently held-key refusal.
    if (edit.replacement >= 0) {
        // The pending confirmation owns new physical presses, including
        // unrelated system hotkeys. Only Return may confirm; every other
        // new press stays inert and masked until its own release, even
        // when a pad confirms or cancels before that release arrives.
        g_key_owned.insert(scancode);
        if (scancode == SDL_SCANCODE_RETURN) g_key_confirm_release = true;
        return true;
    }
    g_key_owned.insert(scancode);
    if (!g_key_wait.empty()) {
        g_key_wait.insert(scancode);
        return true;
    }
    const char* name = SDL_GetScancodeName(static_cast<SDL_Scancode>(scancode));
    const int index = (edit.player - 1) * 12 + edit.button;
    if (scancode <= 0 || !name || !*name ||
        native_key_decode(name) != std::optional<int>(scancode) ||
        edit.live[index] == scancode) {
        g_key_status = "PICK A DIFFERENT KEY";
        return true;
    }
    // Avoid silently making one key drive two actions or both seats.
    if (std::find(edit.live.begin(), edit.live.end(), scancode) != edit.live.end()) {
        g_key_status = "KEY IN USE / PICK ANOTHER";
        return true;
    }
    edit.replacement = scancode;
    edit.name = name;
    g_key_status = "CONFIRM NEW KEY?";
    return true;
}

// P1/P2 first mapping page selects a bound button and a swap or move destination.
// Both root and pause call these same helpers. Confirmation owns a snapshot
// of the actual mappings, not a separate editable binding table.
using NativePadSnapshot = std::array<int, 2 * kGamepadBtn_Count>;
std::optional<NativePadSnapshot> g_pad_swap_confirm;
const char* g_pad_swap_status = "";
int g_pad_swap_first = kGamepadBtn_A;
int g_pad_swap_second = kGamepadBtn_B;
NativePadSnapshot native_pad_snapshot() {
    NativePadSnapshot result{};
    for (int seat = 0; seat < 2; ++seat)
        for (int button = 0; button < kGamepadBtn_Count; ++button)
            result[seat * kGamepadBtn_Count + button] =
                FindCmdForGamepadButton(button + seat * kGamepadBtn_Count, 1u << button);
    return result;
}
bool native_pad_swap_page() {
    return g_options.controls_help &&
        (g_options.controls_page == 1 || g_options.controls_page == 4);
}
int native_pad_swap_seat() { return g_options.controls_page == 1 ? 0 : 1; }
int native_pad_next_bound(int seat, int from, int delta, int excluded,
                          bool allow_vacant = false) {
    const int first = seat == 0 ? kKeys_Controls : kKeys_ControlsP2;
    for (int i = 0; i < kGamepadBtn_Count; ++i) {
        from = (from + kGamepadBtn_Count + (delta > 0 ? 1 : -1)) % kGamepadBtn_Count;
        if (from == excluded) continue;
        const int cmd = FindCmdForGamepadButton(
            from + seat * kGamepadBtn_Count, 1u << from);
        if ((cmd >= first && cmd < first + 12) ||
            (allow_vacant && cmd == kKeys_Null && from != kGamepadBtn_Guide)) return from;
    }
    return -1;
}
// P1 can directly pick non-navigation buttons for either seat. Start
// arms one-shot capture of the next fresh physical press (including Start,
// Confirm, Back and D-pad). Capture is selection only, not publication.
// The initiating press must be released; owned releases never leak to the
// menu or guest, even if the editor is closed before the release.
std::array<bool, kGamepadBtn_Count> g_pad_direct_down{};
std::array<bool, kGamepadBtn_Count> g_pad_direct_owned{};
long long g_pad_direct_source = -1;
bool g_pad_capture_armed = false;
// An invalid physical pick must never confirm the previous valid choice.
bool g_pad_selection_invalid = false;
bool native_pad_direct_edge(int button, bool pressed, bool editor_active) {
    if (button < 0 || button >= kGamepadBtn_Count) return false;
    const auto source = snesrecomp_desktop_product_seat_source(0);
    if (source != g_pad_direct_source) {
        g_pad_direct_source = source;
        g_pad_direct_down.fill(false);
        g_pad_direct_owned.fill(false);
        g_pad_capture_armed = false;
    }
    if (!pressed) {
        const bool owned = g_pad_direct_owned[button];
        g_pad_direct_down[button] = false;
        g_pad_direct_owned[button] = false;
        return owned;
    }
    if (g_pad_direct_down[button]) return g_pad_direct_owned[button];
    g_pad_direct_down[button] = true;
    // Keyboard binding pages share the same physical P1 edge ownership as
    // pad mapping pages, including release after editor closure. X is a
    // list-only action; it cannot replace or confirm an armed key edit.
    if (editor_active && g_options.open && native_keyboard_page() &&
        button == kGamepadBtn_X) {
        g_pad_direct_owned[button] = true;
        if (!g_key_edit) native_key_request_clear();
        return true;
    }
    if (!editor_active || !g_options.open || !native_pad_swap_page()) {
        g_pad_capture_armed = false;
        return false;
    }
    if (g_pad_capture_armed) {
        g_pad_direct_owned[button] = true;
        if (button != kGamepadBtn_Start && g_pad_direct_down[kGamepadBtn_Start])
            return true; // still holding the capture initiator
        g_pad_capture_armed = false;
        if (button == kGamepadBtn_Guide) {
            g_pad_selection_invalid = true;
            g_pad_swap_status = "BUTTON NOT EDITABLE";
            return true;
        }
    } else if (button == kGamepadBtn_Start) {
        g_pad_direct_owned[button] = true;
        g_pad_capture_armed = true;
        g_pad_swap_status = "";
        return true;
    } else {
        switch (button) {
        case kGamepadBtn_A: case kGamepadBtn_B: case kGamepadBtn_Guide:
        case kGamepadBtn_DpadUp: case kGamepadBtn_DpadDown:
        case kGamepadBtn_DpadLeft: case kGamepadBtn_DpadRight: return false;
        default: break;
        }
        g_pad_direct_owned[button] = true;
    }
    const int seat = native_pad_swap_seat();
    const int first = seat == 0 ? kKeys_Controls : kKeys_ControlsP2;
    const int cmd = FindCmdForGamepadButton(
        button + seat * kGamepadBtn_Count, 1u << button);
    const bool bound = cmd >= first && cmd < first + 12;
    if ((!g_pad_swap_confirm && !bound) ||
        (g_pad_swap_confirm && (button == g_pad_swap_first ||
            (!bound && cmd != kKeys_Null)))) {
        g_pad_selection_invalid = true;
        g_pad_swap_status = "BUTTON NOT EDITABLE";
        return true;
    }
    (g_pad_swap_confirm ? g_pad_swap_second : g_pad_swap_first) = button;
    g_pad_selection_invalid = false;
    g_pad_swap_status = "";
    return true;
}
void reset_pad_swap_prompt() {
    g_pad_capture_armed = false;
    g_pad_selection_invalid = false;
    g_pad_swap_confirm.reset();
    g_pad_swap_status = "";
    g_pad_swap_first = kGamepadBtn_A;
    g_pad_swap_second = kGamepadBtn_B;
}
void native_options_move(int delta) {
    if (native_keyboard_page()) {
        if (!g_key_edit && delta) {
            g_key_row = (g_key_row + (delta > 0 ? 1 : 5)) % 6;
            g_key_status = "";
        }
        return;
    }
    g_pad_capture_armed = false;
    if (!native_pad_swap_page() || delta == 0) {
        ur::product::baldosa_options_move(g_options, delta);
        return;
    }
    const int seat = native_pad_swap_seat();
    int& choice = g_pad_swap_confirm ? g_pad_swap_second : g_pad_swap_first;
    const int next = native_pad_next_bound(
        seat, choice, delta, g_pad_swap_confirm ? g_pad_swap_first : -1,
        g_pad_swap_confirm.has_value());
    if (next < 0) return;
    choice = next;
    g_pad_selection_invalid = false;
    g_pad_swap_status = "";
}
void native_options_activate() {
    using namespace ur::product;
    if (native_keyboard_page()) { native_key_activate(); return; }
    if (g_pad_capture_armed) {
        g_pad_capture_armed = false;
        return;
    }
    if (!native_pad_swap_page()) {
        reset_pad_swap_prompt();
        baldosa_options_activate(g_options);
        return;
    }
    if (g_pad_selection_invalid) {
        g_pad_swap_status = "PICK EDITABLE BUTTON";
        return;
    }
    if (!g_pad_swap_confirm) {
        const int seat = native_pad_swap_seat();
        const int first_cmd = seat == 0 ? kKeys_Controls : kKeys_ControlsP2;
        const auto live = native_pad_snapshot();
        const int command = live[seat * kGamepadBtn_Count + g_pad_swap_first];
        if (command < first_cmd || command >= first_cmd + 12) {
            const int first = native_pad_next_bound(seat, g_pad_swap_first, 1, -1);
            if (first < 0) { g_pad_swap_status = "NO EDITABLE BINDINGS"; return; }
            g_pad_swap_first = first;
            g_pad_swap_status = "PICK FIRST BINDING";
            return;
        }
        const int second = native_pad_next_bound(seat, g_pad_swap_first, 1, g_pad_swap_first, true);
        if (second < 0) { g_pad_swap_status = "NO SECOND BINDING"; return; }
        g_pad_swap_second = second;
        g_pad_swap_confirm = live;
        g_pad_swap_status = "";
        return;
    }
    const int seat = native_pad_swap_seat();
    const auto expected = *g_pad_swap_confirm;
    // A guest-owned held command keeps its old mapping until release.
    // Keep the exact selected pair and snapshot for an explicit retry;
    // never write or reload while either selected command is guest-held.
    if (!snesrecomp_desktop_product_pad_pair_ready(seat, g_pad_swap_first, g_pad_swap_second)) {
        g_pad_swap_status = "RELEASE SELECTED BUTTONS";
        std::fprintf(stderr, "UR_BALDOSA_OPTIONS_PAD_SWAP seat=%d result=%s south=%s east=%s\n",
                     seat + 1, g_pad_swap_status,
                     native_pad_single_command(seat, kGamepadBtn_A),
                     native_pad_single_command(seat, kGamepadBtn_B));
        return;
    }
    auto result = BaldosaPadSwapResult::Unsupported;
    const char* config = snesrecomp_desktop_product_pad_config();
    if (config && *config) {
        try {
            // The C framework opens this narrow path itself; match its path
            // semantics rather than guessing a different portable config.
            result = baldosa_publish_face_button_swap<kGamepadBtn_Count>(
                std::filesystem::path(config), std::filesystem::path("config.local.ini"),
                seat, seat == 0 ? kKeys_Controls : kKeys_ControlsP2,
                expected, native_pad_snapshot, snesrecomp_desktop_product_reload_pad_config,
                g_pad_swap_first, g_pad_swap_second, kKeys_Null);
        } catch (const std::filesystem::filesystem_error&) {
            result = BaldosaPadSwapResult::Uncertain;
        }
    }
    // Busy never writes or reloads. Keep the original confirmation for
    // an explicit retry; the publisher still rejects a stale live snapshot.
    // All other outcomes require a new selection/confirmation.
    if (result != BaldosaPadSwapResult::Busy) g_pad_swap_confirm.reset();
    switch (result) {
    case BaldosaPadSwapResult::Saved: g_pad_swap_status = "MAPPING SAVED"; break;
    case BaldosaPadSwapResult::Unsupported: g_pad_swap_status = "CONFIG NOT EDITABLE"; break;
    case BaldosaPadSwapResult::Busy: g_pad_swap_status = "CONFIG BUSY"; break;
    case BaldosaPadSwapResult::ChangedElsewhere: g_pad_swap_status = "MAPPING CHANGED"; break;
    case BaldosaPadSwapResult::WriteFailed: g_pad_swap_status = "SAVE FAILED"; break;
    case BaldosaPadSwapResult::ReloadFailedRestored: g_pad_swap_status = "RELOAD FAILED: RESTORED"; break;
    case BaldosaPadSwapResult::Uncertain: g_pad_swap_status = "CHECK CONFIG / RESTART"; break;
    }
    if (g_pad_swap_first == kGamepadBtn_A && g_pad_swap_second == kGamepadBtn_B) {
        std::fprintf(stderr, "UR_BALDOSA_OPTIONS_PAD_SWAP seat=%d result=%s south=%s east=%s\n",
                     seat + 1, g_pad_swap_status,
                     native_pad_single_command(seat, kGamepadBtn_A),
                     native_pad_single_command(seat, kGamepadBtn_B));
    } else {
        std::fprintf(stderr, "UR_BALDOSA_OPTIONS_PAD_PAIR seat=%d result=%s first=%s:%s second=%s:%s\n",
                     seat + 1, g_pad_swap_status,
                     kNativePadNames[g_pad_swap_first],
                     native_pad_single_command(seat, g_pad_swap_first),
                     kNativePadNames[g_pad_swap_second],
                     native_pad_single_command(seat, g_pad_swap_second));
    }
    if (result == BaldosaPadSwapResult::Saved &&
        expected[seat * kGamepadBtn_Count + g_pad_swap_second] == kKeys_Null)
        g_pad_swap_first = g_pad_swap_second;
}
void native_options_close() {
    if (native_keyboard_page() && g_key_edit) {
        reset_key_prompt(false);
        g_key_status = "EDIT CANCELLED";
        return;
    }
    reset_key_prompt();
    if (g_pad_capture_armed) {
        g_pad_capture_armed = false;
        return;
    }
    if (g_pad_swap_confirm && native_pad_swap_page()) {
        g_pad_selection_invalid = false;
        g_pad_swap_confirm.reset();
        g_pad_swap_status = "SWAP CANCELLED";
        std::fprintf(stderr, "UR_BALDOSA_OPTIONS_PAD_SWAP_CANCELLED\n");
        return;
    }
    reset_pad_swap_prompt();
    ur::product::baldosa_options_close(g_options);
}
void native_options_adjust(int delta) {
    if (g_key_edit) return;
    reset_key_prompt();
    reset_pad_swap_prompt();
    ur::product::baldosa_options_adjust(g_options, delta);
}
void native_options_open() {
    reset_key_prompt();
    reset_pad_swap_prompt();
    ur::product::baldosa_options_open(g_options);
}

void log_options(const char* event) {
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT %s row=%s display=%s vsync=%s volume=%d "
        "status=%s help=%d load=%s ghost=%d\n",
        event,
        ur::product::baldosa_options_row_label(g_options.selected),
        ur::product::baldosa_options_display_label(g_options.display),
        ur::product::baldosa_options_vsync_label(g_options.vsync),
        g_options.volume,
        g_options.status == ur::product::BaldosaOptionsStatus::None
            ? "NONE" : ur::product::baldosa_options_status_text(
                  g_options.status),
        g_options.controls_help ? 1 : 0,
        options_load_name(g_options.load), g_options.ghost);
    if (std::getenv("UR_BALDOSA_QA_MOTION_OPTIONS_STAGE")) {
        std::fprintf(stderr, "UR_BALDOSA_OPTIONS_MOTION event=%s saved=%s effective=%d title=%d\n",
            event, !g_options.motion ? "system" : *g_options.motion ? "reduced" : "full",
            ur::product::modern_reduced_motion_preference(
                std::getenv("UR_REDUCED_MOTION"), g_options.motion) ? 1 : 0,
            g_title.reduced_motion ? 1 : 0);
        std::fprintf(stderr, "UR_BALDOSA_OPTIONS_FOCUS_PAUSE event=%s enabled=%d\n",
            event, ur::product::baldosa_options_focus_pause(g_options) ? 1 : 0);
    }
}
// The in-race pause menu can open the same Options model (guest frozen).
void fill_options_view(
    ModernRootOverlayView& view,
    std::array<ur::product::BaldosaOptionsRowText,
               ur::product::kBaldosaOptionsRowCount>& option_text) {
    ur::product::baldosa_options_refresh_live_display(g_options);
    option_text = ur::product::baldosa_options_row_texts(g_options);
    view.options_open = true;
    view.options_controls_help = g_options.controls_help;
    view.options_pad_pages_available = true;
    if (g_options.controls_help && g_options.controls_page > 0 &&
        g_options.controls_page <= 6) {
        const unsigned page = g_options.controls_page - 1;
        const int seat = static_cast<int>(page / 3);
        const int part = static_cast<int>(page % 3);
        view.options_pad_page_title = "P" + std::to_string(seat + 1) +
            " SINGLE " + std::to_string(part + 1) + "/3";
        for (int i = 0; i < 6; ++i) {
            const int button = part * 6 + i;
            if (button >= kGamepadBtn_Count) break;
            view.options_pad_rows[i] = std::string(kNativePadNames[button]) +
                ": " + native_pad_single_command(seat, button);
        }
    }
    if (native_keyboard_page()) {
        const unsigned page = g_options.controls_page - 7;
        const int player = static_cast<int>(page / 2) + 1;
        const int part = static_cast<int>(page % 2);
        view.options_pad_page_title = "P" + std::to_string(player) +
            " KEYS " + std::to_string(part + 1) + "/2";
        for (int i = 0; i < 6; ++i)
            view.options_pad_rows[i] = native_keyboard_binding_row(player, part * 6 + i);
        view.options_pad_rows[g_key_row] = "> " + view.options_pad_rows[g_key_row];
        view.options_pad_notice = *g_key_status ? g_key_status : "UP/DN SELECT  L/R PAGE";
        view.options_pad_hint = "A EDIT X/DEL CLEAR B BACK";
        if (g_key_edit) {
            const auto& edit = *g_key_edit;
            view.options_pad_rows = {};
            view.options_pad_rows[0] = native_keyboard_binding_row(edit.player, edit.button);
            view.options_pad_rows[2] = edit.replacement < 0 ? "PRESS A NEW KEY" :
                "NEW: " + edit.name;
            view.options_pad_hint = edit.replacement < 0 ?
                "PICK KEY / B OR ESC CANCEL" : "A/ENTER SAVE  B/ESC BACK";
        }
    }
    if (native_pad_swap_page()) {
        view.options_pad_notice = g_pad_swap_status;
        view.options_pad_hint = "UP/DN PICK A NEXT B BACK";
        const int seat = native_pad_swap_seat();
        if (g_pad_swap_confirm) {
            view.options_pad_rows = {};
            view.options_pad_rows[0] = std::string("FIRST: ") + kNativePadNames[g_pad_swap_first];
            view.options_pad_rows[1] = native_pad_single_command(seat, g_pad_swap_first);
            view.options_pad_rows[2] = std::string("SECOND: ") + kNativePadNames[g_pad_swap_second];
            view.options_pad_rows[3] = native_pad_single_command(seat, g_pad_swap_second);
            view.options_pad_rows[4] = "START CAPTURE";
            view.options_pad_rows[5] = "X/Y ETC ALSO PICK";
            const bool move = (*g_pad_swap_confirm)[seat * kGamepadBtn_Count +
                g_pad_swap_second] == kKeys_Null;
            const bool retry = *g_pad_swap_status != '\0';
            view.options_pad_notice = retry ? g_pad_swap_status :
                (move ? "MOVE TO UNUSED BUTTON?" : "SWAP SELECTED BINDINGS?");
            view.options_pad_hint = retry ? (move ? "A RETRY MOVE B BACK" : "A RETRY SWAP B BACK") :
                (move ? "UP/DN PICK A MOVE B BACK" : "UP/DN PICK A SWAP B BACK");
        } else {
            // Source selection spans every physical button, not just the
            // six on the first inspection page. Keep its live command and
            // focus visible even after a move, cancellation or save failure.
            view.options_pad_page_title = "P" + std::to_string(seat + 1) + " EDIT SINGLE";
            view.options_pad_rows = ur::product::baldosa_pad_selected_rows(
                kNativePadNames, g_pad_swap_first,
                [seat](int button) { return native_pad_single_command(seat, button); });
            if (view.options_pad_notice.empty())
                view.options_pad_notice = "START CAPTURE  L/R PAGE";
        }
    }
    if (native_pad_swap_page() && g_pad_selection_invalid) {
        view.options_pad_hint = "PICK VALID BUTTON / B BACK";
    }
    if (native_pad_swap_page() && g_pad_capture_armed) {
        view.options_pad_notice = "RELEASE START, PICK BUTTON";
        view.options_pad_hint = "PICK THEN A NEXT / B BACK";
    }
    const auto selected = ur::product::baldosa_options_selected_index(g_options);
    const auto count = ur::product::baldosa_options_visible_row_count(g_options);
    // Keep the existing eight-row painter and its message/footer geometry.
    // The ninth row scrolls into view when selected.
    const auto visible = std::min(count, view.options_rows.size());
    const auto first = selected >= visible ? selected - visible + 1 : 0;
    view.options_selected = selected - first;
    view.options_row_count = visible;
    view.options_first_row = first;
    view.options_total_rows = count;
    for (std::size_t i = 0; i < visible; ++i) {
        const auto& row = option_text[first + i];
        view.options_rows[i] = {row.label, row.value, row.adjustable};
    }
    view.options_status =
        ur::product::baldosa_options_status_text(g_options.status);
    view.options_notice =
        ur::product::baldosa_options_standing_notice(g_options);
}
ur::product::ModernRootPhysicalEdges g_navigation_edges{};
ur::product::ModernRootPhysicalEdges g_p2_join_edges{};
ur::product::BaldosaNativeTwoSeatJoin g_two_seat_join{};
// Owned by the existing root; explicit fixture selection will arm this host.
ur::product::BaldosaNativeTournamentHost g_tournament_host;
bool g_tournament_selected = false;
bool g_vs_selected = false;
bool g_tournament_panel_open = false;
bool g_tournament_end_confirming = false;
bool g_tournament_replace_unfinished = false;
bool g_tournament_keyboard_confirm = false;
long long g_tournament_p1_source = -1;
ur::product::LocalTournamentPanelState g_tournament_panel;
std::optional<ur::product::LocalTournamentCoordinator> g_tournament_session;
ur::product::LocalTournamentCoordinatorPaths g_tournament_paths;
std::vector<ur::product::HostProfileCatalogEntry> g_tournament_catalog;
std::vector<std::string> g_tournament_history;
std::string g_tournament_notice;
std::size_t g_tournament_history_cursor = 0;
void reset_tournament_panel() {
    g_tournament_panel_open = false;
    g_tournament_end_confirming = false;
    g_tournament_replace_unfinished = false;
    g_tournament_selected = false;
    g_vs_selected = false;
    g_tournament_panel = {};
    g_tournament_session.reset();
    g_tournament_catalog.clear();
    g_tournament_history.clear();
    g_tournament_notice.clear();
    g_tournament_p1_source = -1;
}
// Keyboard + one pad (#2225). The keyboard can only ever drive P1, so once
// it has confirmed P1, the lone seat-0 pad's next Confirm moves it to seat 2
// and it joins as P2. The device that confirmed P2 is remembered; if it
// leaves before the race, P2's confirmation is withdrawn. A semantic join
// with no seated device (scripted journeys) records -1 and is never revoked.
bool g_join_p1_by_keyboard = false;
long long g_join_p2_source = -1;
// The pad the join moved to seat 2. The root is driven from seat 1 only, so
// once that join is over (cancelled, or the 2P race returned to the root) the
// pad goes back to seat 1 and its player can use the menu again.
long long g_join_moved_source = -1;
std::string g_racer_name = "STOCK RACER - NO PROFILE";
bool g_confirm_quit = false;
bool g_records_open = false;
// Root Records, Options and Tournament share an acknowledged guest freeze, separate
// from the in-race pause owner. Releasing it retains Modern host focus.
bool g_records_modal_paused = false;
bool g_options_modal_frozen = false;
bool g_tournament_modal_frozen = false;
const char* root_freeze_log() {
    if (g_tournament_modal_frozen) return "UR_BALDOSA_TOURNAMENT_FREEZE";
    return g_options_modal_frozen ? "UR_BALDOSA_OPTIONS_FREEZE" : "UR_BALDOSA_RECORDS_FREEZE";
}
bool g_records_replay_pending = false;
unsigned g_records_replay_requested_frame = 0;
unsigned g_records_script_ticks = 0;
unsigned g_records_frozen_frame = 0;
unsigned g_records_frozen_ticks = 0;
unsigned g_records_frozen_paints = 0;
unsigned g_records_frozen_pages = 0;
bool g_records_frozen_page = false;
std::array<std::uint8_t, 0x20000> g_records_frozen_ram{};
std::array<std::uint32_t, 342 * 224> g_records_backdrop{};
std::array<std::uint32_t, 342 * 224> g_records_raster{};
int g_records_backdrop_width = 0;

bool g_unbound_two_player_warning_open = false;
bool g_named_profile_stale = false;
std::optional<std::uint8_t> g_active_profile_rider;
bool g_first_racer_open = false;
bool g_first_racer_created = false;
bool g_first_racer_failed = false;
std::size_t g_first_racer_preset = 0;
bool g_second_racer_open = false;
bool g_second_racer_created = false;
bool g_second_racer_failed = false;
bool g_can_add_second_racer = false;
bool g_existing_switch_available = false;
bool g_existing_switch_open = false;
bool g_existing_switch_saved = false;
bool g_existing_switch_failed = false;
std::string g_existing_switch_target;
std::string g_existing_switch_name;
std::size_t g_existing_switch_preset = 1;
bool g_ever_entered_stock = false;
// A Records-only process must not publish autonomous title/menu SRAM changes.
// Once actual career input ownership has been granted, retain legitimate live
// progress even if the player subsequently launches a private replay.
bool g_career_stock_handed_off = false;
bool g_private_replay_requested = false;
// A frontend-only Ghost Options visit owns no stock career changes.
bool g_ghost_options_visited = false;
// A revoked join never authorizes a stock career write.
bool g_join_owner_revoked = false;
// Opening the read-only archive does not grant stock career authority.
bool g_records_visited = false;
std::size_t g_second_racer_preset = 1;
ur::product::BaldosaNativeRunSaveFeedback g_run_save_feedback =
    ur::product::BaldosaNativeRunSaveFeedback::None;
// Separate from ordinary Records publication: a saved pair does not imply
// that its tournament receipt was committed.
ur::product::BaldosaNativeRunSaveFeedback g_tournament_save_feedback =
    ur::product::BaldosaNativeRunSaveFeedback::None;
// Private playback settlement is separate from publication feedback.
ur::product::BaldosaNativeRunSaveFeedback g_replay_result_feedback =
    ur::product::BaldosaNativeRunSaveFeedback::None;
std::string g_records_status;
std::string g_records_recent;
std::string g_records_detail;
std::string g_records_one_status;
std::string g_records_one_recent;
std::string g_records_two_status;
std::string g_records_two_recent;
std::string g_records_two_detail;
bool g_records_two_player = false;
std::optional<ur::product::StoredRunRecord> g_replay_selection;
std::string g_replay_selection_owner;
ur::product::NativeCompletedRunReplay g_private_replay;
ur::product::BaldosaGuestResultObserver g_private_replay_observer;

ur::product::RunPlaybackTarget native_replay_target(int course) {
    char id[16]{};
    std::snprintf(id, sizeof(id), "course:%02d", course);
    return {"uniracers-usa",
        "859ec99fdc25dd9b239d9085bf656e4f49c93a32faa5bb248da83efd68ebd478",
        ur::product::kBaldosaNativeRunCompatId, id, "race-1p"};
}
int replay_selection_course() {
    if (!g_replay_selection) return -1;
    const auto& rec = g_replay_selection->record;
    const auto& id = rec.provenance.course_id;
    if (id.size() != 9u || id.compare(0, 7, "course:") ||
        id[7] < '0' || id[7] > '9' || id[8] < '0' || id[8] > '9') return -1;
    const int course = (id[7] - '0') * 10 + id[8] - '0';
    if (course < 1 || course > 45 || !rec.frame_count ||
        !ur::product::compatible_for_playback(rec, native_replay_target(course)) ||
        !ur::product::quick_practice_track_available(native_practice_availability(),
            static_cast<std::uint8_t>(course - 1))) return -1;
    for (const auto& run : rec.inputs) if (run.p2_mask) return -1;
    return course;
}
bool g_replay_result_raster_captured = false;
bool g_replay_stopped_raster_captured = false;
void cancel_private_replay(const char* reason) {
    g_replay_result_raster_captured = false;
    g_replay_stopped_raster_captured = false;
    g_replay_result_feedback = ur::product::BaldosaNativeRunSaveFeedback::None;
    if (g_private_replay.phase() != ur::product::NativeReplayPhase::Idle)
        std::fprintf(stderr, "UR_BALDOSA_PRIVATE_REPLAY cancelled=%s\n", reason);
    g_private_replay.cancel();
    g_private_replay_observer.reset();
}
bool g_render_reported = false;
unsigned g_paint_count = 0;
// Receipt of the actually painted destination and source-root geometry.
// Unchanged frames do not allocate or format debug messages.
std::string g_last_native_destination_stage;
struct NativeDestinationReceiptGeometry {
    int raster_w = -1, raster_h = -1, x = -1, y = -1, w = -1, h = -1;
    bool matches(int rw, int rh, ur::product::HostOverlayRect rect) const noexcept {
        return raster_w == rw && raster_h == rh &&
               x == rect.x && y == rect.y &&
               w == rect.width && h == rect.height;
    }
};
NativeDestinationReceiptGeometry g_last_native_destination_geometry{};
// Native UI clock only, no guest or input simulation state.
ur::product::ModernMenuMotionState g_native_menu_motion{};
std::uint64_t g_native_menu_motion_root_presents = 0;
int g_stock_target = -1;
std::uint16_t g_stock_settle = 0;
std::uint32_t g_stock_budget = 0;
std::uint8_t g_stock_previous_cursor = 0;
bool g_stock_waiting_cursor = false;
bool g_stock_waiting_transition = false;
bool g_stock_handed_off = false;
// Exact live pre-route SRAM is retained until successful settlement or
// shutdown. A cancelled/failed stock transition cannot become ordinary
// career input, even if the guest is no longer on MAIN.
unsigned g_tour_panel = 0;
ur::product::ModernTourContinueState g_tour_route{};
std::optional<ur::title::TourProgress> g_tour_source;
std::vector<std::uint8_t> g_tour_route_snapshot;
bool g_tour_restart_committing = false;
bool g_tour_route_failed = false;
unsigned g_handed_off_players = 0;
bool g_handed_off_vs = false;
bool g_handed_off_saw_race = false;
unsigned g_handed_off_invalid_menu = 0x100u;
unsigned g_handed_off_invalid_streak = 0u;
constexpr unsigned kSinglePlayerInvalidMenuSettleFrames = 8u;

void reset_handoff_invalid_menu() {
    g_handed_off_invalid_menu = 0x100u;
    g_handed_off_invalid_streak = 0u;
}
// Independent of the result-authority streak, which is cleared when seats
// are revoked. Reentry remains available after a genuine return to MAIN.
constexpr unsigned kStockMainReentrySettleFrames = kSinglePlayerInvalidMenuSettleFrames;
unsigned g_stock_main_reentry_stable = 0;
// Mode-55-only handshake: a submitted virtual state is not an SDL callback.
bool g_named_vs_back_armed = false;
bool g_named_vs_back_down_seen = false;
bool g_named_vs_back_up_seen = false;
bool g_reentry_smoke_queued = false;
bool g_reentry_needs_paint = false;

bool restore_practice_session() {
    if (!g_practice_session_active) return true;
    if (!g_sram || g_sram_size !=
            static_cast<int>(ur::product::kStockSramBytes) ||
        g_practice_sram_snapshot.size() !=
            ur::product::kStockSramBytes)
        return false;
    // Switch ownership away from scratch storage *before* committing the
    // career snapshot to live SRAM. On refusal, keep scratch and snapshot
    // unchanged so the restoration can be retried safely.
    RtlSetSaveRoot(g_practice_previous_save_root.empty()
                       ? nullptr : g_practice_previous_save_root.c_str());
    const char* restored = RtlSaveRoot();
    if ((restored ? std::string_view(restored) : std::string_view{}) !=
        g_practice_previous_save_root)
        return false;
    std::memcpy(g_sram, g_practice_sram_snapshot.data(),
                ur::product::kStockSramBytes);
    g_practice_session_active = false;
    g_practice_repeat_track = -1;
    g_practice_repeat_result_frames = 0;
    g_practice_sram_snapshot.clear();
    g_practice_previous_save_root.clear();
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT practice_sram_restored=1 "
        "bytes=8192 original_root=1\n");
    return true;
}
bool begin_practice_session() {
    namespace fs = std::filesystem;
    const auto deny = [](const char* reason) {
        std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT practice_sandbox_rejected=%s\n", reason);
        return false;
    };
    if (g_practice_session_active || !g_sram ||
        g_sram_size != static_cast<int>(ur::product::kStockSramBytes) ||
        g_ram[0x0313] == 1u || !g_visible || g_stock_target != -1)
        return deny("source_guest_not_ready");
    // The root is visible before the original title MAIN is guaranteed to
    // settle. The existing QuickPracticeLaunch::AwaitMain stage waits for
    // 0xD7 and its source-qualified 60-frame stable window; requiring MAIN
    // here prematurely rejects a valid real P1 Down/A/A root gesture.
    const fs::path user_root = modern_user_data_root();
    if (user_root.empty()) return deny("user_root_absent");
    if (!user_root.is_absolute()) return deny("user_root_not_absolute");
    std::error_code ec;
    if (!ur::product::baldosa_native_real_directory_chain(user_root))
        return deny("user_root_untrusted");
    const fs::path session_path = user_root / "practice-session";
    const auto status = fs::symlink_status(session_path, ec);
    if (status.type() == fs::file_type::not_found) {
        ec.clear();
        if (!fs::create_directory(session_path, ec) || ec) return deny("scratch_create_failed");
    } else if (ec || !fs::is_directory(status) || fs::is_symlink(status)) {
        return deny("scratch_root_untrusted");
    }
    if (!ur::product::baldosa_native_practice_scratch_is_private(user_root))
        return deny("scratch_save_untrusted");
    const char* original = RtlSaveRoot();
    g_practice_previous_save_root = original ? original : "";
    g_practice_sram_snapshot.assign(
        g_sram, g_sram + ur::product::kStockSramBytes);
    // Baldosa pins its mutable cwd to the validated explicit user root.
    // Keep the original fixed relative save-root spelling within the
    // framework\'s bounded save-root buffer, even when the user root has
    // a long Windows pathname.
    const std::string requested_root = "practice-session";
    RtlSetSaveRoot(requested_root.c_str());
    if (!RtlSaveRoot() ||
        std::string_view(RtlSaveRoot()) != requested_root) {
        RtlSetSaveRoot(g_practice_previous_save_root.c_str());
        g_practice_sram_snapshot.clear();
        g_practice_previous_save_root.clear();
        return deny("scratch_save_root_not_accepted");
    }
    RtlEnsureSaveDir();
    g_practice_session_active = true;
    g_practice_repeat_track = -1;
    g_practice_repeat_result_frames = 0;
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT practice_sram_sandbox=1 bytes=8192 "
        "root=practice-session publication=disabled\n");
    return true;
}
void practice_route_abort(const char* reason) {
    ur_baldosa_product_cancel_stock_menu_input();
    g_practice_target_track = -1;
    g_practice_repeat_track = -1;
    g_practice_repeat_result_frames = 0;
    if (std::strcmp(reason, "cancelled") != 0)
        g_root_notice = std::strcmp(reason, "timeout") == 0
            ? "COURSE NOT REACHABLE - RETRY"
            : std::strcmp(reason, "active_profile_stale") == 0
                ? "RACER CHANGED - RESTART GAME"
                : "PRACTICE STOPPED - TRY AGAIN";
    g_practice_launch = {};
    cancel_private_replay(reason);
    // A rejected/cancelled stock route can already be in a different race,
    // or in a transition that will enter one. Releasing that guest after
    // restoring career SRAM would give it career write ownership. Retain
    // the scratch transaction until observed stock MAIN reentry or shutdown.
    // The raw menu byte can alias D7 during course load (before race=1).
    // Only the stock frontend NMI owns that byte as a menu. Retain scratch
    // on an unqualified observation; settled MAIN reentry will restore it.
    if (g_practice_session_active &&
        (g_ram[0x0313u] == 1u ||
         ur::product::qualified_stock_frontend_menu(
             g_ram[0x009fu], g_ram[0x0053u], g_ram[0x0054u]) != 0xd7u)) {
        g_visible = false;
        g_stock_handed_off = true; // permits source MAIN reentry, not Records
        g_ever_entered_stock = true;
        g_handed_off_players = 0;
        g_handed_off_vs = false;
        g_handed_off_saw_race = false;
        reset_handoff_invalid_menu();
        ur_baldosa_product_set_host_focus(0);
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT practice_abort_scratch_retained=1\n");
    } else if (!restore_practice_session()) {
        g_named_profile_stale = true;
    }
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT practice_rejected=%s source_course_admitted=0\n",
        reason);
}
void stock_route_abort(const char* reason) {
    g_tournament_host.abandon_unsettled();
    reset_tournament_panel();
    ur_baldosa_product_cancel_stock_menu_input();
    g_two_seat_join.cancel();
    std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT stock_rejected=%s\n", reason);
    if (std::strcmp(reason, "cancelled") != 0)
        g_root_notice = std::strcmp(reason, "active_profile_stale") == 0 ||
                        std::strcmp(reason, "join_authority_changed") == 0
            ? "RACER CHANGED - RESTART GAME"
            : std::strcmp(reason, "tournament_evidence_rejected") == 0
                ? "EVENT DATA - RESTORE BACKUP"
                : "COULD NOT START - TRY AGAIN";
    g_stock_target = -1;
    g_stock_waiting_transition = false;
    g_stock_waiting_cursor = false;
    // Root remains visible and owns human inputs. Never dismiss on a
    // guessed stock surface or synthesize a completed event.
}

bool configured() {
    const char* opt = std::getenv("UR_BALDOSA_MODERN_ROOT");
    const char* mode = std::getenv("UR_EXECUTION_MODE");
    return opt && std::strcmp(opt, "1") == 0 &&
        !(mode && std::strcmp(mode, "authentic") == 0);
}
// Only an admitted human Practice attempt may offer the shortcut. A stable
// stock result and the unchanged live course are required; the lifecycle
// independently requires its rollback anchor and an unpaused Modern host.
bool practice_repeat_source_result() {
    return configured() && !g_visible && g_stock_handed_off &&
        g_handed_off_players == 1u && g_practice_session_active &&
        g_practice_repeat_track >= 0 &&
        g_ram[0x00ceu] == g_practice_repeat_track &&
        g_ram[0x009fu] == 0x99u && g_ram[0x0313u] != 1u;
}
bool practice_repeat_ready() {
    return practice_repeat_source_result() &&
        g_practice_repeat_result_frames >= kPracticeRepeatResultSettleFrames &&
        ur_baldosa_native_practice_repeat_available();
}
void observe_practice_repeat_result() {
    if (g_practice_repeat_track < 0) return;
    if (practice_repeat_source_result()) {
        if (g_practice_repeat_result_frames < kPracticeRepeatResultSettleFrames)
            ++g_practice_repeat_result_frames;
        return;
    }
    // A stock continuation or a different actual race retires this offer.
    // Repeat itself clears the streak before restoring the existing anchor.
    if (g_practice_repeat_result_frames >= kPracticeRepeatResultSettleFrames ||
        (g_ram[0x0313u] == 1u && g_ram[0x00ceu] != g_practice_repeat_track))
        g_practice_repeat_track = -1;
    g_practice_repeat_result_frames = 0;
}
void repeat_practice_result() {
    if (!practice_repeat_ready()) return;
    const int track = g_practice_repeat_track;
    if (ur_baldosa_native_practice_repeat()) {
        g_practice_repeat_result_frames = 0;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT practice_repeat=applied course=%d\n", track);
    } else {
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT practice_repeat=rejected course=%d\n", track);
    }
}
bool stock_main_reentry_observed() {
    return configured() && !g_visible && g_stock_handed_off &&
        g_stock_target == -1 && g_ram[0x0313u] != 1u &&
        ur::product::qualified_stock_frontend_menu(
            g_ram[0x009fu], g_ram[0x0053u], g_ram[0x0054u]) == 0xd7u;
}

bool reopen_on_observed_stock_main() {
    // This is the only frontend reentry authority. Keyboard Escape and
    // P1 physical gamepad B share exactly the same guest-state admission.
    if (!configured() || g_visible || !g_stock_handed_off ||
        g_stock_target != -1 || g_ram[0x009f] != 0xd7u ||
        g_ram[0x0313] == 0x01u || !stock_main_reentry_observed() ||
        g_stock_main_reentry_stable < kStockMainReentrySettleFrames) return false;
    if (!restore_practice_session()) return false;
    cancel_private_replay("stock_main");
    g_tournament_host.abandon_unsettled();
    reset_tournament_panel();
    g_menu = ur::product::modern_root_menu_reset();
    g_title = ur::product::modern_title_boot(false); // no intro on reentry
    g_visible = true;
    g_confirm_quit = false;
    g_records_open = false;
    g_options.open = false;
    g_options.controls_help = false;
    g_practice_picker = {};
    g_practice_launch = {};
    g_unbound_two_player_warning_open = false;
    g_run_save_feedback = ur::product::BaldosaNativeRunSaveFeedback::None;
    g_tournament_save_feedback = ur::product::BaldosaNativeRunSaveFeedback::None;
    g_two_seat_join.cancel();
    g_p2_join_edges.reset();
    g_stock_handed_off = false;
    g_handed_off_players = 0;
    g_handed_off_vs = false;
    g_handed_off_saw_race = false;
    reset_handoff_invalid_menu();
    g_stock_main_reentry_stable = 0;
    g_reentry_needs_paint = true;
    ur_baldosa_product_set_host_focus(1);
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT reopened=1 menu=d7 guest_writes=0\n");
    return true;
}
void select_records_page(bool two_player) {
    g_records_two_player = two_player;
    g_records_status = two_player ? g_records_two_status : g_records_one_status;
    g_records_recent = two_player ? g_records_two_recent : g_records_one_recent;
    g_records_detail = two_player ? g_records_two_detail : "";
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT records_page=%s\n",
        two_player ? "2p" : "1p");
    // Emit the real shared painter's last validated 2P detail only when
    // the player actually navigates to that read-only Records page.
    // This is archive-consumer evidence, not a guest-finished match.
    if (two_player && !g_records_two_detail.empty())
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT records_last_2p=%s "
            "source=historical_paired_archive\n",
            g_records_two_detail.c_str());
}
void open_records_archive() {
    g_records_visited = true;
    g_records_open = true;
    g_records_two_player = false;
    g_records_two_detail.clear();
    g_replay_selection.reset();
    g_replay_selection_owner.clear();
    const char* directory = ur_baldosa_modern_profile_records_directory();
    const char* match_directory =
        ur_baldosa_modern_profile_multiplayer_records_directory();
    const char* profile_id = ur_baldosa_modern_profile_selected_id();
    if (!directory || !*directory || !match_directory ||
        !*match_directory || !profile_id || !*profile_id) {
        g_records_one_status = "NO ACTIVE NAMED RACER";
        g_records_one_recent = "CREATE OR SELECT A RACER";
        g_records_two_status = g_records_one_status;
        g_records_two_recent = g_records_one_recent;
        select_records_page(false);
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT records_opened=1 profile=none validated=0 unavailable=0\n");
        return;
    }
    const auto result =
        ur::product::inspect_baldosa_native_records_archive(directory);
    if (!result.directory_available) {
        g_records_one_status = "RECORDS DIRECTORY INVALID";
        g_records_one_recent = "NOTHING WAS LOADED";
    } else {
        g_records_one_status =
            "VALID " + std::to_string(result.validated_archives) +
            "  UNAVAILABLE " + std::to_string(result.unavailable_artifacts);
        if (result.validated_archives == 0) {
            g_records_one_recent = "NO STORED RUNS YET";
        } else {
            g_records_one_recent =
                "LAST: " + result.recent_course + " " +
                ur::product::format_baldosa_native_record_ticks60(
                    result.recent_ticks60);
        }
    }
    g_replay_selection = result.recent_record;
    g_replay_selection_owner = profile_id;
    const auto matches =
        ur::product::inspect_baldosa_native_two_player_records_archive(
            match_directory, profile_id);
    if (!matches.directory_available) {
        g_records_two_status = "2P HISTORY UNAVAILABLE";
        g_records_two_recent = "NOTHING WAS LOADED";
    } else {
        // Surface archive damage explicitly. Suppressed malformed matches
        // must not disappear as if the selected racer had no history.
        g_records_two_status =
            "MY 2P " + std::to_string(matches.selected_profile_matches) +
            "  UNAVAILABLE " + std::to_string(matches.unavailable_pairs);
        g_records_two_recent =
            "W " + std::to_string(matches.wins) +
            "  L " + std::to_string(matches.losses) +
            "  D " + std::to_string(matches.draws);
        g_records_two_detail = matches.latest_match_line;
    }
    select_records_page(false);
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT records_opened=1 profile=selected validated=%zu unavailable=%zu\n",
        result.validated_archives, result.unavailable_artifacts);
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT matches_readonly=1 paired=%zu "
        "unavailable=%zu selected=%zu\n",
        matches.validated_pairs, matches.unavailable_pairs,
        matches.selected_profile_matches);
}
bool named_profile_still_playable() {
    // Once a selected profile becomes stale, require a process restart.
    // Reopening the root must never silently reactivate a different SRAM.
    if (g_named_profile_stale) {
        g_root_notice = "RESTART TO USE NEW RACER";
        return false;
    }
    if (ur_baldosa_modern_profile_can_begin_race()) return true;
    g_named_profile_stale = true;
    g_racer_name = "PROFILE CHANGED - RESTART APP";
    g_root_notice = "RACER CHANGED - RESTART GAME";
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT active_profile_stale=1 restart_required=1\n");
    return false;
}
bool native_tour_route_pending() {
    return g_tour_route.stage != ur::product::ModernTourContinueStage::Idle;
}
void abort_native_tour_route(const char* reason) {
    ur_baldosa_product_cancel_stock_menu_input();
    g_tour_route = {};
    g_tour_restart_committing = false;
    g_tour_route_failed = true;
    g_tour_panel = 5;
    std::fprintf(stderr,
        "UR_BALDOSA_NATIVE_TOUR route_rejected=%s snapshot_retained=1\n", reason);
}
bool native_tour_next_event_available() {
    return g_tour_source &&
        ur::product::unique_remaining_tour_slot(g_tour_source->qualified).has_value();
}
bool begin_native_tour_route(ur::product::ModernTourEntryIntent intent) {
    using namespace ur::product;
    ur::title::TourProgress current;
    if (!g_tour_source || !g_visible || g_stock_target != -1 ||
        !source_main_observed() ||
        ur_baldosa_modern_profile_frontend_tour(&current) != 1 ||
        !(current == *g_tour_source) || !g_sram ||
        g_sram_size != static_cast<int>(kStockSramBytes)) {
        g_tour_panel = 0;
        g_tour_source.reset();
        g_root_notice = "TOUR CHANGED - RETRY PLAY";
        return false;
    }
    const auto next_slot = unique_remaining_tour_slot(current.qualified);
    const bool restart = intent == ModernTourEntryIntent::Restart;
    const bool next = intent == ModernTourEntryIntent::NextEvent;
    const ModernTourEntryContext context{
        ExecutionMode::Modern, true, true, true, next_slot.has_value()};
    const auto decision = resolve_modern_tour_entry(context, intent, restart);
    const auto route = next
        ? (next_slot ? begin_modern_tour_next_event(current.tour_row, decision,
                                                  *next_slot) : ModernTourContinueState{})
        : begin_modern_tour_entry(current.tour_row, decision);
    if (route.stage == ModernTourContinueStage::Idle) return false;
    g_tour_route_snapshot.assign(g_sram, g_sram + kStockSramBytes);
    g_tour_route = route;
    g_tour_panel = 4;
    std::fprintf(stderr,
        "UR_BALDOSA_NATIVE_TOUR route_requested=%s rider=%u row=%u\n",
        next ? "next_event" : restart ? "restart" : "resume",
        unsigned(current.rider_index),
        unsigned(current.tour_row));
    return true;
}
void request_stock_route(int players, bool versus = false) {
    g_stock_target = versus ? 2 : players - 1;
    g_stock_settle = 0;
    g_stock_budget = ur::product::kQuickPracticeLaunchMaxObservations;
    g_stock_waiting_cursor = false;
    g_stock_waiting_transition = false;
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT stock_requested players=%d\n", players);
    if (versus) std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT vs_requested=1\n");
}
// True while P2's confirming device is still the one in seat 2.
bool join_p2_owner_present() {
    return g_join_p2_source == -1 ||
        snesrecomp_desktop_product_seat_source(1) == g_join_p2_source;
}
void join_return_moved_pad() {
    if (g_join_moved_source == -1 || g_two_seat_join.open() ||
        g_stock_target != -1) return;
    if (snesrecomp_desktop_product_seat_source(1) != g_join_moved_source) {
        g_join_moved_source = -1;  // it left or was replaced: nothing to undo
        return;
    }
    if (snesrecomp_desktop_product_seat_source(0) != -1) return;
    if (snesrecomp_desktop_product_seat_move(1, 0)) {
        g_join_moved_source = -1;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT join_pad_returned from=2 to=1\n");
    }
}
// The root is driven from seat 1 only. A pad left alone in seat 2 (P1's
// pad went away: battery, unplug, Bluetooth drop) could not use the menus,
// so a controller-only player was stuck. Once seat 1 has been empty for a
// while (a brief drop does not swap anyone), the root moves that pad to
// seat 1. Never while a join is open or a stock route is pending; the root
// is not drawn during a race, its pause or results, so P2 stays P2 there.
// If P1's pad comes back it takes the free seat 2; the next 2P join
// confirms players again.
constexpr unsigned kLonePadPromoteFrames = 90;
void promote_lone_seat2_pad() {
    static unsigned vacant_frames = 0;
    if (g_two_seat_join.open() || g_stock_target != -1 ||
        snesrecomp_desktop_product_seat_source(0) != -1 ||
        snesrecomp_desktop_product_seat_source(1) == -1) {
        vacant_frames = 0;
        return;
    }
    if (++vacant_frames < kLonePadPromoteFrames) return;
    vacant_frames = 0;
    if (snesrecomp_desktop_product_seat_move(1, 0))
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT lone_pad_promoted from=2 to=1\n");
}
void join_watch_seat_owners() {
    if (!g_two_seat_join.open() || !g_two_seat_join.confirmed(1) ||
        join_p2_owner_present()) return;
    g_two_seat_join.clear(1);
    g_join_p2_source = -1;
    g_join_owner_revoked = true;
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT join_seat_left seat=2 confirmation_cleared=1\n");
}
bool confirmed_join_still_admissible() {
    if (!g_two_seat_join.ready()) return false;
    if (!join_p2_owner_present()) return false;
    if (g_tournament_selected && g_tournament_p1_source != -1 &&
        snesrecomp_desktop_product_seat_source(0) != g_tournament_p1_source)
        return false;
    const auto* first = g_two_seat_join.participant(0);
    const auto* second = g_two_seat_join.participant(1);
    const char* selected = ur_baldosa_modern_profile_selected_id();
    const char* catalog_path = ur_baldosa_modern_profile_catalog_path();
    if (!first || !second || !selected || !*selected ||
        !catalog_path || !*catalog_path || first->profile_id != selected)
        return false;
    const auto current =
        ur::product::load_host_profile_catalog_file(catalog_path);
    return current &&
        named_profile_still_playable() &&
        g_two_seat_join.confirmed_profiles_match_catalog(*current) &&
        ur_baldosa_modern_profile_can_join_opponent(second);
}
// All player-visible tournament requests use the existing coordinator and
// the same boot-admitted catalog and Records directory as ordinary 2P.
bool refresh_tournament_catalog() {
    const char* path = ur_baldosa_modern_profile_catalog_path();
    const char* active = ur_baldosa_modern_profile_selected_id();
    if (!path || !*path || !active || !*active) return false;
    const auto catalog = ur::product::load_host_profile_catalog_file(path);
    if (!catalog) return false;
    g_tournament_catalog = *catalog;
    g_tournament_catalog.erase(std::remove_if(g_tournament_catalog.begin(),
        g_tournament_catalog.end(), [active](const auto& e) {
            return e.profile_id != active &&
                !ur_baldosa_modern_profile_can_join_opponent(&e);
        }), g_tournament_catalog.end());
    return true;
}
void tournament_overview() {
    using namespace ur::product;
    g_tournament_end_confirming = false;
    g_tournament_replace_unfinished = false;
    g_tournament_panel = {};
    g_tournament_panel.page = LocalTournamentPanelPage::Standings;
    if (!g_tournament_session) return;
    g_tournament_panel.completed_event = local_tournament_coordinator_complete(*g_tournament_session);
    const auto* p1 = g_two_seat_join.participant(0);
    const auto* p2 = g_two_seat_join.participant(1);
    if (p1 && p2) {
        const auto fixture = local_tournament_seated_fixture(
            g_tournament_session->results, p1->profile_id, p2->profile_id);
        if (fixture) g_tournament_panel.fixture_cursor = *fixture;
    }
}
bool tournament_setup() {
    const auto* p1 = g_two_seat_join.participant(0);
    const auto* p2 = g_two_seat_join.participant(1);
    if (!p1 || !p2 || !refresh_tournament_catalog()) return false;
    g_tournament_panel = ur::product::make_local_tournament_setup(
        g_tournament_catalog, p1->profile_id, p2->profile_id);
    return true;
}
bool restore_tournament_panel(const char*& failure_reason) {
    using namespace ur::product;
    if (!refresh_tournament_catalog()) return false;
    const auto result = restore_local_tournament_coordinator(
        g_tournament_paths, g_tournament_catalog);
    if (result.usable()) {
        g_tournament_session = *result.session;
        tournament_overview();
        return true;
    }
    g_tournament_session.reset();
    // Only a rejected durable evidence projection warrants backup recovery.
    // A missing active event still opens setup; transient/storage/catalog
    // failures retain the caller's ordinary retry message.
    if (result.status == LocalTournamentCoordinatorStatus::EvidenceRejected)
        failure_reason = "tournament_evidence_rejected";
    return result.status == LocalTournamentCoordinatorStatus::Unavailable &&
        tournament_setup();
}
bool open_tournament_panel(const char*& failure_reason) {
    using namespace ur::product;
    if (!confirmed_join_still_admissible()) return false;
    const auto root = modern_user_data_root();
    const char* records = ur_baldosa_modern_profile_multiplayer_records_directory();
    const auto directory = root / "local-tournaments";
    if (root.empty() || !root.is_absolute() || !records || !*records ||
        !baldosa_native_real_directory_chain(root) ||
        baldosa_native_archive_directory(directory) == BaldosaNativeArchiveDirectory::Unavailable ||
        baldosa_native_archive_directory(std::filesystem::u8path(records)) ==
            BaldosaNativeArchiveDirectory::Unavailable) return false;
    std::error_code ec;
    const auto active = directory / "active.urtournament";
    const auto active_status = std::filesystem::symlink_status(active, ec);
    if (active_status.type() != std::filesystem::file_type::not_found &&
        (ec || !baldosa_native_real_file(active))) return false;
    g_tournament_paths = {directory.u8string(), records};
    g_tournament_notice.clear();
    if (g_tournament_host.receipt_pending()) {
        g_tournament_notice = "RECEIPT NOT SAVED";
    } else if (!restore_tournament_panel(failure_reason)) {
        return false;
    }
    g_tournament_panel_open = true;
    std::fprintf(stderr, "UR_BALDOSA_NATIVE_TOURNAMENT panel_opened=1\n");
    return true;
}
void tournament_refresh_history() {
    using namespace ur::product;
    g_tournament_history.clear();
    g_tournament_history_cursor = 0;
    const auto history = load_completed_local_tournament_history(g_tournament_paths);
    for (const auto& event : history.completed)
        g_tournament_history.push_back(local_tournament_history_row(
            event.results, g_tournament_catalog));
    if (!history.scanned || history.truncated || history.unavailable_instances)
        g_tournament_notice = "HISTORY INCOMPLETE";
}
void tournament_navigate(ur::product::LocalTournamentPanelNav nav) {
    using namespace ur::product;
    using Nav = LocalTournamentPanelNav;
    using Page = LocalTournamentPanelPage;
    using Status = LocalTournamentCoordinatorStatus;
    using Request = LocalTournamentPanelRequestKind;
    if (!g_tournament_panel_open || g_stock_target != -1) return;
    if (!confirmed_join_still_admissible()) {
        stock_route_abort("join_authority_changed");
        return;
    }
    if (g_tournament_host.receipt_pending()) {
        if (nav == Nav::Confirm) {
            const auto status = g_tournament_host.retry_receipt();
            if (status == Status::Committed) {
                const char* failure_reason = "tournament_restore_failed";
                if (!restore_tournament_panel(failure_reason)) {
                    stock_route_abort(failure_reason);
                    return;
                }
                g_tournament_notice = "RECEIPT SAVED";
            } else if (status == Status::StorageFailed) {
                g_tournament_notice = "RECEIPT NOT SAVED";
            } else stock_route_abort("tournament_receipt_rejected");
        } else if (nav == Nav::Back) {
            // Leave the exact committed pair available for later retry.
            reset_tournament_panel();
            g_two_seat_join.cancel();
        }
        return;
    }
    const auto previous = g_tournament_panel.page;
    // End Event is a two-edge opt-in, just as in the existing Modern host.
    // Neither confirming nor entering Setup changes durable event state.
    if (nav == Nav::Confirm && previous == Page::Standings &&
        g_tournament_session && !g_tournament_panel.completed_event) {
        if (!g_tournament_end_confirming) {
            g_tournament_end_confirming = true;
            g_tournament_notice = "A AGAIN: END THIS EVENT";
            return;
        }
        g_tournament_end_confirming = false;
        if (!tournament_setup()) {
            g_tournament_notice = "EVENT SETUP UNAVAILABLE";
            return;
        }
        g_tournament_replace_unfinished = true;
        g_tournament_notice = "START REPLACES THE EVENT";
        return;
    }
    g_tournament_end_confirming = false;
    if (nav == Nav::Back && previous == Page::Setup && g_tournament_session) {
        tournament_overview();
        g_tournament_notice.clear();
        return;
    }
    if (previous == Page::History && !g_tournament_history.empty() &&
        (nav == Nav::Up || nav == Nav::Down)) {
        const auto n = g_tournament_history.size();
        g_tournament_history_cursor = nav == Nav::Down
            ? (g_tournament_history_cursor + 1) % n
            : (g_tournament_history_cursor + n - 1) % n;
        return;
    }
    const auto request = local_tournament_panel_navigate(g_tournament_panel,
        nav, g_tournament_session ? g_tournament_session->results.fixtures.size() : 0);
    // A partial History scan remains partial while the player browses it.
    // Clear transient notices only on other pages or when leaving History.
    if (previous != Page::History || g_tournament_panel.page != Page::History)
        g_tournament_notice.clear();
    if (g_tournament_panel.page == Page::History && previous != Page::History)
        tournament_refresh_history();
    const auto setup_refusal = local_tournament_setup_refusal_notice(request.setup_refusal);
    if (!setup_refusal.empty()) {
        g_tournament_notice = setup_refusal;
        return; // stay on setup; no coordinator mutation or fixture admission
    }
    if (request.kind == Request::Close) {
        reset_tournament_panel();
        g_two_seat_join.cancel();
        return;
    }
    if (request.kind == Request::NewEvent) {
        // Keep the restored incumbent until the explicit START action. Back
        // or History browsing must not replace any durable session.
        if (!g_tournament_session ||
            !local_tournament_coordinator_complete(*g_tournament_session) ||
            !tournament_setup()) {
            g_tournament_notice = "EVENT SETUP UNAVAILABLE";
        }
        return;
    }
    if (request.kind == Request::Create) {
        if (g_tournament_session &&
            !local_tournament_coordinator_complete(*g_tournament_session) &&
            !g_tournament_replace_unfinished) {
            g_tournament_notice = "EVENT IN PROGRESS";
            return;
        }
        if (!refresh_tournament_catalog()) {
            g_tournament_notice = "RACER CATALOG CHANGED";
            return;
        }
        const auto token = mint_local_tournament_token();
        if (!token) { g_tournament_notice = "NO SECURE ID"; return; }
        const std::string incumbent = g_tournament_session
            ? g_tournament_session->definition.instance_id : std::string{};
        const auto created = create_local_tournament_coordinator(
            g_tournament_paths, *token, request.roster, g_tournament_catalog,
            request.courses, !incumbent.empty(), request.legs,
            g_tournament_replace_unfinished ? std::string_view{} : std::string_view(incumbent),
            g_tournament_replace_unfinished ? std::string_view(incumbent) : std::string_view{});
        if (!created.usable()) {
            g_tournament_notice = created.status == Status::Busy
                ? "FIXTURE BUSY - RETRY" : "EVENT NOT CREATED";
            return;
        }
        g_tournament_session = *created.session;
            tournament_overview();
        g_tournament_panel.page = Page::Fixtures;
        std::fprintf(stderr, "UR_BALDOSA_NATIVE_TOURNAMENT event_created=1\n");
        return;
    }
    if (request.kind != Request::ArmFixture || !g_tournament_session) return;
    const auto* p1 = g_two_seat_join.participant(0);
    const auto* p2 = g_two_seat_join.participant(1);
    if (!p1 || !p2 || !local_tournament_fixture_playable_by(
            g_tournament_session->results, request.fixture_index,
            p1->profile_id, p2->profile_id)) {
        g_tournament_notice = "NOT YOUR UNPLAYED FIXTURE";
        return;
    }
    const auto token = mint_local_tournament_token();
    if (!token) { g_tournament_notice = "NO SECURE ID"; return; }
    const auto status = g_tournament_host.arm(*g_tournament_session,
        request.fixture_index, *token, p1->profile_id, p2->profile_id);
    if (status != Status::Armed) {
        g_tournament_notice = status == Status::Busy
            ? "FIXTURE BUSY - RETRY" : "FIXTURE NOT ARMED";
        return;
    }
    g_tournament_panel_open = false;
    g_tournament_session.reset();
    std::fprintf(stderr, "UR_BALDOSA_NATIVE_TOURNAMENT fixture_armed=%zu\n",
        request.fixture_index);
    // The player chooses the displayed fixture course in the original
    // stock 2P menu; the guest observer rejects any other actual course.
    request_stock_route(2);
}
void join_confirm(unsigned seat) {
    if (!g_two_seat_join.open()) return;
    join_watch_seat_owners();
    const bool was_confirmed = g_two_seat_join.confirmed(seat);
    if (g_tournament_selected && was_confirmed) return;
    if (!g_two_seat_join.confirm(seat)) {
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT join_rejected seat=%u\n", seat + 1u);
        return;
    }
    if (seat == 1) g_join_p2_source = snesrecomp_desktop_product_seat_source(1);
    if (seat == 0 && !was_confirmed)
        g_tournament_p1_source = g_tournament_keyboard_confirm ? -1 :
            snesrecomp_desktop_product_seat_source(0);
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT join_confirmed seat=%u\n", seat + 1u);
    if (g_two_seat_join.ready()) {
        if (!confirmed_join_still_admissible()) {
            stock_route_abort("join_authority_changed");
            return;
        }
        if (g_tournament_selected) {
            const char* failure_reason = "tournament_open_failed";
            if (!open_tournament_panel(failure_reason)) stock_route_abort(failure_reason);
            return;
        }
        request_stock_route(2, g_vs_selected);
    }
}
std::vector<ur::product::HostProfileCatalogEntry> native_selectable_racers() {
    const char* catalog_path = ur_baldosa_modern_profile_catalog_path();
    const auto roster = catalog_path
        ? ur::product::load_host_profile_catalog_file(catalog_path)
        : std::optional<std::vector<ur::product::HostProfileCatalogEntry>>{};
    std::vector<ur::product::HostProfileCatalogEntry> choices;
    if (roster)
        for (const auto& candidate : *roster)
            if (ur_baldosa_modern_profile_can_join_opponent(&candidate))
                choices.push_back(candidate);
    return choices;
}

void set_native_switch_target(const ur::product::HostProfileCatalogEntry& entry) {
    g_existing_switch_target = entry.profile_id;
    g_existing_switch_name = entry.identity.name;
    g_existing_switch_preset = entry.identity.rider_index;
    g_existing_switch_failed = false;
}

bool open_native_add_racer(const char* selected) {
    if (!g_can_add_second_racer || g_ever_entered_stock ||
        !named_profile_still_playable() || !selected || !*selected)
        return false;
    const char* catalog_path = ur_baldosa_modern_profile_catalog_path();
    const auto roster = catalog_path
        ? ur::product::load_host_profile_catalog_file(catalog_path)
        : std::optional<std::vector<ur::product::HostProfileCatalogEntry>>{};
    if (!roster) return false;
    const auto current = std::find_if(roster->begin(), roster->end(),
        [selected](const auto& e) { return e.profile_id == selected; });
    if (current == roster->end() ||
        !ur::product::valid_racer_identity(current->identity))
        return false;
    const auto index = ur::product::next_unlisted_legacy_racer_preset(
        *roster, current->identity.rider_index, 1);
    if (index) {
        g_existing_switch_open = false;
        g_existing_switch_failed = false;
        g_second_racer_open = true;
        g_second_racer_failed = false;
        g_second_racer_preset = *index;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT second_racer_opened=1 preset=%zu "
            "activation=next_process\n", g_second_racer_preset);
        return true;
    }
    return false;
}

void open_stock_racer_setup() {
    if (g_tournament_panel_open || g_tour_panel || g_tour_route_failed) return;
    // X on the explicit existing-racer selector opens a distinct Add modal.
    // A still selects the current highlighted racer. Preserve the original
    // two-racer X/A path and all next-process ownership barriers.
    if (g_existing_switch_open && !g_existing_switch_saved &&
        !g_named_profile_stale) {
        open_native_add_racer(ur_baldosa_modern_profile_selected_id());
        return;
    }
    // No typed/catalog mutation from stock gameplay, stale authority, a
    // second seat's input, or while another root child owns focus.
    if (!g_visible || g_stock_target != -1 ||
        ur::product::quick_practice_launch_owns_player_input(g_practice_launch) ||
        g_practice_picker.visible || g_records_open || g_options.open ||
        g_confirm_quit || g_two_seat_join.open() ||
        g_unbound_two_player_warning_open || g_first_racer_open ||
        g_second_racer_open || g_existing_switch_open ||
        g_first_racer_created || g_second_racer_created ||
        g_existing_switch_saved || g_named_profile_stale) return;
    const char* selected = ur_baldosa_modern_profile_selected_id();
    if (!selected || !*selected) {
        g_first_racer_open = true;
        g_first_racer_failed = false;
        g_first_racer_preset = 0;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT first_racer_opened=1 "
            "activation=next_process\n");
        return;
    }
    if (g_existing_switch_available && !g_ever_entered_stock &&
        named_profile_still_playable()) {
        const auto choices = native_selectable_racers();
        if (!choices.empty()) {
            set_native_switch_target(choices.front());
            g_existing_switch_open = true;
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT existing_p1_opened=1 "
                "from=%s to=%s activation=next_process\n",
                selected, g_existing_switch_target.c_str());
            return;
        }
    }
    open_native_add_racer(selected);
}
// A real stock attract demo continues in the original guest after wake.
// Keep host navigation available, but never offer source-gameplay entry until
// the original cartridge has returned to its ACTUAL main-menu authority.
// This is a read-only guarded admission, not a synthetic guest input.
bool original_stock_attract_source_ready() noexcept {
    return !g_original_attract_woken ||
        (g_original_attract_main_stable >=
             ur::product::kQuickPracticeMenuSettleObservations &&
         source_main_observed());
}
// Once A has entered the root, the player must still be able to exit the
// real demo. Only top-level gameplay destinations are eligible; Start/Return
// retain their normal confirmation meaning in Records, Options and modals.
bool original_attract_root_gameplay_exit_available() noexcept {
    if (g_original_attract_main_recovered || g_tour_route_failed ||
        g_tour_panel || native_tour_route_pending() || g_options.open ||
        g_practice_picker.visible || g_existing_switch_open ||
        g_second_racer_open || g_first_racer_open ||
        g_unbound_two_player_warning_open || g_tournament_panel_open ||
        g_two_seat_join.open() || g_records_open || g_records_replay_pending ||
        g_confirm_quit ||
        ur::product::quick_practice_launch_owns_player_input(g_practice_launch))
        return false;
    const auto selected = ur::product::modern_root_menu_selected(g_menu);
    return selected == ModernRootDestination::Play ||
           selected == ModernRootDestination::Practice ||
           selected == ModernRootDestination::Multiplayer;
}
void choose() {
    if (g_tour_route_failed && !g_confirm_quit) return;
    if (native_tour_route_pending()) return;
    if (g_tour_panel == 1) {
        begin_native_tour_route(ur::product::ModernTourEntryIntent::Resume); return;
    }
    if (g_tour_panel == 2) { g_tour_panel = 3; return; }
    if (g_tour_panel == 3) {
        begin_native_tour_route(ur::product::ModernTourEntryIntent::Restart); return;
    }
    if (g_tour_panel == 6) {
        begin_native_tour_route(ur::product::ModernTourEntryIntent::NextEvent); return;
    }
    if (g_stock_target != -1 ||
        ur::product::quick_practice_launch_owns_player_input(g_practice_launch))
        return;
    if (g_options.open) {
        native_options_activate();
        log_options("options_activated");
        return;
    }
    if (g_practice_picker.visible) {
        if (!named_profile_still_playable()) {
            // The stale-profile notice belongs to the root, not the child
            // picker. Leave the picker without acquiring a scratch session
            // or starting a different course under the invalid authority.
            g_practice_picker = {};
            return;
        }
        const auto selected = ur::product::quick_practice_available_selection_apply(
            g_practice_picker,
            ur::product::QuickPracticeSelectionCommand::Confirm,
            native_practice_availability());
        if (selected.result != ur::product::QuickPracticeSelectionResult::Confirmed ||
            !selected.target.valid) {
            // Keep the shared availability normalization, but never launch a
            // different course on the same confirmation edge.
            g_practice_picker = selected.state;
            if (!g_practice_picker.visible)
                g_root_notice = "NO PRACTICE COURSES AVAILABLE";
            return;
        }
        if (!begin_practice_session()) {
            // The child picker covers the root notice. Return to the selected
            // Practice destination so the refusal is visible and retryable.
            g_practice_picker = selected.state;
            g_root_notice = "PRACTICE SAVE UNAVAILABLE";
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT practice_rejected=save_sandbox "
                "source_course_admitted=0\n");
            return;
        }
        g_practice_picker = selected.state;
        g_practice_target_track = selected.target.track_id;
        g_practice_input_gap = 0;
        g_practice_launch = ur::product::begin_quick_practice_launch(selected.target);
        {
            const auto* course = ur::product::quick_practice_course(
                selected.target.track_id);
            std::string name(course ? course->name : "");
            for (auto& ch : name)
                ch = static_cast<char>(std::toupper(static_cast<unsigned char>(ch)));
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT practice_requested=1 course=%d name=%s "
                "source_route=stock\n",
                static_cast<int>(selected.target.track_id), name.c_str());
        }
        return;
    }
    if (g_existing_switch_open) {
        if (g_existing_switch_saved || g_ever_entered_stock ||
            !named_profile_still_playable()) return;
        if (ur_baldosa_modern_select_existing_p1_next_boot(
                g_existing_switch_target.c_str())) {
            g_existing_switch_saved = true;
            g_existing_switch_failed = false;
            g_existing_switch_available = false;
            g_named_profile_stale = true;
            g_racer_name = "P1 SWITCH QUEUED - QUIT TO SAVE";
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT existing_p1_queued=1 "
                "activation=next_process\n");
        } else {
            g_existing_switch_failed = true;
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT existing_p1_queued=0 "
                "reason=verified_selector_rejected\n");
        }
        return;
    }
    if (g_second_racer_open) {
        if (g_second_racer_created || g_ever_entered_stock ||
            !named_profile_still_playable()) return;
        const auto& stock = ur::product::legacy_racer_presets();
        if (g_second_racer_preset >= stock.size()) return;
        if (ur_baldosa_modern_create_second_preset(
                static_cast<unsigned>(g_second_racer_preset))) {
            g_second_racer_created = true;
            g_second_racer_failed = false;
            g_can_add_second_racer = false;
            g_named_profile_stale = true;
            g_racer_name = "SECOND RACER SAVED - RESTART";
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT second_racer_created=1 "
                "activation=next_process\n");
        } else {
            g_second_racer_failed = true;
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT second_racer_created=0 "
                "reason=canonical_create_rejected\n");
        }
        return;
    }
    if (g_first_racer_open) {
        if (g_first_racer_created) return;
        const auto& presets = ur::product::legacy_racer_presets();
        if (g_first_racer_preset >= presets.size()) return;
        if (ur_baldosa_modern_create_first_preset(
                static_cast<unsigned>(g_first_racer_preset))) {
            g_first_racer_created = true;
            g_first_racer_failed = false;
            // The source SRAM/guest is still anonymous until *next boot*.
            // Blocking the stock route prevents accidental unrecorded play
            // under a UI that now claims a named racer.
            g_named_profile_stale = true;
            g_racer_name = "RESTART TO USE NEW RACER";
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT first_racer_created=1 "
                "activation=next_process\n");
        } else {
            g_first_racer_failed = true;
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT first_racer_created=0 "
                "reason=canonical_create_rejected\n");
        }
        return;
    }
    if (g_unbound_two_player_warning_open) {
        // Separate explicit consent for a playable unrecorded session.
        g_unbound_two_player_warning_open = false;
        if (!named_profile_still_playable()) return;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT unbound_2p_consented=1\n");
        request_stock_route(2, g_vs_selected);
        return;
    }
    if (g_tournament_panel_open) {
        tournament_navigate(ur::product::LocalTournamentPanelNav::Confirm);
        return;
    }
    if (g_two_seat_join.open()) {
        join_confirm(0);
        return;
    }
    if (g_records_open) {
        g_records_open = false;
        std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT records_closed=1\n");
        return;
    }
    if (g_confirm_quit) {
        SDL_Event quit{};
        quit.type = SDL_QUIT;
        if (SDL_PushEvent(&quit) != 1)
            std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT quit_event_rejected\n");
        else
            std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT quit_confirmed=1 native_sdl_quit_queued=1\n");
        return;
    }
    const auto selected = ur::product::modern_root_menu_selected(g_menu);
    // Non-gameplay Records/Options remain usable while the real guest is
    // still playing the demo. Source menus must not be faked as D7 to start
    // a course; block Play/Practice/Multiplayer before profile admission.
    if (!original_stock_attract_source_ready() &&
        selected != ModernRootDestination::Records &&
        selected != ModernRootDestination::Options) {
        g_root_notice = g_ram[0x0313u] == 1u
            ? "DEMO: PRESS START / ENTER" : "ORIGINAL DEMO RUNNING";
        std::fprintf(stderr,
            "UR_MODERN_TITLE_STOCK_ATTRACT play_deferred=1 frame=%u source_menu=%02x source_race=%02x guest_writes=0\n",
            g_title_guest_frame, static_cast<unsigned>(g_ram[0x009fu]),
            static_cast<unsigned>(g_ram[0x0313u]));
        return;
    }
    const auto index = ur::product::modern_root_destination_index(selected);
    if (selected == ModernRootDestination::Practice) {
        if (!named_profile_still_playable()) return;
        const auto availability = native_practice_availability();
        g_practice_picker = ur::product::open_available_quick_practice_selection(
            0u, availability);
        if (g_practice_picker.visible)
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT practice_opened=1 available=%d "
                "course=%d source_menu_required=1\n",
                ur::product::quick_practice_available_count(availability),
                static_cast<int>(g_practice_picker.picker.track_id));
        else {
            g_root_notice = "NO PRACTICE COURSES AVAILABLE";
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT practice_unavailable=1 "
                "reason=no_unlocked_tours\n");
        }
        return;
    }
    if (selected == ModernRootDestination::Records) {
        open_records_archive();
        return;
    }
    if (selected == ModernRootDestination::Options) {
        // Settings never depend on a racer: a stale or absent profile must
        // not lock the player out of volume or display recovery.
        native_options_open();
        log_options("options_opened");
        return;
    }
    if ((kNativeRootAvailable & (1u << index)) == 0) {
        // Practice and Options still require original Modern route admission.
        // Never invent guest course selection or an alternate storage root.
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT route=%zu unavailable=1\n", index);
        return;
    }
    if (!named_profile_still_playable()) return;
    if (selected == ModernRootDestination::Multiplayer) {
        g_vs_selected = false;
        // No anonymous match binding: historical stock 2P remains playable
        // without manufacturing profile identities. A verified named P1
        // with at least two catalog entries must explicitly confirm both.
        const char* active = ur_baldosa_modern_profile_selected_id();
        if (active && *active) {
            // Reuse the boot-verified Modern user-root catalog, never CWD.
            const char* catalog_path =
                ur_baldosa_modern_profile_catalog_path();
            const auto roster = catalog_path
                ? ur::product::load_host_profile_catalog_file(catalog_path)
                : std::optional<std::vector<
                    ur::product::HostProfileCatalogEntry>>{};
            std::vector<ur::product::HostProfileCatalogEntry> ready;
            if (roster) {
                ready = *roster;
                // Never offer a roster-only or partially created P2 racer
                // whose typed state and raw SRAM cannot be verified. The
                // P1 active profile was separately verified at native boot.
                ready.erase(std::remove_if(ready.begin(), ready.end(),
                    [active](const auto& entry) {
                        return entry.profile_id != active &&
                            !ur_baldosa_modern_profile_can_join_opponent(
                                &entry);
                    }), ready.end());
            }
            if (!roster || !g_two_seat_join.begin(std::move(ready), active)) {
                // A fresh named install can still play an unbound stock 2P
                // session. It cannot acquire match-history identity until
                // two real distinct profiles are confirmed. Do not strand
                // multiplayer behind missing optional product metadata.
                std::fprintf(stderr,
                    "UR_BALDOSA_MODERN_ROOT join_unavailable=1 "
                    "stock_2p_without_record_identity=1\n");
                g_unbound_two_player_warning_open = true;
                std::fprintf(stderr,
                    "UR_BALDOSA_MODERN_ROOT unbound_2p_warning_open=1\n");
                return;
            }
            reset_tournament_panel();
            g_p2_join_edges.reset();
            g_join_p1_by_keyboard = false;
            g_join_p2_source = -1;
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT join_opened=1 players=2\n");
            return;
        }
    }
    if (selected == ModernRootDestination::Multiplayer) {
        // Anonymous P1 needs the same explicit unrecorded-play consent.
        g_unbound_two_player_warning_open = true;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT unbound_2p_warning_open=1\n");
        return;
    }
    // A valid continuation is an explicit player decision, never a
    // hidden shortcut or an automatic destructive stock rider confirmation.
    if (selected == ModernRootDestination::Play) {
        ur::title::TourProgress continuation;
        const int admission = ur_baldosa_modern_profile_frontend_tour(&continuation);
        if (admission < 0) {
            g_root_notice = "TOUR UNAVAILABLE - REOPEN GAME";
            std::fprintf(stderr, "UR_BALDOSA_NATIVE_TOUR play_admission_refused=1\n");
            return;
        }
        if (admission == 1) {
            g_tour_source = continuation;
            g_tour_panel = 1;
            std::fprintf(stderr, "UR_BALDOSA_NATIVE_TOUR play_actions_opened=1\n");
            return;
        }
    }
    request_stock_route(1);
}
void navigate(int delta) {
    if (g_tour_route_failed || native_tour_route_pending()) return;
    if (g_tour_panel == 1 || g_tour_panel == 2 || g_tour_panel == 6) {
        const bool next = native_tour_next_event_available();
        if (g_tour_panel == 1)
            g_tour_panel = next && delta < 0 ? 6 : 2;
        else if (g_tour_panel == 2)
            g_tour_panel = next && delta > 0 ? 6 : 1;
        else
            g_tour_panel = delta < 0 ? 2 : 1;
        return;
    }
    if (g_tour_panel) return;
    if (g_confirm_quit || g_stock_target != -1 ||
        ur::product::quick_practice_launch_owns_player_input(g_practice_launch) ||
        g_unbound_two_player_warning_open) return;
    if (g_options.open) {
        native_options_move(delta);
        if (g_options.selected == ur::product::BaldosaOptionsRow::Ghost &&
            g_options.ghost >= 0) g_ghost_options_visited = true;
        log_options("options_row");
        return;
    }
    if (g_practice_picker.visible) {
        const auto result = ur::product::quick_practice_available_selection_apply(
            g_practice_picker,
            delta > 0
                ? ur::product::QuickPracticeSelectionCommand::NextCourse
                : ur::product::QuickPracticeSelectionCommand::PreviousCourse,
            native_practice_availability());
        g_practice_picker = result.state;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT practice_course=%d\n",
            static_cast<int>(g_practice_picker.picker.track_id));
        return;
    }
    if (g_existing_switch_open) {
        if (g_existing_switch_saved || !named_profile_still_playable()) return;
        const auto choices = native_selectable_racers();
        if (choices.empty()) return;
        const auto current = std::find_if(choices.begin(), choices.end(),
            [](const auto& e) { return e.profile_id == g_existing_switch_target; });
        const auto count = static_cast<int>(choices.size());
        const int pos = current == choices.end() ? (delta > 0 ? -1 : 0)
            : static_cast<int>(current - choices.begin());
        set_native_switch_target(choices[
            static_cast<std::size_t>((pos + (delta > 0 ? 1 : -1) + count) % count)]);
        std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT existing_p1_highlighted=%s\n",
            g_existing_switch_target.c_str());
        return;
    }
    if (g_second_racer_open) {
        if (g_second_racer_created || !named_profile_still_playable()) return;
        // Refresh the existing catalog rather than cycling into identities
        // the locked create/recover path will necessarily reject.
        const char* catalog_path = ur_baldosa_modern_profile_catalog_path();
        const auto roster = catalog_path
            ? ur::product::load_host_profile_catalog_file(catalog_path)
            : std::optional<std::vector<ur::product::HostProfileCatalogEntry>>{};
        if (!roster) {
            g_second_racer_failed = true;
            return;
        }
        const auto next = ur::product::next_unlisted_legacy_racer_preset(
            *roster, g_second_racer_preset, delta);
        if (!next) {
            g_second_racer_failed = true;
            return;
        }
        g_second_racer_preset = *next;
        g_second_racer_failed = false;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT second_racer_preset=%zu\n",
            g_second_racer_preset);
        return;
    }
    if (g_first_racer_open) {
        if (g_first_racer_created) return;
        const auto count =
            static_cast<int>(ur::product::legacy_racer_presets().size());
        const int pos = static_cast<int>(g_first_racer_preset);
        g_first_racer_preset = static_cast<std::size_t>(
            (pos + (delta > 0 ? 1 : -1) + count) % count);
        g_first_racer_failed = false;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT first_racer_preset=%zu\n",
            g_first_racer_preset);
        return;
    }
    if (g_tournament_panel_open) {
        tournament_navigate(delta > 0 ? ur::product::LocalTournamentPanelNav::Down :
            ur::product::LocalTournamentPanelNav::Up);
        return;
    }
    if (g_two_seat_join.open()) {
        g_two_seat_join.move(0, delta);
        return;
    }
    if (g_records_open) {
        select_records_page(!g_records_two_player);
        return;
    }
    g_menu = ur::product::modern_root_menu_move(g_menu, delta);
    std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT selected=%zu\n",
        ur::product::modern_root_destination_index(
            ur::product::modern_root_menu_selected(g_menu)));
}
// RIGHT explicitly replays the exact displayed, compatible 1P record.
// A/B retain their established archive navigation semantics.
void adjust(int delta) {
    if (g_tour_panel || g_tour_route_failed) return;
    using namespace ur::product;
    if (g_tournament_panel_open) {
        tournament_navigate(delta > 0 ? LocalTournamentPanelNav::Right : LocalTournamentPanelNav::Left);
        return;
    }
    if (g_unbound_two_player_warning_open && g_stock_target == -1) {
        g_vs_selected = delta < 0;
        return;
    }
    if (g_two_seat_join.open() && g_stock_target == -1 && !g_two_seat_join.ready()) {
        // Preserve Right from Match -> Tournament and Left back to Match.
        // Left from Match selects VS; Right from VS returns to Match.
        const bool was_tournament = g_tournament_selected;
        const bool was_vs = g_vs_selected;
        g_tournament_selected = delta > 0 && !was_vs;
        g_vs_selected = delta < 0 && !was_tournament;
        if (g_tournament_selected && g_two_seat_join.confirmed(0) &&
            g_tournament_p1_source != -1 &&
            snesrecomp_desktop_product_seat_source(0) != g_tournament_p1_source) {
            stock_route_abort("join_authority_changed");
        }
        return;
    }
    if (g_records_open && !g_records_two_player && delta > 0) {
        // Explicit replay intent is read-only even if admission is refused.
        // Keep the boot career baseline on exit unless real career input
        // ownership was granted; autonomous title ticks are not career play.
        g_private_replay_requested = true;
        if (replay_selection_course() < 1) {
            std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT replay_refused=no_compatible_record\n");
            return;
        }
        if (g_private_replay.phase() != NativeReplayPhase::Idle) return;
        // Never arm a save-owning replay while the source is frozen.
        // Close Records, then wait for real completed MAIN observations.
        g_records_replay_pending = true;
        g_records_replay_requested_frame = g_title_guest_frame;
        g_records_open = false;
        g_root_notice = "PREPARING SOURCE REPLAY - B TO CANCEL";
        return;
    }
    if (g_practice_picker.visible && g_stock_target == -1 &&
        !ur::product::quick_practice_launch_owns_player_input(
            g_practice_launch)) {
        const auto result = ur::product::quick_practice_available_selection_apply(
            g_practice_picker,
            delta > 0 ? ur::product::QuickPracticeSelectionCommand::NextTour
                      : ur::product::QuickPracticeSelectionCommand::PreviousTour,
            native_practice_availability());
        g_practice_picker = result.state;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT practice_course=%d tour_step=%d\n",
            static_cast<int>(g_practice_picker.picker.track_id), delta);
        return;
    }
    if (!g_options.open || g_confirm_quit || g_stock_target != -1) return;
    native_options_adjust(delta);
    log_options("options_adjusted");
    if (native_keyboard_page()) {
        const unsigned page = g_options.controls_page - 7;
        const int player = static_cast<int>(page / 2) + 1;
        const int part = static_cast<int>(page % 2);
        std::fprintf(stderr, "UR_BALDOSA_OPTIONS_KEYS page=%u seat=%d first=%s last=%s\n",
            g_options.controls_page, player,
            native_keyboard_binding_row(player, part * 6).c_str(),
            native_keyboard_binding_row(player, part * 6 + 5).c_str());
    }
    if (g_options.controls_help && g_options.controls_page > 0 &&
        g_options.controls_page <= 6) {
        const unsigned page = g_options.controls_page - 1;
        const int seat = static_cast<int>(page / 3);
        const int part = static_cast<int>(page % 3);
        std::fprintf(stderr, "UR_BALDOSA_OPTIONS_PAD page=%u seat=%d first=%s:%s\n",
            g_options.controls_page, seat + 1, kNativePadNames[part * 6],
            native_pad_single_command(seat, part * 6));
        if (part == 0)
            std::fprintf(stderr, "UR_BALDOSA_OPTIONS_PAD_READ seat=%d south=%s back=%s\n",
                         seat + 1, native_pad_single_command(seat, kGamepadBtn_A),
                         native_pad_single_command(seat, kGamepadBtn_Back));
        if (part == 0)
            std::fprintf(stderr, "UR_BALDOSA_OPTIONS_PAD_VACANT_READ seat=%d south=%s l3=%s\n",
                         seat + 1, native_pad_single_command(seat, kGamepadBtn_A),
                         native_pad_single_command(seat, kGamepadBtn_L3));
    }
}
void start_pending_records_replay() {
    using namespace ur::product;
    if (!g_records_replay_pending || g_records_modal_paused) return;
    if (g_title_guest_frame - g_records_replay_requested_frame > 1800u) {
        g_records_replay_pending = false;
        g_root_notice = "SOURCE MENU NOT READY - RETRY RECORDS";
        return;
    }
    if (!replay_source_main_ready() || !original_stock_attract_source_ready())
        return;
    g_records_replay_pending = false;
    g_root_notice.clear();
        const int course = replay_selection_course();
        const char* profile = ur_baldosa_modern_profile_selected_id();
        // Eligibility may change during the source-menu wait. Records has
        // already closed, so refusal must leave feedback at the root.
        if (course < 1 || !profile || !*profile) {
            g_root_notice = "REPLAY SELECTION CHANGED - RETRY RECORDS";
            return;
        }
        if (!named_profile_still_playable()) return; // retains restart notice
        if (!original_stock_attract_source_ready()) {
            g_root_notice = "SOURCE MENU NOT READY - RETRY RECORDS";
            return;
        }
        if (g_private_replay.phase() != NativeReplayPhase::Idle) {
            g_root_notice = "REPLAY BUSY - RETRY RECORDS";
            return;
        }
        const auto target = quick_practice_target_for_track(
            static_cast<std::uint8_t>(course - 1));
        if (!target.valid || !g_private_replay.arm_profile_record(
            modern_user_data_root().u8string(), profile, g_replay_selection_owner,
            g_replay_selection->path, g_replay_selection->record,
            native_replay_target(course))) {
            g_root_notice = "REPLAY SELECTION CHANGED - RETRY RECORDS";
            return;
        }
        if (!begin_practice_session()) {
            cancel_private_replay("sandbox_rejected");
            g_root_notice = "REPLAY SANDBOX UNAVAILABLE";
            return;
        }
        g_private_replay_observer.reset();
        g_records_open = false;
        g_practice_target_track = course - 1;
        g_practice_input_gap = 0;
        g_practice_launch = begin_quick_practice_launch(target);
        std::fprintf(stderr, "UR_BALDOSA_PRIVATE_REPLAY armed=1 course=%d\n", course);
        return;

}

void back() {
    if (native_tour_route_pending()) {
        abort_native_tour_route("cancelled");
        return;
    }
    if (g_tour_route_failed) {
        g_confirm_quit = !g_confirm_quit;
        return;
    }
    if (g_tour_panel == 3) { g_tour_panel = 2; return; }
    if (g_tour_panel) {
        g_tour_panel = 0;
        g_tour_source.reset();
        return;
    }
    if (g_tournament_panel_open) {
        tournament_navigate(ur::product::LocalTournamentPanelNav::Back);
        return;
    }
    if (g_options.open) {
        native_options_close();
        log_options(g_options.open ? "options_help_closed"
                                   : "options_closed");
        return;
    }
    if (ur::product::quick_practice_launch_owns_player_input(g_practice_launch)) {
        practice_route_abort("cancelled");
        return;
    }
    if (g_practice_picker.visible) {
        g_practice_picker = {};
        std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT practice_closed=1\n");
        return;
    }
    if (g_existing_switch_open) {
        g_existing_switch_open = false;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT existing_p1_closed=1\n");
        return;
    }
    if (g_second_racer_open) {
        g_second_racer_open = false;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT second_racer_closed=1\n");
        return;
    }
    if (g_first_racer_open) {
        g_first_racer_open = false;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT first_racer_closed=1\n");
        return;
    }
    if (g_unbound_two_player_warning_open) {
        g_unbound_two_player_warning_open = false;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT unbound_2p_declined=1\n");
        return;
    }
    if (g_two_seat_join.open()) {
        // Both confirmations may already have queued original stock menu
        // inputs. B/ESC must cancel that source route as well as the child
        // panel, rather than silently launching an unbound guest match.
        if (g_stock_target != -1)
            stock_route_abort("cancelled");
        else {
            reset_tournament_panel();
            g_two_seat_join.cancel();
        }
        std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT join_closed=1\n");
        return;
    }
    if (g_records_open) {
        g_records_open = false;
        std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT records_closed=1\n");
        return;
    }
    if (g_stock_target != -1) {
        stock_route_abort("cancelled");
        return;
    }
    if (g_confirm_quit) g_confirm_quit = false;
    else g_confirm_quit = true;
}
}  // namespace

// Only genuine root-controlled 2P handoff with two distinct explicit pad
// confirmations may expose identities to the existing source-result binder.
// A stock 2P race entered anonymously remains playable but unbound.
extern "C" int ur_baldosa_modern_root_source_bound_2p_profiles(
    ur::product::HostProfileCatalogEntry* p1,
    ur::product::HostProfileCatalogEntry* p2) {
    if (!p1 || !p2 || g_visible || !g_stock_handed_off ||
        g_handed_off_players != 2u || g_handed_off_vs || !g_two_seat_join.ready())
        return 0;
    const auto* first = g_two_seat_join.participant(0);
    const auto* second = g_two_seat_join.participant(1);
    if (!first || !second) return 0;
    *p1 = *first;
    *p2 = *second;
    return 1;
}

// Called only by the real guest-frame observer, never by a terminal result.
ur::product::BaldosaTournamentCaptureBinding
ur_baldosa_modern_root_bind_tournament_attempt(int course_index) {
    if (!g_tournament_host.awaiting_capture()) return {};
    ur::product::HostProfileCatalogEntry p1{}, p2{};
    if (!ur_baldosa_modern_root_source_bound_2p_profiles(&p1, &p2) ||
        !confirmed_join_still_admissible()) {
        g_tournament_host.abandon_unsettled();
        return {std::nullopt, true};
    }
    auto token = g_tournament_host.bind(p1.profile_id, p2.profile_id, course_index);
    const bool refused = !token;
    return {std::move(token), refused};
}

extern "C" void ur_baldosa_modern_root_tournament_pair_published(
    const std::optional<std::string>* token, const std::string* path,
    bool capture_refused) {
    if (!token || !path || path->empty()) return;
    if (!*token) {
        // This exact ordinary Records pair was saved, but an armed fixture
        // had already been refused at source race entry (e.g. wrong course).
        // An ordinary unarmed race has no such refusal and keeps RECORD SAVED.
        if (capture_refused)
            g_tournament_save_feedback =
                ur::product::BaldosaNativeRunSaveFeedback::FixtureRejected;
        return;
    }
    // Explicit native smoke route only: the ordinary writer has returned
    // success, but the coordinator has not yet attempted the fixture claim.
    // The harness must terminate this disposable process externally.
    const char* mode = std::getenv("UR_BALDOSA_MODERN_ROOT_KEY_SMOKE");
    const char* variant = std::getenv("UR_BALDOSA_QA_TOURNAMENT_COLD_VARIANT");
    if (mode && std::strcmp(mode, "39") == 0 &&
            variant && std::strcmp(variant, "lease-cut-c14") == 0) {
        std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_C14 pair_published=1 receipt_not_started=1\n");
        std::fflush(stderr);
        SDL_Delay(60000);
        std::abort(); // Never proceed to receipt if the harness missed the cut.
    }
    const auto status = g_tournament_host.published(*token, *path);
    using Status = ur::product::LocalTournamentCoordinatorStatus;
    using Feedback = ur::product::BaldosaNativeRunSaveFeedback;
    g_tournament_save_feedback = status == Status::Committed
        ? Feedback::FixtureCredited : status == Status::StorageFailed
        ? Feedback::FixturePending : Feedback::FixtureRejected;
    std::fprintf(stderr, "UR_BALDOSA_NATIVE_TOURNAMENT receipt=%s\n",
        status == Status::Committed ? "committed" :
        status == Status::StorageFailed ? "pending" : "rejected");
}

extern "C" void ur_baldosa_modern_root_abandon_tournament_attempt(void) {
    g_tournament_host.abandon_unsettled();
}

extern "C" void ur_baldosa_modern_root_set_run_save_feedback(unsigned status) {
    using ur::product::BaldosaNativeRunSaveFeedback;
    g_run_save_feedback = status >= 1u && status <= 3u
        ? static_cast<BaldosaNativeRunSaveFeedback>(status)
        : BaldosaNativeRunSaveFeedback::None;
}

extern "C" void ur_baldosa_modern_root_set_racer_name(const char* name) {
    g_racer_name = name && *name ? name : "STOCK RACER - NO PROFILE";
}

extern "C" void ur_baldosa_modern_root_after_config(void) {
    if (!configured()) return;
    if (!restore_practice_session()) std::abort();
    cancel_private_replay("configuration");
    g_tournament_host.cancel();
    reset_tournament_panel();
    g_menu = ur::product::modern_root_menu_reset();
    // Existing scripted journeys start directly at root. Mode 24 is the
    // explicit title journey; ordinary Modern launches display the title.
    const char* fixture = std::getenv("UR_BALDOSA_MODERN_ROOT_KEY_SMOKE");
    const char* reduced = std::getenv("UR_REDUCED_MOTION");
    g_title = ur::product::modern_title_boot(
        !(fixture && *fixture && std::strcmp(fixture, "24") != 0 &&
        std::strcmp(fixture, "25") != 0 &&
        std::strcmp(fixture, "26") != 0 &&
        std::strcmp(fixture, "27") != 0 &&
        std::strcmp(fixture, "28") != 0 &&
        std::strcmp(fixture, "29") != 0 &&
        std::strcmp(fixture, "30") != 0 &&
        std::strcmp(fixture, "31") != 0 &&
        std::strcmp(fixture, "32") != 0 &&
        std::strcmp(fixture, "33") != 0 &&
        std::strcmp(fixture, "34") != 0 &&
        std::strcmp(fixture, "35") != 0 &&
        std::strcmp(fixture, "36") != 0 &&
        std::strcmp(fixture, "37") != 0 &&
        std::strcmp(fixture, "52") != 0 &&
        std::strcmp(fixture, "53") != 0 &&
        std::strcmp(fixture, "39") != 0 &&
        std::strcmp(fixture, "40") != 0 &&
        std::strcmp(fixture, "20") != 0 &&
        std::strcmp(fixture, "21") != 0 &&
        std::strcmp(fixture, "22") != 0 &&
        std::strcmp(fixture, "23") != 0),
        false); // resolved after loading saved Options below
    g_title_logged = false;
    g_title_painted_reported = false;
    g_title_intro_captured = false;
    g_title_root_captured = false;
    g_original_attract_seen_main = false;
    g_original_attract_visible = false;
    g_original_attract_woken = false;
    g_post_wake_keyboard_start_held = false;
    g_original_attract_main_recovered = false;
    g_original_attract_main_stable = 0;
    g_replay_source_main_stable = 0;
    g_records_modal_paused = false;
    g_options_modal_frozen = false;
    g_tournament_modal_frozen = false;
    g_records_replay_pending = false;
    g_records_script_ticks = 0;
    g_records_backdrop_width = 0;
    g_original_attract_p2_release_button = -1;
    g_original_attract_unknown_key_releases.clear();
    g_original_attract_unknown_pad_releases.clear();
    g_navigation_edges.reset();
    g_pad_direct_down.fill(false);
    g_pad_direct_owned.fill(false);
    g_pad_direct_source = -1;
    g_pad_capture_armed = false;
    reset_key_prompt();
    g_key_down.clear();
    g_key_owned.clear();
    g_p2_join_edges.reset();
    g_two_seat_join.cancel();
    g_practice_picker = {};
    g_practice_launch = {};
    g_confirm_quit = false;
    g_records_open = false;
    {
        // Restore saved Display/VSync before the window is created; a
        // missing file leaves the framework's own config.ini authoritative
        // and a damaged one is reported in OPTIONS without being forced.
        const auto user_root = modern_user_data_root();
        const std::string options_path = !user_root.empty()
            ? ur::product::baldosa_options_path(user_root).u8string()
            : std::string{};
        ur::product::baldosa_options_boot(
            g_options, options_path, options_host());
        g_options.motion_override = reduced && std::strcmp(reduced, "1") == 0 ? 1 :
            reduced && std::strcmp(reduced, "0") == 0 ? 0 : -1;
        g_title = ur::product::modern_title_boot(
            ur::product::modern_title_active(g_title),
            ur::product::modern_reduced_motion_preference(reduced, g_options.motion));
        log_options("options_boot");
    }
    g_unbound_two_player_warning_open = false;
    g_named_profile_stale = false;
    g_active_profile_rider.reset();
    g_first_racer_open = false;
    g_first_racer_created = false;
    g_first_racer_failed = false;
    g_first_racer_preset = 0;
    g_second_racer_open = false;
    g_second_racer_created = false;
    g_second_racer_failed = false;
    g_second_racer_preset = 1;
    g_existing_switch_open = false;
    g_existing_switch_saved = false;
    g_existing_switch_failed = false;
    g_existing_switch_target.clear();
    g_existing_switch_name.clear();
    g_existing_switch_preset = 1;
    g_existing_switch_available = false;
    g_ever_entered_stock = false;
    g_career_stock_handed_off = false;
    g_tour_panel = 0;
    g_tour_route = {};
    g_tour_source.reset();
    g_tour_route_snapshot.clear();
    g_tour_restart_committing = false;
    g_tour_route_failed = false;
    g_private_replay_requested = false;
    g_ghost_options_visited = false;
    g_join_owner_revoked = false;
    g_records_visited = false;
    g_can_add_second_racer = false;
    if (const char* selected = ur_baldosa_modern_profile_selected_id()) {
        const char* catalog = ur_baldosa_modern_profile_catalog_path();
        const auto entries = catalog
            ? ur::product::load_host_profile_catalog_file(catalog)
            : std::optional<std::vector<
                ur::product::HostProfileCatalogEntry>>{};
        if (entries) {
            const auto active_entry = std::find_if(
                entries->begin(), entries->end(),
                [selected](const auto& e) {
                    return e.profile_id == selected &&
                        ur::product::valid_racer_identity(e.identity);
                });
            const bool active_found = active_entry != entries->end();
            if (active_found) g_active_profile_rider = active_entry->identity.rider_index;
            g_can_add_second_racer = active_found &&
                std::any_of(ur::product::legacy_racer_presets().begin(),
                    ur::product::legacy_racer_presets().end(), [&](const auto& preset) {
                        const auto identity = ur::product::make_legacy_racer_identity(preset.rider_index);
                        return identity && std::none_of(entries->begin(), entries->end(),
                            [&](const auto& entry) { return entry.identity == *identity; });
                    });
            g_existing_switch_available = active_found &&
                std::any_of(entries->begin(), entries->end(), [](const auto& e) {
                    return ur_baldosa_modern_profile_can_join_opponent(&e);
                });
        }
    }
    g_run_save_feedback = ur::product::BaldosaNativeRunSaveFeedback::None;
    g_tournament_save_feedback = ur::product::BaldosaNativeRunSaveFeedback::None;
    g_visible = true;
    g_render_reported = false;
    g_paint_count = 0;
    g_stock_target = -1;
    g_stock_budget = 0;
    g_stock_handed_off = false;
    g_handed_off_players = 0;
    g_handed_off_vs = false;
    g_handed_off_saw_race = false;
    reset_handoff_invalid_menu();
    g_stock_main_reentry_stable = 0;
    g_reentry_smoke_queued = false;
    g_reentry_needs_paint = false;
    ur_baldosa_product_set_host_focus(1);
    std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT opened=1\n");
}

void confirm_modern_native_title() {
    g_title = ur::product::modern_title_confirm(g_title);
    // Reduced motion intentionally bypasses the 14-frame sweep. Publish
    // the SAME genuine transition witness and let the root capture on its
    // first draw, rather than silently losing the native entry receipt.
    if (!ur::product::modern_title_active(g_title) && !g_title_logged) {
        g_title_logged = true;
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_TITLE entered_root=1 frame=%u input_owned=1\n",
            g_title_guest_frame);
    }
}

void wake_original_stock_attract() {
    // The observed MAIN D7 that armed the previous cycle is no longer
    // authority to reveal an intermediate title 84 during rapid source
    // Start exit. A fresh original MAIN must occur before a new idle cycle.
    g_original_attract_seen_main = false;
    // A wake is host-only. Keep the original demo running underneath;
    // never forward, retype, rewind or modify the guest input/WRAM.
    g_original_attract_visible = false;
    g_original_attract_woken = true;
    g_visible = true;
    g_title = ur::product::modern_title_boot(true,
        ur::product::modern_reduced_motion_preference(
            std::getenv("UR_REDUCED_MOTION"), g_options.motion));
    g_title.age = 40; // restored settled title, not a second opening flourish
    g_title_logged = false;
    g_title_painted_reported = false;
    g_title_intro_captured = false;
    g_title_root_captured = false;
    g_render_reported = false;
    std::fprintf(stderr,
        "UR_MODERN_TITLE_STOCK_ATTRACT restored_title=1 frame=%u guest_writes=0\n",
        g_title_guest_frame);
}

// The staged main SDL loop calls this BEFORE keycode hotkeys and menu navigation.
extern "C" int ur_baldosa_product_keyboard_capture(int scancode, int pressed, int repeat) {
    return native_key_capture(scancode, pressed != 0, repeat != 0) ? 1 : 0;
}
extern "C" void ur_baldosa_product_keyboard_filter(std::uint8_t* keys, int count) {
    if (!SDL_GetKeyboardFocus()) {
        if (g_key_edit) {
            reset_key_prompt(false);
            g_key_status = "FOCUS LOST / EDIT CANCELLED";
        }
        g_key_down.clear();
        // SDL may not deliver a physical release after losing keyboard focus.
        // Keep ownership only for keys still reported down in the copied poll.
        for (auto it = g_key_owned.begin(); it != g_key_owned.end();) {
            const int code = *it;
            if (code <= 0 || code >= count || !keys[code]) it = g_key_owned.erase(it);
            else ++it;
        }
    } else if (g_key_edit && !native_key_editor_active()) {
        reset_key_prompt();
    }
    for (const int code : g_key_owned)
        if (code > 0 && code < count) keys[code] = 0;
}
extern "C" int ur_baldosa_modern_root_key(int key, int pressed) {
    // A keyboard Return that actually started the guest demo must also
    // release its guest Start bit, even if Modern focus changes meanwhile.
    // The first Return that merely woke the demo never sets this latch.
    if (key == SDLK_RETURN && !pressed && g_post_wake_keyboard_start_held) {
        ur_baldosa_product_attract_p1_start_event(0);
        g_post_wake_keyboard_start_held = false;
    }
    // Unknown keys that woke the original demo remain host-owned until
    // release, even though the wake has already restored the Modern title.
    if (g_original_attract_unknown_key_releases.count(key)) {
        if (!pressed) g_original_attract_unknown_key_releases.erase(key);
        return 1;
    }
    // The authentic demo's first keyboard wake is always consumed. Unknown
    // keyboard keys also restore the title, never reach the hidden guest.
    if (g_original_attract_visible) {
        const bool known = key == SDLK_UP || key == SDLK_DOWN ||
            key == SDLK_RETURN || key == SDLK_ESCAPE || key == SDLK_x ||
            key == SDLK_LEFT || key == SDLK_RIGHT;
        if (!known) {
            if (pressed) {
                g_original_attract_unknown_key_releases.insert(key);
                wake_original_stock_attract();
            }
            return 1;
        }
    }
    int action = 0;
    std::size_t physical = 0;
    switch (key) {
    case SDLK_UP: physical = 0; action = -1; break;
    case SDLK_DOWN: physical = 1; action = 1; break;
    case SDLK_RETURN: physical = 2; action = 2; break;
    case SDLK_ESCAPE: physical = 3; action = 3; break;
    case SDLK_x: physical = 4; action = 4; break;
    case SDLK_LEFT: physical = 5; action = 5; break;
    case SDLK_RIGHT: physical = 6; action = 6; break;
    default: return 0;
    }
    // Continue tracking release after a stock-game handoff. An Escape held
    // while the stock guest returned to main must not reopen the host root
    // on SDL key-repeat; a new physical press is required.
    const bool first_press =
        g_navigation_edges.keyboard(physical, pressed != 0);
    if (key == SDLK_x && g_practice_repeat_key_owned) {
        if (!pressed) g_practice_repeat_key_owned = false;
        return 1;
    }
    if (key == SDLK_x && first_press && practice_repeat_ready()) {
        g_practice_repeat_key_owned = true;
        repeat_practice_result();
        return 1;
    }
    if (g_original_attract_visible) {
        if (first_press) wake_original_stock_attract();
        return 1; // retain physical latch across the wake
    }
    if (!g_visible)
        return key == SDLK_ESCAPE && first_press &&
               reopen_on_observed_stock_main() ? 1 : 0;
    if (g_original_attract_woken && g_visible &&
        (ur::product::modern_title_active(g_title) ||
         original_attract_root_gameplay_exit_available()) &&
        key == SDLK_RETURN && first_press &&
        !g_post_wake_keyboard_start_held &&
        g_ram[0x0313u] == 1u && g_stock_target == -1) {
        // A new keyboard Return, distinct from the consumed wake edge,
        // is the keyboard's genuine P1 Start. Never retype the first wake
        // or confirm Modern while the original guest demo is still active.
        g_post_wake_keyboard_start_held = true;
        ur_baldosa_product_attract_p1_start_event(1);
        std::fprintf(stderr,
            "UR_MODERN_TITLE_STOCK_ATTRACT post_wake_keyboard_start_to_demo=1 frame=%u host_confirm=0\n",
            g_title_guest_frame);
        return 1;
    }
    if (!first_press) return 1;
    if (ur::product::modern_title_active(g_title)) {
        if (action == 2) confirm_modern_native_title();
        return 1;
    }
    if (g_records_replay_pending) {
        if (action == 3) {
            g_records_replay_pending = false;
            g_root_notice.clear();
        }
        return 1;
    }
    g_root_notice.clear();
    const bool p1_was_confirmed =
        g_two_seat_join.open() && g_two_seat_join.confirmed(0);
    if (action == 2) {
        g_tournament_keyboard_confirm = true;
        choose();
        g_tournament_keyboard_confirm = false;
    }
    else if (action == 3) back();
    else if (action == 4) open_stock_racer_setup();
    else if (action == 5) adjust(-1);
    else if (action == 6) adjust(1);
    else navigate(action);
    if (action == 2 && !p1_was_confirmed && g_two_seat_join.open() &&
        g_two_seat_join.confirmed(0))
        g_join_p1_by_keyboard = true;
    return 1;
}

extern "C" int ur_baldosa_modern_root_gamepad(
    int player, int button, int pressed) {
    if (g_named_vs_back_armed && button == kGamepadBtn_B)
        std::fprintf(stderr,
            "UR_BALDOSA_VS_BACK_TRACE callback seat=%d pressed=%d visible=%u\n",
            player + 1, pressed, unsigned(g_visible));
    if (g_original_attract_visible && player == 1) {
        // The P2 physical wake is consumed; retain its exact button until
        // release so the next event cannot leak into original demo guest.
        if (pressed) {
            g_original_attract_p2_release_button = button;
            wake_original_stock_attract();
        }
        return 1;
    }
    if (player == 1 && button == g_original_attract_p2_release_button) {
        if (!pressed) g_original_attract_p2_release_button = -1;
        return 1;
    }
    // While the Modern title/root is visible, unjoined P2 cannot send
    // unrelated buttons into the hidden stock demo, even after a P2 wake.
    // Diagnostic-only receipt of the SDL virtual seat-2 callback, distinct
    // from successful event submission and the read-only guest word.
    if (player == 1 && button == kGamepadBtn_B && g_visible &&
        !g_two_seat_join.open() &&
        std::getenv("UR_BALDOSA_PRODUCT_INPUT_ISOLATION_DIAGNOSTICS")) {
        std::fprintf(stderr,
            "UR_MODERN_TITLE_STOCK_ATTRACT p2_sdl_callback_received=1 pressed=%d seat2_source=%d\n",
            pressed != 0, snesrecomp_desktop_product_seat_source(1));
    }
    if (player == 1 && g_visible && !g_two_seat_join.open())
        return 1;
    if (player == 1 && g_visible && g_two_seat_join.open()) {
        int action = 0;
        std::size_t physical = 0;
        switch (button) {
        case kGamepadBtn_DpadUp: physical = 0; action = -1; break;
        case kGamepadBtn_DpadDown: physical = 1; action = 1; break;
        case kGamepadBtn_A: physical = 2; action = 2; break;
        case kGamepadBtn_Start: physical = 3; action = 2; break;
        case kGamepadBtn_B: physical = 4; action = 3; break;
        default: return 1; // host-owned join; no hidden guest P2 input
        }
        const bool edge = g_p2_join_edges.p1_gamepad(physical, pressed != 0);
        if (!edge) return 1;
        if (g_stock_target != -1 || g_tournament_panel_open) return 1;
        if (action == 2) join_confirm(1);
        else if (action == 3) g_two_seat_join.clear(1);
        else g_two_seat_join.move(1, action);
        return 1;
    }
    // During stock gameplay P2 remains P2. If P1 has disconnected and the
    // guest has genuinely returned to the stock main menu, however, P2 must
    // be able to reopen Modern without a keyboard or a replacement P1 pad.
    // Track the physical B edge even while the stock guest owns the display:
    // holding B through the race/menu transition must not reopen on repeat.
    // The shared reentry authority still checks the observed stock surface,
    // source handoff and practice restoration before any focus transition.
    if (player == 1 && !g_visible && button == kGamepadBtn_B) {
        const bool fresh_press =
            g_p2_join_edges.p1_gamepad(4, pressed != 0);
        if (!fresh_press ||
            snesrecomp_desktop_product_seat_source(0) != -1 ||
            snesrecomp_desktop_product_seat_source(1) == -1) return 0;
        return reopen_on_observed_stock_main() ? 1 : 0;
    }
    if (player != 0) return 0;
    // Release the original physical Start even after its wake returned focus
    // to Modern. Never substitute A, Return, P2 or scripted stock-menu input.
    if (button == kGamepadBtn_Start && !pressed)
        ur_baldosa_product_attract_p1_start_event(0);
    // A P1 button unsupported by the root can still wake the original demo.
    // Consume its later release, but not unrelated buttons on the title.
    if (g_original_attract_unknown_pad_releases.count(button)) {
        if (!pressed) g_original_attract_unknown_pad_releases.erase(button);
        return 1;
    }
    // Direct picks own their release even after Options closes. A button
    // already held by another surface cannot become a new editor selection.
    if (native_pad_direct_edge(button, pressed != 0,
            g_visible || (g_pause_options_open && snesrecomp_desktop_product_is_paused())))
        return 1;
    // Keyboard + one pad: the keyboard has confirmed P1 and seat 2 has no
    // pad, so the seat-0 pad's Confirm is a P2 join. The pad moves seats
    // (its held bits are released by the host) and this press is consumed;
    // from now on its input arrives as player 1.
    if (pressed && g_visible && g_two_seat_join.open() && g_stock_target == -1 &&
        g_join_p1_by_keyboard && g_two_seat_join.confirmed(0) &&
        !g_two_seat_join.confirmed(1) &&
        (button == kGamepadBtn_A || button == kGamepadBtn_Start) &&
        snesrecomp_desktop_product_seat_source(1) == -1 &&
        snesrecomp_desktop_product_seat_source(0) != -1 &&
        snesrecomp_desktop_product_seat_move(0, 1)) {
        g_p2_join_edges.reset();
        g_join_moved_source = snesrecomp_desktop_product_seat_source(1);
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT join_pad_moved from=1 to=2\n");
        return 1;
    }
    int action = 0;
    std::size_t physical = 0;
    switch (button) {
    case kGamepadBtn_DpadUp: physical = 0; action = -1; break;
    case kGamepadBtn_DpadDown: physical = 1; action = 1; break;
    case kGamepadBtn_A: physical = 2; action = 2; break;
    case kGamepadBtn_Start: physical = 3; action = 2; break;
    case kGamepadBtn_B: physical = 4; action = 3; break;
    case kGamepadBtn_X: physical = 5; action = 4; break;
    case kGamepadBtn_DpadLeft: physical = 6; action = 5; break;
    case kGamepadBtn_DpadRight: physical = 7; action = 6; break;
    default:
        if (g_original_attract_visible) {
            if (pressed) {
                g_original_attract_unknown_pad_releases.insert(button);
                wake_original_stock_attract();
            }
            return 1;
        }
        return 0;
    }
    // A and Start keep separate physical latches while sharing Confirm.
    // P2 never owns this root. These latches do not alter the guest word.
    const bool first_press =
        g_navigation_edges.p1_gamepad(physical, pressed != 0);
    if (button == kGamepadBtn_X) {
        const auto source = snesrecomp_desktop_product_seat_source(0);
        if (g_practice_repeat_pad_owner != -1 && source != g_practice_repeat_pad_owner)
            g_practice_repeat_pad_owner = -1;
        if (g_practice_repeat_pad_owner != -1) {
            if (!pressed) g_practice_repeat_pad_owner = -1;
            return 1;
        }
        if (first_press && source >= 0 && practice_repeat_ready()) {
            g_practice_repeat_pad_owner = source;
            repeat_practice_result();
            return 1;
        }
    }
    if (g_original_attract_visible) {
        if (first_press) {
            const bool genuine_p1_start_in_demo =
                button == kGamepadBtn_Start && g_ram[0x0313u] == 1u;
            wake_original_stock_attract();
            // Only an actual P1 Start-down during the real guest demo gets
            // transported to that demo; its matching up terminates the input.
            // The host still consumes this wake edge and blocks Play until
            // the unchanged 60-source-frame MAIN D7 admission.
            if (genuine_p1_start_in_demo) {
                ur_baldosa_product_attract_p1_start_event(1);
                std::fprintf(stderr,
                    "UR_MODERN_TITLE_STOCK_ATTRACT p1_real_start_to_demo=1 frame=%u race=01 host_confirm=0\n",
                    g_title_guest_frame);
            }
        }
        return 1; // repeated/held physical down never launches Play
    }
    if (g_visible && g_original_attract_woken &&
        (ur::product::modern_title_active(g_title) ||
         original_attract_root_gameplay_exit_available()) &&
        button == kGamepadBtn_Start && first_press &&
        g_ram[0x0313u] == 1u && g_stock_target == -1) {
        // A/B/keyboard wake remains host-only. A *new, real P1 Start*
        // press can subsequently exit the still-running original demo,
        // without silently retyping the first wake as guest Start.
        // Its matching release clears the mapped held bit above.
        ur_baldosa_product_attract_p1_start_event(1);
        std::fprintf(stderr,
            "UR_MODERN_TITLE_STOCK_ATTRACT post_wake_real_start_to_demo=1 frame=%u race=01 host_confirm=0\n",
            g_title_guest_frame);
        return 1;
    }
    if (!g_visible) {
        const bool reopened = button == kGamepadBtn_B && first_press &&
            reopen_on_observed_stock_main();
        // Mode 55 needs evidence from the actual dispatched P1 edge, not
        // merely from successfully setting a virtual joystick button.
        if (g_named_vs_back_armed && button == kGamepadBtn_B && !reopened &&
            g_handed_off_vs && g_ram[0x0313u] == 1u) {
            if (first_press) {
                g_named_vs_back_down_seen = true;
                std::fprintf(stderr, "UR_BALDOSA_NAMED_VS live_back_dispatched=1 reopened=0\n");
            } else if (!pressed && g_named_vs_back_down_seen) {
                g_named_vs_back_up_seen = true;
                std::fprintf(stderr, "UR_BALDOSA_NAMED_VS live_back_released=1\n");
            }
        }
        return reopened ? 1 : 0;
    }
    if (!first_press) return 1;
    if (ur::product::modern_title_active(g_title)) {
        if (action == 2)
            confirm_modern_native_title();
        return 1;
    }
    if (g_records_replay_pending) {
        if (action == 3) {
            g_records_replay_pending = false;
            g_root_notice.clear();
        }
        return 1;
    }
    g_root_notice.clear();
    if (action == 2) choose();
    else if (action == 3) back();
    else if (action == 4) open_stock_racer_setup();
    else if (action == 5) adjust(-1);
    else if (action == 6) adjust(1);
    else navigate(action);
    return 1;
}

extern "C" int ur_baldosa_modern_root_window_base_width(int) {
    // The native host initializes its SDL window before its first present.
    // The default Modern window is 16:9 in display pixels (428x240 base),
    // while Authentic continues using the untouched 4:3 stock 320x240.
    // Resizing to a 4:3 drawable selects a native 256-width title below.
    return configured() ? 428 : 320;
}

// The same native scene policy and world-shadow materializer used by the
// bounded widescreen experiments. Observe completed guest frames even when
// the renderer skips a draw or the root is driving a stock launch route.
static ur::product::HostWidescreenSceneState g_world_scene{};
static bool g_world_wide_prepared = false;
static bool g_qa_wide_2p_margin_seen = false;

extern "C" int ur_baldosa_qa_wide_pause_ready(void) {
    return g_qa_wide_2p_margin_seen && g_world_wide_prepared &&
        g_world_scene.race_mode == static_cast<decltype(g_world_scene.race_mode)>(2) &&
        g_ram[0x0313] == 1 && g_ram[0x0e1f] != 0;
}
static ur::product::HostSceneComposition sample_world_scene() {
    using namespace ur::product;
    if (!configured()) {
        reset_widescreen_scene_state(&g_world_scene);
        return HostSceneComposition::FixedCenter;
    }
    const auto menu = qualified_stock_frontend_menu(
        g_ram[0x009f], g_ram[0x0053], g_ram[0x0054]);
    if (g_ram[0x0313] != 1 && menu == 0xd7)
        reset_widescreen_scene_state(&g_world_scene);
    return observe_widescreen_scene(&g_world_scene, g_ram[0x0313], menu);
}

extern "C" void ur_baldosa_modern_root_prepare_frame(
    int drawable_width, int drawable_height,
    int* logical_width, int* logical_height) {
    using namespace ur::product;
    g_world_wide_prepared = false;
    const auto scene = sample_world_scene();
    const bool try_wide = logical_width && logical_height &&
        !g_visible && g_stock_handed_off &&
        scene == HostSceneComposition::WorldExpand &&
        baldosa_options_widescreen(g_options) == HostWidescreenMode::Authentic16x9;
    // Never expose uncalibrated/stale margins, even on a transient mismatch.
    ur_ws_margins_prepare_frame(try_wide ? 1 : 0, try_wide ? 48 : 0);
    if (!logical_width || !logical_height || !configured()) return;
    if (g_visible) {
        *logical_width = modern_title_logical_width(
            drawable_width, drawable_height, true);
        *logical_height = 224;
    } else {
        g_world_wide_prepared = try_wide && ur_ws_margins_frame_ready();
        *logical_width = g_world_wide_prepared ? 342 : 256;
        *logical_height = 224;
    }
}

extern "C" int ur_baldosa_modern_world_viewport(
    int iw, int ih, int dw, int dh, int* x, int* y, int* w, int* h) {
    // A frozen gameplay raster retains its last prepared geometry. No
    // calibration or guest read occurs inside the viewport/frozen draw.
    // The pinned frozen presenter doubles the last live source in both
    // axes. Keep the same calibrated output for a 684x448 frozen world.
    if (!g_world_wide_prepared ||
        !((iw == 342 && ih == 224) || (iw == 684 && ih == 448)) ||
        !x || !y || !w || !h) return 0;
    const auto plan = ur::product::resolve_16x9_output_composition(
        ur::product::HostGraphicsRepresentation::Original,
        ur::product::HostSceneComposition::WorldExpand);
    const auto vp = ur::product::resolve_output_viewport(plan, dw, dh);
    if (vp.width <= 0 || vp.height <= 0) return 0;
    *x = vp.x; *y = vp.y; *w = vp.width; *h = vp.height;
    if (std::getenv("UR_BALDOSA_QA_WIDE_PAUSE")) {
        static bool reported[2]{};
        const unsigned frozen = iw == 684 ? 1u : 0u;
        if (!reported[frozen]) {
            reported[frozen] = true;
            std::fprintf(stderr,
                "UR_BALDOSA_WIDE_PAUSE_VIEWPORT source=%dx%d drawable=%dx%d rect=%d,%d,%d,%d\n",
                iw, ih, dw, dh, *x, *y, *w, *h);
        }
    }
    return 1;
}

// Diagnostic source-raster capture, never a claim about the physical SDL
// drawable. QA must separately bind this PAM and the route to exact executable
// identity and inspect real 16:9 presented pixels. Opt-in and write-once.
void capture_modern_title_native_frame(
    const std::uint8_t* source, std::size_t pitch, int width, int height,
    const char* stage, bool replay_result = false) {
#if defined(_WIN32)
    const wchar_t* directory = _wgetenv(replay_result
        ? L"UR_BALDOSA_PRIVATE_REPLAY_CAPTURE_DIR"
        : L"UR_BALDOSA_MODERN_TITLE_CAPTURE_DIR");
#else
    const char* directory = std::getenv(replay_result
        ? "UR_BALDOSA_PRIVATE_REPLAY_CAPTURE_DIR"
        : "UR_BALDOSA_MODERN_TITLE_CAPTURE_DIR");
#endif
    if (!directory || !*directory || !source || width < 256 || height != 224 ||
        pitch < static_cast<std::size_t>(width) * 4) return;
    const std::filesystem::path file =
        std::filesystem::path(directory) /
        (std::string("modern-native-") + stage + "-" +
         std::to_string(width) + "x224.pam");
#if defined(_WIN32)
    std::FILE* out = _wfopen(file.c_str(), L"wb");
#else
    std::FILE* out = std::fopen(file.c_str(), "wb");
#endif
    if (!out) {
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_TITLE capture_error stage=%s open_failed=1\n",
            stage);
        return;
    }
    const std::string header =
        "P7\nWIDTH " + std::to_string(width) +
        "\nHEIGHT 224\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n";
    bool written = std::fwrite(header.data(), 1, header.size(), out) ==
                   header.size();
    std::uint64_t hash = 1469598103934665603ull;
    for (int y = 0; y < height && written; ++y) {
        const auto* line = source + static_cast<std::size_t>(y) * pitch;
        for (int x = 0; x < width; ++x) {
            std::uint32_t argb{};
            std::memcpy(&argb, line + static_cast<std::size_t>(x) * 4, 4);
            const std::uint8_t rgba[4] = {
                static_cast<std::uint8_t>(argb >> 16),
                static_cast<std::uint8_t>(argb >> 8),
                static_cast<std::uint8_t>(argb),
                static_cast<std::uint8_t>(argb >> 24)};
            for (std::uint8_t c : rgba) {
                hash ^= c;
                hash *= 1099511628211ull;
            }
            if (std::fwrite(rgba, 1, sizeof(rgba), out) != sizeof(rgba)) {
                written = false;
                break;
            }
        }
    }
    if (std::fclose(out) != 0) written = false;
    if (!written) {
        std::error_code remove_error;
        std::filesystem::remove(file, remove_error);
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_TITLE capture_error stage=%s write_failed=1\n",
            stage);
        return;
    }
    // Native APIs may use UTF-16; keep receipts as UTF-8 on every host.
    const std::string receipt_path_utf8 = file.u8string();
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_TITLE native_capture=1 stage=%s guest_frame=%u "
        "raster=%dx%d rgba_fnv1a64=%016llx path=%s\n",
        stage, g_title_guest_frame, width, height,
        static_cast<unsigned long long>(hash), receipt_path_utf8.c_str());
}

extern "C" int ur_baldosa_source_ghost_draw(std::uint8_t*, std::size_t, const std::uint8_t*, int, int);

extern "C" int ur_baldosa_modern_root_draw_frame(
    std::uint8_t* dst, std::size_t pitch, const std::uint8_t* field,
    int width, int height, double) {
    // Opt-in evidence from the actual ordinary-host draw callback, not
    // just the requested logical width or a settings-file read.
    if (!g_visible && g_stock_handed_off && g_ram[0x0313] == 1 &&
        dst && field && height == 224 &&
        (width == 256 || width == 342) &&
        pitch >= static_cast<std::size_t>(width) * 4 &&
        std::getenv("UR_BALDOSA_QA_WIDE_DRAW")) {
        static bool seen[4][2][2] = {};
        const unsigned mode = static_cast<unsigned>(g_world_scene.race_mode);
        const unsigned wide = width == 342 ? 1u : 0u;
        const unsigned prepared = g_world_wide_prepared ? 1u : 0u;
        if (mode < 4 && !seen[mode][wide][prepared]) {
            seen[mode][wide][prepared] = true;
            std::fprintf(stderr,
                "UR_BALDOSA_WIDE_DRAW mode=%u raster=%dx%d prepared=%u\n",
                mode, width, height, prepared);
        }
        // Inspect the actual contiguous expanded PPU field before any host
        // overlay. Count horizontal RGB transitions inside the two 43-pixel
        // margins (not the centre seam or alpha). A flat matte or horizontally
        // replicated edge cannot satisfy this witness. This is a structural
        // check, not a claim of source pixel parity or final SDL output.
        static bool margin_seen[4] = {};
        if (wide && prepared && mode >= 1 && mode < 4 && !margin_seen[mode]) {
            unsigned changes[2][2] = {};
            for (int y = 0; y < height; ++y) {
                const auto* row = field + static_cast<std::size_t>(y) * width * 4;
                for (unsigned side = 0; side < 2; ++side) {
                    const int first = side == 0 ? 0 : width - 43;
                    std::uint32_t previous{};
                    std::memcpy(&previous, row + first * 4, 4);
                    for (int x = first + 1; x < first + 43; ++x) {
                        std::uint32_t current{};
                        std::memcpy(&current, row + x * 4, 4);
                        if ((current ^ previous) & 0x00ffffffu)
                            ++changes[y >= height / 2 ? 1 : 0][side];
                        previous = current;
                    }
                }
            }
            const bool both_sides =
                (changes[0][0] || changes[1][0]) &&
                (changes[0][1] || changes[1][1]);
            const bool both_bands = changes[0][0] && changes[0][1] &&
                changes[1][0] && changes[1][1];
            if (both_sides && (mode == 1 || both_bands)) {
                margin_seen[mode] = true;
                if (mode == 2) g_qa_wide_2p_margin_seen = true;
                std::fprintf(stderr,
                    "UR_BALDOSA_WIDE_MARGIN_RGB mode=%u top_left=%u top_right=%u "
                    "bottom_left=%u bottom_right=%u\n",
                    mode, changes[0][0], changes[0][1], changes[1][0], changes[1][1]);
            }
        }
    }
    if (g_visible) {
        join_watch_seat_owners();
        if (g_tournament_panel_open && (!g_two_seat_join.ready() ||
            (g_tournament_p1_source != -1 && snesrecomp_desktop_product_seat_source(0) != g_tournament_p1_source)))
            stock_route_abort("join_authority_changed");
        join_return_moved_pad();
        promote_lone_seat2_pad();
    }
    const bool repeat_ready = practice_repeat_ready();
    const auto save_feedback = ur::product::baldosa_native_result_feedback(
        g_run_save_feedback, g_tournament_save_feedback, g_handed_off_players,
        g_replay_result_feedback, g_practice_session_active);
    if (!g_visible && !repeat_ready &&
        save_feedback == ur::product::BaldosaNativeRunSaveFeedback::None) {
        g_last_native_destination_stage.clear();
        return ur_baldosa_source_ghost_draw(dst, pitch, field, width, height);
    }
    // The host paints only the prepared 256/342 source; gameplay guest stays native.
    if (!dst || !field || (width != 256 && width != 342) || height != 224 ||
        pitch < static_cast<std::size_t>(width) * 4 ||
        pitch % 4 != 0) return 0;
    // Preserve the clean source raster, never a previous Records overlay.
    if (g_visible && !g_records_modal_paused) {
        std::memcpy(g_records_backdrop.data(), field,
                    static_cast<std::size_t>(width) * height * 4);
        g_records_backdrop_width = width;
    }
    for (int y = 0; y < height; ++y)
        std::memcpy(dst + static_cast<std::size_t>(y) * pitch,
                    field + static_cast<std::size_t>(y) * width * 4,
                    static_cast<std::size_t>(width) * 4);
    const ModernRootOverlayPainter painter{
        &snes_ovl_fill_rect, &snes_ovl_stroke_rect, &snes_ovl_draw_text};
    if (!g_visible) {
        g_last_native_destination_stage.clear();
        g_native_menu_motion = {};
        g_native_menu_motion_root_presents = 0;
        if (repeat_ready) {
            const auto& pal = ur::product::kModernStockMenuPalette;
            auto* pixels = reinterpret_cast<std::uint32_t*>(dst);
            const int stride = static_cast<int>(pitch / 4);
            const int x = (width - 192) / 2;
            painter.fill_rect(pixels, stride, height, x, 193, 192, 21, pal.background);
            painter.stroke_rect(pixels, stride, height, x, 193, 192, 21, pal.title_yellow);
            painter.draw_text(pixels, stride, height, x + 13, 199,
                              "X  REPEAT PRACTICE", pal.title_yellow, 1);
            return 1;
        }
        const bool drawn = ur::product::render_baldosa_native_run_save_feedback(
            painter, reinterpret_cast<std::uint32_t*>(dst),
            static_cast<int>(pitch / 4), height, save_feedback, width);
        using Feedback = ur::product::BaldosaNativeRunSaveFeedback;
        if (drawn && !g_replay_stopped_raster_captured &&
            save_feedback == Feedback::ReplayStopped) {
            g_replay_stopped_raster_captured = true;
            capture_modern_title_native_frame(dst, pitch, width, height,
                "replay-stopped", true);
        }
        if (drawn && !g_replay_result_raster_captured &&
            (save_feedback == Feedback::ReplayComplete ||
             save_feedback == Feedback::ReplayMismatch)) {
            g_replay_result_raster_captured = true;
            capture_modern_title_native_frame(dst, pitch, width, height,
                save_feedback == Feedback::ReplayComplete
                    ? "replay-complete" : "replay-mismatch", true);
        }
        return drawn ? 1 : 0;
    }
    if (ur::product::modern_title_active(g_title)) {
        const bool drawn = ur::product::render_modern_title(
            painter, reinterpret_cast<std::uint32_t*>(dst),
            static_cast<int>(pitch / 4), height, width, g_title);
        if (drawn) {
            ++g_paint_count;
            if (!g_title_painted_reported) {
                std::fprintf(stderr,
                    "UR_BALDOSA_MODERN_TITLE painted=1 raster=%dx%d host=modern\n",
                    width, height);
                g_title_painted_reported = true;
            }
            if (!g_title_intro_captured &&
                g_title.phase == ur::product::ModernTitlePhase::Intro &&
                g_title.age >= 40) {
                g_title_intro_captured = true;
                capture_modern_title_native_frame(dst, pitch, width,
                    height, "title");
            }
        }
        return drawn ? 1 : 0;
    }
    ModernRootOverlayView view{
        g_menu, false, g_racer_name,
        false, g_confirm_quit, kNativeRootAvailable, false,
        g_records_open, g_records_status, g_records_recent,
        g_records_two_player, true};
    view.records_detail = g_records_detail;
    view.records_replay_available = g_records_open && !g_records_two_player &&
        replay_selection_course() > 0;
    view.root_notice = g_root_notice;
    view.stock_play_route = true;
    view.native_tour_panel = g_confirm_quit ? 0 : g_tour_panel;
    view.native_tour_next_event_available = native_tour_next_event_available();
    // Only the boot-selected profile's ordinary stock medals are shown.
    // A different live rider or an invalid save cannot supply its summary.
    if (g_active_profile_rider && !g_named_profile_stale && g_sram &&
        g_sram_size == static_cast<int>(ur::product::kStockSramBytes) &&
        g_sram[0x0748u] == *g_active_profile_rider) {
        const auto overview = ur::title::observe_stock_tour_progress_overview(
            g_sram, ur::product::kStockSramBytes, *g_active_profile_rider);
        if (overview.valid) {
            view.stock_play_medals_valid = true;
            view.stock_play_medals = {overview.bronze_or_better,
                overview.silver_or_better, overview.gold};
        }
    }
    view.practice_picker_open = g_practice_picker.visible;
    view.practice_launch_pending =
        ur::product::quick_practice_launch_owns_player_input(g_practice_launch);
    if (view.practice_picker_open) {
        const auto preview = ur::product::quick_practice_selection_view(
            g_practice_picker);
        view.practice_course_name = preview.course_name;
        view.practice_courses_open = static_cast<std::uint8_t>(
            ur::product::quick_practice_available_count(
                native_practice_availability()));
        view.practice_tour_name = preview.tour_name;
        view.practice_kind_label = preview.kind_label;
    }
    view.unbound_two_player_warning_open =
        g_unbound_two_player_warning_open;
    view.first_racer_shortcut_available =
        !ur_baldosa_modern_profile_selected_id() &&
        !g_first_racer_created;
    view.second_racer_shortcut_available =
        g_can_add_second_racer && !g_ever_entered_stock &&
        !g_second_racer_created && !g_named_profile_stale;
    view.second_racer_created = g_second_racer_created;
    view.existing_profile_switch_available =
        g_existing_switch_available && !g_ever_entered_stock &&
        !g_named_profile_stale;
    view.existing_profile_switch_saved = g_existing_switch_saved;
    view.first_racer_open =
        g_first_racer_open || g_second_racer_open || g_existing_switch_open;
    view.first_racer_is_second = g_second_racer_open;
    view.first_racer_is_switch = g_existing_switch_open;
    view.first_racer_created =
        g_first_racer_created || g_second_racer_created ||
        g_existing_switch_saved;
    view.first_racer_failed =
        g_first_racer_failed || g_second_racer_failed ||
        g_existing_switch_failed;
    view.racer_shortcuts_available = false;
    const auto& presets = ur::product::legacy_racer_presets();
    const auto chosen = g_existing_switch_open
        ? g_existing_switch_preset
        : g_second_racer_open ? g_second_racer_preset : g_first_racer_preset;
    if (g_existing_switch_open)
        view.first_racer_preset_name = g_existing_switch_name;
    else if (chosen < presets.size())
        view.first_racer_preset_name = presets[chosen].name;
    view.two_seat_join_open = g_two_seat_join.open() && !g_tournament_panel_open;
    view.join_tournament_mode = g_tournament_selected;
    view.multiplayer_vs_available = true;
    view.multiplayer_vs_selected = g_vs_selected;
    if (view.two_seat_join_open) {
        const auto* p1 = g_two_seat_join.candidate(0);
        const auto* p2 = g_two_seat_join.candidate(1);
        view.join_p1_name = p1 ? std::string_view(p1->identity.name) : "";
        view.join_p2_name = p2 ? std::string_view(p2->identity.name) : "";
        // Show the true cartridge rider presets the two Modern identities
        // are bound to. A completed 2P result only admits their exact
        // source-observed rider indices, never a guessed name match.
        const auto& stock = ur::product::legacy_racer_presets();
        view.join_p1_stock = p1 ? stock[p1->identity.rider_index].name : "";
        view.join_p2_stock = p2 ? stock[p2->identity.rider_index].name : "";
        view.join_p1_confirmed = g_two_seat_join.confirmed(0);
        view.join_p2_confirmed = g_two_seat_join.confirmed(1);
    }
    // Strings are owned until the native destination painter returns.
    std::array<std::string, 8> tournament_rows{};
    std::string tournament_detail, tournament_help;
    if (g_tournament_panel_open) {
        using namespace ur::product;
        using Page = LocalTournamentPanelPage;
        view.tournament_open = true;
        const auto& state = g_tournament_panel;
        auto add = [&](std::string row, bool selected = false) {
            if (view.tournament_row_count >= tournament_rows.size()) return;
            const auto i = view.tournament_row_count++;
            tournament_rows[i] = std::move(row);
            view.tournament_rows[i] = tournament_rows[i];
            if (selected) view.tournament_selected = static_cast<int>(i);
        };
        if (g_tournament_host.receipt_pending()) {
            view.tournament_page = "SAVE RESULT";
            add("RETRY EXACT RACE RECEIPT");
            tournament_help = "A RETRY   B BACK";
        } else if (state.page == Page::Setup) {
            view.tournament_page = "SETUP";
            const auto n = local_tournament_setup_row_count(state);
            const auto first = state.cursor >= 6 ? state.cursor - 5 : 0;
            for (std::size_t i = first; i < n && i < first + 6; ++i) {
                if (i < state.candidates.size())
                    add(std::string(state.selected[i] ? "+ " : "- ") +
                        local_tournament_entrant_label(state.candidates,
                            state.candidates[i].profile_id, 18), i == state.cursor);
                else if (i == local_tournament_setup_courses_row(state))
                    add("COURSES " + local_tournament_course_preset_label(state.course_preset), i == state.cursor);
                else if (i == local_tournament_setup_legs_row(state))
                    add("MEET EACH " + std::to_string(state.legs) + "X", i == state.cursor);
                else add("START " + std::to_string(local_tournament_setup_race_count(state)) + " RACES", i == state.cursor);
            }
            tournament_detail = std::to_string(local_tournament_setup_selected_count(state)) + " RACERS SELECTED";
            tournament_help = g_tournament_replace_unfinished
                ? "START REPLACES THE EVENT" : "A SELECT   L/R CHANGE";
        } else if (state.page == Page::History) {
            view.tournament_page = "HISTORY";
            const auto first = g_tournament_history_cursor >= 6 ? g_tournament_history_cursor - 5 : 0;
            for (std::size_t i = first; i < g_tournament_history.size() && i < first + 6; ++i)
                add(g_tournament_history[i], i == g_tournament_history_cursor);
            if (g_tournament_history.empty()) add("NO COMPLETED EVENTS");
            tournament_help = "UP/DN SCROLL  B BACK";
        } else if (g_tournament_session) {
            const auto& results = g_tournament_session->results;
            if (state.page == Page::Standings) {
                view.tournament_page = "STANDINGS";
                for (const auto& standing : local_tournament_standings(results))
                    add(local_tournament_standing_row(standing, g_tournament_catalog));
                tournament_detail = local_tournament_result_notice(results, g_tournament_catalog);
                tournament_help = state.completed_event
                    ? "A NEW EVENT  L/R PAGE" : "A END EVENT  L/R PAGE";
            } else {
                view.tournament_page = "FIXTURES";
                const auto first = state.fixture_cursor >= 6 ? state.fixture_cursor - 5 : 0;
                for (std::size_t i = first; i < results.fixtures.size() && i < first + 6; ++i)
                    add(local_tournament_fixture_row(results, i, g_tournament_catalog, false), i == state.fixture_cursor);
                tournament_detail = local_tournament_fixture_detail(results, state.fixture_cursor, g_tournament_catalog);
                tournament_help = "A ARM   L/R PAGE";
            }
        }
        view.tournament_detail = g_tournament_notice.empty() ? tournament_detail : g_tournament_notice;
        view.tournament_help = tournament_help;
    }
    std::array<ur::product::BaldosaOptionsRowText,
               ur::product::kBaldosaOptionsRowCount> option_text{};
    if (g_options.open) fill_options_view(view, option_text);
    // Shared responsive shell and child use the same rectangle; the 60Hz
    // root motion below uses that exact rectangle as well. Child state is
    // hidden from only the presentation shell pass, never from product state.
    const int panel_w = width == 342 ? 320 : 240;
    const HostOverlayRect root_rect{(width - panel_w) / 2, 10, panel_w, 204};
    const int stride = static_cast<int>(pitch / 4);
    auto* pixels = reinterpret_cast<std::uint32_t*>(dst);
    auto shell_view = view;
    shell_view.practice_picker_open = false;
    shell_view.practice_launch_pending = false;
    shell_view.options_open = false;
    shell_view.read_only_records_open = false;
    shell_view.two_seat_join_open = false;
    shell_view.tournament_open = false;
    shell_view.first_racer_open = false;
    shell_view.unbound_two_player_warning_open = false;
    const bool drawn = ur::product::render_modern_root_overlay(
        painter, pixels, stride, height, 1, panel_w, root_rect, shell_view);
    // A shell-only render is not evidence that a requested destination
    // rendered successfully. If the child rejects bounds/painter state,
    // refuse this frame and its QA stage receipt, rather than reporting
    // a populated destination over a stale root.
    const bool child_open =
        ur::product::modern_native_destination_is_open(view);
    const bool child_ok = !drawn || !child_open ||
        ur::product::render_modern_native_destination(
            painter, pixels, stride, height, 1, panel_w, root_rect, view);
    if (drawn && !child_ok) {
        g_last_native_destination_stage.clear();
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_DESTINATION paint_refused=1 "
            "source=modern_product_view\n");
        return 0;
    }
    if (drawn) {

        // Host-only motion overlays the existing focus row. Do not animate
        // through a modal, quit prompt or source guest handoff.
        const bool root_focus_visible = !view.quit_confirm &&
            !view.practice_picker_open && !view.practice_launch_pending &&
            !view.options_open && !view.read_only_records_open &&
            !view.two_seat_join_open && !view.tournament_open && !view.first_racer_open &&
            !view.unbound_two_player_warning_open;
        if (!root_focus_visible) g_native_menu_motion_root_presents = 0;
        const char* capture_advance =
            std::getenv("UR_MODERN_MENU_TEST_ADVANCE_PER_PRESENT");
        const bool stepped_capture = capture_advance &&
            std::strcmp(capture_advance, "1") == 0;
        const bool reduced_motion =
            ur::product::modern_reduced_motion_preference(
                std::getenv("UR_REDUCED_MOTION"), g_options.motion);
        const char* seed = std::getenv("UR_MODERN_MENU_TEST_TICK60");
        std::uint64_t parsed_seed = 0;
        const bool provenance_log = stepped_capture &&
            ur::product::modern_menu_parse_test_tick60(seed, parsed_seed);
        const auto ordinal = g_native_menu_motion_root_presents;
        const auto capture_tick = ur::product::modern_menu_capture_test_tick60(
            ur::product::modern_menu_tick60(
                static_cast<std::uint64_t>(SDL_GetTicks())),
            seed, stepped_capture, ordinal);
        // Normal distributable builds retain the existing eight-source-pose
        // event. An explicit, generated, opt-in ORIGINAL-raster header owns
        // its own registered length; do not silently truncate a later
        // qualified nine- or ten-frame event in the native game.
#if defined(UR_NATIVE_ORIGINAL_HERO_EXPERIMENTAL_AVAILABLE)
        const auto hero_source_frames = static_cast<std::uint8_t>(
            ur::product::modern_menu_source_hero::kClip.frame_count);
#else
        constexpr std::uint8_t hero_source_frames =
            ur::product::kModernMenuStockHeroMaxCycle;
#endif
        const auto phase = ur::product::advance_modern_menu_motion(
            g_native_menu_motion,
            {capture_tick,
             static_cast<std::uint8_t>(
                 ur::product::modern_root_destination_index(
                     ur::product::modern_root_menu_selected(g_menu))),
             root_focus_visible, reduced_motion, hero_source_frames});
        if (root_focus_visible) {
            const bool motion_painted =
                ur::product::paint_modern_menu_selection_motion(
                    painter, reinterpret_cast<std::uint32_t*>(dst),
                    static_cast<int>(pitch / 4), height, 1,
                    root_rect, phase);
            // Native QA only: one ACTUAL native root compositor paint per
            // record, NOT a guaranteed SDL swap/present. The final P7
            // readback must be independently matched to this draw and its
            // selection/clock; never synthesize or claim a guest frame.
            if (provenance_log) {
                std::fprintf(stderr,
                    "UR_MODERN_MENU_MOTION_CAPTURE ordinal=%llu tick60=%llu "
                    "selection=%u spin=%d offset=%d entrance=%d reduced=%d "
                    "root_x=%d root_w=%d surface_w=%d surface_h=%d painted=%d\n",
                    static_cast<unsigned long long>(ordinal),
                    static_cast<unsigned long long>(capture_tick),
                    static_cast<unsigned>(phase.selection),
                    phase.cursor_spin_phase, phase.cursor_remainder_px,
                    phase.entrance_distance_px, reduced_motion ? 1 : 0,
                    root_rect.x, root_rect.width, width, height,
                    motion_painted ? 1 : 0);
            }
            if (g_native_menu_motion_root_presents < UINT64_MAX)
                ++g_native_menu_motion_root_presents;
#if defined(UR_NATIVE_ORIGINAL_HERO_EXPERIMENTAL_AVAILABLE)
            // Real game opt-in ONLY. These are original cartridge racer poses,
            // but their one-shot 2P-race clip is NOT approved as title artwork
            // or a polished showroom cycle. Keep this separate from normal UI.
            const char* stock_preview =
                std::getenv("UR_MODERN_SOURCE_HERO_EXPERIMENTAL");
            if (stock_preview && std::strcmp(stock_preview, "1") == 0 &&
                width == 342) {
                const auto drawn_hero =
                    ur::product::paint_modern_menu_stock_hero(
                        reinterpret_cast<std::uint32_t*>(dst),
                        static_cast<int>(pitch / 4), height,
                        HostOverlayRect{0, 0, width, height},
                        ur::product::ModernMenuStockHeroPlacement{90, 12, 4},
                        ur::product::modern_menu_source_hero::kClip, phase);
                if (drawn_hero ==
                    ur::product::ModernMenuStockHeroDraw::Drawn)
                    painter.draw_text(
                        reinterpret_cast<std::uint32_t*>(dst),
                        static_cast<int>(pitch / 4), height, 184, 168,
                        "ORIGINAL ART TEST",
                        ur::product::kModernStockMenuPalette.secondary_grey,
                        1);
            }
#endif
        }
        ++g_paint_count;
        // Observe the actual rendered child page, only for the cold witness.
        if (view.tournament_open) {
            const char* mode = std::getenv("UR_BALDOSA_MODERN_ROOT_KEY_SMOKE");
            if (mode && std::strcmp(mode, "39") == 0 &&
                    !std::getenv("UR_BALDOSA_QA_TOURNAMENT_COLD_VARIANT") &&
                    view.tournament_page == "SETUP" &&
                    view.tournament_detail == "SELECT AT LEAST 2 RACERS") {
                static bool refusal_painted = false;
                if (!refusal_painted) {
                    refusal_painted = true;
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_SETUP painted=SELECT AT LEAST 2 RACERS\n");
                }
            }
            if (mode && std::strcmp(mode, "40") == 0) {
                static std::string previous_page;
                if (previous_page != view.tournament_page) {
                    previous_page = view.tournament_page;
                    std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_COLD painted=%s\n",
                        previous_page.c_str());
                }
            }
        }
        // Source-bound observation from the actual authoritative product
        // view, after both shell and destination have been drawn. A return
        // to the root or a real 256↔342 change emits a new receipt.
        const char* stage = ur::product::modern_native_destination_stage(view);
        if (g_last_native_destination_stage != stage ||
            !g_last_native_destination_geometry.matches(width, height,
                                                         root_rect)) {
            g_last_native_destination_stage = stage;
            g_last_native_destination_geometry = {
                width, height, root_rect.x, root_rect.y,
                root_rect.width, root_rect.height};
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_DESTINATION stage=%s "
                "raster=%dx%d root=%d,%d,%d,%d "
                "source=modern_product_view\n",
                stage, width, height, root_rect.x, root_rect.y,
                root_rect.width, root_rect.height);
        }
        if (g_title_logged && !g_title_root_captured) {
            g_title_root_captured = true;
            capture_modern_title_native_frame(dst, pitch, width,
                height, "root");
        }
        if (g_reentry_needs_paint) {
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT reopened_painted=1 renderer=shared\n");
            g_reentry_needs_paint = false;
        }
        if (!g_render_reported) {
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT painted=1 destinations=5 renderer=shared\n");
            g_render_reported = true;
        }
    }
    return drawn ? 1 : 0;
}

// CI-only genuine SDL event-pump route. This is NOT controller hardware QA.
// It proves the native host dispatches the five-way root's existing menu
// contract and Play releases the original guest input without fake guest state.
// Advance exclusively from the native guest's actual post-frame WRAM.
// Buttons travel on the existing host-only input filter, not RAM writes,
// fake menu flags, scripted debug inputs, or a competing emulator loop.
// Reuse the shipping QuickPracticeLaunch state machine and stock input
// transport. The original guest must enter the requested original course,
// not merely show a 1P picker, before the host releases controller focus.
// The source owns MAIN and rider select only under the frontend NMI.
// Loading scratch has been observed to alias both IDs. Practice and career
// routing share this admission rule; leave other stages unchanged pending
// their own source evidence.
constexpr std::uint8_t route_source_menu(std::uint8_t menu,
    std::uint8_t nmi_low, std::uint8_t nmi_high) noexcept {
    return menu == 0xd7u || menu == 0x3cu
        ? ur::product::qualified_stock_frontend_menu(menu, nmi_low, nmi_high)
        : menu;
}

void observe_practice_guest() {
    using namespace ur::product;
    if (!quick_practice_launch_owns_player_input(g_practice_launch)) return;
    if (!named_profile_still_playable()) {
        practice_route_abort("active_profile_stale");
        return;
    }
    const bool in_race = g_ram[0x0313] == 1u;
    const auto identity = in_race
        ? ur_uniracers_identify_course(g_ram + 0x10000u, 0x10000u)
        : UrUniracersCourseIdentity{};
    {
        // Bounded, change-only diagnostic of the ORIGINAL menus the route
        // is walking (menu id and cursor), so a stranded course shows
        // exactly where the stock game refused to go.
        static unsigned last = 0x10000u;
        const unsigned now = (static_cast<unsigned>(g_ram[0x009f]) << 8) |
                             g_ram[0x009b];
        if (now != last) {
            last = now;
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT practice_trace menu=%02x cursor=%u\n",
                static_cast<unsigned>(g_ram[0x009f]),
                static_cast<unsigned>(g_ram[0x009b]));
        }
    }
    // The stock list menus do not register a second discrete press issued on
    // the very next frame after a cursor move (measured on the real guest:
    // a one-step tour/track move works, a multi-step walk strands). Give each
    // queued input a short physical-style gap before the next is considered.
    const auto source_menu = route_source_menu(
        g_ram[0x009f], g_ram[0x0053], g_ram[0x0054]);
    if (g_practice_input_gap > 0 && !in_race) {
        // Release the prior input without queuing a second edge. Still
        // observe original menu identity on *every* guest frame: a transient
        // scene during this gap invalidates the saved cursor acknowledgement
        // and 60-frame settlement before the next Practice action.
        g_practice_launch = ur::product::quick_practice_launch_observe_source_menu(
            g_practice_launch, source_menu);
        --g_practice_input_gap;
        return;
    }
    const QuickPracticeLaunchObservation observation{
        source_menu, g_ram[0x009b], in_race,
        identity.valid ? identity.course_index - 1 : -1};
    const auto step = advance_quick_practice_launch(
        g_practice_launch, observation);
    if (step.route_violation || step.course_mismatch || step.timed_out) {
        practice_route_abort(step.course_mismatch ? "wrong_source_course" :
                             step.timed_out ? "timeout" : "source_route_violation");
        return;
    }
    if (step.input != QuickPracticeLaunchInput::None) {
        const auto mask = quick_practice_runner_mask(step.input);
        if (!quick_practice_runner_mask_is_discrete_menu_input(mask) ||
            !ur_baldosa_product_queue_stock_menu_input(mask)) {
            g_practice_launch = quick_practice_launch_retry_state(
                g_practice_launch);
            if (g_practice_launch.observations_remaining == 0u)
                practice_route_abort("source_input_unavailable");
            return;
        }
    }
    g_practice_launch = step.state;
    if (step.input != QuickPracticeLaunchInput::None)
        g_practice_input_gap = kPracticeInputGapFrames;
    if (!step.race_ready) return;
    if (!in_race || !identity.valid || g_practice_target_track < 0 ||
        identity.course_index != g_practice_target_track + 1) {
        practice_route_abort("course_identity_unverified");
        return;
    }
    const int entered_track = g_practice_target_track;
    g_practice_repeat_track =
        g_private_replay.phase() == NativeReplayPhase::Idle ? entered_track : -1;
    g_practice_repeat_result_frames = 0;
    g_practice_target_track = -1;
    g_practice_launch = {};
    g_visible = false;
    g_stock_handed_off = true;
    g_ever_entered_stock = true;
    g_handed_off_players = 1u;
    g_handed_off_vs = false;
    g_handed_off_saw_race = true;
    reset_handoff_invalid_menu();
    ur_baldosa_product_set_host_focus(0);
    std::fprintf(stderr,
        "UR_BALDOSA_MODERN_ROOT practice_entered=1 course=%d "
        "original_course=%d race=1 source_identity=verified\n",
        entered_track, entered_track + 1);
}
// A restart save is admitted only while this exact explicit route owns the
// settled source menu, before career handoff. No generic live rank override.
extern "C" int ur_baldosa_modern_root_tour_restart_authorized(
    const ur::title::TourProgress* expected) {
    using namespace ur::product;
    return expected && g_tour_restart_committing && g_visible &&
        !g_tour_route_failed && g_tour_source && *g_tour_source == *expected &&
        g_tour_route.stage == ModernTourContinueStage::Ready &&
        g_tour_route.intent == ModernTourEntryIntent::Restart &&
        g_ram[0x009f] == 0xf6u && g_ram[0x0313] != 1u &&
        g_ram[0x00d0] == expected->tour_row ? 1 : 0;
}
// Final input/publication authority is granted only after the source route
// settles (Resume/Restart), or the exact derived active course (Next Event).
void finish_native_tour_route(bool in_race) {
    g_tour_route = {};
    g_tour_source.reset();
    g_tour_route_snapshot.clear();
    g_tour_panel = 0;
    g_visible = false;
    g_stock_handed_off = true;
    g_ever_entered_stock = true;
    g_career_stock_handed_off = true;
    g_handed_off_players = 1u;
    g_handed_off_vs = false;
    g_handed_off_saw_race = in_race;
    reset_handoff_invalid_menu();
    ur_baldosa_product_set_host_focus(0);
}
void observe_native_tour_guest() {
    using namespace ur::product;
    if (!native_tour_route_pending()) return;
    if (!g_tour_source || !g_sram ||
        g_sram_size != static_cast<int>(kStockSramBytes) ||
        g_tour_route_snapshot.size() != kStockSramBytes) {
        abort_native_tour_route("source_context_lost");
        return;
    }
    const bool in_race = g_ram[0x0313u] == 1u;
    const auto source_menu = route_source_menu(
        g_ram[0x009f], g_ram[0x0053], g_ram[0x0054]);
    const auto step = advance_modern_tour_continue(g_tour_route,
        {source_menu, g_ram[0x009b], in_race});
    if (step.next_event_race_entered) {
        const auto& progress = *g_tour_source;
        const auto track = unique_next_track_id(progress.tour_row, progress.qualified);
        const auto identity = ur_uniracers_identify_course(g_ram + 0x10000u, 0x10000u);
        if (!in_race || !track || !identity.valid ||
            identity.course_index != static_cast<int>(*track) + 1 ||
            g_ram[0x00d0u] != progress.tour_row ||
            !ur_baldosa_modern_profile_tour_route_owner(&progress) ||
            !ur::title::tour_resume_source_matches_sram(progress, g_sram, kStockSramBytes)) {
            abort_native_tour_route("next_event_identity_unverified");
            return;
        }
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_TOUR next_event_entered=1 course=%d rider=%u row=%u\n",
            identity.course_index, unsigned(progress.rider_index), unsigned(progress.tour_row));
        finish_native_tour_route(true);
        return;
    }
    if (step.timed_out || step.state.stage == ModernTourContinueStage::Idle) {
        abort_native_tour_route("timeout");
        return;
    }
    if (step.input != QuickPracticeMenuInput::None || step.track_select_ready) {
        if (!ur_baldosa_modern_profile_tour_route_owner(&*g_tour_source)) {
            abort_native_tour_route("profile_owner_changed");
            return;
        }
    }
    if (step.input != QuickPracticeMenuInput::None) {
        const auto mask = quick_practice_runner_mask(
            launch_input_from_menu_input(step.input));
        if (!quick_practice_runner_mask_is_discrete_menu_input(mask) ||
            !ur_baldosa_product_queue_stock_menu_input(mask)) {
            abort_native_tour_route("input_rejected");
            return;
        }
    }
    g_tour_route = step.state;
    if (!step.track_select_ready) return;
    const auto& progress = *g_tour_source;
    if (g_ram[0x009f] != 0xf6u || g_ram[0x00d0] != progress.tour_row ||
        !ur::title::tour_route_preserves_other_progression(
            progress, g_tour_route_snapshot.data(), g_sram, kStockSramBytes)) {
        abort_native_tour_route("settlement_context_mismatch");
        return;
    }
    if (g_tour_route.intent == ModernTourEntryIntent::Resume ||
        g_tour_route.intent == ModernTourEntryIntent::NextEvent) {
        const auto result = ur::title::apply_tour_resume(progress, g_ram,
            sizeof(g_ram), g_sram, kStockSramBytes);
        if ((result != ur::title::TourResumeApplyStatus::Applied &&
             result != ur::title::TourResumeApplyStatus::AlreadyPresent) ||
            !ur::title::tour_resume_source_matches_sram(
                progress, g_sram, kStockSramBytes)) {
            abort_native_tour_route("restore_rejected");
            return;
        }
    } else if (g_tour_route.intent == ModernTourEntryIntent::Restart) {
        if (!ur::title::tour_restart_source_matches_sram(
                progress, g_sram, kStockSramBytes)) {
            abort_native_tour_route("stock_wipe_unverified");
            return;
        }
        g_tour_restart_committing = true;
        const bool saved =
            ur_baldosa_modern_profile_checkpoint_live_tour_restart(&progress) != 0;
        g_tour_restart_committing = false;
        if (!saved) {
            abort_native_tour_route("restart_save_rejected");
            return;
        }
    } else {
        abort_native_tour_route("invalid_intent");
        return;
    }
    if (g_tour_route.intent == ModernTourEntryIntent::NextEvent) {
        g_tour_route = enter_modern_tour_next_event_selection(g_tour_route);
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_TOUR next_event_restored=1 menu=f6 rider=%u row=%u slot=%u\n",
            unsigned(progress.rider_index), unsigned(progress.tour_row),
            unsigned(g_tour_route.next_event_slot));
        return;
    }
    std::fprintf(stderr,
        "UR_BALDOSA_NATIVE_TOUR route_settled=%s menu=f6 rider=%u row=%u\n",
        g_tour_route.intent == ModernTourEntryIntent::Resume ? "resume" : "restart",
        unsigned(progress.rider_index), unsigned(progress.tour_row));
    finish_native_tour_route(false);
}
extern "C" void ur_baldosa_modern_root_stock_observe_guest(void) {
    if (native_tour_route_pending()) {
        observe_native_tour_guest();
        return;
    }
    observe_practice_guest();
    if (g_stock_target == -1) return;
    // The stock-menu route itself takes several frames. Do not release host
    // input using participants revoked after their second confirmation.
    if (g_stock_target >= 1 && g_two_seat_join.open() &&
        !confirmed_join_still_admissible()) {
        stock_route_abort("join_authority_changed");
        return;
    }
    if (g_stock_budget-- == 0) {
        stock_route_abort("timeout");
        return;
    }
    const std::uint8_t menu = ur::product::qualified_stock_frontend_menu(
        g_ram[0x009fu], g_ram[0x0053u], g_ram[0x0054u]);
    // Reject stale P1 before another stock input is sent from MAIN.
    // Never attempt to rewind a guest that has already left MAIN.
    if (menu == 0xd7u && !named_profile_still_playable()) {
        stock_route_abort("active_profile_stale");
        return;
    }
    const std::uint8_t expected =
        g_stock_target == 0 ? 0x3cu : g_stock_target == 1 ? 0x3du : 0x3eu;
    if (g_stock_waiting_transition) {
        if (menu == expected) {
            g_handed_off_vs = g_stock_target == 2;
            const int players = g_stock_target == 0 ? 1 : 2;
            g_stock_target = -1;
            g_visible = false;
            g_stock_handed_off = true;
            g_ever_entered_stock = true;
            g_career_stock_handed_off = true;
            g_handed_off_players = static_cast<unsigned>(players);
            g_handed_off_saw_race = false;
            reset_handoff_invalid_menu();
            ur_baldosa_product_set_host_focus(0);
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT stock_entered players=%d menu=%02x\n",
                players, static_cast<unsigned>(menu));
        }
        // A menu transition can pass through intermediary guest phases.
        // Only the exact expected settled 1P/2P surface authorizes handoff;
        // the bounded frame budget rejects any route that never arrives.
        return;
    }
    if (menu != 0xd7u) {
        g_stock_settle = 0;
        g_stock_waiting_cursor = false;
        return;
    }
    const std::uint8_t cursor = g_ram[0x009b];
    if (g_stock_waiting_cursor) {
        if (cursor == g_stock_previous_cursor) return;
        g_stock_waiting_cursor = false;
        g_stock_settle = 0;
    }
    if (++g_stock_settle < ur::product::kQuickPracticeMenuSettleObservations)
        return;
    if (cursor > 4u) {
        stock_route_abort("invalid_stock_cursor");
        return;
    }
    const auto desired = g_stock_target == 0
        ? ur::product::stock_main_menu_one_player_input(cursor)
        : (cursor < g_stock_target ? ur::product::QuickPracticeMenuInput::Down
           : cursor > g_stock_target ? ur::product::QuickPracticeMenuInput::Up
           : ur::product::QuickPracticeMenuInput::Accept);
    const auto mask = ur::product::quick_practice_runner_mask(
        ur::product::launch_input_from_menu_input(desired));
    if (!ur_baldosa_product_queue_stock_menu_input(mask)) {
        stock_route_abort("stock_input_rejected");
        return;
    }
    g_stock_settle = 0;
    if (desired == ur::product::QuickPracticeMenuInput::Accept) {
        g_stock_waiting_transition = true;
    } else {
        g_stock_previous_cursor = cursor;
        g_stock_waiting_cursor = true;
    }
}

static void drive_root_smoke(unsigned frame);

extern "C" void ur_baldosa_modern_root_after_run_frame(unsigned frame) {
    (void)sample_world_scene();
    g_title_guest_frame = frame;
    if (g_records_modal_paused) {
        std::fprintf(stderr, "%s fault=guest_callback\n", root_freeze_log());
    }

    // CI-only read-only preflight of the *real* original idle attract.
    // A host-owned title may overlay a still-running guest. Do not
    // assume that 503 nominal frames authorizes a real visible demo:
    // observe stock MAIN -> stock title -> actual demo-race state in WRAM.
    // This probe never switches host focus or writes/injects guest input.
    const char* attract_probe = std::getenv("UR_BALDOSA_MODERN_TITLE_ATTRACT_PROBE");
    if (attract_probe && std::strcmp(attract_probe, "1") == 0 &&
        configured() && (g_visible || g_original_attract_visible) &&
        g_stock_target == -1) {
        static unsigned stage = 0;
        const unsigned menu = g_ram[0x009fu];
        const unsigned race = g_ram[0x0313u];
        if (stage == 0 && menu == 0xd7u && race != 1u) {
            stage = 1;
            std::fprintf(stderr,
                "UR_MODERN_TITLE_ORIGINAL_SOURCE phase=main_menu frame=%u menu=d7 race=%02x overlay_title=%d\n",
                frame, race, (g_visible && ur::product::modern_title_active(g_title)) ? 1 : 0);
        } else if (stage == 1 && menu == 0x84u && race != 1u) {
            stage = 2;
            std::fprintf(stderr,
                "UR_MODERN_TITLE_ORIGINAL_SOURCE phase=attract_title frame=%u menu=84 race=%02x overlay_title=%d\n",
                frame, race, (g_visible && ur::product::modern_title_active(g_title)) ? 1 : 0);
        } else if (stage == 2 && race == 1u) {
            stage = 3;
            std::fprintf(stderr,
                "UR_MODERN_TITLE_ORIGINAL_SOURCE phase=demo_race frame=%u menu=%02x race=01 overlay_title=%d\n",
                frame, menu, (g_visible && ur::product::modern_title_active(g_title)) ? 1 : 0);
        }
    }
    // Original guest, not the host input shim, owns the actual demo flag.
    // Report each observed frame and fail closed on any non-demo phase.
    ur_baldosa_product_attract_source_demo_observed(g_ram[0x0313u] == 1u);
    ur_baldosa_modern_root_stock_observe_guest();
    observe_practice_repeat_result();
    if (g_visible && g_stock_target == -1) {
        advance_source_main_streak(g_replay_source_main_stable);
    } else {
        g_replay_source_main_stable = 0;
    }
    // The stock menu ID is also used as scratch during scene loads.
    // Require the SAME 60 consecutive MAIN observations as the already
    // shipping source-menu route before the demo can unlock Play.
    if (g_original_attract_woken) {
        advance_source_main_streak(g_original_attract_main_stable);
        if (!g_original_attract_main_recovered &&
            original_stock_attract_source_ready()) {
            g_original_attract_main_recovered = true;
            if (g_root_notice == "ORIGINAL DEMO RUNNING" ||
                g_root_notice == "DEMO: PRESS START / ENTER")
                g_root_notice = "READY TO PLAY";
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT source_main_recovered=1 frame=%u menu=d7 race=%02x stable=%u guest_writes=0\n",
                frame, static_cast<unsigned>(g_ram[0x0313u]),
                static_cast<unsigned>(g_original_attract_main_stable));
        }
    }
    // The original guest's *observed* MAIN D7 -> TITLE 84 transition,
    // not a guessed 503-frame timeout, gates the default idle attract.
    // Guest inputs/WRAM are never synthesized; focus remains host-owned.
    if (g_visible && g_stock_target == -1 &&
        g_title.phase == ur::product::ModernTitlePhase::Intro) {
        const unsigned source_menu = g_ram[0x009fu];
        const bool guest_in_race = g_ram[0x0313u] == 1u;
        if (!guest_in_race && source_menu == 0xd7u)
            g_original_attract_seen_main = true;
        if (g_original_attract_seen_main && !guest_in_race &&
            source_menu == 0x84u) {
            g_original_attract_visible = true;
            g_visible = false;
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT source_revealed=1 frame=%u menu=84 focus=host guest_writes=0\n",
                frame);
        }
    }
    if (g_visible && ur::product::modern_title_active(g_title)) {
        g_title = ur::product::modern_title_advance(g_title);
        if (!ur::product::modern_title_active(g_title) && !g_title_logged) {
            g_title_logged = true;
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_TITLE entered_root=1 frame=%u input_owned=1\n",
                frame);
        }
    }
    // A genuine 1P/2P terminal result may show the SAME existing Modern
    // acknowledgement strip. It is revoked on any new race, setup screen,
    // lost source handoff, or mode change. No guest result is fabricated.
    const bool stock_result_still_visible =
        (g_handed_off_players == 1u && g_ram[0x009fu] == 0x99u) ||
        (g_handed_off_players == 2u && !g_handed_off_vs &&
         g_ram[0x009fu] == ur::title::kOrdinaryTwoPlayerRaceResultMenu);
    if (g_visible || !g_stock_handed_off ||
        g_ram[0x0313u] == 0x01u || !stock_result_still_visible) {
        g_run_save_feedback = ur::product::BaldosaNativeRunSaveFeedback::None;
        g_tournament_save_feedback = ur::product::BaldosaNativeRunSaveFeedback::None;
    }
    if (g_handed_off_players != 2u)
        g_tournament_save_feedback = ur::product::BaldosaNativeRunSaveFeedback::None;
    using ReplayFeedback = ur::product::BaldosaNativeRunSaveFeedback;
    if (g_visible || !g_stock_handed_off || !g_practice_session_active ||
        g_handed_off_players != 1u) {
        g_replay_result_feedback = ReplayFeedback::None;
    } else if (g_replay_result_feedback == ReplayFeedback::ReplayStopped) {
        // Playback ran out of recorded input before a terminal result.
        // While the same scratch race is active, disclose that live input
        // has resumed. Never carry this warning into a new race or setup.
        if (g_ram[0x0313u] != 1u)
            g_replay_result_feedback = stock_result_still_visible
                ? ReplayFeedback::ReplayMismatch : ReplayFeedback::None;
    } else if (g_ram[0x0313u] == 1u || !stock_result_still_visible) {
        g_replay_result_feedback = ReplayFeedback::None;
    }
    // The original guest can return to stock setup and let a player change
    // the mode without revisiting our root. Such a new session must NOT
    // inherit the previous acknowledged 1P/2P result authority.
    if (g_visible || g_handed_off_players != 1u)
        reset_handoff_invalid_menu();
    if (!g_visible && g_handed_off_players) {
        // QA03: Switcher course load exposes 3C/D7 as scratch at NMI
        // 8610, before active == 1. Only the real frontend may revoke
        // a confirmed pair. Preserve existing settled 1P and setup policy.
        const auto menu = ur::product::qualified_stock_frontend_menu(
            g_ram[0x009fu], g_ram[0x0053u], g_ram[0x0054u]);
        if (g_ram[0x0313u] == 1u)
            g_handed_off_saw_race = true;
        const bool opposite_mode =
            (g_handed_off_players == 1 && (menu == 0x3du || menu == 0x3eu)) ||
            (g_handed_off_players == 2 && (menu == 0x3cu ||
                (g_handed_off_vs ? menu == 0x3du : menu == 0x3eu)));
        const bool setup_after_race = g_handed_off_saw_race &&
            (menu == 0x3cu || menu == 0x3du || menu == 0x3eu ||
             menu == 0x6du || menu == 0xf6u);
        const bool invalid = g_ram[0x0313u] != 1u &&
            (menu == 0xd7u || opposite_mode || setup_after_race);
        // Switcher emits one-frame D7/3D setup aliases on a legitimate
        // 1P route. Require the same inactive invalid menu to settle before
        // revoking that seat; never extend two-player authority this way.
        if (g_handed_off_players == 1u) {
            if (invalid && g_ram[0x0313u] != 1u) {
                if (g_handed_off_invalid_menu != menu) {
                    reset_handoff_invalid_menu();
                    g_handed_off_invalid_menu = menu;
                }
                ++g_handed_off_invalid_streak;
            } else {
                reset_handoff_invalid_menu();
            }
        }
        if (invalid && (g_handed_off_players != 1u ||
                        g_handed_off_invalid_streak >= kSinglePlayerInvalidMenuSettleFrames)) {
            // Returning to title/setup invalidates both source event and
            // the separately pad-confirmed human profile identities.
            g_tournament_host.abandon_unsettled();
            g_two_seat_join.cancel();
            g_handed_off_players = 0;
            g_handed_off_vs = false;
            g_handed_off_saw_race = false;
            reset_handoff_invalid_menu();
        }
    }
    // Completed guest-frame observations only. D7 is reused as scratch
    // (including Switcher course loads), so a single raw byte is not MAIN.
    // Use the existing source frontend qualifier and the same eight-frame
    // stability interval as the settled 1P seat-revocation guard above.
    if (stock_main_reentry_observed()) {
        if (g_stock_main_reentry_stable < kStockMainReentrySettleFrames)
            ++g_stock_main_reentry_stable;
    } else {
        g_stock_main_reentry_stable = 0;
    }
    const char* reopen_test = std::getenv("UR_BALDOSA_MODERN_ROOT_REENTER_SMOKE");
    // Test-only trace of actual guest transitions. This is intentionally
    // passive: never type an input or modify a guest menu/state byte.
    if (reopen_test && std::strcmp(reopen_test, "1") == 0 &&
        g_stock_handed_off && !g_visible) {
        static unsigned last_menu = 0x100u;
        const unsigned menu = g_ram[0x009f];
        if (menu != last_menu || frame % 180u == 0u) {
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT source_menu frame=%u menu=%02x "
                "cursor=%02x race=%02x\n",
                frame, menu, static_cast<unsigned>(g_ram[0x009b]),
                static_cast<unsigned>(g_ram[0x0313]));
            last_menu = menu;
        }
    }
    if (reopen_test && std::strcmp(reopen_test, "1") == 0 &&
        g_stock_handed_off && !g_visible && !g_reentry_smoke_queued &&
        stock_main_reentry_observed() &&
        g_stock_main_reentry_stable >= kStockMainReentrySettleFrames) {
        g_reentry_smoke_queued = true;
        SDL_Event event{};
        event.type = SDL_KEYDOWN;
#if SNESRECOMP_SDL3
        event.key.key = SDLK_ESCAPE;
#else
        event.key.keysym.sym = SDLK_ESCAPE;
#endif
        if (SDL_PushEvent(&event) != 1) std::abort();
        event.type = SDL_KEYUP;
        if (SDL_PushEvent(&event) != 1) std::abort();
    }
    start_pending_records_replay();
    drive_root_smoke(frame + g_records_script_ticks);
}

// Only the test input schedule uses this clock. All source observations,
// result timing and playback authority remain on completed guest frames.
static void drive_root_smoke(unsigned frame) {
    const char* opt = std::getenv("UR_BALDOSA_MODERN_ROOT_KEY_SMOKE");
    // Existing controller smoke 1..19, title/attract 20..28 and 35, native SDL journeys 29..34.
    // Modes 41/42 exercise explicit additional-racer creation and cold selection.
    {
        char* parse_end = nullptr;
        const long mode = opt && *opt ? std::strtol(opt, &parse_end, 10) : 0;
        const bool source_return_probe =
            (mode == 30 || mode == 31 || mode == 32 || mode == 34 || mode == 39 ||
             mode == 55) &&
            g_stock_handed_off && !g_visible;
        if ((!g_visible && !g_original_attract_visible &&
             !source_return_probe) ||
            !opt || !parse_end || *parse_end != '\0' ||
            mode < 1 || mode > 55) return;
        // Test-only: stop scripted input after this frame so a human or a
        // screenshot harness can inspect the held screen.
        const char* last = std::getenv("UR_BALDOSA_MODERN_ROOT_KEY_SMOKE_LAST_FRAME");
        if (last && *last && frame > static_cast<unsigned>(std::strtoul(
                last, nullptr, 10))) return;
    }
    // 55: named VS with two independently seated SDL virtual pads.
    // Cancel a partially confirmed VS join, reopen in Match, traverse
    // Tournament -> Match -> VS, and confirm both named seats afresh.
    // All navigation uses actual SDL button edges; observations are read-only.
    if (std::strcmp(opt, "55") == 0) {
#if SNESRECOMP_SDL3
        static SDL_Joystick* pads[2] = {};
        // Continue the same native SDL journey into live VS gameplay.
        // Never manufacture a stock MAIN observation or a race flag.
        static unsigned live_frames = 0;
        static unsigned back_stage = 0;
        static unsigned back_frame = 0;
        static unsigned release_frame = 0;
        static bool saw_go = false;
        static unsigned last_state = 0x100u;
        static unsigned reopened_frame = 0;
        if (back_stage == 4) {
            if (frame > back_frame + 90u) std::abort();
            if (g_visible && !g_reentry_needs_paint) {
                if (!SDL_SetJoystickVirtualButton(
                        pads[0], SDL_GAMEPAD_BUTTON_EAST, false)) std::abort();
                SDL_UpdateJoysticks();
                reopened_frame = frame;
                back_stage = 5;
            }
            return;
        }
        if (back_stage == 5) {
            if (!g_visible || g_stock_handed_off || g_handed_off_players != 0u ||
                    g_handed_off_vs) std::abort();
            const unsigned elapsed = frame - reopened_frame;
            if (elapsed == 48u) {
                const auto* p1 = g_two_seat_join.candidate(0);
                const auto* p2 = g_two_seat_join.candidate(1);
                if (!g_two_seat_join.open() || !p1 || !p2 ||
                        p1->profile_id != "mike" || p2->profile_id != "martin" ||
                        g_two_seat_join.confirmed(0) || g_two_seat_join.confirmed(1) ||
                        g_vs_selected || g_tournament_selected ||
                        g_stock_target != -1 ||
                        snesrecomp_desktop_product_seat_source(0) !=
                            static_cast<long long>(SDL_GetJoystickID(pads[0])) ||
                        snesrecomp_desktop_product_seat_source(1) !=
                            static_cast<long long>(SDL_GetJoystickID(pads[1])))
                    std::abort();
                std::fprintf(stderr, "UR_BALDOSA_NAMED_VS fresh_join_after_stock_quit=1\n");
            }
            if (elapsed == 72u) {
                if (g_two_seat_join.open() || g_stock_target != -1) std::abort();
                std::fprintf(stderr, "UR_BALDOSA_NAMED_VS fresh_join_closed=1\n");
                back_stage = 6;
                return;
            }
            const SDL_GamepadButton button =
                (elapsed == 16u || elapsed == 24u || elapsed == 17u || elapsed == 25u)
                    ? SDL_GAMEPAD_BUTTON_DPAD_DOWN :
                (elapsed == 32u || elapsed == 33u) ? SDL_GAMEPAD_BUTTON_SOUTH :
                (elapsed == 56u || elapsed == 57u) ? SDL_GAMEPAD_BUTTON_EAST :
                    SDL_GAMEPAD_BUTTON_INVALID;
            if (button != SDL_GAMEPAD_BUTTON_INVALID) {
                const bool down = elapsed == 16u || elapsed == 24u ||
                    elapsed == 32u || elapsed == 56u;
                if (!SDL_SetJoystickVirtualButton(pads[0], button, down))
                    std::abort();
                SDL_UpdateJoysticks();
            }
            return;
        }
        if (back_stage == 6) return;
        if (!g_visible && g_stock_handed_off) {
            // Independently observe VS via the source-qualified scene latch.
            // GO is a barrier, not an eight-frame invariant of NMI/ticker.
            const bool live_vs = g_world_scene.race_mode ==
                ur::product::HostRacePresentationMode::Vs &&
                g_ram[0x0313u] == 1u;
            const bool go = g_ram[0x0053u] == 0x10u &&
                g_ram[0x0054u] == 0x86u && g_ram[0x0e1fu] != 0u;
            const bool authority = g_handed_off_players == 2u &&
                g_handed_off_vs && g_handed_off_saw_race;
            if (live_vs && go) saw_go = true;
            const unsigned state = (live_vs ? 1u : 0u) |
                (go ? 2u : 0u) | (authority ? 4u : 0u) |
                (saw_go ? 8u : 0u);
            if (back_stage == 0 && state != last_state) {
                last_state = state;
                std::fprintf(stderr,
                    "UR_BALDOSA_VS_BACK_TRACE frame=%u live=%u go=%u authority=%u latched_go=%u menu=%02x phase=%02x%02x active=%u players=%u vs=%u\n",
                    frame, unsigned(live_vs), unsigned(go), unsigned(authority),
                    unsigned(saw_go), unsigned(g_ram[0x009fu]),
                    unsigned(g_ram[0x0054u]), unsigned(g_ram[0x0053u]),
                    unsigned(g_ram[0x0313u]), g_handed_off_players,
                    unsigned(g_handed_off_vs));
            }
            if (back_stage == 0) {
                live_frames = live_vs && saw_go ? live_frames + 1u : 0u;
                if (live_frames >= 8u) {
                    if (!authority) {
                        std::fprintf(stderr, "UR_BALDOSA_VS_BACK_TRACE live_vs_authority_lost=1\n");
                        std::abort();
                    }
                    if (!pads[0] || snesrecomp_desktop_product_seat_source(0) !=
                            static_cast<long long>(SDL_GetJoystickID(pads[0])))
                        std::abort();
                    // Verify the hosted input opt-in reached SDL itself, not
                    // just the Python subprocess environment.
                    const bool background = SDL_GetHintBoolean(
                        SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, false);
                    std::fprintf(stderr,
                        "UR_BALDOSA_VS_BACK_TRACE SDL=%d background=%u focus=%u\n",
                        SDL_GetVersion(), unsigned(background),
                        unsigned(SDL_GetKeyboardFocus() != nullptr));
                    if (!background) std::abort();
                    g_named_vs_back_armed = true;
                    if (!SDL_SetJoystickVirtualButton(
                            pads[0], SDL_GAMEPAD_BUTTON_EAST, true)) std::abort();
                    // SDL queues virtual state until a joystick update.
                    // Apply it explicitly in this test-only producer; leave
                    // event dequeue and dispatch to the real desktop host.
                    SDL_UpdateJoysticks();
                    std::fprintf(stderr,
                        "UR_BALDOSA_VS_BACK_TRACE applied_down=%u gamepad_events=%u joystick_events=%u\n",
                        unsigned(SDL_GetJoystickButton(pads[0], SDL_GAMEPAD_BUTTON_EAST)),
                        unsigned(SDL_EventEnabled(SDL_EVENT_GAMEPAD_BUTTON_DOWN)),
                        unsigned(SDL_EventEnabled(SDL_EVENT_JOYSTICK_BUTTON_DOWN)));
                    if (!SDL_GetJoystickButton(pads[0], SDL_GAMEPAD_BUTTON_EAST))
                        std::abort();
                    back_frame = frame;
                    back_stage = 1;
                    std::fprintf(stderr, "UR_BALDOSA_NAMED_VS live_back_pressed=1\n");
                }
            } else if (back_stage == 1) {
                // Turbo/host event cadence need not match guest frame cadence.
                // Keep the physical state held until its actual P1 callback.
                if (!live_vs || !authority || frame > back_frame + 90u) {
                    std::fprintf(stderr, "UR_BALDOSA_VS_BACK_TRACE down_timeout frame=%u seen=%u virtual_down=%u\n",
                        frame, unsigned(g_named_vs_back_down_seen),
                        unsigned(SDL_GetJoystickButton(pads[0], SDL_GAMEPAD_BUTTON_EAST)));
                    std::abort();
                }
                if (g_named_vs_back_down_seen && frame >= back_frame + 6u) {
                    if (!SDL_SetJoystickVirtualButton(
                            pads[0], SDL_GAMEPAD_BUTTON_EAST, false)) std::abort();
                    SDL_UpdateJoysticks();
                    std::fprintf(stderr, "UR_BALDOSA_VS_BACK_TRACE applied_up=%u\n",
                        unsigned(!SDL_GetJoystickButton(pads[0], SDL_GAMEPAD_BUTTON_EAST)));
                    if (SDL_GetJoystickButton(pads[0], SDL_GAMEPAD_BUTTON_EAST))
                        std::abort();
                    release_frame = frame;
                    back_stage = 2;
                }
            } else if (back_stage == 2) {
                if (!live_vs || !authority || g_stock_main_reentry_stable != 0u ||
                        frame > release_frame + 60u) {
                    std::fprintf(stderr, "UR_BALDOSA_VS_BACK_TRACE up_timeout frame=%u seen=%u\n",
                        frame, unsigned(g_named_vs_back_up_seen));
                    std::abort();
                }
                if (g_named_vs_back_up_seen && frame >= release_frame + 8u) {
                    g_named_vs_back_armed = false;
                    back_stage = 3;
                    std::fprintf(stderr, "UR_BALDOSA_NAMED_VS live_back_denied=1 still_vs=1\n");
                }
            } else if (back_stage == 3) {
                // Observe the actual stock result/challenger/track choice
                // transitions; no host-side menu injection or WRAM writes.
                const unsigned menu = g_ram[0x009fu];
                const unsigned trace = 0x100u + menu;
                if (trace != last_state) {
                    last_state = trace;
                    std::fprintf(stderr,
                        "UR_BALDOSA_VS_BACK_TRACE post_race frame=%u menu=%02x phase=%02x%02x active=%u players=%u stable=%u\n",
                        frame, menu, unsigned(g_ram[0x0054u]),
                        unsigned(g_ram[0x0053u]), unsigned(g_ram[0x0313u]),
                        g_handed_off_players, g_stock_main_reentry_stable);
                }
                if (stock_main_reentry_observed() &&
                        g_stock_main_reentry_stable >= kStockMainReentrySettleFrames) {
                    if (g_handed_off_players != 0u || g_handed_off_vs ||
                            g_handed_off_saw_race || g_two_seat_join.open())
                        std::abort();
                    std::fprintf(stderr,
                        "UR_BALDOSA_NAMED_VS stock_main_settled=1 authority_revoked=1\n");
                    back_stage = 4;
                    back_frame = frame;
                    if (!SDL_SetJoystickVirtualButton(
                            pads[0], SDL_GAMEPAD_BUTTON_EAST, true)) std::abort();
                    SDL_UpdateJoysticks();
                }
            }
            return;
        }
        if (back_stage != 0) std::abort();
        if (frame == 50u || frame == 52u) {
            const int i = frame == 50u ? 0 : 1;
            SDL_VirtualJoystickDesc desc;
            SDL_INIT_INTERFACE(&desc);
            desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
            desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
            desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
            desc.vendor_id = 0x1209;
            desc.product_id = static_cast<Uint16>(0x5581 + i);
            desc.name = i ? "UR named VS P2" : "UR named VS P1";
            const SDL_JoystickID id = SDL_AttachVirtualJoystick(&desc);
            pads[i] = id ? SDL_OpenJoystick(id) : nullptr;
            if (!pads[i]) std::abort();
            return;
        }
        if (frame == 88u && (!g_two_seat_join.open() || !g_vs_selected ||
                !g_two_seat_join.confirmed(0) || g_two_seat_join.confirmed(1) ||
                g_stock_target != -1)) std::abort();
        if (frame == 96u) {
            if (g_two_seat_join.open() || g_stock_target != -1 ||
                    g_tournament_panel_open || g_vs_selected) std::abort();
            std::fprintf(stderr, "UR_BALDOSA_NAMED_VS cancelled=1\n");
        }
        if (frame == 104u) {
            const auto* p1 = g_two_seat_join.candidate(0);
            const auto* p2 = g_two_seat_join.candidate(1);
            if (!g_two_seat_join.open() || !p1 || !p2 ||
                    p1->profile_id != "mike" || p2->profile_id != "martin" ||
                    p1->identity.rider_index != 0 || p2->identity.rider_index != 2 ||
                    g_two_seat_join.confirmed(0) || g_two_seat_join.confirmed(1) ||
                    g_vs_selected || g_tournament_selected || g_stock_target != -1)
                std::abort();
            std::fprintf(stderr, "UR_BALDOSA_NAMED_VS reopened_match=1 fresh_seats=1\n");
        }
        if (frame == 116u && (!g_tournament_selected || g_vs_selected ||
                g_tournament_panel_open || g_stock_target != -1)) std::abort();
        if (frame == 124u && (g_tournament_selected || g_vs_selected ||
                g_stock_target != -1)) std::abort();
        if (frame == 140u) {
            if (!g_two_seat_join.open() || !g_vs_selected ||
                    g_tournament_selected || g_tournament_panel_open ||
                    !g_two_seat_join.confirmed(0) || g_two_seat_join.confirmed(1) ||
                    g_stock_target != -1 || snesrecomp_desktop_product_seat_source(0) == -1 ||
                    snesrecomp_desktop_product_seat_source(1) == -1 ||
                    snesrecomp_desktop_product_seat_source(0) ==
                        snesrecomp_desktop_product_seat_source(1)) std::abort();
            std::fprintf(stderr, "UR_BALDOSA_NAMED_VS distinct_seats=1 p1_only=1\n");
        }
        struct Step { unsigned frame; int seat; SDL_GamepadButton button; };
        static constexpr Step steps[] = {
            {60u, 0, SDL_GAMEPAD_BUTTON_DPAD_DOWN},
            {64u, 0, SDL_GAMEPAD_BUTTON_DPAD_DOWN},
            {68u, 0, SDL_GAMEPAD_BUTTON_SOUTH},
            {76u, 0, SDL_GAMEPAD_BUTTON_DPAD_LEFT},
            {84u, 0, SDL_GAMEPAD_BUTTON_SOUTH},
            {92u, 0, SDL_GAMEPAD_BUTTON_EAST},
            {100u, 0, SDL_GAMEPAD_BUTTON_SOUTH},
            {112u, 0, SDL_GAMEPAD_BUTTON_DPAD_RIGHT},
            {120u, 0, SDL_GAMEPAD_BUTTON_DPAD_LEFT},
            {128u, 0, SDL_GAMEPAD_BUTTON_DPAD_LEFT},
            {136u, 0, SDL_GAMEPAD_BUTTON_SOUTH},
            {144u, 1, SDL_GAMEPAD_BUTTON_SOUTH},
        };
        for (const auto& step : steps) {
            if (frame != step.frame && frame != step.frame + 1u) continue;
            if (!pads[step.seat] || !SDL_SetJoystickVirtualButton(
                    pads[step.seat], step.button, frame == step.frame)) std::abort();
            return;
        }
#else
        std::abort();
#endif
        return;
    }
    // 54: anonymous Modern VS through the ordinary semantic P1 pad
    // handler. No stock route injection or guest state changes. The stock
    // script takes over only downstream of the real frontend handoff.
    if (std::strcmp(opt, "54") == 0) {
        const int button = frame == 60 || frame == 62 ? kGamepadBtn_DpadDown :
            frame == 64 ? kGamepadBtn_A :
            frame == 68 ? kGamepadBtn_DpadLeft :
            frame == 72 ? kGamepadBtn_A : -1;
        if (button < 0) return;
        if ((frame == 68 || frame == 72) && !g_unbound_two_player_warning_open)
            std::abort();
        if (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
            !ur_baldosa_modern_root_gamepad(0, button, 0)) std::abort();
        return;
    }
    // 50: select contextual Next Event with ordinary root keyboard edges.
    // 51: cancel after the restored Track Select, before active handoff.
    if (std::strcmp(opt, "50") == 0 || std::strcmp(opt, "51") == 0) {
        static unsigned step = 0, last_edge = 0;
        if (frame < 60 || (step && frame - last_edge < 20u)) return;
        int key = 0;
        if (step == 0 && g_visible && g_ram[0x009f] == 0xd7u)
            key = SDLK_RETURN;
        else if (step == 1 && g_tour_panel == 1)
            key = SDLK_UP;
        else if (step == 2 && g_tour_panel == 6)
            key = SDLK_RETURN;
        else if (step == 3 && std::strcmp(opt, "51") == 0 &&
                 g_tour_route.stage == ur::product::ModernTourContinueStage::SelectNextEvent)
            key = SDLK_ESCAPE;
        if (!key) return;
        if (!ur_baldosa_modern_root_key(key, 1) ||
            !ur_baldosa_modern_root_key(key, 0)) std::abort();
        ++step;
        last_edge = frame;
        std::fprintf(stderr, "UR_BALDOSA_TOUR_WITNESS mode=%s edge=%u panel=%u\n",
            opt, step, g_tour_panel);
        return;
    }
    // CI-only earned-tour routes. Use the ordinary desktop key handler,
    // including release; no direct route initiation or guest/SRAM edits.
    // 43 Resume, 44 confirmed Restart, 45 decline Restart, 46 interrupt
    // after stock rider confirmation (before the tour is selected).
    // 47 confirms Restart and interrupts at the same pre-settlement boundary.
    if (std::strcmp(opt, "43") == 0 || std::strcmp(opt, "44") == 0 ||
        std::strcmp(opt, "45") == 0 || std::strcmp(opt, "46") == 0 ||
        std::strcmp(opt, "47") == 0) {
        const bool interrupt_restart = std::strcmp(opt, "47") == 0;
        const bool restart = std::strcmp(opt, "44") == 0 || interrupt_restart;
        const bool decline = std::strcmp(opt, "45") == 0;
        const bool interrupt = std::strcmp(opt, "46") == 0;
        static unsigned step = 0, last_edge = 0;
        if (frame < 60 || (step && frame - last_edge < 20u)) return;
        int key = 0;
        if (step == 0 && g_ram[0x009f] == 0xd7u && g_visible) {
            key = SDLK_RETURN; // Play
        } else if (step == 1 && g_tour_panel == 1) {
            key = restart || decline ? SDLK_DOWN : SDLK_RETURN;
        } else if (step == 2 && (restart || decline) && g_tour_panel == 2) {
            key = SDLK_RETURN; // open confirmation
        } else if (step == 3 && (restart || decline) && g_tour_panel == 3) {
            key = decline ? SDLK_ESCAPE : SDLK_RETURN;
        } else if (step == 4 && decline && g_tour_panel == 2) {
            key = SDLK_ESCAPE; // close without starting a stock route
        } else if (((step == 2 && interrupt) || (step == 4 && interrupt_restart)) &&
                   native_tour_route_pending() &&
                   g_ram[0x009f] == 0x6du) {
            key = SDLK_ESCAPE;
        }
        if (!key) return;
        if (!ur_baldosa_modern_root_key(key, 1) ||
            !ur_baldosa_modern_root_key(key, 0)) std::abort();
        ++step;
        last_edge = frame;
        std::fprintf(stderr,
            "UR_BALDOSA_TOUR_WITNESS mode=%s edge=%u panel=%u\n",
            opt, step, g_tour_panel);
        return;
    }
    // CI selects the visible Records action via ordinary SDL key edges.
    // No saved-record path, input word or result is supplied by this fixture.
    if (std::strcmp(opt, "38") == 0) {
        int key = 0;
        if (frame == 60 || frame == 62 || frame == 64) key = SDLK_DOWN;
        else if (frame == 66) key = SDLK_RETURN;
        else if (frame >= 68 && g_records_open) {
            static unsigned requested_at = 0;
            static bool dismissed = false;
            if (!requested_at) {
                requested_at = frame;
                key = SDLK_RIGHT;
            } else if (!dismissed && g_records_modal_paused &&
                       frame - requested_at >= 40u) {
                // An unavailable replay leaves the modal open by design.
                // Exercise ordinary Back before the guest-frame quit script.
                // A valid replay must already have closed the modal itself.
                dismissed = true;
                key = SDLK_ESCAPE;
            }
        }
        if (!key) return;
        SDL_Event event{};
        event.type = SDL_KEYDOWN;
#if SNESRECOMP_SDL3
        event.key.key = key;
#else
        event.key.keysym.sym = key;
#endif
        if (SDL_PushEvent(&event) != 1) std::abort();
        event.type = SDL_KEYUP;
        if (SDL_PushEvent(&event) != 1) std::abort();
        return;
    }
    // Controlled host-root edge on an anonymous install. No created racer
    // is activated in this guest; a new process must load canonical SRAM.
    if (std::strcmp(opt, "4") == 0) {
        // No-argument real CMD-launcher acceptance only. The existing stock
        // profile creation smoke remains identical without this explicit
        // test-only environment flag. Exercise Quit in process one and Quit
        // again after the CMD launcher restarted the *same* native game.
        const char* launcher_probe =
            std::getenv("UR_BALDOSA_LAUNCHER_RESTART_SMOKE");
        const bool launcher_smoke = launcher_probe &&
            std::strcmp(launcher_probe, "1") == 0;
        int key = 0;
        if (!launcher_smoke) {
            // Separate opt-in, TEST ONLY: navigate to stock preset 1 and
            // confirm through the very same real root menu edges. Nothing
            // changes in the no-args launcher or default Mike acceptance.
            const char* preset_probe =
                std::getenv("UR_BALDOSA_FIRST_RACER_TEST_PRESET");
            const bool second_stock_preset = preset_probe &&
                std::strcmp(preset_probe, "1") == 0;
            key = frame == 60 ? SDLK_x :
                  second_stock_preset && frame == 61 ? SDLK_DOWN :
                  frame == (second_stock_preset ? 63u : 62u)
                      ? SDLK_RETURN : 0;
        } else if (ur_baldosa_modern_profile_selected_id()) {
            // Second game: no first-racer creation or stock-route input.
            key = frame == 90 ? SDLK_ESCAPE :
                  frame == 92 ? SDLK_RETURN : 0;
        } else {
            // First game: create; close modal; request Quit; confirm Quit.
            key = frame == 60 ? SDLK_x :
                  frame == 62 ? SDLK_RETURN :
                  (frame == 90 || frame == 92) ? SDLK_ESCAPE :
                  frame == 94 ? SDLK_RETURN : 0;
        }
        if (!key) return;
        SDL_Event event{};
        event.type = SDL_KEYDOWN;
#if SNESRECOMP_SDL3
        event.key.key = key;
#else
        event.key.keysym.sym = key;
#endif
        if (SDL_PushEvent(&event) != 1) std::abort();
        event.type = SDL_KEYUP;
        if (SDL_PushEvent(&event) != 1) std::abort();
        return;
    }
    // Distinct stock P2 profile from an already named P1 native guest.
    // Test-only SDL button edges; never an automatic profile/catalog
    // update, forged native result, or change to live original SRAM.
    if (std::strcmp(opt, "5") == 0 ||
        std::strcmp(opt, "6") == 0) {
        // Mode 6 additionally cancels the successful modal, then attempts
        // a stock Play command against the same STILL-OLD guest. The sticky
        // stale barrier must keep P1 on its original SRAM until restart.
        const bool selector_smoke = std::strcmp(opt, "6") == 0;
        if (selector_smoke && frame == 90) {
            if (!g_named_profile_stale || !g_existing_switch_saved ||
                !g_visible || g_stock_target != -1)
                std::abort();
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT "
                "existing_p1_stale_race_blocked=1\n");
            return;
        }
        // Test-only existing P2 creation selects Martin via X/Down/A,
        // matching the already-proven original 2P source picker exactly.
        // Mode 6's existing P1 selector path remains unchanged.
        const char* preset_probe =
            std::getenv("UR_BALDOSA_SECOND_RACER_TEST_PRESET");
        const bool source_martin = !selector_smoke && preset_probe &&
            std::strcmp(preset_probe, "2") == 0;
        const int key = frame == 60 ? SDLK_x :
                        source_martin && frame == 61 ? SDLK_DOWN :
                        frame == (source_martin ? 63u : 62u)
                            ? SDLK_RETURN :
                        selector_smoke && frame == 76 ? SDLK_ESCAPE :
                        selector_smoke && frame == 80 ? SDLK_RETURN : 0;
        if (!key) return;
        SDL_Event event{};
        event.type = SDL_KEYDOWN;
#if SNESRECOMP_SDL3
        event.key.key = key;
#else
        event.key.keysym.sym = key;
#endif
        if (SDL_PushEvent(&event) != 1) std::abort();
        event.type = SDL_KEYUP;
        if (SDL_PushEvent(&event) != 1) std::abort();
        return;
    }
    // Additional-profile setup and selection through the real native P1
    // handler. Test-only button edges, not actual USB hardware or guest writes.
    if (std::strcmp(opt, "41") == 0 || std::strcmp(opt, "42") == 0) {
        const bool add = std::strcmp(opt, "41") == 0;
        if (!add && frame == 90) {
            if (!g_named_profile_stale || !g_existing_switch_saved ||
                !g_visible || g_stock_target != -1) std::abort();
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT existing_p1_stale_race_blocked=1\n");
            return;
        }
        const int button = frame == 60 ? kGamepadBtn_X :
            frame == 62 ? (add ? kGamepadBtn_X : kGamepadBtn_DpadDown) :
            frame == 64 ? kGamepadBtn_A :
            !add && frame == 76 ? kGamepadBtn_B :
            !add && frame == 80 ? kGamepadBtn_A : -1;
        if (button < 0) return;
        if (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
            !ur_baldosa_modern_root_gamepad(0, button, 0))
            std::abort();
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT synthetic_multi_racer mode=%s button=%d\n",
            opt, button);
        return;
    }
    // Test-only mode 7 exercises the REAL P1 gamepad dispatch/physical-edge
    // owner for selecting an existing racer. It is semantic gamepad input,
    // NOT a physical USB/Bluetooth controller or artificial guest event.
    // The source guest cannot race after next-boot selection is committed.
    if (std::strcmp(opt, "7") == 0) {
        if (frame == 90) {
            if (!g_named_profile_stale || !g_existing_switch_saved ||
                !g_visible || g_stock_target != -1)
                std::abort();
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_ROOT "
                "existing_p1_stale_race_blocked=1\n");
            return;
        }
        const int button = frame == 60 ? kGamepadBtn_X :
                           frame == 62 ? kGamepadBtn_A :
                           frame == 76 ? kGamepadBtn_B :
                           frame == 80 ? kGamepadBtn_A : -1;
        if (button < 0) return;
        if (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
            !ur_baldosa_modern_root_gamepad(0, button, 0))
            std::abort();
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT synthetic_p1_switch_gamepad=%d\n",
            button);
        return;
    }
    // Test-only first and second profile creation via the already-shipping
    // P1 native gamepad handler: X, (P2 Down), A. Preserve the old keyboard
    // fixture modes 4/5 and the P1 gamepad selector mode 7 unchanged.
    // These inputs are semantic controller edges, never synthetic guest
    // writes, a fake achievement or a physical-controller certification.
    if (std::strcmp(opt, "8") == 0 || std::strcmp(opt, "9") == 0) {
        const bool first_racer = std::strcmp(opt, "8") == 0;
        const int button = frame == 60 ? kGamepadBtn_X :
                           !first_racer && frame == 61
                               ? kGamepadBtn_DpadDown :
                           frame == (first_racer ? 62u : 63u)
                               ? kGamepadBtn_A : -1;
        if (button < 0) return;
        const char* const action =
            button == kGamepadBtn_X ? "X" :
            button == kGamepadBtn_DpadDown ? "DPAD_DOWN" : "A";
        if (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
            !ur_baldosa_modern_root_gamepad(0, button, 0))
            std::abort();
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT "
            "synthetic_profile_gamepad mode=%s button=%s\n", opt, action);
        return;
    }
    // Test-only no-argument extracted Windows CMD startup route:
    // actually dispatch native P1 gamepad X/A then B/B/A to create Mike,
    // quit and let the unchanged CMD launcher detect the new selector.
    // Its second unmodified native process receives B/A to quit after
    // validating the newly booted named SRAM. No --script/ROM argument,
    // synthetic result, guest write, or second launcher implementation.
    if (std::strcmp(opt, "10") == 0) {
        const char* launcher = std::getenv(
            "UR_BALDOSA_LAUNCHER_RESTART_SMOKE");
        if (!launcher || std::strcmp(launcher, "1") != 0) return;
        const char* selected = ur_baldosa_modern_profile_selected_id();
        const bool named = selected && *selected;
        const int button = named
            ? (frame == 90 ? kGamepadBtn_B :
               frame == 92 ? kGamepadBtn_A : -1)
            : (frame == 60 ? kGamepadBtn_X :
               frame == 62 ? kGamepadBtn_A :
               (frame == 90 || frame == 92) ? kGamepadBtn_B :
               frame == 94 ? kGamepadBtn_A : -1);
        if (button < 0) return;
        const char* action = button == kGamepadBtn_X ? "X" :
                             button == kGamepadBtn_B ? "B" : "A";
        if (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
            !ur_baldosa_modern_root_gamepad(0, button, 0))
            std::abort();
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT noargs_launcher_gamepad "
            "profile=%s button=%s\n",
            named ? "mike" : "anonymous", action);
        return;
    }
    // CI-only mode 12 drives the real native OPTIONS journey through the
    // production P1 gamepad handler: Down x4 and A open OPTIONS; RIGHT
    // changes Display to borderless; Down + RIGHT moves VSync to adaptive;
    // Down + LEFT lowers Volume to 90; Down + A opens the Controls page,
    // B closes it, B closes OPTIONS, then B / A confirms Quit so the
    // normal host shutdown persists nothing it has not already saved.
    // Semantic pad edges only: not physical controller acceptance.
    // Mode 48 follows the same Options journey, visiting all six pad
    // and four keyboard readback pages with semantic D-pad edges.
    const bool pad_pages_probe = std::strcmp(opt, "48") == 0;
    if (std::strcmp(opt, "12") == 0 || pad_pages_probe) {
        // Separate cold/rebind journey: no volume or display change can
        // rewrite the fixture config before the production swap transaction.
        if (const char* stage = pad_pages_probe
                ? std::getenv("UR_BALDOSA_QA_PAD_SWAP_STAGE") : nullptr) {
            const bool swap = std::strcmp(stage, "swap") == 0;
            const bool pair = std::strcmp(stage, "pair") == 0;
            const bool move = std::strcmp(stage, "move") == 0;
            if (!swap && !pair && !move && std::strcmp(stage, "cold") != 0) std::abort();
            const int button = move ?
                (frame >= 60 && frame <= 63 ? kGamepadBtn_DpadDown :
                 frame == 64 ? kGamepadBtn_A :
                 frame >= 66 && frame <= 68 ? kGamepadBtn_DpadDown :
                 frame == 70 ? kGamepadBtn_A :
                 frame == 72 ? kGamepadBtn_DpadRight :
                 frame == 74 || frame == 86 ? kGamepadBtn_A :
                 frame == 90 || frame == 92 || frame == 94 ? kGamepadBtn_B :
                 frame == 96 ? kGamepadBtn_A : -1) : pair ?
                (frame >= 60 && frame <= 63 ? kGamepadBtn_DpadDown :
                 frame == 64 ? kGamepadBtn_A :
                 frame >= 66 && frame <= 68 ? kGamepadBtn_DpadDown :
                 frame == 70 ? kGamepadBtn_A :
                 frame == 72 ? kGamepadBtn_DpadRight :
                 frame == 74 || frame == 82 || frame == 84 ? kGamepadBtn_A :
                 frame == 90 || frame == 92 || frame == 94 ? kGamepadBtn_B :
                 frame == 96 ? kGamepadBtn_A : -1) :

                frame >= 60 && frame <= 63 ? kGamepadBtn_DpadDown :
                frame == 64 ? kGamepadBtn_A :
                frame >= 66 && frame <= 68 ? kGamepadBtn_DpadDown :
                frame == 70 ? kGamepadBtn_A :
                frame == 72 ? kGamepadBtn_DpadRight :
                swap && (frame == 74 || frame == 78 || frame == 80 ||
                         frame == 86 || frame == 88) ? kGamepadBtn_A :
                swap && frame == 76 ? kGamepadBtn_B :
                (swap ? frame >= 82 && frame <= 84 :
                        frame >= 74 && frame <= 76) ? kGamepadBtn_DpadRight :
                frame == 90 || frame == 92 || frame == 94 ? kGamepadBtn_B :
                frame == 96 ? kGamepadBtn_A : -1;
            if (pair && frame == 73) {
                const auto before = native_pad_snapshot();
                // An unavailable source must not confirm the old South selection.
                const auto tap_invalid = [](int b) {
                    if (!ur_baldosa_modern_root_gamepad(0, b, 1) ||
                        !ur_baldosa_modern_root_gamepad(0, b, 0)) std::abort();
                };
                tap_invalid(kGamepadBtn_L3);
                tap_invalid(kGamepadBtn_A);
                if (!g_pad_selection_invalid || g_pad_swap_confirm ||
                    g_pad_swap_first != kGamepadBtn_A || native_pad_snapshot() != before)
                    std::abort();
                std::fprintf(stderr, "UR_BALDOSA_OPTIONS_PAD_INVALID source_blocked=1\n");
                // Direct source pick, followed by the existing directional
                // selection back to South. No mapping publication yet.
                if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_X, 1) ||
                    !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_X, 0) ||
                    g_pad_swap_first != kGamepadBtn_X || g_pad_swap_confirm ||
                    native_pad_snapshot() != before) std::abort();
                for (int i = 0; i < 2; ++i)
                    if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_DpadUp, 1) ||
                        !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_DpadUp, 0))
                        std::abort();
                if (g_pad_swap_first != kGamepadBtn_A) std::abort();
                // Start arms capture, not confirmation. A button pressed
                // before the initiator is released must not select.
                const auto edge = [](int b, int p) {
                    if (!ur_baldosa_modern_root_gamepad(0, b, p)) std::abort();
                };
                const auto tap = [&](int b) { edge(b, 1); edge(b, 0); };
                edge(kGamepadBtn_Start, 1);
                tap(kGamepadBtn_DpadUp);
                if (!g_pad_capture_armed || g_pad_swap_first != kGamepadBtn_A)
                    std::abort();
                edge(kGamepadBtn_Start, 0);
                tap(kGamepadBtn_DpadUp);
                if (g_pad_capture_armed || g_pad_swap_first != kGamepadBtn_DpadUp)
                    std::abort();
                tap(kGamepadBtn_Start);
                tap(kGamepadBtn_Start);
                if (g_pad_capture_armed || g_pad_swap_first != kGamepadBtn_Start)
                    std::abort();
                tap(kGamepadBtn_Start);
                tap(kGamepadBtn_B);
                if (g_pad_capture_armed || g_pad_swap_first != kGamepadBtn_B ||
                    !g_options.controls_help) std::abort();
                tap(kGamepadBtn_Start);
                tap(kGamepadBtn_A);
                if (g_pad_capture_armed || g_pad_swap_first != kGamepadBtn_A ||
                    g_pad_swap_confirm || native_pad_snapshot() != before)
                    std::abort();
                std::fprintf(stderr, "UR_BALDOSA_OPTIONS_PAD_CAPTURE navigation=1 selection_only=1\n");
                return;
            }
            if ((pair || move) && frame == 76) {
                const int direct = pair ? kGamepadBtn_Back : kGamepadBtn_L3;
                if (!g_pad_swap_confirm) std::abort();
                const auto before = *g_pad_swap_confirm;
                if (pair) {
                    const auto tap = [](int b) {
                        if (!ur_baldosa_modern_root_gamepad(0, b, 1) ||
                            !ur_baldosa_modern_root_gamepad(0, b, 0)) std::abort();
                    };
                    // Selecting the source again as destination is invalid.
                    // Confirm must not publish the earlier destination.
                    tap(kGamepadBtn_Start);
                    tap(kGamepadBtn_A);
                    tap(kGamepadBtn_A);
                    if (!g_pad_selection_invalid || !g_pad_swap_confirm ||
                        *g_pad_swap_confirm != before || native_pad_snapshot() != before)
                        std::abort();
                    std::fprintf(stderr, "UR_BALDOSA_OPTIONS_PAD_INVALID destination_blocked=1\n");
                    tap(kGamepadBtn_Start);
                    tap(kGamepadBtn_B);
                    if (g_pad_selection_invalid || g_pad_capture_armed || !g_pad_swap_confirm ||
                        g_pad_swap_second != kGamepadBtn_B ||
                        *g_pad_swap_confirm != before || native_pad_snapshot() != before)
                        std::abort();
                    std::fprintf(stderr, "UR_BALDOSA_OPTIONS_PAD_CAPTURE destination=EAST\n");
                }
                if (!ur_baldosa_modern_root_gamepad(0, direct, 1) ||
                    g_pad_swap_second != direct ||
                    !ur_baldosa_modern_root_gamepad(0, direct, 1) ||
                    !ur_baldosa_modern_root_gamepad(0, direct, 0) ||
                    !g_pad_swap_confirm || *g_pad_swap_confirm != before ||
                    native_pad_snapshot() != before) std::abort();
                std::fprintf(stderr, "UR_BALDOSA_OPTIONS_PAD_DIRECT destination=%s\n",
                             kNativePadNames[direct]);
                return;
            }
            if (pair && frame == 88) {
                // A direct pick held across closing the editor must retain
                // its release ownership without committing another edit.
                if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_Back, 1) ||
                    g_pad_swap_confirm || g_pad_swap_first != kGamepadBtn_Back)
                    std::abort();
                return;
            }
            if (pair && frame == 91) {
                if (g_options.controls_help ||
                    !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_Back, 0) ||
                    g_pad_direct_owned[kGamepadBtn_Back]) std::abort();
                return;
            }
            if (pair && frame == 82) {
                // Hold the real configuration lock over the first explicit
                // confirmation. No mock mapping or forced result: exercise
                // the actual publisher and retain the pair for frame 84.
                const char* config = snesrecomp_desktop_product_pad_config();
                if (!config || !*config || !g_pad_swap_confirm) std::abort();
                const std::filesystem::path path(config);
                const auto before = ur::product::pad_swap_detail::read_config(path);
                const auto snapshot = *g_pad_swap_confirm;
                const int first = g_pad_swap_first, second = g_pad_swap_second;
                ur::product::TournamentLaunchPathLock lock(path, true);
                if (!before || !lock.acquired() ||
                    !ur_baldosa_modern_root_gamepad(0, button, 1) ||
                    !ur_baldosa_modern_root_gamepad(0, button, 0) ||
                    !g_pad_swap_confirm || *g_pad_swap_confirm != snapshot ||
                    g_pad_swap_first != first || g_pad_swap_second != second ||
                    std::strcmp(g_pad_swap_status, "CONFIG BUSY") != 0 ||
                    native_pad_snapshot() != snapshot ||
                    ur::product::pad_swap_detail::read_config(path) != before)
                    std::abort();
                return;
            }
            if (button >= 0 &&
                (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
                 !ur_baldosa_modern_root_gamepad(0, button, 0))) std::abort();
            return;
        }
        // Synthetic scancode edges through the production capture handler.
        // No physical-keyboard certification or substitute mapping table.
        if (const char* stage = pad_pages_probe
                ? std::getenv("UR_BALDOSA_QA_KEY_EDIT_STAGE") : nullptr) {
            const bool save = std::strcmp(stage, "save") == 0;
            if (!save && std::strcmp(stage, "cold") != 0) std::abort();
            const auto tap = [](int b) {
                if (!ur_baldosa_modern_root_gamepad(0, b, 1) ||
                    !ur_baldosa_modern_root_gamepad(0, b, 0)) std::abort();
            };
            if (frame == 80) {
                if (!native_key_editor_active() || g_options.controls_page != 7 ||
                    g_key_row != 0) std::abort();
                const auto before = native_key_snapshot();
                const char* config = keybinds_product_config_path();
                if (!config || !*config) std::abort();
                const std::filesystem::path path(config);
                const auto bytes = ur::product::pad_swap_detail::read_config(path);
                if (!bytes) std::abort();
                if (!save) {
                    std::fprintf(stderr, "UR_BALDOSA_KEY_PROBE cold=%d cleared=%d\n", before[0], before[1]);
                    return;
                }
                if (!SDL_GetKeyboardFocus()) {
                    std::fprintf(stderr, "UR_BALDOSA_KEY_PROBE no_keyboard_focus\n");
                    std::abort();
                }
                int replacement = 0;
                for (int code = SDL_SCANCODE_F1; code <= SDL_SCANCODE_F12; ++code) {
                    const char* name = SDL_GetScancodeName(static_cast<SDL_Scancode>(code));
                    if (name && *name &&
                        native_key_decode(name) == std::optional<int>(code) &&
                        std::find(before.begin(), before.end(), code) == before.end() &&
                        keybinds_product_pair_released(before[0], code)) {
                        replacement = code;
                        break;
                    }
                }
                if (!replacement) std::abort();
                const auto edge = [](int code, bool down) {
                    if (!native_key_capture(code, down, false)) std::abort();
                };
                // Arm and cancel without altering the file or live table.
                tap(kGamepadBtn_A);
                if (!g_key_edit) std::abort();
                edge(SDL_SCANCODE_ESCAPE, true);
                edge(SDL_SCANCODE_ESCAPE, false);
                if (g_key_edit || native_key_snapshot() != before ||
                    ur::product::pad_swap_detail::read_config(path) != bytes)
                    std::abort();
                tap(kGamepadBtn_A);
                if (!g_key_edit || !g_key_wait.empty()) std::abort();
                edge(replacement, true);
                if (!g_key_edit || g_key_edit->replacement != replacement ||
                    !g_key_owned.count(replacement)) std::abort();
                edge(replacement, false);
                if (g_key_owned.count(replacement) || native_key_snapshot() != before ||
                    ur::product::pad_swap_detail::read_config(path) != bytes)
                    std::abort();
                {
                    ur::product::TournamentLaunchPathLock lock(path, true);
                    if (!lock.acquired()) std::abort();
                    tap(kGamepadBtn_A);
                    if (!g_key_edit || std::strcmp(g_key_status, "CONFIG BUSY / RETRY") ||
                        native_key_snapshot() != before ||
                        ur::product::pad_swap_detail::read_config(path) != bytes)
                        std::abort();
                }
                const auto parsed = ur::product::keyboard_edit_detail::parse(*bytes, native_key_decode);
                if (!parsed) std::abort();
                std::string wanted_bytes = *bytes;
                wanted_bytes.replace(parsed->offset[0], parsed->length[0], g_key_edit->name);
                auto wanted = before;
                wanted[0] = replacement;
                tap(kGamepadBtn_A);
                if (g_key_edit || std::strcmp(g_key_status, "KEY SAVED") ||
                    native_key_snapshot() != wanted ||
                    ur::product::pad_swap_detail::read_config(path) !=
                        std::optional<std::string>(wanted_bytes))
                    std::abort();
                // Clear a different bound row through the list action. Cancel
                // first, then confirm; prove only its value bytes change.
                tap(kGamepadBtn_DpadDown);
                if (g_key_row != 1 || wanted[1] == SDL_SCANCODE_UNKNOWN)
                    std::abort();
                edge(SDL_SCANCODE_DELETE, true);
                edge(SDL_SCANCODE_DELETE, false);
                if (!g_key_edit || g_key_edit->replacement != SDL_SCANCODE_UNKNOWN ||
                    std::strcmp(g_key_status, "CONFIRM CLEAR KEY?")) std::abort();
                edge(SDL_SCANCODE_ESCAPE, true);
                edge(SDL_SCANCODE_ESCAPE, false);
                if (g_key_edit || native_key_snapshot() != wanted ||
                    ur::product::pad_swap_detail::read_config(path) !=
                        std::optional<std::string>(wanted_bytes)) std::abort();
                // Initiate clear using only the controller. A duplicate
                // down must remain owned without replacing the snapshot.
                if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_X, 1) ||
                    !g_key_edit || !g_pad_direct_owned[kGamepadBtn_X] ||
                    g_key_edit->replacement != SDL_SCANCODE_UNKNOWN ||
                    std::strcmp(g_key_status, "CONFIRM CLEAR KEY?")) std::abort();
                const auto clear_snapshot = g_key_edit->live;
                if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_X, 1) ||
                    !g_key_edit || g_key_edit->live != clear_snapshot ||
                    !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_X, 0) ||
                    g_pad_direct_owned[kGamepadBtn_X] ||
                    native_key_snapshot() != wanted ||
                    ur::product::pad_swap_detail::read_config(path) !=
                        std::optional<std::string>(wanted_bytes)) std::abort();
                const auto clear_parsed = ur::product::keyboard_edit_detail::parse(
                    wanted_bytes, native_key_decode);
                if (!g_key_edit || !clear_parsed) std::abort();
                wanted_bytes.replace(clear_parsed->offset[1], clear_parsed->length[1], "None");
                wanted[1] = SDL_SCANCODE_UNKNOWN;
                tap(kGamepadBtn_A);
                if (g_key_edit || std::strcmp(g_key_status, "KEY SAVED") ||
                    native_key_snapshot() != wanted ||
                    ur::product::pad_swap_detail::read_config(path) !=
                        std::optional<std::string>(wanted_bytes)) std::abort();
                edge(SDL_SCANCODE_DELETE, true);
                edge(SDL_SCANCODE_DELETE, false);
                if (g_key_edit || std::strcmp(g_key_status, "ALREADY UNBOUND") ||
                    native_key_snapshot() != wanted ||
                    ur::product::pad_swap_detail::read_config(path) !=
                        std::optional<std::string>(wanted_bytes)) std::abort();
                tap(kGamepadBtn_X);
                if (g_key_edit || std::strcmp(g_key_status, "ALREADY UNBOUND") ||
                    native_key_snapshot() != wanted ||
                    ur::product::pad_swap_detail::read_config(path) !=
                        std::optional<std::string>(wanted_bytes)) std::abort();
                std::fprintf(stderr, "UR_BALDOSA_KEY_PROBE saved=%d cancelled=1 busy_retry=1 exact_bytes=1 cleared=0 clear_cancelled=1 clear_exact_bytes=1 pad_clear=1\n",
                             replacement);
                return;
            }
            const int button =
                frame >= 60 && frame <= 63 ? kGamepadBtn_DpadDown :
                frame == 64 ? kGamepadBtn_A :
                frame >= 66 && frame <= 68 ? kGamepadBtn_DpadDown :
                frame == 70 ? kGamepadBtn_A :
                frame >= 72 && frame <= 78 ? kGamepadBtn_DpadRight :
                frame == 90 || frame == 92 || frame == 94 ? kGamepadBtn_B :
                frame == 96 ? kGamepadBtn_A : -1;
            if (button >= 0) tap(button);
            return;
        }
        if (const char* stage = std::getenv("UR_BALDOSA_QA_OUTPUT_OPTIONS_STAGE")) {
            using namespace ur::product;
            const bool save = std::strcmp(stage, "save") == 0;
            if (!save && std::strcmp(stage, "cold") != 0) std::abort();
            const auto tap = [](int button) {
                if (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
                    !ur_baldosa_modern_root_gamepad(0, button, 0)) std::abort();
            };
            if (frame >= 60 && frame <= 63) tap(kGamepadBtn_DpadDown);
            else if (frame == 64) tap(kGamepadBtn_A);
            else if (frame == 66 && save) tap(kGamepadBtn_DpadLeft);
            else if (frame == 68) {
                if (!g_options.open || !baldosa_options_output_visible(g_options))
                    std::abort();
                tap(kGamepadBtn_DpadUp); // wrap from Display to Output
                if (g_options.selected != BaldosaOptionsRow::Output) std::abort();
            } else if (frame == 70) {
                auto live = baldosa_options_live_output(g_options);
                if (!live || !g_options.persisted) {
                    std::fprintf(stderr,
                        "UR_BALDOSA_OUTPUT_PROBE stage=%s unavailable live=%d persisted=%d display=%d vsync=%d\n",
                        stage, static_cast<int>(live.has_value()),
                        static_cast<int>(g_options.persisted.has_value()),
                        static_cast<int>(g_options.display), static_cast<int>(g_options.vsync));
                    std::abort();
                }
                if (save) {
                    if (live->kind != HostOutputResolutionKind::Native) std::abort();
#if SNESRECOMP_SDL3
                    // Independently identify the desktop pixel size before
                    // changing modes; the host readback verifies the applied
                    // exclusive mode against actual display and window pixels.
                    int count = 0, native_w = 0, native_h = 0;
                    SDL_Window** windows = SDL_GetWindows(&count);
                    int fullscreen_windows = 0;
                    for (int i = 0; windows && i < count; ++i) {
                        if (!(SDL_GetWindowFlags(windows[i]) & SDL_WINDOW_FULLSCREEN)) continue;
                        ++fullscreen_windows;
                        if (!SDL_GetWindowSizeInPixels(windows[i], &native_w, &native_h))
                            std::abort();
                    }
                    SDL_free(windows);
                    if (fullscreen_windows != 1 || native_w <= 0 || native_h <= 0)
                        std::abort();
                    const auto choices = build_output_resolution_choices(
                        g_options.host.output_modes(g_options.host.ctx));
                    if (choices.size() < 2) std::abort();
                    // Prefer the first advertised distinct size. At most one
                    // explicit choice can equal the desktop dimensions.
                    std::size_t selected = 1;
                    if (choices.size() > 2 && choices[1].width == native_w &&
                        choices[1].height == native_h) selected = 2;
                    const auto expected = choices[selected];
                    for (std::size_t i = 1; i <= selected; ++i) {
                        tap(kGamepadBtn_DpadRight);
                        live = baldosa_options_live_output(g_options);
                        if (!live || !(*live == choices[i]) ||
                            g_options.status != BaldosaOptionsStatus::Saved)
                            std::abort();
                    }
                    if (!g_options.persisted ||
                        !(g_options.persisted->settings.output_resolution == expected))
                        std::abort();
                    std::fprintf(stderr,
                        "UR_BALDOSA_OUTPUT_PROBE save=%dx%d native=%dx%d distinct=%d\n",
                        live->width, live->height, native_w, native_h,
                        live->width != native_w || live->height != native_h);
#else
                    std::abort();
#endif
                } else {
                    const auto& saved = g_options.persisted->settings;
                    const char* notice = baldosa_options_standing_notice(g_options);
                    if (live->kind != HostOutputResolutionKind::Explicit ||
                        !(*live == saved.output_resolution) || *notice) {
                        std::fprintf(stderr,
                            "UR_BALDOSA_OUTPUT_PROBE cold_mismatch live=%dx%d kind=%d "
                            "saved=%dx%d display=%d/%d vsync=%d/%d notice=%s\n",
                            live->width, live->height, static_cast<int>(live->kind),
                            saved.output_resolution.width, saved.output_resolution.height,
                            static_cast<int>(g_options.display), static_cast<int>(saved.display_mode),
                            static_cast<int>(g_options.vsync), static_cast<int>(saved.vsync_mode),
                            notice);
                        std::abort();
                    }
                    std::fprintf(stderr, "UR_BALDOSA_OUTPUT_PROBE cold=%dx%d\n",
                        live->width, live->height);
                }
                const auto rows = baldosa_options_row_texts(g_options);
                const auto& row = rows[baldosa_options_selected_index(g_options)];
                if (row.label != "OUTPUT" || !row.adjustable ||
                    row.value != std::to_string(live->width) + "x" +
                                 std::to_string(live->height)) {
                    std::fprintf(stderr,
                        "UR_BALDOSA_OUTPUT_PROBE stage=%s row_mismatch label=%s value=%s adjustable=%d selected=%zu live=%dx%d\n",
                        stage, row.label.c_str(), row.value.c_str(), static_cast<int>(row.adjustable),
                        baldosa_options_selected_index(g_options), live->width, live->height);
                    std::abort();
                }
            } else if (frame == 80 || frame == 90) tap(kGamepadBtn_B);
            else if (frame == 92) tap(kGamepadBtn_A);
            return;
        }
        if (const char* stage = std::getenv("UR_BALDOSA_QA_MOTION_OPTIONS_STAGE")) {
            const bool save = std::strcmp(stage, "save") == 0;
            if (!save && std::strcmp(stage, "cold") != 0) std::abort();
            // Anonymous racer: Up wraps through Widescreen and Focus Pause to Motion.
            const int button =
                frame >= 60 && frame <= 63 ? kGamepadBtn_DpadDown :
                frame == 64 ? kGamepadBtn_A :
                frame >= 65 && frame <= 67 ? kGamepadBtn_DpadUp :
                save && frame == 68 ? kGamepadBtn_DpadRight :
                frame == 70 ? kGamepadBtn_DpadDown :
                save && frame == 72 ? kGamepadBtn_DpadRight :
                frame == 80 || frame == 90 ? kGamepadBtn_B :
                frame == 92 ? kGamepadBtn_A : -1;
            if (button >= 0 &&
                (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
                 !ur_baldosa_modern_root_gamepad(0, button, 0))) std::abort();
            return;
        }
        if (std::getenv("UR_BALDOSA_QA_WIDE_OPTIONS_SAVE")) {
            // Fresh anonymous, windowed Options: Widescreen is the last row.
            if (frame == 68 &&
                g_options.selected != ur::product::BaldosaOptionsRow::Widescreen)
                std::abort();
            const int button =
                frame >= 60 && frame <= 63 ? kGamepadBtn_DpadDown :
                frame == 64 ? kGamepadBtn_A :
                frame == 66 ? kGamepadBtn_DpadUp :
                frame == 68 ? kGamepadBtn_DpadRight :
                frame == 80 || frame == 90 ? kGamepadBtn_B :
                frame == 92 ? kGamepadBtn_A : -1;
            if (button >= 0 &&
                (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
                 !ur_baldosa_modern_root_gamepad(0, button, 0))) std::abort();
            return;
        }
        if (const char* steps = std::getenv("UR_BALDOSA_QA_GHOST_OPTIONS_STEPS")) {
            const int count = std::atoi(steps);
            if (count < 0 || count > 2) std::abort();
            const int button =
                frame >= 60 && frame <= 63 ? kGamepadBtn_DpadDown :
                frame == 64 ? kGamepadBtn_A :
                frame == 66 ? kGamepadBtn_DpadUp :
                (frame == 68 && count >= 1) || (frame == 70 && count >= 2) ? kGamepadBtn_DpadRight :
                frame == 80 || frame == 90 ? kGamepadBtn_B :
                frame == 92 ? kGamepadBtn_A : -1;
            if (button >= 0 &&
                (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
                 !ur_baldosa_modern_root_gamepad(0, button, 0))) std::abort();
            return;
        }
        const int button =
            frame >= 60 && frame <= 63 ? kGamepadBtn_DpadDown :
            frame == 64 ? kGamepadBtn_A :
            frame == 66 ? kGamepadBtn_DpadRight :
            frame == 68 ? kGamepadBtn_DpadDown :
            frame == 70 ? kGamepadBtn_DpadRight :
            frame == 72 ? kGamepadBtn_DpadDown :
            frame == 74 ? kGamepadBtn_DpadLeft :
            frame == 76 ? kGamepadBtn_DpadDown :
            frame == 78 ? kGamepadBtn_A :
            pad_pages_probe && frame >= 79 && frame <= 88 ? kGamepadBtn_DpadRight :
            (pad_pages_probe ? frame == 90 || frame == 92 || frame == 94 :
                               frame == 80 || frame == 82 || frame == 90) ? kGamepadBtn_B :
            (pad_pages_probe ? frame == 96 : frame == 92) ? kGamepadBtn_A : -1;
        if (button < 0) return;
        if (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
            !ur_baldosa_modern_root_gamepad(0, button, 0))
            std::abort();
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT options_gamepad frame=%u button=%d\n",
            frame, button);
        return;
    }
    // CI-only mode 25: drive title -> existing root via the REAL desktop
    // keyboard Enter handler, including edge release. No SDL key event
    // shortcut, guest input injection or bypass of Modern title ownership.
    if (std::strcmp(opt, "25") == 0) {
        if (frame != 60) return;
        if (!ur_baldosa_modern_root_key(SDLK_RETURN, 1) ||
            !ur_baldosa_modern_root_key(SDLK_RETURN, 0))
            std::abort();
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_TITLE native_keyboard_enter=1 frame=%u\n", frame);
        return;
    }
    // CI-only mode 26: prove real gamepad START independently from A.
    // Do not replace the gamepad handler or type guest SRAM/WRAM bytes.
    if (std::strcmp(opt, "26") == 0) {
        if (frame != 60) return;
        if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_Start, 1) ||
            !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_Start, 0))
            std::abort();
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_TITLE native_p1_start_button=1 frame=%u\n", frame);
        return;
    }
    // CI-only mode 23: full two-process NAMED-P1 original attract to real
    // source gameplay. First process created a canonical named racer through
    // the shipping P1 X/A frontend. This second process boots that actual
    // typed profile and shares the source D7/60-settle title journey with 20.
    // Do not fake guest/menu/profile data; use the existing source router.
    if (std::strcmp(opt, "23") == 0) {
        if (frame == 1600) {
            if (!g_original_attract_visible ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1))
                std::abort();
        } else if (frame == 1602) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
                std::abort();
        } else if (frame == 1660) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
                std::abort();
        } else if (frame == 1710 || frame == 3770) {
            if (!g_visible || ur::product::modern_title_active(g_title) ||
                original_stock_attract_source_ready() ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0) ||
                g_stock_target != -1 || g_named_profile_stale)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT named_play_denied=1 frame=%u source_admitted=0 guest_writes=0\n",
                frame);
        } else if (frame == 3900) {
            const char* profile = ur_baldosa_modern_profile_selected_id();
            if (!g_visible || ur::product::modern_title_active(g_title) ||
                !original_stock_attract_source_ready() || !profile ||
                !*profile || !named_profile_still_playable() ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0) ||
                g_stock_target != 0 || g_named_profile_stale)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT named_play_requested=1 frame=%u source_main=d7 source_stable=60\n",
                frame);
        }
        return;
    }
    // CI-only mode 21: actual native keyboard Enter wakes stock demo,
    // is consumed, and only a separate Enter enters Modern root.
    if (std::strcmp(opt, "21") == 0) {
        if (frame == 1600) {
            if (!g_original_attract_visible ||
                !ur_baldosa_modern_root_key(SDLK_RETURN, 1) ||
                !g_visible || !ur::product::modern_title_active(g_title))
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT keyboard_wake_consumed=1 frame=%u\n", frame);
        } else if (frame == 1602) {
            if (!ur_baldosa_modern_root_key(SDLK_RETURN, 0))
                std::abort();
        } else if (frame == 1640) {
            if (!g_visible || !ur::product::modern_title_active(g_title) ||
                g_stock_target != -1)
                std::abort();
        } else if (frame == 1660) {
            if (!ur_baldosa_modern_root_key(SDLK_RETURN, 1) ||
                !ur_baldosa_modern_root_key(SDLK_RETURN, 0))
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT separate_keyboard_confirm=1 frame=%u\n", frame);
        } else if (frame == 1690) {
            if (!g_visible || ur::product::modern_title_active(g_title) ||
                g_stock_target != -1)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT reached_root=1 frame=%u no_stock_route=1\n", frame);
        }
        return;
    }
    // CI-only mode 22: unjoined P2 can wake true original demo, but does
    // not own P1 selection. A distinct P1 A remains required for root entry.
    if (std::strcmp(opt, "22") == 0) {
        // Read-only original guest P2 word ($030F/$0310), not a host
        // event-consumption claim. Probe after wake, release and an
        // unrelated P2 B press, without changing guest or input state.
        if (frame == 1599 || frame == 1601 || frame == 1603 || frame == 1643) {
            const char* stage = frame == 1599 ? "baseline" :
                frame == 1601 ? "after_wake" :
                frame == 1603 ? "after_release" : "after_other";
            const unsigned word = static_cast<unsigned>(g_ram[0x030fu]) |
                (static_cast<unsigned>(g_ram[0x0310u]) << 8);
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT p2_guest_word stage=%s frame=%u value=%04x source=wr030f-0310\n",
                stage, frame, word);
        }
        // The historical direct-callback wake remains a control. In the
        // opt-in mapped-word witness, a *different* B arrives through a real
        // SDL3 virtual seat-2 device and the ordinary event pump.
#if SNESRECOMP_SDL3
        const bool mapped_p2_probe =
            std::getenv("UR_BALDOSA_PRODUCT_INPUT_ISOLATION_DIAGNOSTICS") != nullptr;
        static SDL_Joystick* p1_pad = nullptr;
        static SDL_Joystick* p2_pad = nullptr;
        if (mapped_p2_probe && (frame == 1570u || frame == 1572u)) {
            SDL_VirtualJoystickDesc desc;
            SDL_INIT_INTERFACE(&desc);
            desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
            desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
            desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
            desc.vendor_id = 0x1209;
            desc.product_id = frame == 1570u ? 0x5571 : 0x5572;
            desc.name = frame == 1570u ? "UR attract seat 1" : "UR attract seat 2";
            const SDL_JoystickID id = SDL_AttachVirtualJoystick(&desc);
            SDL_Joystick*& pad = frame == 1570u ? p1_pad : p2_pad;
            pad = id ? SDL_OpenJoystick(id) : nullptr;
            if (!pad) std::abort();
            return;
        }
        if (mapped_p2_probe && frame == 1590u &&
            (!p1_pad || !p2_pad ||
             snesrecomp_desktop_product_seat_source(0) == -1 ||
             snesrecomp_desktop_product_seat_source(1) == -1))
            std::abort();
#endif
        if (frame == 1600) {
            if (!g_original_attract_visible ||
                !ur_baldosa_modern_root_gamepad(1, kGamepadBtn_A, 1) ||
                !g_visible || !ur::product::modern_title_active(g_title))
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT p2_wake_consumed=1 frame=%u\n", frame);
        } else if (frame == 1602) {
            // Release is also host-consumed; no hidden source demo input.
            if (!ur_baldosa_modern_root_gamepad(1, kGamepadBtn_A, 0) ||
                g_original_attract_p2_release_button != -1)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT p2_wake_release_consumed=1 frame=%u\n", frame);
        } else if (frame == 1640) {
            if (!g_visible || !ur::product::modern_title_active(g_title) ||
                g_stock_target != -1 || g_two_seat_join.open())
                std::abort();
        } else if (frame == 1642) {
            // Submit the unrelated P2 B through SDL, not the direct host
            // callback. The mapped-human-word witness must separately show
            // that this event never reaches the hidden guest.
#if SNESRECOMP_SDL3
            if (mapped_p2_probe) {
                if (!p2_pad || !SDL_SetJoystickVirtualButton(
                        p2_pad, SDL_GAMEPAD_BUTTON_EAST, true))
                    std::abort();
                std::fprintf(stderr,
                    "UR_MODERN_TITLE_STOCK_ATTRACT p2_sdl_event_submitted=1 frame=%u\n", frame);
            } else
#endif
            {
                if (!ur_baldosa_modern_root_gamepad(1, kGamepadBtn_B, 1) ||
                    !ur_baldosa_modern_root_gamepad(1, kGamepadBtn_B, 0) ||
                    !g_visible || g_stock_target != -1)
                    std::abort();
                std::fprintf(stderr,
                    "UR_MODERN_TITLE_STOCK_ATTRACT p2_other_button_isolated=1 frame=%u\n", frame);
            }
        } else if (frame == 1644) {
#if SNESRECOMP_SDL3
            if (mapped_p2_probe) {
                if (!p2_pad || !SDL_SetJoystickVirtualButton(
                        p2_pad, SDL_GAMEPAD_BUTTON_EAST, false))
                    std::abort();
                std::fprintf(stderr,
                    "UR_MODERN_TITLE_STOCK_ATTRACT p2_sdl_release_submitted=1 frame=%u\n", frame);
            }
#endif
        } else if (frame == 1645) {
#if SNESRECOMP_SDL3
            if (mapped_p2_probe) {
                if (!g_visible || g_stock_target != -1 || g_two_seat_join.open())
                    std::abort();
                std::fprintf(stderr,
                    "UR_MODERN_TITLE_STOCK_ATTRACT p2_other_button_isolated=1 frame=%u\n", frame);
            }
#endif
        } else if (frame == 1660) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT p2_then_p1_confirm=1 frame=%u\n", frame);
        } else if (frame == 1690) {
            if (!g_visible || ur::product::modern_title_active(g_title) ||
                g_stock_target != -1 || g_two_seat_join.open())
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT reached_root=1 frame=%u no_stock_route=1\n", frame);
        }
        return;
    }
    // CI-only mode 20: extend identical real source attract/wake fixture
    // until the guest returns NATURALLY to MAIN D7. P1 A at 1710 must be
    // consumed as a denied Play, not mutate stock guest, stale the profile
    // or request a course. Subsequent frame3800 observes source recovery.
    if (std::strcmp(opt, "20") == 0) {
        if (frame == 1600) {
            if (!g_original_attract_visible ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1))
                std::abort();
        } else if (frame == 1602) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
                std::abort();
        } else if (frame == 1660) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
                std::abort();
        } else if (frame == 1710) {
            if (ur::product::modern_title_active(g_title) ||
                original_stock_attract_source_ready() ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0) ||
                g_stock_target != -1 || g_named_profile_stale ||
                g_root_notice != "DEMO: PRESS START / ENTER")
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT native_play_denied=1 frame=%u profile_stale=0\n", frame);
        } else if (frame == 3770) {
            // Even authentic MAIN D7 is not yet source-settled. An early
            // Play press must remain denied, without stale-profile effects.
            if (g_ram[0x009fu] != 0xd7u || g_ram[0x0313u] == 1u ||
                original_stock_attract_source_ready() ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0) ||
                g_stock_target != -1 || g_named_profile_stale ||
                g_root_notice != "ORIGINAL DEMO RUNNING")
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT native_play_denied_settling=1 frame=%u menu=d7 guest_writes=0\n", frame);
        } else if (frame == 3900) {
            if (!g_visible || ur::product::modern_title_active(g_title) ||
                !g_original_attract_main_recovered ||
                !original_stock_attract_source_ready() ||
                g_original_attract_main_stable <
                    ur::product::kQuickPracticeMenuSettleObservations ||
                g_ram[0x009fu] != 0xd7u ||
                g_ram[0x0313u] == 1u ||
                g_stock_target != -1 || g_named_profile_stale)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT play_rearmed=1 frame=%u source_main=d7 stable=%u guest_writes=0\n",
                frame, static_cast<unsigned>(g_original_attract_main_stable));
        }
        return;
    }
    // CI-only modes 52/53: A wakes then enters the root while the source
    // demo still runs. A cannot launch Play; a fresh Start/Return can exit
    // the demo without confirming Play. Preserve ordinary admission.
    if (std::strcmp(opt, "52") == 0 || std::strcmp(opt, "53") == 0) {
        const bool keyboard = std::strcmp(opt, "53") == 0;
        const auto start = [keyboard](int pressed) {
            return keyboard ? ur_baldosa_modern_root_key(SDLK_RETURN, pressed)
                            : ur_baldosa_modern_root_gamepad(0, kGamepadBtn_Start, pressed);
        };
        if (frame == 1600) {
            if (!g_original_attract_visible || g_visible ||
                g_ram[0x0313u] != 1u ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !g_visible || !ur::product::modern_title_active(g_title))
                std::abort();
        } else if (frame == 1602) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
                std::abort();
        } else if (frame == 1660) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
                std::abort();
        } else if (frame == 1710) {
            if (!g_visible || ur::product::modern_title_active(g_title) ||
                g_ram[0x0313u] != 1u || original_stock_attract_source_ready() ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0) ||
                g_stock_target != -1 || g_named_profile_stale ||
                g_root_notice != "DEMO: PRESS START / ENTER")
                std::abort();
        } else if (frame == 1712) {
            if (!original_attract_root_gameplay_exit_available() ||
                !start(1) || g_stock_target != -1 ||
                (keyboard && !g_post_wake_keyboard_start_held))
                std::abort();
        } else if (frame == 1714) {
            if (!start(1) || g_stock_target != -1) std::abort();
        } else if (frame == 1716) {
            if (!start(0) || g_post_wake_keyboard_start_held)
                std::abort();
        } else if (frame == 2050) {
            if (!g_visible || ur::product::modern_title_active(g_title) ||
                !g_original_attract_main_recovered ||
                !original_stock_attract_source_ready() ||
                g_ram[0x009fu] != 0xd7u || g_ram[0x0313u] == 1u ||
                g_stock_target != -1 || g_named_profile_stale ||
                g_root_notice != "READY TO PLAY")
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT root_demo_exit_ready=1 frame=%u keyboard=%d stable=%u host_confirm=0\n",
                frame, keyboard ? 1 : 0,
                static_cast<unsigned>(g_original_attract_main_stable));
        }
        return;
    }
    // CI-only mode 37: keyboard Return wakes the real demo host-only;
    // a separate Return down/up exits the underlying guest via real P1 Start.
    // Only a third Return confirms Modern after observed MAIN D7 + 60.
    // Semantic keyboard callback, not physical-device acceptance.
    if (std::strcmp(opt, "37") == 0) {
        if (frame == 1600) {
            if (!g_original_attract_visible || g_visible ||
                g_ram[0x0313u] != 1u ||
                !ur_baldosa_modern_root_key(SDLK_RETURN, 1) ||
                !g_visible || !ur::product::modern_title_active(g_title) ||
                g_post_wake_keyboard_start_held ||
                original_stock_attract_source_ready() || g_stock_target != -1)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT keyboard_wake_host_only=1 frame=%u\n",
                frame);
        } else if (frame == 1602) {
            if (!ur_baldosa_modern_root_key(SDLK_RETURN, 0) ||
                g_post_wake_keyboard_start_held ||
                g_ram[0x0313u] != 1u || original_stock_attract_source_ready())
                std::abort();
        } else if (frame == 1604) {
            if (!g_visible || !ur::product::modern_title_active(g_title) ||
                g_ram[0x0313u] != 1u ||
                !ur_baldosa_modern_root_key(SDLK_RETURN, 1) ||
                !g_post_wake_keyboard_start_held || g_stock_target != -1)
                std::abort();
        } else if (frame == 1608) {
            if (!ur_baldosa_modern_root_key(SDLK_RETURN, 0) ||
                g_post_wake_keyboard_start_held)
                std::abort();
        } else if (frame == 1940) {
            if (!g_visible || !ur::product::modern_title_active(g_title) ||
                !g_original_attract_main_recovered ||
                !original_stock_attract_source_ready() ||
                g_ram[0x009fu] != 0xd7u || g_ram[0x0313u] == 1u ||
                g_original_attract_main_stable <
                    ur::product::kQuickPracticeMenuSettleObservations ||
                g_stock_target != -1)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT post_wake_keyboard_exit_ready=1 frame=%u menu=d7 stable=%u host_confirm=0\n",
                frame, static_cast<unsigned>(g_original_attract_main_stable));
        } else if (frame == 1960) {
            if (!ur_baldosa_modern_root_key(SDLK_RETURN, 1) ||
                !ur_baldosa_modern_root_key(SDLK_RETURN, 0))
                std::abort();
        } else if (frame == 1990) {
            if (!g_visible || ur::product::modern_title_active(g_title) ||
                g_stock_target != -1 || !original_stock_attract_source_ready() ||
                g_post_wake_keyboard_start_held)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT post_wake_keyboard_root_ready=1 frame=%u separate_confirm=1\n",
                frame);
        }
        return;
    }
    // CI-only mode 36: first wake the original demo with P1 A (host-only),
    // release it, then send a DISTINCT actual P1 Start down/up while the
    // restored Modern title is visible. The original guest must recover
    // source MAIN D7 + 60 before a third, separate A confirms Modern root.
    // Semantic SDL callback, never a physical-device acceptance witness.
    if (std::strcmp(opt, "36") == 0) {
        if (frame == 1600) {
            if (!g_original_attract_visible || g_visible ||
                g_ram[0x0313u] != 1u ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !g_visible || !ur::product::modern_title_active(g_title) ||
                original_stock_attract_source_ready() || g_stock_target != -1)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT a_wake_host_only=1 frame=%u race=01\n",
                frame);
        } else if (frame == 1602) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0) ||
                g_ram[0x0313u] != 1u || original_stock_attract_source_ready())
                std::abort();
        } else if (frame == 1604) {
            if (!g_visible || !ur::product::modern_title_active(g_title) ||
                g_ram[0x0313u] != 1u ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_Start, 1) ||
                g_stock_target != -1)
                std::abort();
        } else if (frame == 1608) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_Start, 0))
                std::abort();
        } else if (frame == 1940) {
            if (!g_visible || !ur::product::modern_title_active(g_title) ||
                !g_original_attract_main_recovered ||
                !original_stock_attract_source_ready() ||
                g_ram[0x009fu] != 0xd7u || g_ram[0x0313u] == 1u ||
                g_original_attract_main_stable <
                    ur::product::kQuickPracticeMenuSettleObservations ||
                g_stock_target != -1)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT post_wake_start_exit_ready=1 frame=%u menu=d7 stable=%u host_confirm=0\n",
                frame, static_cast<unsigned>(g_original_attract_main_stable));
        } else if (frame == 1960) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
                std::abort();
        } else if (frame == 1990) {
            if (!g_visible || ur::product::modern_title_active(g_title) ||
                g_stock_target != -1 || !original_stock_attract_source_ready())
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT post_wake_start_root_ready=1 frame=%u separate_confirm=1\n",
                frame);
        }
        return;
    }
    // CI-only mode 35: an actual P1 Start semantic down/up goes through
    // the production callback and mapped-guest seam, preserving exactly its
    // held duration. The reference original shows Start can exit a live demo.
    // We demand MAIN D7 + 60 independently observed settles BEFORE Play.
    // This is a source-bound semantic callback, not physical-device evidence.
    if (std::strcmp(opt, "35") == 0) {
        if (frame == 1600) {
            if (!g_original_attract_visible || g_visible ||
                g_ram[0x0313u] != 1u ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_Start, 1) ||
                !g_visible || !ur::product::modern_title_active(g_title) ||
                g_stock_target != -1)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT real_start_wake_consumed=1 frame=%u\n",
                frame);
        } else if (frame == 1604) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_Start, 0))
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT real_start_released=1 frame=%u\n",
                frame);
        } else if (frame == 1940) {
            if (!g_visible || !ur::product::modern_title_active(g_title) ||
                !g_original_attract_main_recovered ||
                !original_stock_attract_source_ready() ||
                g_ram[0x009fu] != 0xd7u ||
                g_ram[0x0313u] == 1u ||
                g_original_attract_main_stable <
                    ur::product::kQuickPracticeMenuSettleObservations ||
                g_stock_target != -1)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT rapid_start_exit_ready=1 frame=%u menu=d7 stable=%u host_confirm=0\n",
                frame, static_cast<unsigned>(g_original_attract_main_stable));
        } else if (frame == 1960) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
                std::abort();
        } else if (frame == 1990) {
            if (!g_visible || ur::product::modern_title_active(g_title) ||
                g_stock_target != -1 || !original_stock_attract_source_ready())
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT rapid_start_root_ready=1 frame=%u separate_confirm=1\n",
                frame);
        }
        return;
    }
    // CI-only mode 28: source-driven opt-in ORIGINAL demo to Modern title
    // wake, through the REAL existing P1 semantic handler. One wake edge
    // cannot select the root; only a separate later physical A may confirm.
    if (std::strcmp(opt, "28") == 0) {
        if (frame == 1600) {
            if (!g_original_attract_visible || g_visible ||
                g_ram[0x0313u] != 1u ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !g_visible || !ur::product::modern_title_active(g_title) ||
                g_stock_target != -1)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT p1_wake_consumed=1 frame=%u race=01\n", frame);
        } else if (frame == 1602) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
                std::abort();
        } else if (frame == 1640) {
            if (!g_visible || !ur::product::modern_title_active(g_title) ||
                g_stock_target != -1 || g_confirm_quit || g_records_open)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT stable_title=1 frame=%u root_unselected=1\n", frame);
        } else if (frame == 1660) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT separate_confirm=1 frame=%u\n", frame);
        } else if (frame == 1690) {
            if (!g_visible || ur::product::modern_title_active(g_title) ||
                g_stock_target != -1 || g_confirm_quit || g_records_open)
                std::abort();
            std::fprintf(stderr,
                "UR_MODERN_TITLE_STOCK_ATTRACT reached_root=1 frame=%u no_stock_route=1\n", frame);
        }
        return;
    }
    // CI-only mode 27: keep the ACTUAL P1 A physical edge held across
    // the title->root handoff. A repeated down is deliberately delivered to
    // the real root handler at frame80. It must be consumed without opening
    // Play, changing a menu or injecting guest input; release only at frame150.
    if (std::strcmp(opt, "27") == 0) {
        if (frame == 60) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1))
                std::abort();
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_TITLE native_p1_held_begin=1 frame=%u\n", frame);
        } else if (frame == 80) {
            if (ur::product::modern_title_active(g_title) ||
                !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
                !g_visible || g_stock_target != -1)
                std::abort();
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_TITLE native_p1_held_filtered=1 frame=%u\n", frame);
        } else if (frame == 120) {
            if (ur::product::modern_title_active(g_title) || !g_visible ||
                g_stock_target != -1 || g_confirm_quit || g_records_open ||
                g_first_racer_open || g_practice_picker.visible ||
                g_two_seat_join.open())
                std::abort();
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_TITLE native_p1_held_isolated=1 frame=%u\n", frame);
        } else if (frame == 150) {
            if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
                std::abort();
        }
        return;
    }
    // CI-only mode 24: drive title -> existing root via actual native P1 A.
    if (std::strcmp(opt, "24") == 0) {
        if (frame != 60) return;
        if (!ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 1) ||
            !ur_baldosa_modern_root_gamepad(0, kGamepadBtn_A, 0))
            std::abort();
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_TITLE native_p1_start=1 frame=%u\n", frame);
        return;
    }
    // CI-only mode 14: boot, then ask to quit and confirm (B, A) through the
    // production P1 handler. Used by packaged-launcher runs that must not
    // change any setting but still need a clean, script-free exit.
    if (std::strcmp(opt, "14") == 0) {
        const int button = frame == 60 ? kGamepadBtn_B :
                           frame == 62 ? kGamepadBtn_A : -1;
        if (button < 0) return;
        if (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
            !ur_baldosa_modern_root_gamepad(0, button, 0))
            std::abort();
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT quit_gamepad frame=%u button=%d\n",
            frame, button);
        return;
    }
    // CI-only mode 13: a fresh process proves the persisted choices were
    // restored, then reaches DEFAULTS (Down x4 after A opens OPTIONS) and
    // restores them, then quits.
    if (std::strcmp(opt, "13") == 0) {
        const int button =
            frame >= 60 && frame <= 63 ? kGamepadBtn_DpadDown :
            frame == 64 ? kGamepadBtn_A :
            frame >= 66 && frame <= 69 ? kGamepadBtn_DpadDown :
            frame == 71 ? kGamepadBtn_A :
            frame == 80 || frame == 82 ? kGamepadBtn_B :
            frame == 84 ? kGamepadBtn_A : -1;
        if (button < 0) return;
        if (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
            !ur_baldosa_modern_root_gamepad(0, button, 0))
            std::abort();
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT options_gamepad frame=%u button=%d\n",
            frame, button);
        return;
    }
    // CI-only mode 11 traverses the real P1 handler: Down, A to open
    // Practice, A to confirm Dragster. The original tour/racer/track/GO
    // navigation thereafter belongs solely to the shared route state.
    if (std::strcmp(opt, "11") == 0) {
        // Optional CI-only course walk: UR_BALDOSA_PRACTICE_TEST_STEPS=n
        // presses DPAD DOWN n more times inside the picker (each is one
        // genuine NextCourse over the unlocked courses) before the confirm A.
        // Unset keeps the original Down, A, A (Dragster) gesture exactly.
        const char* steps_env = std::getenv("UR_BALDOSA_PRACTICE_TEST_STEPS");
        const unsigned steps = steps_env && *steps_env
            ? static_cast<unsigned>(std::strtoul(steps_env, nullptr, 10)) : 0u;
        const unsigned confirm = 64u + 2u * steps;
        int button = -1;
        if (frame == 60) button = kGamepadBtn_DpadDown;
        else if (frame == 62 || frame == confirm) button = kGamepadBtn_A;
        else if (frame > 62 && frame < confirm && (frame % 2u) == 0u)
            button = kGamepadBtn_DpadDown;
        if (button < 0) return;
        if (!ur_baldosa_modern_root_gamepad(0, button, 1) ||
            !ur_baldosa_modern_root_gamepad(0, button, 0))
            std::abort();
        std::fprintf(stderr, "UR_BALDOSA_MODERN_ROOT practice_gamepad=%s\n",
                     button == kGamepadBtn_DpadDown ? "DOWN" : "A");
        return;
    }
    // Mode 3 is a deliberately TEST-ONLY synthetic gamepad semantic
    // injection, not an SDL hardware controller or guest memory write.
    // All stock menu transitions still occur inside the original guest.
    // The real direct gamepad entrypoints and physical-edge latches are
    // exercised; exact real-device routing needs independent QA later.

    // CI-only mode 29: ONE real SDL3 virtual pad traverses the title and
    // all five native destinations in a single process before requesting
    // original stock 1P. Every edge travels through the host's ordinary
    // gamepad event pump. The guest, not this fixture, owns stock admission.
    // This is hosted product evidence, not a physical controller or a
    // completed race/result/return acceptance.
    if (std::strcmp(opt, "29") == 0 || std::strcmp(opt, "30") == 0 ||
        std::strcmp(opt, "31") == 0 || std::strcmp(opt, "32") == 0) {
#if SNESRECOMP_SDL3
        static SDL_Joystick* pad = nullptr;
        if (frame == 50u) {
            SDL_VirtualJoystickDesc desc;
            SDL_INIT_INTERFACE(&desc);
            desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
            desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
            desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
            desc.vendor_id = 0x1209;
            desc.product_id = 0x5569;
            desc.name = "UR five-destination P1";
            const SDL_JoystickID id = SDL_AttachVirtualJoystick(&desc);
            pad = id ? SDL_OpenJoystick(id) : nullptr;
            if (!pad) std::abort();
            return;
        }
        struct Step { unsigned frame; SDL_GamepadButton button; };
        // The native compositor presents asynchronously (the Windows CI
        // run observed 112 presentations across 1800 simulation frames).
        // Keep each modal open for 64 simulation frames so the verifier can
        // require an actual painted destination, not merely open/close logs.
        // Each press is still released on the following frame below.
        static constexpr Step steps[] = {
            {60u, SDL_GAMEPAD_BUTTON_SOUTH},       // Title -> root
            {84u, SDL_GAMEPAD_BUTTON_DPAD_DOWN},   // Practice
            {88u, SDL_GAMEPAD_BUTTON_SOUTH},       // Open picker
            {152u, SDL_GAMEPAD_BUTTON_EAST},       // Back
            {156u, SDL_GAMEPAD_BUTTON_DPAD_DOWN},  // Multiplayer
            {160u, SDL_GAMEPAD_BUTTON_SOUTH},      // Open join
            {224u, SDL_GAMEPAD_BUTTON_EAST},       // Back
            {228u, SDL_GAMEPAD_BUTTON_DPAD_DOWN},  // Records
            {232u, SDL_GAMEPAD_BUTTON_SOUTH},      // Open archive
            {264u, SDL_GAMEPAD_BUTTON_DPAD_DOWN},  // Navigate frozen archive
            {296u, SDL_GAMEPAD_BUTTON_EAST},       // Back
            {300u, SDL_GAMEPAD_BUTTON_DPAD_DOWN},  // Options
            {304u, SDL_GAMEPAD_BUTTON_SOUTH},      // Open settings
            {368u, SDL_GAMEPAD_BUTTON_EAST},       // Back
            {372u, SDL_GAMEPAD_BUTTON_DPAD_UP},    // Records
            {376u, SDL_GAMEPAD_BUTTON_DPAD_UP},    // Multiplayer
            {380u, SDL_GAMEPAD_BUTTON_DPAD_UP},    // Practice
            {384u, SDL_GAMEPAD_BUTTON_DPAD_UP},    // Play
            {388u, SDL_GAMEPAD_BUTTON_SOUTH},      // Original stock 1P
        };
        for (const auto& step : steps) {
            if (frame != step.frame && frame != step.frame + 1u) continue;
            if (!pad || !SDL_SetJoystickVirtualButton(
                    pad, step.button, frame == step.frame))
                std::abort();
            return;
        }
        // Mode 30 alone continues beyond original 1P stock admission.
        // Use the *same* SDL pad and original source menu observations:
        // original X backs out of the 1P setup (B advances it), then a
        // separate fresh physical B edge may reopen the Modern root only
        // when the real guest has reached MAIN D7. No WRAM/menu writes,
        // keyboard shortcut, synthetic result or guest-input script.
        static unsigned return_stage = 0;
        static unsigned settled_setup = 0;
        static unsigned reopened_frame = 0;
        static bool early_main_rejected = false;
        if (std::strcmp(opt, "30") == 0 && pad) {
            const unsigned menu = g_ram[0x009fu];
            const bool stock_setup = g_stock_handed_off && !g_visible &&
                menu == 0x3cu && g_ram[0x0313u] != 1u;
            if (return_stage == 0) {
                settled_setup = stock_setup ? settled_setup + 1u : 0u;
                if (settled_setup >= 60u) {
                    if (!SDL_SetJoystickVirtualButton(
                            pad, SDL_GAMEPAD_BUTTON_WEST, true))
                        std::abort();
                    return_stage = 1;
                    std::fprintf(stderr,
                        "UR_BALDOSA_MODERN_PAD_RETURN guest_back_x=1 source_menu=3c\n");
                }
            } else if (return_stage == 1) {
                if (!SDL_SetJoystickVirtualButton(
                        pad, SDL_GAMEPAD_BUTTON_WEST, false))
                    std::abort();
                return_stage = 2;
            } else if (return_stage == 2 && stock_main_reentry_observed() &&
                       g_stock_main_reentry_stable < kStockMainReentrySettleFrames) {
                // Exercise the real shared authority against genuine, early
                // source MAIN observations, without injecting a guest input.
                if (reopen_on_observed_stock_main() || g_visible) std::abort();
                early_main_rejected = true;
                std::fprintf(stderr,
                    "UR_BALDOSA_MODERN_PAD_RETURN early_main_denied=1 stable=%u\n",
                    g_stock_main_reentry_stable);
            } else if (return_stage == 2 && stock_main_reentry_observed() &&
                       g_stock_main_reentry_stable >= kStockMainReentrySettleFrames) {
                if (!early_main_rejected) std::abort();
                if (!SDL_SetJoystickVirtualButton(
                        pad, SDL_GAMEPAD_BUTTON_EAST, true))
                    std::abort();
                return_stage = 3;
                std::fprintf(stderr,
                    "UR_BALDOSA_MODERN_PAD_RETURN root_back_b=1 source_menu=d7\n");
            } else if (return_stage == 3) {
                if (!SDL_SetJoystickVirtualButton(
                        pad, SDL_GAMEPAD_BUTTON_EAST, false))
                    std::abort();
                return_stage = 4;
            } else if (return_stage == 4 && g_visible) {
                return_stage = 5;
                reopened_frame = frame;
                std::fprintf(stderr,
                    "UR_BALDOSA_MODERN_PAD_RETURN reopened=1 source_menu=d7\n");
            } else if (return_stage == 5 && g_visible) {
                // Reentry must restore live controller focus, not just paint
                // an inert root. Reopen Records using the SAME SDL P1, wait
                // for an actual native paint, then close it with physical B.
                static constexpr Step post_return[] = {
                    {16u, SDL_GAMEPAD_BUTTON_DPAD_DOWN},
                    {20u, SDL_GAMEPAD_BUTTON_DPAD_DOWN},
                    {24u, SDL_GAMEPAD_BUTTON_DPAD_DOWN},
                    {28u, SDL_GAMEPAD_BUTTON_SOUTH},
                    {92u, SDL_GAMEPAD_BUTTON_EAST},
                };
                for (const auto& step : post_return) {
                    if (frame != reopened_frame + step.frame &&
                        frame != reopened_frame + step.frame + 1u) continue;
                    if (!SDL_SetJoystickVirtualButton(
                            pad, step.button,
                            frame == reopened_frame + step.frame))
                        std::abort();
                    break;
                }
            }
            if (!g_visible && g_stock_handed_off && frame % 180u == 0u)
                std::fprintf(stderr,
                    "UR_BALDOSA_MODERN_PAD_RETURN source_observed frame=%u menu=%02x race=%02x stage=%u\n",
                    frame, menu, static_cast<unsigned>(g_ram[0x0313u]),
                    return_stage);
        }

        // CI-only mode 31: the SAME SDL P1 drives original stock menus,
        // GO and the source-scored 1P race. No guest-input script or memory
        // writes; the production run observer must author the earned record.
        // Button durations reproduce source_finish_script() via SDL.
        static unsigned race_stage = 0;
        static unsigned race_step_frame = 0;
        static unsigned race_start_count = 0;
        // Opt-in hosted QA: a distinct first-tour course through the same
        // seated SDL pad. Unset preserves the historical Dragster route.
        const char* ghost_course = std::getenv("UR_BALDOSA_QA_GHOST_SWITCHER");
        const bool ghost_switcher = ghost_course && std::strcmp(ghost_course, "1") == 0;
        if ((std::strcmp(opt, "31") == 0 ||
             std::strcmp(opt, "32") == 0) && pad) {
            const unsigned source_phase =
                static_cast<unsigned>(g_ram[0x0053u]) |
                (static_cast<unsigned>(g_ram[0x0054u]) << 8);
            if (race_stage == 0 && g_stock_handed_off && !g_visible &&
                g_ram[0x009fu] == 0x3cu && g_ram[0x0313u] != 1u &&
                source_phase == 0xf60cu) {
                race_stage = 1;
                // Match the proven stock-script F60C + 900-frame settle.
                race_step_frame = frame + 900u;
                std::fprintf(stderr,
                    "UR_BALDOSA_MODERN_PAD_RACE source_stock_setup=1 menu=3c\n");
            }
            // Between tour and track confirmation, the original first-tour
            // track picker accepts three Down edges (as in the 2P Switcher route).
            if (ghost_switcher && race_stage == 1 && race_start_count == 2u) {
                for (unsigned remaining : {160u, 120u, 80u}) {
                    const unsigned at = race_step_frame - remaining;
                    if (frame != at && frame != at + 2u) continue;
                    if (!SDL_SetJoystickVirtualButton(pad, SDL_GAMEPAD_BUTTON_DPAD_DOWN,
                                                      frame == at)) std::abort();
                    return;
                }
            }
            if (race_stage == 1 && frame >= race_step_frame) {
                if (frame == race_step_frame) {
                    if (!SDL_SetJoystickVirtualButton(
                            pad, SDL_GAMEPAD_BUTTON_START, true))
                        std::abort();
                    return;
                }
                if (frame == race_step_frame + 2u) {
                    if (!SDL_SetJoystickVirtualButton(
                            pad, SDL_GAMEPAD_BUTTON_START, false))
                        std::abort();
                    ++race_start_count;
                    if (race_start_count == 4u) {
                        race_stage = 2;
                        std::fprintf(stderr,
                            "UR_BALDOSA_MODERN_PAD_RACE source_start_pulses=4\n");
                    } else {
                        race_step_frame = frame + 200u;
                    }
                    return;
                }
            }
            if (race_stage == 2 && source_phase == 0x8610u &&
                g_ram[0x0e1fu] != 0u) {
                race_stage = 3;
                race_step_frame = frame;
                std::fprintf(stderr,
                    "UR_BALDOSA_MODERN_PAD_RACE source_go=1 phase=8610 ticker=%u\n",
                    static_cast<unsigned>(g_ram[0x0e1fu]));
            }
            if (race_stage == 3) {
                const unsigned elapsed = frame - race_step_frame;
                // Test-only alternate earned finish through the same seated SDL
                // device, never a direct write to guest input or result state.
                const char* variant = std::getenv("UR_BALDOSA_QA_GHOST_SLOW_START");
                const bool slow = variant && std::strcmp(variant, "1") == 0;
                const unsigned drive_frames = ghost_switcher ? 6000u : 3420u;
                const bool right = elapsed < drive_frames && (!slow || elapsed >= 180u);
                if (ghost_switcher && (elapsed == 0u || elapsed % 600u == 0u)) {
                    const auto identity = ur_uniracers_identify_course(g_ram + 0x10000u, 0x10000u);
                    std::fprintf(stderr, "UR_QA11_SWITCHER elapsed=%u valid=%u index=%d phase=%04x\n",
                                 elapsed, identity.valid ? 1u : 0u,
                                 static_cast<int>(identity.course_index), source_phase);
                }
                if (slow && (elapsed == 0u || elapsed == 180u))
                    std::fprintf(stderr, "UR_QA11_GHOST_INPUT slow_start elapsed=%u right=%u\n",
                                 elapsed, right ? 1u : 0u);
                const bool a = elapsed >= 600u && elapsed < 630u;
                const bool up = elapsed >= 1230u && elapsed < 1290u;
                const bool b = elapsed >= 2190u && elapsed < 2220u;
                if (!SDL_SetJoystickVirtualButton(
                        pad, SDL_GAMEPAD_BUTTON_DPAD_RIGHT, right) ||
                    !SDL_SetJoystickVirtualButton(
                        pad, SDL_GAMEPAD_BUTTON_SOUTH, a) ||
                    !SDL_SetJoystickVirtualButton(
                        pad, SDL_GAMEPAD_BUTTON_DPAD_UP, up) ||
                    !SDL_SetJoystickVirtualButton(
                        pad, SDL_GAMEPAD_BUTTON_EAST, b))
                    std::abort();
                if (elapsed == drive_frames) {
                    race_stage = 4;
                    std::fprintf(stderr,
                        "UR_BALDOSA_MODERN_PAD_RACE source_input_completed=1\n");
                }
            }
            // Mode 32 follows the *documented original menu graph* after
            // source RESULT_RACE 0x99: A -> TRACK F6, then physical X
            // back through TOUR 6D, RIDER 3C and MAIN D7. A fresh B at
            // MAIN alone can reopen Modern. The same SDL P1 owns every
            // input; no guest-state writes or keyboard substitution.
            if (std::strcmp(opt, "32") == 0 && race_stage == 4) {
                static unsigned post_stage = 0;
                static unsigned post_settle = 0;
                static unsigned post_frame = 0;
                static unsigned reopened_frame = 0;
                static unsigned last_menu = 0x100u;
                const unsigned menu = g_ram[0x009fu];
                const unsigned racing = g_ram[0x0313u];
                // A transition and a periodic sample are different evidence.
                // Keep every actual menu transition (including a re-entry),
                // but never count a heartbeat as a second RESULT arrival.
                if (menu != last_menu || frame % 180u == 0u) {
                    const bool transition = menu != last_menu;
                    std::fprintf(stderr,
                        "UR_BALDOSA_MODERN_PAD_POST %s frame=%u "
                        "menu=%02x race=%02x stage=%u\n",
                        transition ? "source_observed" : "source_sample",
                        g_title_guest_frame, menu, racing, post_stage);
                    last_menu = menu;
                }
                // No action on a transient source menu byte: each state
                // must remain observed for 60 consecutive guest frames.
                const unsigned expected_menu =
                    post_stage == 0 ? 0x99u :
                    post_stage == 2 ? 0xf6u :
                    post_stage == 4 ? 0x6du :
                    post_stage == 6 ? 0x3cu :
                    post_stage == 8 ? 0xd7u : 0x100u;
                if (expected_menu != 0x100u) {
                    post_settle = menu == expected_menu && racing != 1u
                        ? post_settle + 1u : 0u;
                    if (post_settle >= 60u) {
                        const SDL_GamepadButton button = post_stage == 0
                            ? SDL_GAMEPAD_BUTTON_SOUTH
                            : post_stage == 8 ? SDL_GAMEPAD_BUTTON_EAST
                            : SDL_GAMEPAD_BUTTON_WEST;
                        if (!SDL_SetJoystickVirtualButton(pad, button, true))
                            std::abort();
                        const char* witness =
                            post_stage == 0 ? "result_continue_a=1 source_menu=99" :
                            post_stage == 2 ? "track_back_x=1 source_menu=f6" :
                            post_stage == 4 ? "tour_back_x=1 source_menu=6d" :
                            post_stage == 6 ? "rider_back_x=1 source_menu=3c" :
                                              "root_back_b=1 source_menu=d7";
                        std::fprintf(stderr,
                            "UR_BALDOSA_MODERN_PAD_POST %s\n", witness);
                        ++post_stage;
                        post_frame = frame;
                        post_settle = 0;
                    }
                } else if (post_stage <= 9u &&
                           (post_stage % 2u) == 1u &&
                           frame >= post_frame + 2u) {
                    const SDL_GamepadButton button = post_stage == 1u
                        ? SDL_GAMEPAD_BUTTON_SOUTH
                        : post_stage == 9u ? SDL_GAMEPAD_BUTTON_EAST
                        : SDL_GAMEPAD_BUTTON_WEST;
                    if (!SDL_SetJoystickVirtualButton(pad, button, false))
                        std::abort();
                    ++post_stage;
                } else if (post_stage == 10u && g_visible) {
                    post_stage = 11u;
                    reopened_frame = frame;
                    std::fprintf(stderr,
                        "UR_BALDOSA_MODERN_PAD_POST reopened=1 source_menu=d7\n");
                } else if (post_stage == 11u && g_visible) {
                    // Keep Modern visible for 900 genuine guest frames before
                    // the same SDL pad resumes navigation. The guest attract
                    // loop may continue beneath the Modern surface.
                    if (frame == reopened_frame + 900u)
                        std::fprintf(stderr,
                            "UR_BALDOSA_MODERN_PAD_POST idle_completed=1 frames=900 modern_visible=1\n");
                    static constexpr Step post_root_steps[] = {
                        {916u, SDL_GAMEPAD_BUTTON_DPAD_DOWN},
                        {920u, SDL_GAMEPAD_BUTTON_DPAD_DOWN},
                        {924u, SDL_GAMEPAD_BUTTON_DPAD_DOWN},
                        {928u, SDL_GAMEPAD_BUTTON_SOUTH},
                        {960u, SDL_GAMEPAD_BUTTON_DPAD_DOWN}, // Navigate frozen archive
                        {992u, SDL_GAMEPAD_BUTTON_EAST}, // Close earned Records.
                        {1050u, SDL_GAMEPAD_BUTTON_EAST}, // Open Quit prompt.
                        {1070u, SDL_GAMEPAD_BUTTON_SOUTH}, // Confirm Quit.
                    };
                    for (const auto& step : post_root_steps) {
                        if (frame != reopened_frame + step.frame &&
                            frame != reopened_frame + step.frame + 1u)
                            continue;
                        if (frame == reopened_frame + 1050u && g_confirm_quit)
                            std::abort();
                        if (frame == reopened_frame + 1070u && !g_confirm_quit)
                            std::abort();
                        if (!SDL_SetJoystickVirtualButton(
                                pad, step.button,
                                frame == reopened_frame + step.frame))
                            std::abort();
                        if (frame == reopened_frame + 1050u)
                            std::fprintf(stderr,
                                "UR_BALDOSA_MODERN_PAD_POST quit_prompt_b=1\n");
                        if (frame == reopened_frame + 1070u)
                            std::fprintf(stderr,
                                "UR_BALDOSA_MODERN_PAD_POST quit_confirm_a=1 prompt=1\n");
                        break;
                    }
                }
            }
        }
#else
        std::abort(); // Native SDL virtual-pad acceptance requires SDL3.
#endif
        return;
    }
    // CI-only modes 33/34: two independently seated SDL virtual controllers
    // traverse the ACTUAL title, visible Practice and Multiplayer join.
    // Neither keyboard nor direct root handler is used: the same P1 opens
    // both destinations, and distinct P1/P2 SDL button edges confirm the
    // join before original stock guest 2P admission (menu 0x3d).
    // This is a native hosted journey, NOT physical two-pad certification.
    if (std::strcmp(opt, "33") == 0 || std::strcmp(opt, "34") == 0 ||
        std::strcmp(opt, "39") == 0 || std::strcmp(opt, "40") == 0) {
#if SNESRECOMP_SDL3
        static SDL_Joystick* pads[2] = {};
        if (frame == 50u || frame == 52u) {
            const int i = frame == 50u ? 0 : 1;
            SDL_VirtualJoystickDesc desc;
            SDL_INIT_INTERFACE(&desc);
            desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
            desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
            desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
            desc.vendor_id = 0x1209;
            desc.product_id = static_cast<Uint16>(0x5571 + i);
            desc.name = i ? "UR root 2P P2" : "UR root 2P P1";
            const SDL_JoystickID id = SDL_AttachVirtualJoystick(&desc);
            pads[i] = id ? SDL_OpenJoystick(id) : nullptr;
            if (!pads[i]) std::abort();
            return;
        }
        struct Step { unsigned frame; int seat; SDL_GamepadButton button; };
        static constexpr Step steps[] = {
            {60u, 0, SDL_GAMEPAD_BUTTON_SOUTH},       // Title -> root
            {84u, 0, SDL_GAMEPAD_BUTTON_DPAD_DOWN},   // Practice
            {88u, 0, SDL_GAMEPAD_BUTTON_SOUTH},       // Open Practice
            {152u, 0, SDL_GAMEPAD_BUTTON_EAST},       // Close Practice
            {156u, 0, SDL_GAMEPAD_BUTTON_DPAD_DOWN},  // Multiplayer
            {160u, 0, SDL_GAMEPAD_BUTTON_SOUTH},      // Open join
            {228u, 0, SDL_GAMEPAD_BUTTON_SOUTH},      // Confirm P1
            {232u, 1, SDL_GAMEPAD_BUTTON_SOUTH},      // Confirm P2
        };
        const char* variant = std::getenv("UR_BALDOSA_QA_TOURNAMENT_COLD_VARIANT");
        const bool score_martin = std::strcmp(opt, "39") == 0 && variant &&
            std::strcmp(variant, "score-three-martin") == 0;
        const bool score_reversed = std::strcmp(opt, "39") == 0 && variant &&
            std::strcmp(variant, "score-three-reversed") == 0;
        const bool score_andrew_martin = std::strcmp(opt, "39") == 0 && variant &&
            std::strcmp(variant, "score-three-andrew-martin") == 0;
        const bool score_andrew = score_reversed || score_andrew_martin;
        const bool score_martin_mike = std::strcmp(opt, "39") == 0 && variant &&
            std::strcmp(variant, "score-three-martin-mike") == 0;
        const bool score_martin_andrew = std::strcmp(opt, "39") == 0 && variant &&
            std::strcmp(variant, "score-three-martin-andrew") == 0;
        const bool score_martin_p1 = score_martin_mike || score_martin_andrew;
        // A real next-process P1 selection precedes this route. P2 chooses
        // the opponent on its own SDL cursor, not by modifying the catalog or guest.
        if (score_andrew || score_martin_p1) {
            const char* opponent = score_martin_andrew ? "andrew" : score_andrew_martin ? "martin" : "mike";
            static bool pressed = false;
            if (frame >= 204u && frame < 220u) {
                if ((frame - 204u) % 4u == 0u) {
                    const auto* candidate = g_two_seat_join.candidate(1);
                    if (!candidate) std::abort();
                    if (candidate->profile_id != opponent) {
                        if (!SDL_SetJoystickVirtualButton(pads[1],
                                SDL_GAMEPAD_BUTTON_DPAD_DOWN, true)) std::abort();
                        pressed = true;
                    }
                    return;
                }
                if ((frame - 204u) % 4u == 1u && pressed) {
                    if (!SDL_SetJoystickVirtualButton(pads[1],
                            SDL_GAMEPAD_BUTTON_DPAD_DOWN, false)) std::abort();
                    pressed = false;
                    return;
                }
            }
            if (frame == 220u) {
                const auto* p1 = g_two_seat_join.candidate(0);
                const auto* p2 = g_two_seat_join.candidate(1);
                if (!p1 || !p2 || p1->profile_id != (score_martin_p1 ? "martin" : "andrew") ||
                    p1->identity.rider_index != (score_martin_p1 ? 2 : 1) || p2->profile_id != opponent ||
                    p2->identity.rider_index != (score_martin_andrew ? 1 : score_andrew_martin ? 2 : 0)) std::abort();
            }
        }
        // P1 is still Mike's cold-booted profile. Select Martin using the
        // second controller's ordinary join cursor, before either confirms.
        if (score_martin) {
            static bool moved = false;
            if (frame == 210u) {
                const auto* candidate = g_two_seat_join.candidate(1);
                if (!candidate) std::abort();
                if (candidate->profile_id != "martin") {
                    moved = true;
                    if (!SDL_SetJoystickVirtualButton(pads[1],
                            SDL_GAMEPAD_BUTTON_DPAD_DOWN, true)) std::abort();
                }
                return;
            }
            if (frame == 211u && moved) {
                if (!SDL_SetJoystickVirtualButton(pads[1],
                        SDL_GAMEPAD_BUTTON_DPAD_DOWN, false)) std::abort();
                return;
            }
            if (frame == 220u) {
                const auto* candidate = g_two_seat_join.candidate(1);
                if (!candidate || candidate->profile_id != "martin" ||
                    candidate->identity.rider_index != 2) std::abort();
            }
        }
        // Native Modern opens the tournament on P2's join confirmation,
        // not F4. Right is held before confirmation; Start and South are
        // asserted together at the actual opening edge (either confirms).
        const bool initial_j06 = std::strcmp(opt, "39") == 0 && !variant;
        if (initial_j06 && frame == 224u) {
            if (!g_two_seat_join.open() || !g_tournament_selected ||
                g_tournament_panel_open ||
                !SDL_SetJoystickVirtualButton(pads[1],
                    SDL_GAMEPAD_BUTTON_DPAD_RIGHT, true)) std::abort();
            return;
        }
        if (initial_j06 && frame == 232u) {
            if (!g_two_seat_join.confirmed(0) || g_two_seat_join.confirmed(1) ||
                g_tournament_panel_open ||
                !SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_DPAD_RIGHT) ||
                !SDL_SetJoystickVirtualButton(pads[1], SDL_GAMEPAD_BUTTON_START, true) ||
                !SDL_SetJoystickVirtualButton(pads[1], SDL_GAMEPAD_BUTTON_SOUTH, true))
                std::abort();
            std::fprintf(stderr,
                "UR_BALDOSA_TOURNAMENT_P2_BOUNDARY preopen_right=1 confirmation_south_start=1\n");
            return;
        }
        for (const auto& step : steps) {
            if (frame != step.frame && frame != step.frame + 1u) continue;
            if (initial_j06 && step.frame == 232u && frame == 233u) return;
            if (!pads[step.seat] || !SDL_SetJoystickVirtualButton(
                    pads[step.seat], step.button, frame == step.frame))
                std::abort();
            return;
        }
        // Opt-in tournament witnesses: same two SDL seats, explicit Right
        // before confirmation, then actual panel inputs. No guest state writes.
        const bool tournament_play = std::strcmp(opt, "39") == 0;
        const bool tournament_cold = std::strcmp(opt, "40") == 0;
        // Exercise the real two-confirm End Event flow with the same SDL
        // seat ownership as ordinary tournament play. No guest state writes.
        const bool end_cancel = tournament_cold && variant &&
            std::strcmp(variant, "end-event-cancel") == 0;
        const bool end_replace = tournament_cold && variant &&
            std::strcmp(variant, "end-event-replace") == 0;
        const bool end_cold = tournament_cold && variant &&
            std::strcmp(variant, "end-event-cold") == 0;
        if (end_cancel || end_replace || end_cold) {
            using Page = LocalTournamentPanelPage;
            using namespace ur::product;
            static std::string incumbent;
            const auto expect = [&](Page page) {
                if (!g_tournament_panel_open || !g_tournament_modal_frozen ||
                    !g_tournament_session || g_tournament_panel.page != page ||
                    !confirmed_join_still_admissible() || g_stock_target != -1 ||
                    g_stock_handed_off) std::abort();
            };
            const auto expect_incumbent = [&]() {
                if (!g_tournament_session ||
                    g_tournament_session->definition.instance_id != incumbent)
                    std::abort();
            };
            if (frame == 300u) {
                expect(Page::Standings);
                incumbent = g_tournament_session->definition.instance_id;
                const auto& state = g_tournament_session->results;
                const auto credited = std::count_if(state.results.begin(),
                    state.results.end(), [](const auto& v) { return v.has_value(); });
                if (state.fixtures.size() != (end_cold ? 1u : 6u) ||
                    credited != (end_cold ? 0 : 1) ||
                    g_tournament_panel.completed_event) std::abort();
                std::fprintf(stderr,
                    "UR_BALDOSA_END_EVENT incumbent=%s fixtures=%zu credited=%zu\n",
                    incumbent.c_str(), state.fixtures.size(),
                    static_cast<std::size_t>(credited));
            }
            if (!end_cold) {
                if (frame == 320u || frame == 400u) {
                    expect(Page::Standings);
                    expect_incumbent();
                    if (!g_tournament_end_confirming ||
                        g_tournament_notice != "A AGAIN: END THIS EVENT") std::abort();
                    std::fprintf(stderr, "UR_BALDOSA_END_EVENT armed=%u\n",
                        frame == 320u ? 1u : 2u);
                }
                if (frame == 370u) {
                    expect(Page::Standings);
                    expect_incumbent();
                    if (g_tournament_end_confirming) std::abort();
                    std::fprintf(stderr, "UR_BALDOSA_END_EVENT navigation_disarmed=1\n");
                }
                if (frame == 440u || (end_replace && frame == 540u)) {
                    expect(Page::Setup);
                    expect_incumbent();
                    if (!g_tournament_replace_unfinished || g_tournament_end_confirming ||
                        g_tournament_notice != "START REPLACES THE EVENT" ||
                        local_tournament_setup_selected_count(g_tournament_panel) != 2)
                        std::abort();
                    std::fprintf(stderr, "UR_BALDOSA_END_EVENT setup=%u\n",
                        frame == 440u ? 1u : 2u);
                }
                if (frame == 480u) {
                    expect(Page::Standings);
                    expect_incumbent();
                    if (g_tournament_end_confirming || g_tournament_replace_unfinished)
                        std::abort();
                    std::fprintf(stderr, "UR_BALDOSA_END_EVENT cancelled=1\n");
                }
                if (end_replace && frame == 580u) {
                    expect(Page::Setup);
                    expect_incumbent();
                    if (g_tournament_panel.cursor !=
                        local_tournament_setup_start_row(g_tournament_panel)) std::abort();
                }
                if (end_replace && frame == 620u) {
                    expect(Page::Fixtures);
                    const auto& state = g_tournament_session->results;
                    if (g_tournament_session->definition.instance_id == incumbent ||
                        state.fixtures.size() != 1 ||
                        state.results.size() != 1 || state.results[0]) std::abort();
                    std::fprintf(stderr, "UR_BALDOSA_END_EVENT replacement=%s fixtures=1 credited=0\n",
                        g_tournament_session->definition.instance_id.c_str());
                }
            }
            if (frame == 680u) {
                expect(Page::History);
                if (g_tournament_history.size() != 1) std::abort();
                std::fprintf(stderr, "UR_BALDOSA_END_EVENT history=%s\n",
                    g_tournament_history[0].c_str());
            }
            if (frame == 740u && (g_tournament_panel_open || g_tournament_modal_frozen ||
                    g_two_seat_join.open() || g_stock_target != -1 || !g_visible))
                std::abort();
            static constexpr Step common[] = {
                {196u, 0, SDL_GAMEPAD_BUTTON_DPAD_RIGHT},
                {660u, 0, SDL_GAMEPAD_BUTTON_DPAD_LEFT},
                {700u, 0, SDL_GAMEPAD_BUTTON_EAST},
                {720u, 0, SDL_GAMEPAD_BUTTON_EAST},
            };
            static constexpr Step cancel[] = {
                {310u, 0, SDL_GAMEPAD_BUTTON_SOUTH},
                {340u, 0, SDL_GAMEPAD_BUTTON_DPAD_RIGHT},
                {360u, 0, SDL_GAMEPAD_BUTTON_DPAD_LEFT},
                {380u, 0, SDL_GAMEPAD_BUTTON_SOUTH},
                {420u, 0, SDL_GAMEPAD_BUTTON_SOUTH},
                {460u, 0, SDL_GAMEPAD_BUTTON_EAST},
            };
            static constexpr Step replace[] = {
                {500u, 0, SDL_GAMEPAD_BUTTON_SOUTH},
                {520u, 0, SDL_GAMEPAD_BUTTON_SOUTH},
                {560u, 0, SDL_GAMEPAD_BUTTON_DPAD_UP},
                {600u, 0, SDL_GAMEPAD_BUTTON_SOUTH},
                {640u, 0, SDL_GAMEPAD_BUTTON_DPAD_LEFT},
            };
            const auto drive = [&](const auto& route) {
                for (const auto& step : route) {
                    if (frame != step.frame && frame != step.frame + 1u) continue;
                    if (!pads[step.seat] || !SDL_SetJoystickVirtualButton(
                            pads[step.seat], step.button, frame == step.frame))
                        std::abort();
                }
            };
            drive(common);
            if (!end_cold) drive(cancel);
            if (end_replace) drive(replace);
            return;
        }
        // Independent cold, read-only tournament journey: actual device removal
        // while frozen, replacement, fresh join, then ordinary Back.
        if (tournament_cold && variant && std::strcmp(variant, "p2-hotplug") == 0) {
            using Page = ur::product::LocalTournamentPanelPage;
            static long long original_p1 = -1, original_p2 = -1, replacement_p2 = -1;
            static std::string p1_id, p2_id;
            const auto press = [&](int seat, SDL_GamepadButton button, bool down) {
                if (!pads[seat] || !SDL_SetJoystickVirtualButton(pads[seat], button, down))
                    std::abort();
            };
            if (frame == 196u || frame == 197u)
                press(0, SDL_GAMEPAD_BUTTON_DPAD_RIGHT, frame == 196u);
            if (frame == 320u) {
                original_p1 = snesrecomp_desktop_product_seat_source(0);
                original_p2 = snesrecomp_desktop_product_seat_source(1);
                const auto* p1 = g_two_seat_join.participant(0);
                const auto* p2 = g_two_seat_join.participant(1);
                if (original_p1 == -1 || original_p2 == -1 || !p1 || !p2 ||
                    g_join_p2_source != original_p2 || !confirmed_join_still_admissible() ||
                    !g_tournament_panel_open || !g_tournament_modal_frozen ||
                    g_tournament_panel.page != Page::Standings || !g_tournament_session ||
                    !ur::product::local_tournament_complete(g_tournament_session->results) ||
                    g_stock_target != -1) std::abort();
                p1_id = p1->profile_id;
                p2_id = p2->profile_id;
                std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_HOTPLUG original_frozen=1\n");
            }
            if (frame == 340u) {
                const auto id = SDL_GetJoystickID(pads[1]);
                SDL_CloseJoystick(pads[1]);
                pads[1] = nullptr;
                if (!id || !SDL_DetachVirtualJoystick(id)) std::abort();
                std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_HOTPLUG detached=1\n");
            }
            if (frame == 380u) {
                if (snesrecomp_desktop_product_seat_source(0) != original_p1 ||
                    snesrecomp_desktop_product_seat_source(1) != -1 ||
                    g_tournament_panel_open || g_tournament_modal_frozen ||
                    g_two_seat_join.open() || g_two_seat_join.confirmed(1) ||
                    g_stock_target != -1 || g_stock_handed_off || !g_visible)
                    std::abort();
                std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_HOTPLUG revoked_resumed_root=1\n");
            }
            if (frame == 400u) {
                SDL_VirtualJoystickDesc desc;
                SDL_INIT_INTERFACE(&desc);
                desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
                desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
                desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
                desc.vendor_id = 0x1209;
                desc.product_id = 0x5573;
                desc.name = "UR root 2P replacement";
                const auto id = SDL_AttachVirtualJoystick(&desc);
                pads[1] = id ? SDL_OpenJoystick(id) : nullptr;
                if (!pads[1]) std::abort();
            }
            if (frame == 430u) {
                replacement_p2 = snesrecomp_desktop_product_seat_source(1);
                if (replacement_p2 == -1 || replacement_p2 == original_p2 ||
                    snesrecomp_desktop_product_seat_source(0) != original_p1 ||
                    g_two_seat_join.open() || g_tournament_panel_open ||
                    g_stock_target != -1 || g_stock_handed_off) std::abort();
                std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_HOTPLUG replacement_unconfirmed=1\n");
            }
            // The aborted join leaves the root's Multiplayer selection intact.
            if (frame == 440u || frame == 441u)
                press(0, SDL_GAMEPAD_BUTTON_SOUTH, frame == 440u);
            if (frame == 456u || frame == 457u)
                press(0, SDL_GAMEPAD_BUTTON_DPAD_RIGHT, frame == 456u);
            if (frame == 480u || frame == 481u)
                press(0, SDL_GAMEPAD_BUTTON_SOUTH, frame == 480u);
            if (frame == 510u) {
                if (!g_two_seat_join.open() || !g_tournament_selected ||
                    !g_two_seat_join.confirmed(0) || g_two_seat_join.confirmed(1) ||
                    g_two_seat_join.ready() || g_tournament_panel_open ||
                    g_stock_target != -1 || g_stock_handed_off ||
                    snesrecomp_desktop_product_seat_source(1) != replacement_p2)
                    std::abort();
                std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_HOTPLUG fresh_p2_required=1\n");
            }
            if (frame == 520u || frame == 521u)
                press(1, SDL_GAMEPAD_BUTTON_SOUTH, frame == 520u);
            if (frame == 560u) {
                const auto* p1 = g_two_seat_join.participant(0);
                const auto* p2 = g_two_seat_join.participant(1);
                if (!p1 || !p2 || p1->profile_id != p1_id || p2->profile_id != p2_id ||
                    g_join_p2_source != replacement_p2 ||
                    !confirmed_join_still_admissible() || !g_tournament_panel_open ||
                    !g_tournament_modal_frozen || g_tournament_panel.page != Page::Standings ||
                    !g_tournament_session ||
                    !ur::product::local_tournament_complete(g_tournament_session->results) ||
                    g_stock_target != -1 || g_stock_handed_off) std::abort();
                std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_HOTPLUG replacement_confirmed_frozen=1\n");
            }
            if (frame == 640u || frame == 641u)
                press(0, SDL_GAMEPAD_BUTTON_EAST, frame == 640u);
            if (frame == 680u) {
                if (!g_visible || g_tournament_panel_open || g_tournament_modal_frozen ||
                    g_two_seat_join.open() || g_stock_target != -1 || g_stock_handed_off)
                    std::abort();
                std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_HOTPLUG closed_root=1\n");
            }
            return;
        }
        // J08: the same real join must reject an event whose committed
        // receipt depends on a damaged or missing match sidecar. Stop before
        // the healthy cold route's standings navigation.
        if (tournament_cold && variant && std::strcmp(variant, "lease-invalid-pair") == 0) {
            if (frame == 196u || frame == 197u) {
                if (!SDL_SetJoystickVirtualButton(pads[0],
                        SDL_GAMEPAD_BUTTON_DPAD_RIGHT, frame == 196u)) std::abort();
            }
            if (frame == 300u) {
                if (!g_visible || g_tournament_panel_open || g_tournament_modal_frozen ||
                    g_tournament_session || g_two_seat_join.open() ||
                    g_root_notice != "EVENT DATA - RESTORE BACKUP" ||
                    g_stock_target != -1 || g_stock_handed_off ||
                    g_tournament_host.awaiting_capture()) std::abort();
                std::fprintf(stderr,
                    "UR_BALDOSA_TOURNAMENT_J08 invalid_pair_denied=1 root_notice=EVENT DATA - RESTORE BACKUP\n");
            }
            return;
        }
        const bool successor = tournament_cold && variant &&
            std::strcmp(variant, "successor") == 0;
        const bool restore_three_scored = tournament_cold && variant &&
            std::strcmp(variant, "restore-three-scored") == 0;
        const bool restore_three_twice = tournament_cold && variant &&
            std::strcmp(variant, "restore-three-twice") == 0;
        const bool restore_three_thrice = tournament_cold && variant &&
            std::strcmp(variant, "restore-three-thrice") == 0;
        const bool restore_three_four = tournament_cold && variant &&
            std::strcmp(variant, "restore-three-four") == 0;
        const bool restore_three_five = tournament_cold && variant &&
            std::strcmp(variant, "restore-three-five") == 0;
        const bool restore_three_complete = tournament_cold && variant &&
            std::strcmp(variant, "restore-three-complete") == 0;
        const bool restore_three = tournament_cold && variant &&
            (std::strcmp(variant, "restore-three") == 0 || restore_three_scored ||
             restore_three_twice || restore_three_thrice || restore_three_four || restore_three_five);
        const bool score_three = tournament_play && variant &&
            (std::strcmp(variant, "score-three") == 0 || score_martin || score_andrew || score_martin_p1);
        static bool score_switcher = false;
        // Exercise only the initial tournament; preserve the six-fixture
        // regression routes. P2 must not operate the P1-owned frozen panel.
        const bool p2_modal_probe = tournament_play && !variant;
        const bool lease_owner = tournament_play && variant &&
            std::strcmp(variant, "lease-owner") == 0;
        const bool lease_busy = tournament_play && variant &&
            std::strcmp(variant, "lease-busy") == 0;
        const bool lease_retry = tournament_play && variant &&
            (std::strcmp(variant, "lease-retry") == 0 ||
             std::strcmp(variant, "lease-cut-c14") == 0 ||
             std::strcmp(variant, "lease-cut-stage") == 0 ||
             std::strcmp(variant, "lease-cut-c15") == 0);
        const bool lease_uncredited = tournament_cold && variant &&
            std::strcmp(variant, "lease-uncredited") == 0;
        const bool lease_completed = tournament_cold && variant &&
            std::strcmp(variant, "lease-completed-rearm") == 0;
        struct J06Input { unsigned samples, nonzero, start_only, south_only, right_only, last; };
        const auto p2_mapped = []() {
            J06Input result{};
            ur_baldosa_product_j06_input_snapshot(&result.samples,
                &result.nonzero, &result.start_only, &result.south_only,
                &result.right_only, &result.last);
            return result;
        };
        static J06Input held_baseline{}, fresh_baseline{}, south_baseline{}, right_baseline{};
        const auto p2_physical_start = [&]() {
            return pads[1] && SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_START);
        };
        if (tournament_play || tournament_cold) {
            using Page = ur::product::LocalTournamentPanelPage;
            if (tournament_cold && frame == 300u) {
                if (!g_tournament_panel_open || !g_tournament_session ||
                    g_tournament_panel.page != Page::Standings ||
                    g_last_native_destination_stage != "local-tournament" ||
                    ur::product::local_tournament_complete(g_tournament_session->results) ==
                        (restore_three || lease_uncredited))
                    std::abort();
                if (lease_uncredited &&
                    (g_tournament_session->results.fixtures.size() != 1 ||
                     g_tournament_session->results.results.size() != 1 ||
                     g_tournament_session->results.results[0]))
                    std::abort();
                if (restore_three || restore_three_complete) {
                    const auto& state = g_tournament_session->results;
                    if (state.entrants.size() != 3 || state.legs != 2 ||
                        state.fixtures.size() != 6 ||
                        std::count_if(state.results.begin(), state.results.end(),
                            [](const auto& result) { return result.has_value(); }) !=
                            (restore_three_complete ? 6 : restore_three_five ? 5 : restore_three_four ? 4 : restore_three_thrice ? 3 : restore_three_twice ? 2 : restore_three_scored ? 1 : 0))
                        std::abort();
                }
                const auto notice = ur::product::local_tournament_result_notice(
                    g_tournament_session->results, g_tournament_catalog);
                std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_COLD standings=%s\n",
                    notice.c_str());
                if (restore_three_complete) {
                    for (const auto& standing : ur::product::local_tournament_standings(
                            g_tournament_session->results)) {
                        const auto row = ur::product::local_tournament_standing_row(
                            standing, g_tournament_catalog);
                        std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_FINAL row=%s\n", row.c_str());
                    }
                }
            }
            // After C15, explicitly try the completed fixture through the
            // ordinary controller path, then continue to the existing History check.
            if (lease_completed && frame >= 310u && frame <= 371u) {
                if (frame == 310u || frame == 311u ||
                        frame == 370u || frame == 371u) {
                    if (!SDL_SetJoystickVirtualButton(pads[0],
                            SDL_GAMEPAD_BUTTON_DPAD_RIGHT,
                            frame == 310u || frame == 370u)) std::abort();
                }
                if (frame == 330u || frame == 331u) {
                    if (frame == 330u &&
                        (!g_tournament_panel_open || !g_tournament_modal_frozen ||
                         !g_tournament_session || g_tournament_panel.page != Page::Fixtures ||
                         g_tournament_panel.fixture_cursor != 0 ||
                         g_tournament_session->results.fixtures.size() != 1 ||
                         g_tournament_session->results.results.size() != 1 ||
                         !g_tournament_session->results.results[0] ||
                         !confirmed_join_still_admissible())) std::abort();
                    if (!SDL_SetJoystickVirtualButton(pads[0],
                            SDL_GAMEPAD_BUTTON_SOUTH, frame == 330u)) std::abort();
                }
                if (frame == 350u) {
                    if (!g_tournament_panel_open || !g_tournament_modal_frozen ||
                        !g_tournament_session || g_tournament_panel.page != Page::Fixtures ||
                        !ur::product::local_tournament_complete(g_tournament_session->results) ||
                        g_tournament_notice != "NOT YOUR UNPLAYED FIXTURE" ||
                        g_stock_target != -1 || g_stock_handed_off ||
                        g_tournament_host.awaiting_capture()) std::abort();
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_COMPLETED rearm_denied=1 stock_denied=1\n");
                }
                return;
            }
            if (tournament_cold && frame == 400u) {
                if (!g_tournament_panel_open ||
                    g_tournament_panel.page != Page::History ||
                    g_last_native_destination_stage != "local-tournament" ||
                    g_tournament_history.size() !=
                        (lease_uncredited ? 0u : restore_three_complete ? 2u : 1u))
                    std::abort();
                auto rows = g_tournament_history;
                std::sort(rows.begin(), rows.end());
                const auto history = lease_uncredited ? std::string("NO COMPLETED EVENTS") :
                    restore_three_complete ? rows[0] + " | " + rows[1] : rows[0];
                std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_COLD history=%s\n",
                    history.c_str());
            }
            if (p2_modal_probe) {
                // Two genuine P2 Back presses, including a release/repress,
                // must neither close Setup nor revoke P2's confirmed seat.
                if (frame == 260u || frame == 262u ||
                    frame == 270u || frame == 272u) {
                    if (!SDL_SetJoystickVirtualButton(pads[1],
                            SDL_GAMEPAD_BUTTON_EAST,
                            frame == 260u || frame == 270u)) std::abort();
                    return;
                }
                if (frame == 280u) {
                    if (!g_tournament_panel_open || !g_tournament_modal_frozen ||
                        g_tournament_panel.page != Page::Setup ||
                        !confirmed_join_still_admissible() || g_stock_target != -1)
                        std::abort();
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2 modal_back_repress_ignored=1\n");
                }
                // Initial two-racer Setup: use normal P1 SDL edges to
                // deselect one entrant, refuse START, restore the same
                // entrant and retry in this frozen session. Preserve the
                // existing P2 hold and the normal 370/440 create/arm edges.
                if (frame == 284u || frame == 285u ||
                    frame == 310u || frame == 311u ||
                    frame == 330u || frame == 331u ||
                    frame == 340u || frame == 341u ||
                    frame == 350u || frame == 351u) {
                    if (frame == 284u &&
                        (!g_tournament_panel_open ||
                         g_tournament_panel.page != Page::Setup ||
                         g_tournament_panel.cursor != 0 ||
                         g_tournament_panel.selected.size() != 2 ||
                         !g_tournament_panel.selected[0] ||
                         ur::product::local_tournament_setup_selected_count(g_tournament_panel) != 2))
                        std::abort();
                    if (frame == 310u &&
                        (g_tournament_panel.page != Page::Setup ||
                         g_tournament_panel.cursor !=
                             ur::product::local_tournament_setup_start_row(g_tournament_panel) ||
                         ur::product::local_tournament_setup_selected_count(g_tournament_panel) != 1))
                        std::abort();
                    const auto button = frame == 330u || frame == 331u
                        ? SDL_GAMEPAD_BUTTON_DPAD_DOWN
                        : frame == 350u || frame == 351u
                            ? SDL_GAMEPAD_BUTTON_DPAD_UP : SDL_GAMEPAD_BUTTON_SOUTH;
                    if (!SDL_SetJoystickVirtualButton(pads[0], button,
                            frame == 284u || frame == 310u || frame == 330u ||
                            frame == 340u || frame == 350u)) std::abort();
                    return;
                }
                if (frame == 320u || frame == 360u) {
                    const bool refused = frame == 320u;
                    if (!g_tournament_panel_open || !g_tournament_modal_frozen ||
                        g_tournament_panel.page != Page::Setup ||
                        g_tournament_panel.cursor !=
                            ur::product::local_tournament_setup_start_row(g_tournament_panel) ||
                        ur::product::local_tournament_setup_selected_count(g_tournament_panel) !=
                            (refused ? 1u : 2u) ||
                        (refused ? g_tournament_notice != "SELECT AT LEAST 2 RACERS"
                                 : !g_tournament_notice.empty()) ||
                        g_tournament_session || g_tournament_host.awaiting_capture() ||
                        !confirmed_join_still_admissible() ||
                        g_stock_target != -1 || g_stock_handed_off ||
                        g_last_native_destination_stage != "local-tournament")
                        std::abort();
                    std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_SETUP %s\n",
                        refused ? "refused=1 selected=1 stock_denied=1"
                                : "retry_ready=1 selected=2 notice_cleared=1");
                }
                // East is also the original game's SNES A/stunt bit.
                // A new press wholly inside the frozen Fixtures page must
                // remain latched out when the guest resumes.
                if (frame == 390u) {
                    if (!g_tournament_panel_open || !g_tournament_modal_frozen ||
                        g_tournament_panel.page != Page::Fixtures ||
                        SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_EAST) ||
                        !SDL_SetJoystickVirtualButton(pads[1],
                            SDL_GAMEPAD_BUTTON_EAST, true)) std::abort();
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2_EAST pressed_only_in_modal=1\n");
                    return;
                }
                // All opening controls and the modal-only East must remain
                // held through the frozen panel and the stock handoff.
                if (frame == 400u) {
                    held_baseline = p2_mapped();
                    if (!g_tournament_panel_open || g_tournament_panel.page != Page::Fixtures ||
                        !SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_EAST) ||
                        !SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_SOUTH) ||
                        !p2_physical_start() ||
                        !SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_DPAD_RIGHT))
                        std::abort();
                    return;
                }
                if (frame == 420u) {
                    if (!g_tournament_panel_open || !g_tournament_modal_frozen ||
                        g_tournament_panel.page != Page::Fixtures ||
                        !confirmed_join_still_admissible() || g_stock_target != -1)
                        std::abort();
                    if (!SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_EAST) ||
                        !SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_SOUTH) ||
                        !p2_physical_start() ||
                        !SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_DPAD_RIGHT))
                        std::abort();
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2 modal_start_held_ignored=1\n");
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2_MULTIBIT held_preopen_right_confirmation_south_start=1\n");
                }
            }
            // Up wraps to START, default two-profile roster and one leg.
            static constexpr Step play[] = {
                {196u, 0, SDL_GAMEPAD_BUTTON_DPAD_RIGHT},
                {300u, 0, SDL_GAMEPAD_BUTTON_DPAD_UP},
                {370u, 0, SDL_GAMEPAD_BUTTON_SOUTH},
                {440u, 0, SDL_GAMEPAD_BUTTON_SOUTH},
            };
            static constexpr Step cold[] = {
                {196u, 0, SDL_GAMEPAD_BUTTON_DPAD_RIGHT},
                {320u, 0, SDL_GAMEPAD_BUTTON_DPAD_LEFT},
                {420u, 0, SDL_GAMEPAD_BUTTON_EAST},
                {500u, 0, SDL_GAMEPAD_BUTTON_EAST},
            };
            // Same genuine completed-event route, then A instead of B.
            // Every setup edit is a normal SDL edge; state is read only to
            // select the unselected third racer irrespective of catalog order.
            if (successor && (frame == 500u || frame == 501u)) {
                if (!SDL_SetJoystickVirtualButton(pads[0],
                        SDL_GAMEPAD_BUTTON_SOUTH, frame == 500u)) std::abort();
                return;
            }
            if (successor && frame == 520u) {
                if (!g_tournament_panel_open || !g_tournament_session ||
                    g_tournament_panel.page != Page::Setup ||
                    !ur::product::local_tournament_complete(g_tournament_session->results) ||
                    g_tournament_panel.candidates.size() != 3 ||
                    ur::product::local_tournament_setup_selected_count(g_tournament_panel) != 2)
                    std::abort();
                std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_SUCCESSOR setup=1 incumbent_complete=1\n");
            }
            if (successor && frame >= 540u && frame < 780u) {
                static SDL_GamepadButton pressed = SDL_GAMEPAD_BUTTON_INVALID;
                const unsigned offset = frame - 540u;
                if (offset % 12u == 1u && pressed != SDL_GAMEPAD_BUTTON_INVALID) {
                    if (!SDL_SetJoystickVirtualButton(pads[0], pressed, false))
                        std::abort();
                    pressed = SDL_GAMEPAD_BUTTON_INVALID;
                    return;
                }
                if (offset % 12u == 0u && g_tournament_panel.page == Page::Setup) {
                    const auto& state = g_tournament_panel;
                    const bool select_racer = state.cursor < state.selected.size() &&
                        !state.selected[state.cursor];
                    const bool add_leg = state.cursor ==
                        ur::product::local_tournament_setup_legs_row(state) &&
                        state.legs == 1;
                    const bool start = state.cursor ==
                        ur::product::local_tournament_setup_start_row(state);
                    if (start && (state.legs != 2 ||
                            ur::product::local_tournament_setup_selected_count(state) != 3))
                        std::abort();
                    pressed = select_racer || add_leg || start
                        ? SDL_GAMEPAD_BUTTON_SOUTH : SDL_GAMEPAD_BUTTON_DPAD_DOWN;
                    if (!SDL_SetJoystickVirtualButton(pads[0], pressed, true))
                        std::abort();
                    return;
                }
            }
            if (successor && frame == 800u) {
                if (!g_tournament_panel_open || !g_tournament_session ||
                    g_tournament_panel.page != Page::Fixtures ||
                    g_tournament_session->results.entrants.size() != 3 ||
                    g_tournament_session->results.legs != 2 ||
                    g_tournament_session->results.fixtures.size() != 6 ||
                    std::any_of(g_tournament_session->results.results.begin(),
                        g_tournament_session->results.results.end(),
                        [](const auto& result) { return result.has_value(); }))
                    std::abort();
                std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_SUCCESSOR fixtures=6 entrants=3 legs=2 credited=0\n");
            }
            // A frozen panel cannot reach the guest-frame quit script until
            // the player exits. After witnessing the successor schedule,
            // return by ordinary P1 Back (Fixtures may return via Standings).
            if (successor) {
                static bool back_pressed = false;
                if (frame == 820u || frame == 840u) {
                    if (g_tournament_panel_open) {
                        if (!SDL_SetJoystickVirtualButton(pads[0],
                                SDL_GAMEPAD_BUTTON_EAST, true)) std::abort();
                        back_pressed = true;
                    }
                    return;
                }
                if (frame == 821u || frame == 841u) {
                    if (back_pressed && !SDL_SetJoystickVirtualButton(pads[0],
                            SDL_GAMEPAD_BUTTON_EAST, false)) std::abort();
                    back_pressed = false;
                    return;
                }
                if (frame == 860u && g_tournament_panel_open) std::abort();
            }
            // A cold successor already owns its six-fixture schedule.
            // Navigate to the actual seated fixture; do not create a new event
            // or inject a fixture result. The existing guest route below earns it.
            if (score_three) {
                if (frame == 300u || frame == 301u) {
                    if (!SDL_SetJoystickVirtualButton(pads[0],
                            SDL_GAMEPAD_BUTTON_DPAD_RIGHT, frame == 300u))
                        std::abort();
                    return;
                }
                if (frame == 370u || frame == 371u) return;
                if (frame == 400u) {
                    if (!g_tournament_panel_open || !g_tournament_session ||
                        g_tournament_panel.page != Page::Fixtures) std::abort();
                    const auto& state = g_tournament_session->results;
                    const auto cursor = g_tournament_panel.fixture_cursor;
                    const auto* p1 = g_two_seat_join.participant(0);
                    const auto* p2 = g_two_seat_join.participant(1);
                    if (!p1 || !p2 || p1->profile_id != (score_martin_p1 ? "martin" : score_andrew ? "andrew" : "mike") ||
                        p2->profile_id != ((score_reversed || score_martin_mike) ? "mike" : (score_martin || score_andrew_martin) ? "martin" : "andrew") ||
                        state.entrants.size() != 3 ||
                        state.legs != 2 || state.fixtures.size() != 6 ||
                        std::count_if(state.results.begin(), state.results.end(),
                            [](const auto& result) { return result.has_value(); }) !=
                            (score_martin_andrew ? 5 : score_martin_mike ? 4 : score_andrew_martin ? 3 : score_reversed ? 2 : score_martin ? 1 : 0) ||
                        !ur::product::local_tournament_fixture_playable_by(
                            state, cursor, p1->profile_id, p2->profile_id))
                        std::abort();
                    const auto& course = state.fixtures[cursor].course_id;
                    if (course != "course:01" && course != "course:04") std::abort();
                    score_switcher = course == "course:04";
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_SUCCESSOR playing=%zu course=%s p1=%s p2=%s\n",
                        cursor, course.c_str(), p1->profile_id.c_str(), p2->profile_id.c_str());
                }
            }
            // J07: use ordinary SDL navigation on the same existing
            // two-racer event. The first process retains the real lease;
            // a separate process must see Busy rather than enter stock.
            if (lease_busy || lease_retry) {
                if (frame == 300u || frame == 301u) {
                    if (!SDL_SetJoystickVirtualButton(pads[0],
                            SDL_GAMEPAD_BUTTON_DPAD_RIGHT, frame == 300u))
                        std::abort();
                    return;
                }
                if (frame == 370u || frame == 371u) return;
                if (frame == 400u) {
                    if (!g_tournament_panel_open || !g_tournament_modal_frozen ||
                        !g_tournament_session || g_tournament_panel.page != Page::Fixtures ||
                        g_tournament_session->results.fixtures.size() != 1 ||
                        g_tournament_session->results.results[0] ||
                        g_tournament_panel.fixture_cursor != 0 ||
                        !confirmed_join_still_admissible()) std::abort();
                }
            }
            if (lease_owner && frame >= 442u) return;
            if (lease_busy && frame >= 442u) {
                if (frame == 460u) {
                    if (!g_tournament_panel_open || !g_tournament_modal_frozen ||
                        g_tournament_panel.page != Page::Fixtures ||
                        g_last_native_destination_stage != "local-tournament" ||
                        g_tournament_notice != "FIXTURE BUSY - RETRY" ||
                        g_stock_target != -1 || g_stock_handed_off ||
                        g_tournament_host.awaiting_capture()) std::abort();
                    std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_LEASE busy_visible=1 stock_denied=1\n");
                }
                static bool back_pressed = false;
                if (frame == 480u || frame == 500u) {
                    if (g_tournament_panel_open) {
                        if (!SDL_SetJoystickVirtualButton(pads[0],
                                SDL_GAMEPAD_BUTTON_EAST, true)) std::abort();
                        back_pressed = true;
                    }
                }
                if (frame == 481u || frame == 501u) {
                    if (back_pressed && !SDL_SetJoystickVirtualButton(pads[0],
                            SDL_GAMEPAD_BUTTON_EAST, false)) std::abort();
                    back_pressed = false;
                }
                if (frame == 540u) {
                    if (g_tournament_panel_open || g_tournament_modal_frozen ||
                        !g_visible || g_stock_target != -1 || g_stock_handed_off)
                        std::abort();
                    std::fprintf(stderr, "UR_BALDOSA_TOURNAMENT_LEASE closed_root=1\n");
                }
                return;
            }
            const auto& route = tournament_play ? play : cold;
            for (const auto& step : route) {
                if (frame != step.frame && frame != step.frame + 1u) continue;
                if (!pads[step.seat] || !SDL_SetJoystickVirtualButton(
                        pads[step.seat], step.button, frame == step.frame))
                    std::abort();
                return;
            }
        }
        // Mode 34 extends the *same two SDL seats* past stock admission.
        // Every stock-menu and race input remains a real host gamepad event.
        // The original source phase/ticker, not elapsed fixture time, gates GO.
        // This intentionally does not inject guest RAM or fabricate a result.
        if (std::strcmp(opt, "34") == 0 || tournament_play) {
            static unsigned two_stage = 0;
            static unsigned two_setup_start = 0;
            static unsigned two_go_frame = 0;
            const unsigned source_phase =
                static_cast<unsigned>(g_ram[0x0053u]) |
                (static_cast<unsigned>(g_ram[0x0054u]) << 8);
            // The stock F9 menu can precede the SRAM writer. Preserve
            // the prior pair and the actual per-rider finish snapshots
            // through that boundary, including after the host publishes.
            // This is read-only, bounded to the opt-in successor smoke.
            if (score_three && (two_stage != 0 ||
                    (g_stock_handed_off && !g_visible)) &&
                    g_sram && g_sram_size >= 0x061cu) {
                const auto sram_word = [](unsigned offset) {
                    return static_cast<int>(g_sram[offset]) |
                        (static_cast<int>(g_sram[offset + 1u]) << 8);
                };
                const auto finish = [](int player) {
                    const auto line = ur_uniracers_read_line_snapshot(
                        g_ram, sizeof(g_ram), player);
                    if (!line.valid) return -1;
                    return (line.minutes * 60 + line.tens_seconds * 10 +
                            line.seconds) * 100 +
                        line.tenths * 10 + line.hundredths;
                };
                const std::array<int, 8> sample = {{
                    g_ram[0x009fu], g_ram[0x0313u],
                    sram_word(0x0618u), sram_word(0x061au),
                    ur_uniracers_read_laps_remaining(g_ram, sizeof(g_ram), 0),
                    ur_uniracers_read_laps_remaining(g_ram, sizeof(g_ram), 1),
                    finish(0), finish(1),
                }};
                static bool sampled = false;
                static std::array<int, 8> previous{};
                if (!sampled || sample != previous) {
                    sampled = true;
                    previous = sample;
                    std::fprintf(stderr,
                        "UR_BALDOSA_TWO_PAD_RESULT_CHRONOLOGY frame=%u phase=%04x menu=%02x active=%d sram=%d,%d laps=%d,%d line=%d,%d\n",
                        g_title_guest_frame, source_phase, static_cast<unsigned>(sample[0]),
                        sample[1], sample[2], sample[3], sample[4], sample[5],
                        sample[6], sample[7]);
                }
            }
            if (two_stage == 0 && g_stock_handed_off && !g_visible &&
                g_ram[0x009fu] == 0x3du && g_ram[0x0313u] != 1u &&
                source_phase == 0xf60cu) {
                two_stage = 1;
                two_setup_start = frame + 900u;
                std::fprintf(stderr,
                    "UR_BALDOSA_MODERN_TWO_PAD_RACE source_stock_setup=1 menu=3d phase=f60c\n");
            }
            // The retained 50608111760 trace shows the cold Andrew save
            // does not preselect Andrew in the stock picker: cursor and live
            // riders are zero, and the first Start hands ownership to P2.
            // Explicitly choose Andrew on P1 before that Start. Selecting
            // Mike on P2 while P1 is still Mike cannot confirm the pair.
            // Preserve the actual rider/result assertions; the proposed
            // input route must still be verified by native execution.
            if ((score_andrew || score_martin_p1) && two_stage == 1 &&
                    (frame + 40u == two_setup_start ||
                     frame + 38u == two_setup_start)) {
                if (!pads[0] || !SDL_SetJoystickVirtualButton(
                        pads[0], score_martin_p1 ? SDL_GAMEPAD_BUTTON_DPAD_DOWN : SDL_GAMEPAD_BUTTON_DPAD_RIGHT,
                        frame + 40u == two_setup_start))
                    std::abort();
                if (frame + 38u == two_setup_start)
                    std::fprintf(stderr,
                        "UR_BALDOSA_TWO_PAD_REVERSED source_p1_picker=%s seat=1\n",
                        score_martin_p1 ? "down" : "right");
                return;
            }
            // Compare the two successful successor pickers with the failing
            // reversed seats. Sample before and after each ordinary SDL
            // edge, including settled values before the next confirmation.
            // 009B is the stock cursor; 0FEF and SRAM 0743 are historical
            // ownership leads (analysis/ui-state-map.yml), not assertions.
            // SRAM 0748/0749 are original executed rider selectors
            // (analysis/data/qa08-original-executed-racer-selectors-1781.json).
            // 017D/017F are the independently checked result rider bytes.
            // No writes, no new inputs and no raw memory artifact.
            if (score_three && (two_stage == 1 || two_stage == 2) &&
                    frame >= two_setup_start && frame - two_setup_start <= 856u &&
                    g_sram && g_sram_size >= 0x074au) {
                const unsigned elapsed = frame - two_setup_start;
                for (unsigned edge : {0u, 202u, 234u, 436u, 480u, 520u, 560u, 638u, 840u}) {
                    if (elapsed != edge && elapsed != edge + 4u &&
                        elapsed != edge + 16u) continue;
                    std::fprintf(stderr,
                        "UR_BALDOSA_TWO_PAD_PICKER offset=%u phase=%04x menu=%02x cursor=%02x selector=%02x owner=%02x saved=%u,%u live=%u,%u\n",
                        elapsed, source_phase,
                        static_cast<unsigned>(g_ram[0x009fu]),
                        static_cast<unsigned>(g_ram[0x009bu]),
                        static_cast<unsigned>(g_ram[0x0fefu]),
                        static_cast<unsigned>(g_sram[0x0743u]),
                        static_cast<unsigned>(g_sram[0x0748u]),
                        static_cast<unsigned>(g_sram[0x0749u]),
                        static_cast<unsigned>(g_ram[0x017du]),
                        static_cast<unsigned>(g_ram[0x017fu]));
                    break;
                }
            }
            if (p2_modal_probe && two_stage == 1) {
                // $030F/$0310 is not a neutral controller word in stock
                // setup (actual run 50715139313: b73c with mapped P2 zero).
                // Witness the real pre-script guest input seam instead.
                // Count every guest-owned frame, not just a lucky sample.
                const auto mapped = p2_mapped();
                if (frame + 800u == two_setup_start ||
                    frame + 100u == two_setup_start ||
                    frame + 90u == two_setup_start) {
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2_DIAG host_frame=%u guest_frame=%u samples=%u nonzero=%u start_only=%u mapped=%04x physical_start=%d\n",
                        frame, g_title_guest_frame, mapped.samples, mapped.nonzero,
                        mapped.start_only, mapped.last, p2_physical_start() ? 1 : 0);
                    if (mapped.samples <= held_baseline.samples ||
                        mapped.nonzero != held_baseline.nonzero ||
                        mapped.last != 0u ||
                        p2_physical_start() != (frame + 90u != two_setup_start))
                        std::abort();
                }
                if (frame + 800u == two_setup_start) {
                    if (mapped.samples - held_baseline.samples < 5u ||
                        !SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_EAST) ||
                        !SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_SOUTH) ||
                        !SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_DPAD_RIGHT))
                        std::abort();
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2 resumed_held_mapped=0000\n");
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2_MULTIBIT resumed_all_held_neutral=1\n");
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2_EAST resumed_held_neutral=1\n");
                }
                if (frame + 780u == two_setup_start) {
                    if (mapped.nonzero != held_baseline.nonzero ||
                        mapped.last != 0u ||
                        !SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_EAST) ||
                        !SDL_SetJoystickVirtualButton(pads[1],
                            SDL_GAMEPAD_BUTTON_EAST, false)) std::abort();
                    return;
                }
                if (frame + 770u == two_setup_start) {
                    if (mapped.nonzero != held_baseline.nonzero || mapped.last != 0u ||
                        SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_EAST))
                        std::abort();
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2_EAST released_neutral=1\n");
                }
                // Release the SDL South (confirmation) button independently,
                // then repress while Start and Right remain physically held.
                // Native run 50752451017 observed mapped word 0001 (SNES B),
                // not 0100 (SNES A); neither other held bit may leak.
                if (frame + 740u == two_setup_start) {
                    if (mapped.nonzero != held_baseline.nonzero ||
                        !SDL_SetJoystickVirtualButton(pads[1],
                            SDL_GAMEPAD_BUTTON_SOUTH, false)) std::abort();
                    return;
                }
                if (frame + 700u == two_setup_start) {
                    if (mapped.nonzero != held_baseline.nonzero || mapped.last != 0u ||
                        SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_SOUTH) ||
                        !p2_physical_start() ||
                        !SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_DPAD_RIGHT))
                        std::abort();
                    south_baseline = mapped;
                    if (!SDL_SetJoystickVirtualButton(pads[1],
                            SDL_GAMEPAD_BUTTON_SOUTH, true)) std::abort();
                    return;
                }
                if (frame + 698u == two_setup_start) {
                    if (!SDL_SetJoystickVirtualButton(pads[1],
                            SDL_GAMEPAD_BUTTON_SOUTH, false)) std::abort();
                    return;
                }
                if (frame + 690u == two_setup_start) {
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2_DIAG south samples=%u nonzero=%u south_only=%u mapped=%04x physical_start=%d physical_right=%d\n",
                        mapped.samples - south_baseline.samples,
                        mapped.nonzero - south_baseline.nonzero,
                        mapped.south_only - south_baseline.south_only, mapped.last,
                        p2_physical_start() ? 1 : 0,
                        SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_DPAD_RIGHT) ? 1 : 0);
                    if (mapped.south_only <= south_baseline.south_only ||
                        mapped.nonzero - south_baseline.nonzero != mapped.south_only - south_baseline.south_only ||
                        mapped.last != 0u || !p2_physical_start() ||
                        !SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_DPAD_RIGHT))
                        std::abort();
                    held_baseline = mapped;
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2_MULTIBIT fresh_south=0001 other_held_neutral=1\n");
                }
                if (frame + 120u == two_setup_start) {
                    if (mapped.nonzero != held_baseline.nonzero ||
                        !SDL_SetJoystickVirtualButton(pads[1],
                            SDL_GAMEPAD_BUTTON_DPAD_RIGHT, false)) std::abort();
                    return;
                }
                if (frame + 110u == two_setup_start) {
                    if (mapped.nonzero != held_baseline.nonzero || mapped.last != 0u ||
                        SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_DPAD_RIGHT) ||
                        !p2_physical_start()) std::abort();
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2_MULTIBIT right_released_start_held_neutral=1\n");
                }
                if (frame == two_setup_start + 202u) {
                    if (mapped.last != 0u) std::abort();
                    right_baseline = mapped;
                }
                if (frame == two_setup_start + 210u) {
                    if (mapped.right_only <= right_baseline.right_only ||
                        mapped.nonzero - right_baseline.nonzero !=
                            mapped.right_only - right_baseline.right_only ||
                        mapped.last != 0u ||
                        SDL_GetJoystickButton(pads[1], SDL_GAMEPAD_BUTTON_DPAD_RIGHT))
                        std::abort();
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2_MULTIBIT fresh_right=0080 final_neutral=1\n");
                }
                if (frame + 100u == two_setup_start) {
                    if (!SDL_SetJoystickVirtualButton(pads[1],
                            SDL_GAMEPAD_BUTTON_START, false)) std::abort();
                    return;
                }
                if (frame + 90u == two_setup_start)
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2 released_mapped=0000\n");
                // The existing physical P2 Start pulse confirms the stock
                // rider. Require exact Start and subsequent neutral input.
                if (frame == two_setup_start + 234u) {
                    if (mapped.last != 0u || p2_physical_start()) std::abort();
                    fresh_baseline = mapped;
                }
                if (frame == two_setup_start + 240u) {
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2_DIAG fresh samples=%u nonzero=%u start_only=%u mapped=%04x physical_start=%d\n",
                        mapped.samples - fresh_baseline.samples,
                        mapped.nonzero - fresh_baseline.nonzero,
                        mapped.start_only - fresh_baseline.start_only,
                        mapped.last, p2_physical_start() ? 1 : 0);
                    if (mapped.samples <= fresh_baseline.samples ||
                        mapped.start_only <= fresh_baseline.start_only ||
                        mapped.nonzero - fresh_baseline.nonzero !=
                            mapped.start_only - fresh_baseline.start_only ||
                        mapped.last != 0u || p2_physical_start()) std::abort();
                    std::fprintf(stderr,
                        "UR_BALDOSA_TOURNAMENT_P2 fresh_mapped=0008 final_mapped=0000\n");
                }
            }
            if (two_stage == 1 && frame >= two_setup_start) {
                // Source-backed stock path: P1 racer, P2's default Andrew
                // racer, then tour, track and NOW PLAYING. Distinct SDL
                // pads, with two-frame Start presses and 200-frame settling.
                // Andrew is the independently created P2 profile in this
                // journey; changing its stock rider would invalidate binding.
                // The real stock P2 picker needs a directional selection
                // before its Start. The earlier five-Start-only fixture
                // remained in F60C for 10,000 frames (Win32 #40337863432).
                // The established ordinary 2P Mike/Andrew source route uses
                // P2 Right, then P2 Start; Down selects a different rider.
                // Keep both actions on the actual SDL P2 device.
                // P1 is explicitly moved to Andrew before its Start.
                // P2 then moves Left to Mike from the P1 picker position;
                // actual stock result identities remain mandatory.
                if (score_andrew && frame == two_setup_start &&
                        g_sram && g_sram_size >= 0x0749u)
                    std::fprintf(stderr,
                        "UR_BALDOSA_TWO_PAD_REVERSED saved_rider=%u\n",
                        static_cast<unsigned>(g_sram[0x0748u]));
                // Andrew starts at stock cursor 1. Move P2 to 0 before the
                // established Down edge to Martin. Martin likewise moves Up to Mike
                // before Right to Andrew. Both edges use SDL;
                // final source rider identity remains independently verified.
                if ((score_andrew_martin || score_martin_andrew) && (frame == two_setup_start + 184u ||
                        frame == two_setup_start + 186u)) {
                    if (!SDL_SetJoystickVirtualButton(pads[1], score_martin_andrew ? SDL_GAMEPAD_BUTTON_DPAD_UP : SDL_GAMEPAD_BUTTON_DPAD_LEFT,
                            frame == two_setup_start + 184u)) std::abort();
                    return;
                }
                if (frame == two_setup_start + 202u ||
                    frame == two_setup_start + 204u) {
                    const auto button = score_martin_mike ? SDL_GAMEPAD_BUTTON_DPAD_UP :
                        score_reversed ? SDL_GAMEPAD_BUTTON_DPAD_LEFT :
                        (score_martin || score_andrew_martin) ? SDL_GAMEPAD_BUTTON_DPAD_DOWN :
                        SDL_GAMEPAD_BUTTON_DPAD_RIGHT;
                    if (!pads[1] || !SDL_SetJoystickVirtualButton(
                            pads[1], button, frame == two_setup_start + 202u))
                        std::abort();
                    if (frame == two_setup_start + 204u)
                        std::fprintf(stderr,
                            "UR_BALDOSA_MODERN_TWO_PAD_RACE source_p2_picker=%s seat=2\n",
                            score_martin_mike ? "up" : score_reversed ? "left" : (score_martin || score_andrew_martin) ? "down" : "right");
                    return;
                }
                // First-tour Switcher is three Down edges from Dragster.
                // Use ordinary guest controls between the tour and track
                // confirmations, as in the proven packaged course:04 route.
                if (score_three && score_switcher) {
                    for (unsigned offset : {480u, 520u, 560u}) {
                        if (frame != two_setup_start + offset &&
                            frame != two_setup_start + offset + 2u) continue;
                        if (!SDL_SetJoystickVirtualButton(pads[0],
                                SDL_GAMEPAD_BUTTON_DPAD_DOWN,
                                frame == two_setup_start + offset)) std::abort();
                        return;
                    }
                }
                struct TwoStep { unsigned offset; int seat; };
                static constexpr TwoStep start_steps[] = {
                    {0u, 0}, {234u, 1}, {436u, 0},
                    {638u, 0}, {840u, 0},
                };
                for (const auto& step : start_steps) {
                    if (frame != two_setup_start + step.offset &&
                        frame != two_setup_start + step.offset + 2u)
                        continue;
                    if (!pads[step.seat] || !SDL_SetJoystickVirtualButton(
                            pads[step.seat], SDL_GAMEPAD_BUTTON_START,
                            frame == two_setup_start + step.offset))
                        std::abort();
                    if (step.offset == 840u &&
                        frame == two_setup_start + 2u + step.offset) {
                        two_stage = 2;
                        std::fprintf(stderr,
                            "UR_BALDOSA_MODERN_TWO_PAD_RACE source_start_pulses=5 seats=1,2\n");
                    }
                    return;
                }
            }
            // One bounded source-state diagnostic if the real GO barrier
            // remains absent. Never advance the race or mint a result here.
            if (two_stage == 2 && frame == two_setup_start + 2000u) {
                std::fprintf(stderr,
                    "UR_BALDOSA_MODERN_TWO_PAD_RACE source_go_pending=1 menu=%02x phase=%04x ticker=%u\n",
                    static_cast<unsigned>(g_ram[0x009fu]), source_phase,
                    static_cast<unsigned>(g_ram[0x0e1fu]));
            }
            if (two_stage == 2 && source_phase == 0x8610u &&
                g_ram[0x0e1fu] != 0u) {
                two_stage = 3;
                two_go_frame = frame;
                std::fprintf(stderr,
                    "UR_BALDOSA_MODERN_TWO_PAD_RACE source_go=1 phase=8610 ticker=%u\n",
                    static_cast<unsigned>(g_ram[0x0e1fu]));
            }
            if (two_stage == 3) {
                const unsigned elapsed = frame - two_go_frame;
                // Established genuine 2P result drive, expressed as SDL
                // button holds rather than the old guest-input script.
                // Switcher is a different, longer course. The Dragster
                // input budget ended without a settled guest result in
                // Windows run 50560343611. Continue ordinary acceleration
                // for a bounded additional interval, and expose actual
                // source course/phase so an unresolved route can be localized.
                const unsigned drive_frames = score_switcher ? 6000u : 3190u;
                const bool right = elapsed < drive_frames;
                if (score_switcher && (elapsed % 600u == 0u || elapsed == 3190u)) {
                    const auto identity = ur_uniracers_identify_course(
                        g_ram + 0x10000u, 0x10000u);
                    std::fprintf(stderr,
                        "UR_BALDOSA_TWO_PAD_SWITCHER elapsed=%u course_valid=%d course_index=%d menu=%02x phase=%04x active=%u ticker=%u\n",
                        elapsed, identity.valid ? 1 : 0,
                        static_cast<int>(identity.course_index),
                        static_cast<unsigned>(g_ram[0x009fu]), source_phase,
                        static_cast<unsigned>(g_ram[0x0313u]),
                        static_cast<unsigned>(g_ram[0x0e1fu]));
                }
                // Exercise the actual pinned-host remap guard using the
                // existing physical SDL stunt edges on both live seats.
                // No extra guest input or changes to the established result route.
                // Sample away from the event-pump boundaries, before the
                // press, during the hold and after the matching release.
                if (std::strcmp(opt, "34") == 0 &&
                        (elapsed == 798u || elapsed == 812u || elapsed == 840u)) {
                    const bool held = elapsed == 812u;
                    const bool p1_down = SDL_GetJoystickButton(
                        pads[0], SDL_GAMEPAD_BUTTON_SOUTH);
                    const bool p2_down = SDL_GetJoystickButton(
                        pads[1], SDL_GAMEPAD_BUTTON_EAST);
                    const bool p1_ready = snesrecomp_desktop_product_pad_swap_ready(0) != 0;
                    const bool p2_ready = snesrecomp_desktop_product_pad_swap_ready(1) != 0;
                    std::fprintf(stderr,
                        "UR_BALDOSA_TWO_PAD_SWAP_GUARD elapsed=%u p1_down=%d p2_down=%d p1_ready=%d p2_ready=%d\n",
                        elapsed, p1_down, p2_down, p1_ready, p2_ready);
                    if (p1_down != held || p2_down != held ||
                        p1_ready == held || p2_ready == held)
                        std::abort();
                }
                const bool stunt = elapsed >= 800u && elapsed < 830u;
                const bool turn = elapsed >= 1630u && elapsed < 1690u;
                if (!SDL_SetJoystickVirtualButton(
                        pads[0], SDL_GAMEPAD_BUTTON_DPAD_RIGHT, right) ||
                    !SDL_SetJoystickVirtualButton(
                        pads[1], SDL_GAMEPAD_BUTTON_DPAD_RIGHT, right) ||
                    !SDL_SetJoystickVirtualButton(
                        pads[0], SDL_GAMEPAD_BUTTON_SOUTH, stunt) ||
                    !SDL_SetJoystickVirtualButton(
                        pads[1], SDL_GAMEPAD_BUTTON_EAST, stunt) ||
                    !SDL_SetJoystickVirtualButton(
                        pads[0], SDL_GAMEPAD_BUTTON_DPAD_UP, turn) ||
                    !SDL_SetJoystickVirtualButton(
                        pads[1], SDL_GAMEPAD_BUTTON_DPAD_DOWN, turn))
                    std::abort();
                if (elapsed == drive_frames) {
                    two_stage = 4;
                    std::fprintf(stderr,
                        "UR_BALDOSA_MODERN_TWO_PAD_RACE source_input_completed=1 frames=%u\n",
                        drive_frames);
                }
            }
        }
#else
        std::abort();  // SDL virtual-pad acceptance requires SDL3.
#endif
        return;
    }
    // CI-only mode 19: two independently seated SDL3 virtual pads confirm
    // both players. Keyboard opens the join but confirms neither racer.
    // The real guest must reach 0x3d; this is not physical-controller QA.
    if (std::strcmp(opt, "19") == 0) {
#if SNESRECOMP_SDL3
        static SDL_Joystick* pads[2] = {};
        if (frame == 50u || frame == 52u) {
            const int i = frame == 50u ? 0 : 1;
            SDL_VirtualJoystickDesc desc;
            SDL_INIT_INTERFACE(&desc);
            desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
            desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
            desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
            desc.vendor_id = 0x1209;
            desc.product_id = static_cast<Uint16>(0x5541 + i);
            desc.name = i ? "UR two-pad P2" : "UR two-pad P1";
            const SDL_JoystickID id = SDL_AttachVirtualJoystick(&desc);
            pads[i] = id ? SDL_OpenJoystick(id) : nullptr;
            if (!pads[i]) std::abort();
            return;
        }
        if (frame == 60u || frame == 62u || frame == 64u) {
            SDL_Event event{};
            event.type = SDL_KEYDOWN;
            event.key.key = frame == 64u ? SDLK_RETURN : SDLK_DOWN;
            if (SDL_PushEvent(&event) != 1) std::abort();
            event.type = SDL_KEYUP;
            if (SDL_PushEvent(&event) != 1) std::abort();
            return;
        }
        if (frame == 68u || frame == 69u ||
            frame == 72u || frame == 73u) {
            const int i = frame >= 72u ? 1 : 0;
            const bool down = frame == 68u || frame == 72u;
            if (!pads[i] || !SDL_SetJoystickVirtualButton(
                    pads[i], SDL_GAMEPAD_BUTTON_SOUTH, down))
                std::abort();
            return;
        }
#else
        std::abort();  // SDL virtual pads require SDL3.
#endif
        return;
    }
    // TEST ONLY modes 15/16 (#2225): SDL virtual pads seated by the host's
    // own hotplug path, pressed through the real event loop, while the
    // keyboard opens the 2P join exactly as in mode 3.
    //   15: keyboard confirms P1; the lone pad's A moves it to seat 2, its
    //       next A confirms P2 and the stock 2P route is requested.
    //   16: P2's pad confirms, is unplugged, then the keyboard confirms P1;
    //       P2's confirmation must be withdrawn and no 2P route requested.
    //   17: as 15 up to the move, then Escape closes the join; the moved
    //       pad must return to seat 1, and its next A drives the root.
    //   18: pads A (seat 1) and B (seat 2); A is unplugged at the root. B
    //       must be moved to seat 1 and its A must drive the root (the
    //       keyboard put the cursor on 2P, so it opens the join).
    if (std::strcmp(opt, "18") == 0) {
#if SNESRECOMP_SDL3
        static SDL_Joystick* pads[2];
        static SDL_JoystickID ids[2];
        const auto attach = [](int i) {
            SDL_VirtualJoystickDesc desc;
            SDL_INIT_INTERFACE(&desc);
            desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
            desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
            desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
            desc.vendor_id = 0x1209;
            desc.product_id = static_cast<Uint16>(0x5531 + i);
            desc.name = i ? "UR lone pad B" : "UR lone pad A";
            ids[i] = SDL_AttachVirtualJoystick(&desc);
            pads[i] = ids[i] ? SDL_OpenJoystick(ids[i]) : nullptr;
            if (!pads[i]) std::abort();
        };
        if (frame == 50) { attach(0); return; }
        if (frame == 52) { attach(1); return; }
        if (frame == 56) {
            SDL_CloseJoystick(pads[0]);
            SDL_DetachVirtualJoystick(ids[0]);
            pads[0] = nullptr;
            return;
        }
        if (frame == 170 || frame == 171) {
            if (!pads[1] || !SDL_SetJoystickVirtualButton(
                    pads[1], SDL_GAMEPAD_BUTTON_SOUTH, frame == 170)) std::abort();
            return;
        }
        if (frame != 60 && frame != 62) return;
        SDL_Event event{};
        event.type = SDL_KEYDOWN;
        event.key.key = SDLK_DOWN;
        if (SDL_PushEvent(&event) != 1) std::abort();
        event.type = SDL_KEYUP;
        if (SDL_PushEvent(&event) != 1) std::abort();
#else
        std::abort();  // SDL virtual pads need SDL3
#endif
        return;
    }
    if (std::strcmp(opt, "15") == 0 || std::strcmp(opt, "16") == 0 ||
        std::strcmp(opt, "17") == 0) {
#if SNESRECOMP_SDL3
        static SDL_Joystick* pads[2];
        static SDL_JoystickID ids[2];
        const bool owner_leaves = std::strcmp(opt, "16") == 0;
        const auto attach = [](int i) {
            SDL_VirtualJoystickDesc desc;
            SDL_INIT_INTERFACE(&desc);
            desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
            desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
            desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
            desc.vendor_id = 0x1209;
            desc.product_id = static_cast<Uint16>(0x5521 + i);
            desc.name = i ? "UR join pad B" : "UR join pad A";
            ids[i] = SDL_AttachVirtualJoystick(&desc);
            pads[i] = ids[i] ? SDL_OpenJoystick(ids[i]) : nullptr;
            if (!pads[i]) std::abort();
        };
        const auto press = [](int i, bool down) {
            if (!pads[i] || !SDL_SetJoystickVirtualButton(
                    pads[i], SDL_GAMEPAD_BUTTON_SOUTH, down)) std::abort();
        };
        if (frame == 50) {
            attach(0);
            if (owner_leaves) attach(1);
            return;
        }
        const bool cancel = std::strcmp(opt, "17") == 0;
        if (!owner_leaves && (frame == 68 || frame == (cancel ? 76u : 72u))) {
            press(0, true);
            return;
        }
        if (!owner_leaves && (frame == 69 || frame == (cancel ? 77u : 73u))) {
            press(0, false);
            return;
        }
        if (owner_leaves && frame == 66) { press(1, true); return; }
        if (owner_leaves && frame == 67) { press(1, false); return; }
        if (owner_leaves && frame == 68) {
            SDL_CloseJoystick(pads[1]);
            SDL_DetachVirtualJoystick(ids[1]);
            pads[1] = nullptr;
            return;
        }
        SDL_Keycode pad_key = 0;
        if (frame == 60 || frame == 62) pad_key = SDLK_DOWN;
        else if (frame == 64) pad_key = SDLK_RETURN;
        else if (frame == (owner_leaves ? 70u : 66u)) pad_key = SDLK_RETURN;
        else if (cancel && frame == 70) pad_key = SDLK_ESCAPE;
        if (!pad_key) return;
        SDL_Event event{};
        event.type = SDL_KEYDOWN;
        event.key.key = pad_key;
        if (SDL_PushEvent(&event) != 1) std::abort();
        event.type = SDL_KEYUP;
        if (SDL_PushEvent(&event) != 1) std::abort();
#else
        std::abort();  // SDL virtual pads need SDL3
#endif
        return;
    }
    if (std::strcmp(opt, "3") == 0 && (frame == 66 || frame == 68)) {
        if (!g_two_seat_join.open()) std::abort();
        const int player = frame == 66 ? 0 : 1;
        if (!ur_baldosa_modern_root_gamepad(
                player, kGamepadBtn_A, 1) ||
            !ur_baldosa_modern_root_gamepad(
                player, kGamepadBtn_A, 0))
            std::abort();
        std::fprintf(stderr,
            "UR_BALDOSA_MODERN_ROOT synthetic_join_edge seat=%d\n",
            player + 1);
        return;
    }
    int key = 0;
    // In mode 1 open and switch 1P/2P read-only Records pages using
    // real SDL key edges, then close and enter 1P. Mode 2 proves the
    // actual stock 2P handoff.
    if (std::strcmp(opt, "2") == 0 ||
        std::strcmp(opt, "3") == 0) {
        if (frame == 60 || frame == 62) key = SDLK_DOWN;
        else if (frame == 64 ||
                 (frame == 66 && std::strcmp(opt, "2") == 0))
            key = SDLK_RETURN;
    } else {
        if (frame >= 60 && frame <= 62) key = SDLK_DOWN;
        else if (frame == 63 || frame == 70) key = SDLK_RETURN;
        else if (frame == 64) key = SDLK_DOWN; // open 2P archive page
        else if (frame == 65) key = SDLK_UP;   // return to 1P page
        else if (frame == 66) key = SDLK_ESCAPE;
        else if (frame >= 67 && frame <= 69) key = SDLK_UP;
    }
    if (!key) return;
    SDL_Event event{};
    event.type = SDL_KEYDOWN;
#if SNESRECOMP_SDL3
    event.key.key = key;
#else
    event.key.keysym.sym = key;
#endif
    if (SDL_PushEvent(&event) != 1) std::abort();
    if (key == SDLK_DOWN && frame == 60) {
        // An SDL keyboard auto-repeat must not skip a Modern destination.
        if (SDL_PushEvent(&event) != 1) std::abort();
    }
    event.type = SDL_KEYUP;
    if (SDL_PushEvent(&event) != 1) std::abort();
}

// Host loop after SDL dispatch and before the framework's pause gate.
// This uses the same offline acknowledgement as race pause without changing
// host focus or acquiring the race menu's separate session authority.
extern "C" void ur_baldosa_modern_root_host_tick(void) {
    const bool options_wanted = configured() && g_visible && g_options.open && !g_pause_options_open;
    const bool records_wanted = configured() && g_visible && g_records_open;
    const bool tournament_wanted = configured() && g_visible && g_tournament_panel_open;
    const bool wanted = options_wanted || records_wanted || tournament_wanted;
    if (g_records_modal_paused) {
        if (!snesrecomp_desktop_product_is_paused() ||
            g_title_guest_frame != g_records_frozen_frame ||
            std::memcmp(g_ram, g_records_frozen_ram.data(), g_records_frozen_ram.size()) != 0) {
            std::fprintf(stderr, "%s fault=guest_changed\n", root_freeze_log());
            if (snesrecomp_desktop_product_is_paused())
                snesrecomp_desktop_product_set_paused(0);
            g_records_modal_paused = false;
            if (g_tournament_modal_frozen) {
                stock_route_abort("tournament_pause_lost");
                g_root_notice = "TOURNAMENT PAUSE LOST - RETRY";
            } else if (g_options_modal_frozen) {
                g_options.open = false;
                g_options.controls_help = false;
                g_root_notice = "OPTIONS PAUSE LOST - RETRY";
            } else {
                g_records_open = false;
                // A queued replay is only authorized by an intact Records
                // freeze followed by acknowledged resume. A lost freeze
                // must not launch the stale selection on the next guest tick.
                g_records_replay_pending = false;
                g_root_notice = "RECORDS PAUSE LOST - RETRY";
            }
            g_options_modal_frozen = false;
            g_tournament_modal_frozen = false;
            return;
        }
        if (g_tournament_modal_frozen ? !tournament_wanted :
            g_options_modal_frozen ? !options_wanted : !records_wanted) {
            if (!snesrecomp_desktop_product_set_paused(0)) {
                std::fprintf(stderr, "%s fault=resume_refused\n", root_freeze_log());
                return;
            }
            g_records_modal_paused = false;
            std::fprintf(stderr,
                "%s closed=1 frame=%u ticks=%u paints=%u pages=%u wram_equal=1\n",
                root_freeze_log(), g_records_frozen_frame, g_records_frozen_ticks,
                g_records_frozen_paints, g_records_frozen_pages);
            g_options_modal_frozen = false;
            g_tournament_modal_frozen = false;
            return;
        }
    } else {
        if (!wanted || !g_records_backdrop_width ||
            snesrecomp_desktop_product_is_paused()) return;
        if (!snesrecomp_desktop_product_set_paused(1)) return;
        g_records_modal_paused = true;
        g_options_modal_frozen = options_wanted;
        g_tournament_modal_frozen = tournament_wanted;
        g_records_frozen_frame = g_title_guest_frame;
        if (tournament_wanted)
            ur_baldosa_product_j06_freeze_boundary(g_records_frozen_frame);
        g_records_frozen_ticks = g_records_frozen_paints = g_records_frozen_pages = 0;
        g_records_frozen_page = g_records_two_player;
        std::memcpy(g_records_frozen_ram.data(), g_ram, g_records_frozen_ram.size());
        std::fprintf(stderr, "%s opened=1 frame=%u\n",
                     root_freeze_log(), g_records_frozen_frame);
    }
    if (!g_options_modal_frozen && !g_tournament_modal_frozen &&
        g_records_frozen_page != g_records_two_player) {
        g_records_frozen_page = g_records_two_player;
        ++g_records_frozen_pages;
    }
    ++g_records_frozen_ticks;
    ++g_records_script_ticks;
    drive_root_smoke(g_title_guest_frame + g_records_script_ticks);
}

// Redraw the actual Modern view over a clean cached guest field. The
// framework's frozen output may already contain the last root overlay,
// or use a different presentation density; never stack overlays.
extern "C" int ur_baldosa_modern_root_frozen_draw(
    std::uint8_t* pixels, std::size_t pitch, int width, int height) {
    if (!g_records_modal_paused ||
        !(g_tournament_modal_frozen ? g_tournament_panel_open :
          g_options_modal_frozen ? g_options.open : g_records_open) || !pixels ||
        width <= 0 || height <= 0 || pitch < static_cast<std::size_t>(width) * 4 ||
        pitch % 4 != 0 || !g_records_backdrop_width) return 0;
    const int w = g_records_backdrop_width;
    if (!ur_baldosa_modern_root_draw_frame(
            reinterpret_cast<std::uint8_t*>(g_records_raster.data()),
            static_cast<std::size_t>(w) * 4,
            reinterpret_cast<const std::uint8_t*>(g_records_backdrop.data()),
            w, 224, 0.0)) return 0;
    for (int y = 0; y < height; ++y) {
        auto* row = reinterpret_cast<std::uint32_t*>(
            pixels + static_cast<std::size_t>(y) * pitch);
        const auto* src = g_records_raster.data() + (y * 224 / height) * w;
        for (int x = 0; x < width; ++x) row[x] = src[x * w / width];
    }
    ++g_records_frozen_paints;
    return 1;
}

// Read-only handoff witnessed by the root after its exact expected stock
// 0x3C/0x3D guest transition. A root preview or arbitrary native script has
// no authority to classify guest results as player-owned.
extern "C" int ur_baldosa_modern_root_practice_active(void) {
    return configured() && g_practice_session_active ? 1 : 0;
}
extern "C" int ur_baldosa_modern_root_replay_only_session(void) {
    return configured() && g_private_replay_requested && !g_career_stock_handed_off ? 1 : 0;
}
// Restrict preservation to a named Ghost Options visit with no stock handoff,
// profile creation or explicit profile switch. A subsequent career handoff
// must retain the actual guest SRAM, even if Options was visited first.
extern "C" int ur_baldosa_modern_root_ghost_options_only_session(void) {
    return configured() && g_ghost_options_visited && !g_ever_entered_stock &&
        !g_career_stock_handed_off && !g_first_racer_created &&
        !g_second_racer_created && !g_existing_switch_saved ? 1 : 0;
}
// An explicit next-boot switch is admitted only before the original stock
// career handoff. It changes the selector, not the retiring racer's career.
extern "C" int ur_baldosa_modern_root_switch_only_session(void) {
    return configured() && g_existing_switch_saved && !g_ever_entered_stock &&
        !g_career_stock_handed_off && !g_first_racer_created &&
        !g_second_racer_created ? 1 : 0;
}
// A disconnected confirmed participant revokes the frontend join. Preserve
// the career only if no actual stock handoff or profile publication followed.
extern "C" int ur_baldosa_modern_root_revoked_join_only_session(void) {
    return configured() && g_join_owner_revoked && !g_ever_entered_stock &&
        !g_career_stock_handed_off && !g_first_racer_created &&
        !g_second_racer_created && !g_existing_switch_saved &&
        !g_private_replay_requested && !g_ghost_options_visited ? 1 : 0;
}
// No stock admission, profile creation or deferred selector publication.
// A Records visit may follow cancelled frontend destinations; none own SRAM.
extern "C" int ur_baldosa_modern_root_records_only_session(void) {
    return configured() && g_records_visited && !g_ever_entered_stock &&
        !g_career_stock_handed_off && !g_first_racer_created &&
        !g_second_racer_created && !g_existing_switch_saved &&
        !g_private_replay_requested && !g_ghost_options_visited &&
        !g_join_owner_revoked ? 1 : 0;
}
// An earned continuation is a durable career commitment. Host-only idle,
// cancelled tour panels and creation of a separate racer do not own the
// active racer's career, even if stock demo code changes live rider/mode.
// Second-racer creation publishes only its own profile and the catalog;
// retain the active racer's exact durable baseline. A queued selector
// switch still needs the normal locked save/selector finish path, and
// explicit ghost preference publication retains its own rules.
extern "C" int ur_baldosa_modern_root_tour_frontend_only_session(void) {
    return configured() && !g_ever_entered_stock &&
        !g_career_stock_handed_off && !g_first_racer_created &&
        !g_existing_switch_saved && !g_ghost_options_visited ? 1 : 0;
}
extern "C" int ur_baldosa_modern_root_restore_practice_on_shutdown(void) {
    cancel_private_replay("shutdown");
    if (!restore_practice_session()) return 0;
    if (!g_tour_route_snapshot.empty()) {
        if (!g_sram || g_sram_size != static_cast<int>(ur::product::kStockSramBytes) ||
            g_tour_route_snapshot.size() != ur::product::kStockSramBytes)
            return 0;
        ur_baldosa_product_cancel_stock_menu_input();
        std::memcpy(g_sram, g_tour_route_snapshot.data(), ur::product::kStockSramBytes);
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_TOUR shutdown_snapshot_restored=1\n");
    }
    return 1;
}

// Called after all guest-word sources have merged, never on a pause pump.
extern "C" std::uint32_t ur_baldosa_modern_root_replay_guest_word(std::uint32_t word) {
    if (!g_practice_session_active) return word;
    const auto replay = g_private_replay.next_guest_word(word);
    return replay ? *replay : word;
}
extern "C" void ur_baldosa_modern_root_replay_cancel(void) {
    cancel_private_replay("restart");
}
extern "C" void ur_baldosa_modern_root_replay_observe(
    unsigned frame, std::uint32_t word) {
    using namespace ur::product;
    const auto phase = g_private_replay.phase();
    if (phase == NativeReplayPhase::Idle) return;
    if (!g_practice_session_active) {
        cancel_private_replay("sandbox_lost");
        return;
    }
    if (phase == NativeReplayPhase::Armed) {
        if (g_ram[0x0313u] != 1u) {
            if (!quick_practice_launch_owns_player_input(g_practice_launch))
                cancel_private_replay("stock_route_aborted");
            return;
        }
        const auto identity = ur_uniracers_identify_course(g_ram + 0x10000u, 0x10000u);
        // Exactly the first real active frame; never begin later in a race.
        // The private observer drops this first sample, just as career capture does.
        if (!identity.valid || g_visible || !g_stock_handed_off ||
            g_handed_off_players != 1u || !named_profile_still_playable() ||
            !g_private_replay.admit_first_active_frame(native_replay_target(identity.course_index))) {
            cancel_private_replay("first_frame_not_admitted");
            practice_route_abort("replay_first_frame_not_admitted");
            return;
        }
        std::fprintf(stderr, "UR_BALDOSA_PRIVATE_REPLAY admitted=1 frame=%u course=%d\n",
            frame, identity.course_index);
    } else if (phase == NativeReplayPhase::Diverged || g_visible ||
               !g_stock_handed_off || g_handed_off_players != 1u) {
        const bool owned = !g_visible && g_stock_handed_off &&
            g_handed_off_players == 1u;
        cancel_private_replay("guest_diverged_or_left_route");
        if (phase == NativeReplayPhase::Diverged && owned) {
            g_root_notice = "REPLAY DID NOT MATCH";
            if (g_ram[0x0313u] == 1u)
                g_replay_result_feedback = BaldosaNativeRunSaveFeedback::ReplayStopped;
            else if (g_ram[0x009fu] == 0x99u)
                g_replay_result_feedback = BaldosaNativeRunSaveFeedback::ReplayMismatch;
        }
        return;
    }
    const auto result = g_private_replay_observer.observe(1u, g_ram, sizeof(g_ram),
        g_sram, g_sram_size > 0 ? static_cast<std::size_t>(g_sram_size) : 0u,
        frame, word);
    if (!result) return;
    const auto record = assemble_baldosa_native_run_record(*result, {true, false});
    const bool matched = record && g_private_replay.settle(*record);
    std::fprintf(stderr,
        "UR_BALDOSA_PRIVATE_REPLAY settled=%d exact_record_bytes=%d frames=%llu publication=disabled\n",
        matched ? 1 : 0, matched ? 1 : 0,
        static_cast<unsigned long long>(g_private_replay.consumed_frames()));
    g_replay_result_feedback = matched ? BaldosaNativeRunSaveFeedback::ReplayComplete
                                       : BaldosaNativeRunSaveFeedback::ReplayMismatch;
    g_root_notice = baldosa_native_run_save_label(g_replay_result_feedback);
    g_private_replay.cancel();
    g_private_replay_observer.reset();
}
// The read-only earned-tour observer needs the restored Track Select and
// actual intro frames before GO. This is not guest input or save authority.
extern "C" int ur_baldosa_modern_root_next_event_observation(void) {
    using namespace ur::product;
    const auto stage = g_tour_route.stage;
    return configured() && g_visible && !g_tour_route_failed &&
        !g_practice_session_active && g_tour_source &&
        g_tour_route_snapshot.size() == kStockSramBytes &&
        g_tour_route.intent == ModernTourEntryIntent::NextEvent &&
        (stage == ModernTourContinueStage::SelectNextEvent ||
         stage == ModernTourContinueStage::AwaitNextEventNowPlaying ||
         stage == ModernTourContinueStage::AwaitNextEventRace) ? 1 : 0;
}
extern "C" unsigned ur_baldosa_modern_root_guest_players(void) {
    // The result observer supports ordinary Race records, not VS records.
    return configured() && !g_practice_session_active &&
        !g_visible && g_stock_handed_off && !g_handed_off_vs
        ? g_handed_off_players : 0u;
}


// In-race pause -> OPTIONS. The pause owner routes only its own edges here
// while the guest is frozen; nothing here steps or writes the guest.
extern "C" int ur_baldosa_modern_root_pause_options_open(void) {
    if (!configured()) return 0;
    native_options_open();
    g_pause_options_open = true;
    log_options("pause_options_opened");
    return 1;
}
extern "C" int ur_baldosa_modern_root_pause_options_active(void) {
    return configured() && g_pause_options_open ? 1 : 0;
}
extern "C" void ur_baldosa_modern_root_pause_options_close(void) {
    if (!g_pause_options_open) return;
    g_options.open = false;
    g_options.controls_help = false;
    g_options.status = ur::product::BaldosaOptionsStatus::None;
    reset_pad_swap_prompt();
    reset_key_prompt();
    g_pause_options_open = false;
}
// action: 0 up, 1 down, 2 activate, 3 cancel, 4 left, 5 right.
extern "C" int ur_baldosa_modern_root_pause_options_input(int action) {
    if (!ur_baldosa_modern_root_pause_options_active()) return 0;
    switch (action) {
    case 0: native_options_move(-1); break;
    case 1: native_options_move(1); break;
    case 2: native_options_activate(); break;
    case 3:
        native_options_close();
        if (!g_options.open) g_pause_options_open = false;
        break;
    case 4: native_options_adjust(-1); break;
    case 5: native_options_adjust(1); break;
    default: return 1;
    }
    log_options(action == 3 ? "pause_options_back" : "pause_options_input");
    return 1;
}
extern "C" int ur_baldosa_modern_root_pause_options_draw(
    std::uint8_t* pixels, std::size_t pitch, int width, int height) {
    if (!ur_baldosa_modern_root_pause_options_active() || !pixels ||
        pitch < static_cast<std::size_t>(width) * 4 || pitch % 4 != 0)
        return 0;
    const ModernRootOverlayPainter painter{
        &snes_ovl_fill_rect, &snes_ovl_stroke_rect, &snes_ovl_draw_text};
    ModernRootOverlayView view{};
    std::array<ur::product::BaldosaOptionsRowText,
               ur::product::kBaldosaOptionsRowCount> option_text{};
    fill_options_view(view, option_text);
    return ur::product::render_modern_native_pause_destination(
        painter, reinterpret_cast<std::uint32_t*>(pixels),
        static_cast<int>(pitch / 4), width, height, view) ? 1 : 0;
}

// Bounded Practice journey, called only from the acknowledged paused Options
// smoke. Use the production system dispatcher, not direct Options actions.
// Synthetic scancodes exercise capture and copied polling ownership, not
// physical keyboard hardware or SDL event delivery.
extern "C" void ur_baldosa_native_pause_keyboard_smoke(void) {
    if (g_visible || !g_pause_options_open || !snesrecomp_desktop_product_is_paused() ||
        g_options.selected != ur::product::BaldosaOptionsRow::Volume ||
        !SDL_GetKeyboardFocus()) std::abort();
    const auto tap = [](int b) {
        if (!ur_baldosa_product_system_gamepad(0, b, 1) ||
            !ur_baldosa_product_system_gamepad(0, b, 0)) std::abort();
    };
    const auto edge = [](int code, bool down) {
        if (!ur_baldosa_product_keyboard_capture(code, down, 0)) std::abort();
    };
    tap(kGamepadBtn_DpadDown);
    tap(kGamepadBtn_A);
    for (int i = 0; i < 7; ++i) tap(kGamepadBtn_DpadRight);
    if (!native_key_editor_active() || g_options.controls_page != 7 ||
        g_key_row != 0) std::abort();
    const auto before = native_key_snapshot();
    const char* config = keybinds_product_config_path();
    if (!config || !*config) std::abort();
    const std::filesystem::path path(config);
    const auto bytes = ur::product::pad_swap_detail::read_config(path);
    if (!bytes || before[1] == SDL_SCANCODE_UNKNOWN) std::abort();
    int replacement = 0;
    for (int code = SDL_SCANCODE_F1; code <= SDL_SCANCODE_F12; ++code) {
        const char* name = SDL_GetScancodeName(static_cast<SDL_Scancode>(code));
        if (name && *name && native_key_decode(name) == std::optional<int>(code) &&
            std::find(before.begin(), before.end(), code) == before.end() &&
            keybinds_product_pair_released(before[0], code)) {
            replacement = code;
            break;
        }
    }
    if (!replacement) std::abort();
    tap(kGamepadBtn_A);
    if (!g_key_edit) std::abort();
    edge(SDL_SCANCODE_ESCAPE, true);
    edge(SDL_SCANCODE_ESCAPE, false);
    if (g_key_edit || !native_key_editor_active() ||
        native_key_snapshot() != before ||
        ur::product::pad_swap_detail::read_config(path) != bytes) std::abort();
    tap(kGamepadBtn_A);
    if (!g_key_edit || !g_key_wait.empty()) std::abort();
    edge(replacement, true);
    if (!g_key_edit || g_key_edit->replacement != replacement ||
        !g_key_owned.count(replacement)) std::abort();
    std::array<std::uint8_t, 512> poll{};
    poll[replacement] = 1;
    ur_baldosa_product_keyboard_filter(poll.data(), static_cast<int>(poll.size()));
    if (poll[replacement] != 0) std::abort();
    edge(replacement, false);
    poll[replacement] = 1;
    ur_baldosa_product_keyboard_filter(poll.data(), static_cast<int>(poll.size()));
    if (poll[replacement] != 1 || g_key_owned.count(replacement) ||
        native_key_snapshot() != before ||
        ur::product::pad_swap_detail::read_config(path) != bytes) std::abort();
    const auto parsed = ur::product::keyboard_edit_detail::parse(*bytes, native_key_decode);
    if (!parsed) std::abort();
    std::string expected_bytes = *bytes;
    expected_bytes.replace(parsed->offset[0], parsed->length[0], g_key_edit->name);
    auto expected = before;
    expected[0] = replacement;
    // A second physical key (potentially a system hotkey) must not reach
    // downstream hotkey handling during confirmation, nor the copied
    // guest poll if a pad confirms while that key remains held.
    const int ignored = replacement == SDL_SCANCODE_F12 ? SDL_SCANCODE_F11 : SDL_SCANCODE_F12;
    edge(ignored, true);
    if (!ur_baldosa_product_keyboard_capture(ignored, 1, 1) ||
        !g_key_edit || g_key_edit->replacement != replacement ||
        native_key_snapshot() != before ||
        ur::product::pad_swap_detail::read_config(path) != bytes) std::abort();
    poll[ignored] = 1;
    ur_baldosa_product_keyboard_filter(poll.data(), static_cast<int>(poll.size()));
    if (poll[ignored] != 0) std::abort();
    tap(kGamepadBtn_A);
    if (g_key_edit || std::strcmp(g_key_status, "KEY SAVED") ||
        native_key_snapshot() != expected ||
        ur::product::pad_swap_detail::read_config(path) !=
            std::optional<std::string>(expected_bytes)) std::abort();
    poll[ignored] = 1;
    ur_baldosa_product_keyboard_filter(poll.data(), static_cast<int>(poll.size()));
    if (poll[ignored] != 0 || !g_key_owned.count(ignored)) std::abort();
    edge(ignored, false);
    poll[ignored] = 1;
    ur_baldosa_product_keyboard_filter(poll.data(), static_cast<int>(poll.size()));
    if (poll[ignored] != 1 || g_key_owned.count(ignored)) std::abort();
    tap(kGamepadBtn_DpadDown);
    if (g_key_row != 1 ||
        !ur_baldosa_product_system_gamepad(0, kGamepadBtn_X, 1) ||
        !g_key_edit || g_key_edit->replacement != SDL_SCANCODE_UNKNOWN ||
        !g_pad_direct_owned[kGamepadBtn_X]) std::abort();
    const auto clear = ur::product::keyboard_edit_detail::parse(expected_bytes, native_key_decode);
    if (!clear) std::abort();
    expected_bytes.replace(clear->offset[1], clear->length[1], "None");
    expected[1] = SDL_SCANCODE_UNKNOWN;
    tap(kGamepadBtn_A);
    if (g_key_edit || std::strcmp(g_key_status, "KEY SAVED") ||
        native_key_snapshot() != expected ||
        ur::product::pad_swap_detail::read_config(path) !=
            std::optional<std::string>(expected_bytes)) std::abort();
    tap(kGamepadBtn_B); // Controls -> Options, not Resume
    if (native_key_editor_active() || !g_pause_options_open ||
        !snesrecomp_desktop_product_is_paused() ||
        !ur_baldosa_product_system_gamepad(0, kGamepadBtn_X, 0) ||
        g_pad_direct_owned[kGamepadBtn_X]) std::abort();
    tap(kGamepadBtn_DpadUp); // restore Volume row for existing Back journey
    if (g_options.selected != ur::product::BaldosaOptionsRow::Volume ||
        !g_pause_options_open || !snesrecomp_desktop_product_is_paused()) std::abort();
    std::fprintf(stderr,
        "UR_BALDOSA_PAUSED_KEY_PROBE remapped=%d cleared=0 cancelled=1 exact_bytes=1 poll_owned=1 pad_release_owned=1 still_paused=1\n",
        replacement);
}
extern "C" unsigned ur_baldosa_modern_root_paint_count(void) {
    return g_paint_count;
}
