/* Baldosa native execution lifecycle witness over the existing observer.
 *
 * In ordinary play this adds only the observer forward and a cheap inert
 * SDL event-loop tick. A bounded, explicit environment test exercises the
 * REAL host pause/guest freeze/audio pause path without a synthetic guest
 * step or made-up event completion.
 */
#include <cstddef>
#include <cstdint>
#include <cerrno>
#include <climits>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <string>
#include <vector>

#include "modern_session_c_api.h"
#include "baldosa_physical_pause_input.hpp"
#include "modern_pause_input.h"
#include "modern_pause_overlay_presenter.hpp"
#include "baldosa_guest_result_observer.hpp"
#include "baldosa_stock_circuit_rank_observer.hpp"
#include "uniracers_tour_resume.hpp"
#include "../native/presentation/source_obj_ghost_provider.hpp"
#include "completed_run_ghost_trace.hpp"
#include "baldosa_native_profile_path_guard.hpp"
#include "local_tournament_utf8_path.hpp"
#include <algorithm>
#include "baldosa_native_run_record_admission.hpp"
#include "host_profile_catalog.hpp"
#include "baldosa_native_run_publish_retry.hpp"
#include "baldosa_native_match_publish_retry.hpp"
#include "baldosa_host_lifecycle_pause.hpp"
#include "baldosa_native_options.hpp"
#include "baldosa_native_options_user_root.hpp"

extern "C" {
#include "desktop/config.h"
#include "desktop/sdl_compat.h"
#include "snes_overlay_draw.h"
}

extern "C" {
#include "host_main.h"
#include "common_rtl.h"
extern std::uint8_t g_ram[0x20000];
void ur_baldosa_product_guest_restarted(void);
int ur_baldosa_product_set_paused(int paused);
// Native Options reachable from the paused menu (owned by the Modern root).
int ur_baldosa_modern_root_pause_options_open(void);
void ur_baldosa_native_pause_keyboard_smoke(void);
int ur_baldosa_modern_root_pause_options_active(void);
void ur_baldosa_modern_root_pause_options_close(void);
int ur_baldosa_modern_root_pause_options_input(int action);
int ur_baldosa_modern_root_pause_options_draw(
    std::uint8_t* pixels, std::size_t pitch, int width, int height);
int snesrecomp_desktop_product_get_volume(void);
int snesrecomp_desktop_product_pad_swap_ready(int seat);
unsigned snesrecomp_desktop_product_pad_bits(void);
int snesrecomp_desktop_product_get_display(int* fullscreen, int* vsync);
// Staged by baldosa_sdl_controller_lifecycle_spike.py: read-only seat view.
long long snesrecomp_desktop_product_seat_source(int seat);
int snesrecomp_desktop_product_input_scripted(void);
int ur_baldosa_product_system_gamepad(int player, int button, int pressed);
int snesrecomp_desktop_product_is_paused(void);
unsigned snesrecomp_desktop_product_pause_presentations(void);
int ur_baldosa_modern_root_key(int key, int pressed);
int ur_baldosa_modern_root_gamepad(int player, int button, int pressed);
void ur_baldosa_modern_root_after_run_frame(unsigned frame);
void ur_baldosa_modern_root_host_tick(void);
int ur_baldosa_qa_wide_pause_ready(void);
int ur_baldosa_modern_root_frozen_draw(
    std::uint8_t* pixels, std::size_t pitch, int width, int height);
void ur_baldosa_modern_root_replay_observe(unsigned frame, std::uint32_t word);
void ur_baldosa_modern_root_replay_cancel(void);
unsigned ur_baldosa_modern_root_guest_players(void);
int ur_baldosa_modern_root_next_event_observation(void);
int ur_baldosa_modern_root_source_bound_2p_profiles(
    ur::product::HostProfileCatalogEntry* p1,
    ur::product::HostProfileCatalogEntry* p2);
int ur_baldosa_modern_publish_settled_two_player_match_with_path(
    const ur::product::BaldosaSettledResult* result,
    const ur::product::HostProfileCatalogEntry* p1,
    const ur::product::HostProfileCatalogEntry* p2,
    std::string* committed_run_path);
void ur_baldosa_modern_root_tournament_pair_published(
    const std::optional<std::string>*, const std::string*, bool);
void ur_baldosa_modern_root_abandon_tournament_attempt(void);

void ur_baldosa_modern_root_set_run_save_feedback(unsigned);
const char* ur_baldosa_modern_profile_records_directory(void);
int ur_baldosa_modern_profile_get_ghost_target(void);
int ur_baldosa_modern_profile_checkpoint_live_circuit(void);
int ur_baldosa_modern_profile_checkpoint_live_tour(const ur::title::TourProgress*);
int ur_baldosa_modern_profile_checkpoint_live_tour_completion(
    const ur::title::TourProgress*);
const char* ur_baldosa_modern_profile_selected_id(void);
int ur_baldosa_native_live_rank_save_allowed(void);
int ur_baldosa_modern_root_practice_active(void);
int ur_baldosa_modern_root_replay_only_session(void);
int ur_baldosa_modern_publish_settled_one_player_run(
    const ur::product::BaldosaSettledResult* result);
void ur_baldosa_guest_snapshot_after_run_frame(
    const SnesDesktopHostFrameStats* stats);
}

ur::product::BaldosaTournamentCaptureBinding ur_baldosa_modern_root_bind_tournament_attempt(int);

extern "C" int ur_baldosa_source_obj_read(
    std::uint8_t bank, std::uint16_t addr, std::uint8_t* dst, std::size_t count);

extern "C" int ur_baldosa_source_obj_palette(std::uint16_t* dst);

namespace {
// Actual loaded-cartridge adapter, with no retained source pointer or guest
// bus operations. The diagnostic proves this seam on earned native frames;
// no overlay is enabled until palette/projection and lifecycle qualify.
bool source_obj_runtime_read(const void*, std::uint8_t bank, std::uint16_t addr,
                             std::uint8_t* dst, std::size_t count) noexcept {
    return ur_baldosa_source_obj_read(bank, addr, dst, count) != 0;
}
void witness_source_obj_runtime(
    const std::optional<ur::product::BaldosaGhostFrameCursor>& cursor) {
    static const bool enabled = [] {
        const char* flag = std::getenv("UR_BALDOSA_QA_SOURCE_OBJ_RUNTIME");
        return flag && std::strcmp(flag, "1") == 0;
    }();
    if (!enabled || !cursor || cursor->race_frame % 60u != 0u) return;
    const auto sample = ur::product::read_completed_run_ghost_world_sample(
        g_ram, sizeof(g_ram), cursor->race_frame);
    if (!sample || sample->composition.p1_selector != 0 ||
        sample->composition.p1_companion_gate_word != 0) return;
    const auto& pose = sample->composition;
    const auto tiles = ur::presentation::resolve_source_obj_tiles(
        source_obj_runtime_read, nullptr,
        {pose.p1_primary, pose.p1_companion, pose.p1_selector, false});
    if (!tiles) {
        std::fprintf(stderr, "UR_BALDOSA_SOURCE_OBJ unresolved frame=%llu pose=%u\n",
                     static_cast<unsigned long long>(cursor->race_frame), pose.p1_primary);
        return;
    }
    const auto pixels = ur::presentation::decode_source_obj(
        *tiles, (sample->sprite_attr & 0x40u) != 0, (sample->sprite_attr & 0x80u) != 0);
    unsigned nonzero = 0;
    std::uint64_t hash = 14695981039346656037ull;
    for (auto index : pixels) {
        nonzero += index != 0;
        hash = (hash ^ index) * 1099511628211ull;
    }
    // Fail-closed controls use the actual loaded-cartridge adapter.
    std::uint8_t sentinel = 0x5a;
    const bool negatives = !source_obj_runtime_read(nullptr, 0x40, 0x8000, &sentinel, 1) &&
        !source_obj_runtime_read(nullptr, 0x20, 0x7fff, &sentinel, 1) &&
        !source_obj_runtime_read(nullptr, 0x20, 0xffff, &sentinel, 2) &&
        sentinel == 0x5a;
    std::fprintf(stderr,
        "UR_BALDOSA_SOURCE_OBJ runtime=1 frame=%llu pose=%u companion=%u attr=%u "
        "nonzero=%u fnv=%016llx negatives=%u\n",
        static_cast<unsigned long long>(cursor->race_frame), pose.p1_primary,
        pose.p1_companion, sample->sprite_attr, nonzero,
        static_cast<unsigned long long>(hash), negatives ? 1u : 0u);
}

struct SourceGhostView {
    std::optional<ur::product::CompletedRunGhostTrace> trace;
    std::optional<ur::product::BaldosaGhostFrameCursor> cursor;
    std::string profile_directory;
    std::string selection_mode;
    std::uint64_t last_receipt = 0;
};
SourceGhostView g_source_ghost;
const char* source_ghost_mode() {
    const char* mode = std::getenv("UR_EXECUTION_MODE");
    if (!mode || std::strcmp(mode, "modern") ||
        ur_baldosa_modern_root_practice_active() ||
        ur_baldosa_modern_root_replay_only_session()) return nullptr;
    const int target = ur_baldosa_modern_profile_get_ghost_target();
    return target == 1 ? "previous" : target == 2 ? "pb" : nullptr;
}
void source_ghost_observe(const std::optional<ur::product::BaldosaGhostFrameCursor>& c) {
    const auto* choice = source_ghost_mode();
    const auto* directory = choice ? ur_baldosa_modern_profile_records_directory() : nullptr;
    if (!c || !directory) { g_source_ghost = {}; return; }
    auto& view = g_source_ghost;
    if (!view.cursor || view.cursor->first_race_host_frame != c->first_race_host_frame ||
        view.cursor->course_index != c->course_index || view.profile_directory != directory || view.selection_mode != choice) {
        view = {};
        view.profile_directory = directory;
        view.selection_mode = choice;
        char id[16]{};
        std::snprintf(id, sizeof(id), "course:%02d", c->course_index);
        const ur::product::RunPlaybackTarget target{"uniracers-usa",
            "859ec99fdc25dd9b239d9085bf656e4f49c93a32faa5bb248da83efd68ebd478",
            ur::product::kBaldosaNativeRunCompatId, id, "race-1p"};
        ur::product::CompletedRunGhostState selection;
        using namespace ur::product;
        const auto archive = host_native_path_from_utf8(directory);
        if (baldosa_native_archive_directory(archive) == BaldosaNativeArchiveDirectory::Present) {
            auto records = load_compatible_run_records(directory, target);
            records.erase(std::remove_if(records.begin(), records.end(),
                [](const StoredRunRecord& record) {
                    return !baldosa_native_real_file(host_native_path_from_utf8(record.path));
                }), records.end());
            selection.bind(records, target);
        }
        const auto kind = !std::strcmp(choice, "pb")
            ? ur::product::CompletedRunGhostKind::PersonalBest
            : ur::product::CompletedRunGhostKind::Previous;
        const auto* selected = selection.stored(kind);
        if (selected && baldosa_native_archive_directory(archive) == BaldosaNativeArchiveDirectory::Present &&
            baldosa_native_real_file(host_native_path_from_utf8(selected->path)) &&
            baldosa_native_real_file(host_native_path_from_utf8(selected->path + ".urghost"))) {
            auto loaded = load_selected_completed_run_ghost_trace(selection, kind);
            if (loaded.loaded()) view.trace = std::move(loaded.trace);
        }
        std::fprintf(stderr, "UR_BALDOSA_SOURCE_GHOST selected=%u course=%d samples=%zu kind=%s\n",
            view.trace ? 1u : 0u, c->course_index, view.trace ? view.trace->samples.size() : 0u, choice);
        if (view.trace)
            std::fprintf(stderr, "UR_BALDOSA_SOURCE_GHOST binding=%s kind=%s\n",
                view.trace->run_artifact_checksum.c_str(), choice);
    }
    view.cursor = c;
}
std::optional<std::pair<int,int>> source_ghost_project(std::uint16_t wx, std::uint16_t wy) {
    const auto u = [](unsigned a) { return unsigned(g_ram[a]) | (unsigned(g_ram[a+1]) << 8); };
    const auto neg = [](unsigned a,unsigned b) { return ((a-b)&0x8000u)!=0; };
    const unsigned x = (wx-u(0x419))&0xffffu, y = (wy-u(0x41d))&0xffffu;
    const unsigned shifts = u(0x3ed);
    if (shifts > 15 || g_ram[0xddb]) return std::nullopt;
    const unsigned scaled = (x << shifts)&0xffffu;
    if (neg(y,0xffd7) || !neg(y,0xe1) || neg(scaled,u(0x421)) || !neg(scaled,u(0x423)))
        return std::nullopt;
    return std::pair<int,int>{int(x&u(0xd49)&255u)-(scaled&0x8000u?256:0),
                              int(y)-(y&0x8000u?65536:0)};
}

bool g_smoke_initialized;
ur::product::BaldosaStockCircuitRankObserver g_stock_circuit_rank_observer;
ur::title::EarnedTourProgressObserver g_earned_tour_progress;
bool g_deferred_tour_circuit_rank = false;
ur::product::BaldosaGuestResultObserver g_native_result_observer{
    &ur::product::read_completed_run_ghost_world_sample};
ur::product::BaldosaPendingOnePlayerRun g_pending_one_player_run;
ur::product::BaldosaPendingTwoPlayerMatch g_pending_two_player_match;
bool g_smoke_enabled;
UrModernSession* g_modern_session;
bool g_native_live_race;
UrModernPauseMenu g_native_pause_menu{};
bool g_pause_navigation_keys[3]{};
bool g_pause_navigation_pad[4]{};
// Only the replacement P2 may confirm Resume on a P2 disconnect pause.
// Its physical gesture is independent of P1's navigation latch.
bool g_pause_p2_recovery_allowed;
bool g_pause_p2_confirm_held;
long long g_pause_p2_confirm_source = -1;
// Independent physical latches for the paused Options panel: up, down,
// confirm, back (Esc / pad B), left, right; the pad adds Start (back).
bool g_pause_options_keys[6]{};
bool g_pause_options_pad[7]{};
int g_pause_options_smoke;  // 0 off, 1 SDL keyboard edges, 2 semantic P1 pad
bool g_pause_options_smoke_verified;
bool g_pause_panel_logged;
unsigned g_pause_panel_paints;
bool g_pause_panel_nav_smoke;
bool g_pause_quit_smoke;
bool g_native_quit_queued;
bool g_pause_quit_key_queued;
std::string g_pause_quit_conflict_gate;
bool g_pause_panel_nav_verified;
ur::product::BaldosaPhysicalPauseInput g_keyboard_pause;
ur::product::BaldosaPhysicalPauseInput g_p1_gamepad_pause;
ur::product::BaldosaPhysicalPauseInput g_keyboard_restart;
bool g_restart_same_frame_checked;
bool g_delayed_restart_enabled;
bool g_delayed_restart_menu_smoke;
bool g_delayed_restart_menu_applied;
bool g_native_anchor_captured;
bool g_delayed_restart_verified;
unsigned g_native_anchor_frame;
std::uint8_t g_native_anchor_ram[0x20000];
std::vector<std::uint8_t> g_paused_persistent_bytes;

// Deliberately opt-in while the native Baldosa executable lacks the visible
// established Modern pause/root surfaces. Authentic remains untouched.
bool physical_modern_enabled() {
    static const bool enabled = [] {
        const char* opt = std::getenv("UR_BALDOSA_MODERN_INPUT");
        const char* mode = std::getenv("UR_EXECUTION_MODE");
        return opt && std::strcmp(opt, "1") == 0 &&
               !(mode && std::strcmp(mode, "authentic") == 0);
    }();
    return enabled;
}

bool acknowledged_guest_pause(void*, int paused) {
    return ur_baldosa_product_set_paused(paused) != 0;
}

std::size_t save_native_guest(void* bytes, std::size_t capacity) {
    return RtlRollbackSaveToMemory(bytes, capacity);
}

bool restore_native_guest_preserving_sram(const void* bytes, std::size_t size) {
    return ur_modern_session_load_preserving_persistent_bytes(
        &RtlRollbackLoadFromMemory, bytes, size, g_sram,
        g_sram_size > 0 ? static_cast<std::size_t>(g_sram_size) : 0u);
}

void reconcile_after_native_restart() {
    // A source-authenticated Restart begins a NEW attempt. Previous course,
    // official line-write, result and mapped input timeline are revoked.
    // Pause/resume without Restart does not reset this observer.
    g_native_result_observer.reset();
    g_stock_circuit_rank_observer.reset();
    g_earned_tour_progress.reset();
    g_deferred_tour_circuit_rank = false;
    ur_baldosa_modern_root_abandon_tournament_attempt();
    g_source_ghost = {};
    ur_baldosa_modern_root_replay_cancel();
    g_pending_one_player_run.reset();
    g_pending_two_player_match.reset();
    ur_baldosa_modern_root_set_run_save_feedback(0);
    // This is the existing Modern host's post-restore audio reconciliation
    // and the already merged two-seat human input release latch. A paused
    // Restart never gives a held physical Start back to the guest.
    ur_baldosa_product_guest_restarted();
    RtlAudioSetFastForward(true);
    RtlAudioSetFastForward(false);
}

// One physical, edge-triggered menu navigation gesture. The guest owns
// every key outside an acknowledged native pause, including its key-up.
bool pause_navigation_edge(int pressed, bool& holding,
                           UrModernPauseAction action,
                           bool* options_hold = nullptr) {
    if (!pressed) {
        if (!holding) return false;
        holding = false;
        return true;
    }
    if (!g_modern_session ||
        !ur_modern_session_is_paused(g_modern_session))
        return false;
    if (holding) return true;
    holding = true;
    if (action == UR_MODERN_PAUSE_ACTIVATE &&
        ur_modern_pause_menu_selected(
            &g_native_pause_menu,
            ur_modern_session_restart_available(g_modern_session)) ==
            UR_MODERN_PAUSE_OPTIONS) {
        // The shared native Options panel, guest frozen. The confirming
        // press stays owned until its release so a held or repeating
        // Enter/A can never change the first row it lands on.
        if (ur_baldosa_modern_root_pause_options_open() && options_hold)
            *options_hold = true;
        return true;
    }
    if (action == UR_MODERN_PAUSE_ACTIVATE &&
        ur_modern_pause_menu_selected(
            &g_native_pause_menu,
            ur_modern_session_restart_available(g_modern_session)) ==
            UR_MODERN_PAUSE_QUIT) {
        // Delegate to Baldosa's already-owned SDL shutdown/event loop. The
        // guest remains frozen until the host processes SDL_QUIT and runs its
        // normal SRAM/profile checkpoint path. No synthetic event result.
        if (g_native_quit_queued) return true;
        SDL_Event quit{};
        quit.type = SDL_QUIT;
        if (SDL_PushEvent(&quit) != 1) {
            std::fprintf(stderr,
                "UR_BALDOSA_NATIVE_PAUSE_MENU QUIT_REJECTED=event_queue\n");
            return true;  // keep host focus and the acknowledged pause
        }
        g_native_quit_queued = true;
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PAUSE_MENU QUIT_QUEUED=1 paused=1 guest_steps=0\n");
        std::fflush(stderr);
        return true;
    }
    const bool observe_menu_restart = g_delayed_restart_menu_smoke &&
        action == UR_MODERN_PAUSE_ACTIVATE &&
        ur_modern_pause_menu_selected(&g_native_pause_menu,
            ur_modern_session_restart_available(g_modern_session)) == UR_MODERN_PAUSE_RESTART;
    const auto result = ur_modern_pause_handle_action(
        g_modern_session, &g_native_pause_menu, action);
    if (observe_menu_restart) {
        g_delayed_restart_menu_applied = result == UR_MODERN_SESSION_APPLIED;
        std::fprintf(stderr, "UR_QA06_MENU_RESTART applied=%d paused=%d\n",
            g_delayed_restart_menu_applied, ur_modern_session_is_paused(g_modern_session));
        std::fflush(stderr);
    }
    std::fprintf(stderr,
        "UR_BALDOSA_NATIVE_PAUSE_MENU action=%d selected=%d result=%d paused=%d\n",
        static_cast<int>(action),
        g_native_pause_menu.selected, static_cast<int>(result),
        ur_modern_session_is_paused(g_modern_session));
    return true;
}

// One physical edge routed to the paused Options panel. Presses are taken
// only while the panel is open on an acknowledged pause; a release is
// reported only for a press this panel owned. Action codes follow
// ur_baldosa_modern_root_pause_options_input.
bool pause_options_edge(int pressed, bool& holding, int action) {
    if (!pressed) {
        if (!holding) return false;
        holding = false;
        return true;
    }
    if (!ur_baldosa_modern_root_pause_options_active()) return false;
    if (!g_modern_session || !ur_modern_session_is_paused(g_modern_session)) {
        ur_baldosa_modern_root_pause_options_close();
        return false;
    }
    if (holding) return true;
    holding = true;
    return ur_baldosa_modern_root_pause_options_input(action) != 0;
}

void reset_native_pause_menu_on_open() {
    g_pause_p2_recovery_allowed = false;
    ur_baldosa_modern_root_pause_options_close();
    if (g_modern_session && ur_modern_session_is_paused(g_modern_session)) {
        ur_modern_pause_menu_reset(&g_native_pause_menu);
        g_pause_panel_logged = false;
    }
}

void create_modern_session() {
    if (g_modern_session) return;
    const UrModernNativeSessionHooks hooks{
        nullptr, &acknowledged_guest_pause, nullptr, nullptr, nullptr};
    const auto capacity = RtlRollbackSnapshotBound();
    g_modern_session = capacity
        ? ur_modern_session_create_native_with_snapshot(
              1, &hooks, capacity, &save_native_guest,
              &restore_native_guest_preserving_sram,
              &reconcile_after_native_restart)
        : ur_modern_session_create_native(1, &hooks);
    if (!g_modern_session) {
        std::fprintf(stderr, "UR_BALDOSA_NATIVE_PAUSE FAIL=modern_session_create\n");
        std::abort();
    }
}
bool g_armed;
bool g_resumed;
unsigned g_guest_frame;
unsigned g_frozen_ticks;
unsigned g_pause_at_frame = 120;
bool g_require_race;
bool g_physical_smoke;
std::uint8_t g_frozen_ram[0x20000];

// Use the real Baldosa SDL event pump in this explicit bounded acceptance.
// Queued synthetic keys exercise host dispatch, NOT physical hardware QA.
void queue_key_edge(int key) {
    SDL_Event event{};
    event.type = SDL_KEYDOWN;
#if SNESRECOMP_SDL3
    event.key.key = key;
#else
    event.key.keysym.sym = key;
#endif
    if (SDL_PushEvent(&event) != 1) {
        std::fprintf(stderr, "UR_BALDOSA_NATIVE_PAUSE FAIL=keydown_not_queued\n");
        std::abort();
    }
    event.type = SDL_KEYUP;
    if (SDL_PushEvent(&event) != 1) {
        std::fprintf(stderr, "UR_BALDOSA_NATIVE_PAUSE FAIL=keyup_not_queued\n");
        std::abort();
    }
}

void queue_escape_edge() { queue_key_edge(SDLK_ESCAPE); }
// Smoke mode 1 queues real SDL key edges; mode 2 drives the production P1
// gamepad entry point (semantic edges, not a physical controller).
void options_smoke_edge(int key, int pad_button) {
    if (g_pause_options_smoke == 2) {
        if (!ur_baldosa_product_system_gamepad(0, pad_button, 1) ||
            !ur_baldosa_product_system_gamepad(0, pad_button, 0)) {
            std::fprintf(stderr,
                "UR_BALDOSA_NATIVE_PAUSE FAIL=options_pad_edge_not_consumed\n");
            std::abort();
        }
    } else {
        queue_key_edge(key);
    }
}
void queue_restart_edge() { queue_key_edge(SDLK_r); }

// Focus-loss and seat-owner-disconnect pauses for a live Modern race. The
// decision is baldosa_host_lifecycle_pause.hpp (reusing the legacy host's
// focus and hotplug policies); this only feeds it and uses the ordinary
// session pause, exactly like a player's own pause.
ur::product::BaldosaHostLifecyclePause g_lifecycle_pause;
unsigned g_lifecycle_pauses_applied;
ur::product::BaldosaLifecyclePauseReason g_lifecycle_last_reason;

bool load_focus_pause_setting() {
    const auto options_path = ur::product::baldosa_native_options_user_path_utf8();
    if (options_path.empty()) return ur::product::HostSettings{}.pause_on_focus_loss;
    const auto loaded = ur::product::load_host_product_state_file(options_path);
    return loaded.loaded()
        ? loaded.state->settings.pause_on_focus_loss
        : ur::product::HostSettings{}.pause_on_focus_loss;
}

int lifecycle_smoke_mode();

void apply_host_lifecycle_pause() {
    ur::product::BaldosaLifecycleObservation in;
    for (int seat = 0; seat < static_cast<int>(ur::product::kControllerSeatCount); ++seat)
        in.seat_sources[static_cast<std::size_t>(seat)] =
            snesrecomp_desktop_product_seat_source(seat);
    in.focused = SDL_GetKeyboardFocus() != nullptr;
    in.mode = physical_modern_enabled() ? ur::product::ExecutionMode::Modern
                                        : ur::product::ExecutionMode::Authentic;
    in.pause_surface = g_modern_session && g_native_live_race;
    in.already_paused = g_modern_session && ur_modern_session_is_paused(g_modern_session);
    // The focus smoke stands in for the player a script otherwise lacks.
    in.focus_pause_eligible =
        !snesrecomp_desktop_product_input_scripted() || lifecycle_smoke_mode() == 2;
    const auto reason = g_lifecycle_pause.step(in, &load_focus_pause_setting);
    if (reason == ur::product::BaldosaLifecyclePauseReason::None) return;
    g_lifecycle_last_reason = reason;
    const auto result = ur_modern_session_pause(g_modern_session);
    if (result == UR_MODERN_SESSION_APPLIED) {
        ++g_lifecycle_pauses_applied;
        reset_native_pause_menu_on_open();
        g_pause_p2_recovery_allowed =
            reason == ur::product::BaldosaLifecyclePauseReason::ControllerDisconnect &&
            (g_lifecycle_pause.disconnected_seats_mask() & 0x2u) != 0;
    }
    const char* notice =
        ur::product::controller_hotplug_notice_text(g_lifecycle_pause.hotplug());
    std::fprintf(stderr,
        "UR_BALDOSA_LIFECYCLE_PAUSE reason=%s seat=%d applied=%d notice=%s\n",
        ur::product::baldosa_lifecycle_pause_reason_name(reason),
        g_lifecycle_pause.disconnected_seat() + 1,
        result == UR_MODERN_SESSION_APPLIED ? 1 : 0, notice ? notice : "-");
    std::fflush(stderr);
}

// Alt+Enter / launcher display changes reach only config.ini, but Modern
// boot restores the typed store over it. When the live display changes,
// record it into the EXISTING store (the same one boot restores from, and
// under the same Modern-root gate) so the next launch keeps it. Options'
// own changes already match the store and are a no-op here.
int g_adopt_live_display = -1;
void adopt_live_display_change() {
    int fullscreen = 0;
    int vsync = 1;
    if (!snesrecomp_desktop_product_get_display(&fullscreen, &vsync)) return;
    const int live = fullscreen * 3 + vsync;
    if (g_adopt_live_display < 0 || live == g_adopt_live_display) {
        g_adopt_live_display = live;  // first frame: boot already restored
        return;
    }
    g_adopt_live_display = live;
    const char* root = std::getenv("UR_BALDOSA_MODERN_ROOT");
    const char* mode = std::getenv("UR_EXECUTION_MODE");
    const auto options_path = ur::product::baldosa_native_options_user_path_utf8();
    if (!root || std::strcmp(root, "1") != 0 ||
        (mode && std::strcmp(mode, "authentic") == 0) || options_path.empty())
        return;
    const auto result = ur::product::baldosa_options_adopt_live_display(
        options_path, fullscreen, vsync);
    std::fprintf(stderr, "UR_BALDOSA_OPTIONS adopt_live_display fullscreen=%d vsync=%d result=%d\n",
                 fullscreen, vsync, static_cast<int>(result));
    std::fflush(stderr);
}

// UR_BALDOSA_LIFECYCLE_PAUSE_SMOKE=disconnect|focus (SDL3, test-only, inert
// otherwise). "disconnect" hot-plugs an SDL virtual gamepad during a live
// race and unplugs it once the host has seated it; "focus" minimizes the
// real window. Either must pause through the ordinary session within the
// next completed frame, keep guest WRAM frozen while paused, then resume and
// advance. Virtual devices and a scripted minimize are not hardware QA.
int g_lps_mode = -1;  // 0 off, 1 disconnect, 2 focus, 3 P2 return, 4 return via P1, 5 return via replacement P2
int g_lps_stage;      // 0 wait, 1 armed, 2 triggered, 3 paused, 4 resumed, 5 done
unsigned g_lps_race_frames, g_lps_trigger_frame, g_lps_ticks, g_lps_after_resume;
unsigned g_lps_pauses_before;
unsigned g_lps_off_wait, g_lps_off_frames;
std::uint8_t g_lps_frozen[0x20000];
#if SNESRECOMP_SDL3
SDL_JoystickID g_lps_pad_id;
SDL_Joystick* g_lps_pad;
SDL_Window* g_lps_window;
SDL_JoystickID g_lps_other_id, g_lps_departed_id;
SDL_Joystick* g_lps_other;
unsigned g_lps_repress_at;
unsigned g_lps_resume_wait;
bool g_lps_fresh_start_seen;
SDL_JoystickID g_lps_initial_departed_id;
SDL_JoystickID g_lps_dual_departed_p1;
unsigned g_lps_repeat_cycle;
unsigned g_lps_reset_ticks, g_lps_reset_frames, g_lps_reset_wait;
SDL_Joystick* lifecycle_attach_pad(SDL_JoystickID& id, unsigned product,
                                  const char* name) {
    SDL_VirtualJoystickDesc desc;
    SDL_INIT_INTERFACE(&desc);
    desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
    desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
    desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
    desc.vendor_id = 0x1209;
    desc.product_id = static_cast<Uint16>(product);
    desc.name = name;
    id = SDL_AttachVirtualJoystick(&desc);
    return id ? SDL_OpenJoystick(id) : nullptr;
}
#endif

#if SNESRECOMP_SDL3
// Opt-in on the existing real Practice pause/Options route. Do not modify
// the guest script, synthesize guest bits or reuse a semantic menu edge.
SDL_JoystickID g_modal_release_id;
SDL_Joystick* g_modal_release_pad;
unsigned g_modal_right_bits, g_modal_south_bits;
#endif
bool modal_release_smoke() {
    const char* enabled = std::getenv("UR_BALDOSA_QA_MODAL_PAD_RELEASE");
    return enabled && std::strcmp(enabled, "1") == 0;
}

int lifecycle_smoke_mode() {
    if (g_lps_mode < 0) {
        const char* v = std::getenv("UR_BALDOSA_LIFECYCLE_PAUSE_SMOKE");
        g_lps_mode = !v ? 0 : std::strcmp(v, "disconnect") == 0 ? 1
                   : std::strcmp(v, "focus") == 0 ? 2
                   : std::strcmp(v, "return") == 0 ? 3
                   : std::strcmp(v, "return-pad") == 0 ? 4
                   : std::strcmp(v, "return-p2-pad") == 0 ? 5 : 0;
    }
    return g_lps_mode;
}

bool lifecycle_repeat_smoke() {
    const char* v = std::getenv("UR_QA05_RETURN_REPEAT");
    return g_lps_mode == 5 && v && std::strcmp(v, "1") == 0;
}

bool lifecycle_dual_smoke() {
    const char* v = std::getenv("UR_QA05_RETURN_DUAL");
    return g_lps_mode == 5 && v && std::strcmp(v, "1") == 0;
}

bool lifecycle_reverse_smoke() {
    const char* v = std::getenv("UR_QA05_RETURN_REVERSE");
    return g_lps_mode == 4 && v && std::strcmp(v, "1") == 0;
}

bool lifecycle_reset_smoke() {
    const char* v = std::getenv("UR_QA05_RETURN_RESET");
    return g_lps_mode == 5 && v && std::strcmp(v, "1") == 0;
}

void lifecycle_smoke_finish(const char* result, const char* detail) {
    std::fprintf(stderr,
        "UR_BALDOSA_LIFECYCLE_PAUSE_SMOKE mode=%s result=%s detail=%s "
        "race_frames=%u paused_ticks=%u frames_after_resume=%u\n",
        g_lps_mode == 1 ? "disconnect" : g_lps_mode == 3 ? "return" :
        g_lps_mode == 4 ? "return-pad" : g_lps_mode == 5 ? "return-p2-pad" : "focus", result, detail,
        g_lps_race_frames, g_lps_ticks, g_lps_after_resume);
    std::fflush(stderr);
    g_lps_stage = 5;
#if SNESRECOMP_SDL3
    if (g_lps_pad) SDL_CloseJoystick(g_lps_pad);
    if (g_lps_pad_id) SDL_DetachVirtualJoystick(g_lps_pad_id);
    g_lps_pad = nullptr;
    g_lps_pad_id = 0;
    if (g_lps_other) SDL_CloseJoystick(g_lps_other);
    if (g_lps_other_id) SDL_DetachVirtualJoystick(g_lps_other_id);
    g_lps_other = nullptr;
    g_lps_other_id = 0;
#endif
    SDL_Event quit{};
    quit.type = SDL_QUIT;
    (void)SDL_PushEvent(&quit);
}

// After every completed guest frame, after apply_host_lifecycle_pause().
void lifecycle_pause_smoke_frame(std::uint32_t guest_word) {
#if SNESRECOMP_SDL3
    if (!lifecycle_smoke_mode() || g_lps_stage == 5) return;
    if ((lifecycle_dual_smoke() || lifecycle_reverse_smoke()) && g_lps_stage == 3)
        return lifecycle_smoke_finish("fail", "dual_guest_frame_while_paused");
    if (g_lps_stage == 7)
        return lifecycle_smoke_finish("fail", "reset_guest_frame_while_paused");
    if (g_lps_stage == 6) return; // waiting for actual P1 Start dispatch
    if (g_lps_stage == 8) {
        ++g_lps_reset_frames;
        if (snesrecomp_desktop_product_is_paused() ||
            ur_modern_session_is_paused(g_modern_session) ||
            snesrecomp_desktop_product_seat_source(0) != g_lps_other_id ||
            snesrecomp_desktop_product_seat_source(1) != g_lps_pad_id ||
            g_pause_p2_recovery_allowed || g_pause_p2_confirm_held ||
            g_ram[0x0313] != 1 || (guest_word & 0x9009u))
            return lifecycle_smoke_finish("fail", "reset_resume_ownership_or_guest_leak");
        if (g_lps_reset_frames == 1 && !g_pause_navigation_pad[2])
            return lifecycle_smoke_finish("fail", "reset_p1_confirm_not_owned");
        if (g_lps_reset_frames == 4 &&
            !SDL_SetJoystickVirtualButton(g_lps_other, SDL_GAMEPAD_BUTTON_SOUTH, false))
            return lifecycle_smoke_finish("fail", "reset_p1_confirm_release_failed");
        if (g_lps_reset_frames == 8) {
            if (g_pause_navigation_pad[2] ||
                std::memcmp(g_ram, g_lps_frozen, sizeof(g_lps_frozen)) == 0)
                return lifecycle_smoke_finish("fail", "reset_guest_did_not_advance_or_release");
            std::fprintf(stderr, "UR_QA05_RETURN_RESET_RESUMED frames=8 p1=%lld p2=%lld advancing=1\n",
                         snesrecomp_desktop_product_seat_source(0),
                         snesrecomp_desktop_product_seat_source(1));
            return lifecycle_smoke_finish("pass", "return_seated_frozen_resumed_go_fresh_start");
        }
        return;
    }
    // On the isolated focus driver only: prove the persisted Off setting at a
    // second genuine focus edge, without another process competing for focus.
    if (g_lps_stage >= 9) {
        if (!g_native_live_race || !g_modern_session ||
            snesrecomp_desktop_product_is_paused() ||
            ur_modern_session_is_paused(g_modern_session) ||
            g_lifecycle_pauses_applied != g_lps_pauses_before + 1)
            return lifecycle_smoke_finish("fail", "focus_off_race_or_pause_changed");
        if (g_lps_stage == 9) {
            if (SDL_GetKeyboardFocus() != g_lps_window) {
                if (++g_lps_off_wait >= 60)
                    return lifecycle_smoke_finish("fail", "focus_off_never_refocused");
                return;
            }
            if (load_focus_pause_setting() || !SDL_MinimizeWindow(g_lps_window))
                return lifecycle_smoke_finish("fail", "focus_off_setting_or_minimize_failed");
            g_lps_stage = 10;
            g_lps_off_wait = 0;
            return;
        }
        if (g_lps_stage == 10) {
            if (SDL_GetKeyboardFocus() != nullptr ||
                !(SDL_GetWindowFlags(g_lps_window) & SDL_WINDOW_MINIMIZED)) {
                if (++g_lps_off_wait >= 60)
                    return lifecycle_smoke_finish("fail", "focus_off_no_real_focus_edge");
                return;
            }
            std::memcpy(g_lps_frozen, g_ram, sizeof(g_lps_frozen));
            g_lps_stage = 11;
            return;
        }
        if (SDL_GetKeyboardFocus() != nullptr ||
            !(SDL_GetWindowFlags(g_lps_window) & SDL_WINDOW_MINIMIZED))
            return lifecycle_smoke_finish("fail", "focus_off_window_regained_focus");
        if (++g_lps_off_frames == 10) {
            if (std::memcmp(g_lps_frozen, g_ram, sizeof(g_lps_frozen)) == 0 ||
                load_focus_pause_setting())
                return lifecycle_smoke_finish("fail", "focus_off_guest_did_not_advance");
            SDL_RestoreWindow(g_lps_window);
            return lifecycle_smoke_finish("pass", "paused_frozen_resumed_off_advanced");
        }
        return;
    }
    if (g_lps_stage == 4) {
        ++g_lps_after_resume;
        if (g_lps_mode < 3) {
            if (g_lps_after_resume >= 10) {
                const char* off = std::getenv("UR_BALDOSA_FOCUS_OFF_CONTINUATION");
                if (g_lps_mode == 2 && off && std::strcmp(off, "1") == 0) {
                    using namespace ur::product;
                    const auto path = baldosa_native_options_user_path_utf8();
                    std::optional<HostProductState> current;
                    const auto load = baldosa_options_detail::read_state(path, current);
                    if (load != BaldosaOptionsLoad::Missing && load != BaldosaOptionsLoad::Loaded)
                        return lifecycle_smoke_finish("fail", "focus_off_store_unavailable");
                    auto next = current.value_or(HostProductState{});
                    next.settings.pause_on_focus_loss = false;
                    if (save_host_product_state_file_if_current(path, current, next) !=
                            HostProductSaveStatus::Saved || load_focus_pause_setting())
                        return lifecycle_smoke_finish("fail", "focus_off_store_write_failed");
                    g_lps_stage = 9;
                } else {
                    lifecycle_smoke_finish("pass", "paused_frozen_resumed");
                }
            }
            return;
        }
        const unsigned elapsed = g_lps_after_resume;
        if (snesrecomp_desktop_product_is_paused() ||
            snesrecomp_desktop_product_seat_source(0) != g_lps_other_id ||
            snesrecomp_desktop_product_seat_source(1) != g_lps_pad_id ||
            g_ram[0x0313] != 1)
            return lifecycle_smoke_finish("fail", "return_seat_or_live_race_lost");
        // SDL South is the host Confirm; the pinned default guest mapping
        // is SNES B (bit 0 of each 12-bit seat). Neither seat may see it.
        if (g_lps_mode >= 4) {
            if (guest_word & 0x1001u)
                return lifecycle_smoke_finish("fail", "return_confirm_guest_leak");
            if (elapsed == 1) {
                if (!(g_lps_mode == 5 ? g_pause_p2_confirm_held : g_pause_navigation_pad[2]))
                    return lifecycle_smoke_finish("fail", "return_confirm_not_menu_owned");
                if (g_lps_mode == 5 && (g_pause_navigation_pad[2] ||
                    g_pause_p2_confirm_source != g_lps_pad_id))
                    return lifecycle_smoke_finish("fail", "return_confirm_wrong_owner");
                std::fprintf(stderr, "UR_QA05_RETURN_CONFIRM_OWNED frame=1\n");
                if (lifecycle_repeat_smoke() && g_lps_repeat_cycle == 0) {
                    if (g_lps_ticks != 40 || (guest_word & 0x8008u) ||
                        g_lifecycle_pauses_applied != g_lps_pauses_before + 1 ||
                        std::memcmp(g_ram, g_lps_frozen, sizeof(g_lps_frozen)) == 0)
                        return lifecycle_smoke_finish("fail", "repeat_first_resume_not_genuine");
                    // Detach while South and Start are still physically held.
                    // Do not clear the product latch or synthesize a release.
                    g_lps_initial_departed_id = g_lps_departed_id;
                    g_lps_departed_id = g_lps_pad_id;
                    std::fprintf(stderr, "UR_QA05_RETURN_REPEAT_DETACH p2=%u frozen_ticks=%u confirm_held=1\n",
                                 static_cast<unsigned>(g_lps_pad_id), g_lps_ticks);
                    std::fprintf(stderr, "UR_QA05_RETURN_DEPART p1=%lld p2=%lld\n",
                                 snesrecomp_desktop_product_seat_source(0),
                                 snesrecomp_desktop_product_seat_source(1));
                    std::fflush(stderr);
                    SDL_CloseJoystick(g_lps_pad);
                    g_lps_pad = nullptr;
                    if (!SDL_DetachVirtualJoystick(g_lps_pad_id))
                        return lifecycle_smoke_finish("fail", "repeat_detach_failed");
                    g_lps_pad_id = 0;
                    g_lps_repeat_cycle = 1;
                    g_lps_pauses_before = g_lifecycle_pauses_applied;
                    g_lps_trigger_frame = g_lps_race_frames;
                    g_lps_ticks = g_lps_after_resume = g_lps_resume_wait = 0;
                    g_lps_stage = 2;
                    return;
                }
            }
            if (elapsed == 4 &&
                !SDL_SetJoystickVirtualButton(g_lps_mode == 5 ? g_lps_pad : g_lps_other,
                                              SDL_GAMEPAD_BUTTON_SOUTH, false))
                return lifecycle_smoke_finish("fail", "return_confirm_release_failed");
            if (elapsed == 8) {
                if (g_pause_navigation_pad[2] || g_pause_p2_confirm_held ||
                    (lifecycle_repeat_smoke() && g_pause_p2_confirm_source != -1))
                    return lifecycle_smoke_finish("fail", "return_confirm_release_not_consumed");
                std::fprintf(stderr, "UR_QA05_RETURN_CONFIRM_RELEASED frame=8\n");
            }
        }
        if (!g_lps_repress_at && (guest_word & 0x8008u))
            return lifecycle_smoke_finish("fail", "return_start_leaked");
        if (elapsed == 4) {
            if (!SDL_SetJoystickVirtualButton(g_lps_pad, SDL_GAMEPAD_BUTTON_START, false))
                return lifecycle_smoke_finish("fail", "return_release_failed");
            std::fprintf(stderr, "UR_QA05_RETURN_PHASE release\n");
            std::fflush(stderr);
        }
        if (elapsed >= 8 && !g_lps_repress_at && g_ram[0x0e1f] != 0) {
            if (std::memcmp(g_ram, g_lps_frozen, sizeof(g_lps_frozen)) == 0)
                return lifecycle_smoke_finish("fail", "return_guest_did_not_advance");
            g_lps_repress_at = elapsed;
            if (!SDL_SetJoystickVirtualButton(g_lps_pad, SDL_GAMEPAD_BUTTON_START, true))
                return lifecycle_smoke_finish("fail", "return_repress_failed");
            std::fprintf(stderr, "UR_QA05_RETURN_PHASE repress elapsed=%u go=%02x\n",
                         elapsed, static_cast<unsigned>(g_ram[0x0e1f]));
            std::fflush(stderr);
        }
        if (g_lps_repress_at && elapsed > g_lps_repress_at) {
            if (guest_word & 0x0008u)
                return lifecycle_smoke_finish("fail", "return_start_wrong_seat");
            if (guest_word & 0x8000u) g_lps_fresh_start_seen = true;
            if (elapsed == g_lps_repress_at + 4) {
                if (!g_lps_fresh_start_seen)
                    return lifecycle_smoke_finish("fail", "return_fresh_start_missing");
                if (!SDL_SetJoystickVirtualButton(g_lps_pad, SDL_GAMEPAD_BUTTON_START, false))
                    return lifecycle_smoke_finish("fail", "return_cleanup_failed");
                std::fprintf(stderr, "UR_QA05_RETURN_PHASE cleanup\n");
                std::fflush(stderr);
            }
            if (elapsed == g_lps_repress_at + 8) {
                if (guest_word & 0x8000u)
                    return lifecycle_smoke_finish("fail", "return_cleanup_leaked");
                if (lifecycle_reset_smoke()) {
                    if (g_pause_p2_confirm_held || g_pause_p2_confirm_source != -1 ||
                        g_pause_navigation_pad[2] ||
                        g_lifecycle_pauses_applied != g_lps_pauses_before + 1)
                        return lifecycle_smoke_finish("fail", "reset_initial_recovery_not_complete");
                    g_lps_stage = 6;
                    std::fprintf(stderr, "UR_QA05_RETURN_RESET_BEGIN p1=%lld p2=%lld\n",
                                 snesrecomp_desktop_product_seat_source(0),
                                 snesrecomp_desktop_product_seat_source(1));
                    if (!SDL_SetJoystickVirtualButton(g_lps_other, SDL_GAMEPAD_BUTTON_START, true))
                        return lifecycle_smoke_finish("fail", "reset_p1_start_failed");
                    return;
                }
                return lifecycle_smoke_finish("pass", "return_seated_frozen_resumed_go_fresh_start");
            }
        }
        if (elapsed >= 900)
            lifecycle_smoke_finish("fail", "return_go_timeout");
        return;
    }
    if (!g_native_live_race || !g_modern_session) return;
    ++g_lps_race_frames;
    if (g_lps_stage == 0 && g_lps_race_frames == 5) {
        if (g_lps_mode >= 3) {
            g_lps_other = lifecycle_attach_pad(g_lps_other_id, 0x5501, "UR return pad A");
            g_lps_pad = lifecycle_attach_pad(g_lps_pad_id, 0x5502, "UR return pad B");
            if (!g_lps_other || !g_lps_pad)
                return lifecycle_smoke_finish("fail", "return_initial_pads_unavailable");
        } else if (g_lps_mode == 1) {
            SDL_VirtualJoystickDesc desc;
            SDL_INIT_INTERFACE(&desc);
            desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
            desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
            desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
            desc.name = "UR lifecycle pause pad";
            g_lps_pad_id = SDL_AttachVirtualJoystick(&desc);
            g_lps_pad = g_lps_pad_id ? SDL_OpenJoystick(g_lps_pad_id) : nullptr;
            if (!g_lps_pad) return lifecycle_smoke_finish("fail", "virtual_pad_unavailable");
        } else {
            g_lps_window = SDL_GetKeyboardFocus();
            if (!g_lps_window) {
                int count = 0;
                SDL_Window** windows = SDL_GetWindows(&count);
                if (windows && count > 0) {
                    g_lps_window = windows[0];
                    SDL_RaiseWindow(g_lps_window);
                }
                SDL_free(windows);
            }
            if (!g_lps_window) return lifecycle_smoke_finish("fail", "no_window");
        }
        g_lps_stage = 1;
        return;
    }
    if (g_lps_stage == 1 && g_lps_race_frames == 30) {
        g_lps_pauses_before = g_lifecycle_pauses_applied;
        g_lps_trigger_frame = g_lps_race_frames;
        if (g_lps_mode >= 3) {
            const auto p1 = snesrecomp_desktop_product_seat_source(0);
            const auto p2 = snesrecomp_desktop_product_seat_source(1);
            if (p1 == g_lps_pad_id && p2 == g_lps_other_id) {
                auto id = g_lps_pad_id; g_lps_pad_id = g_lps_other_id; g_lps_other_id = id;
                auto pad = g_lps_pad; g_lps_pad = g_lps_other; g_lps_other = pad;
            }
            if (p1 != g_lps_other_id || p2 != g_lps_pad_id)
                return lifecycle_smoke_finish("fail", "return_initial_seats_missing");
            g_lps_departed_id = g_lps_pad_id;
            std::fprintf(stderr, "UR_QA05_RETURN_DEPART p1=%lld p2=%lld\n", p1, p2);
            std::fflush(stderr);
            if (lifecycle_reverse_smoke()) {
                g_lps_dual_departed_p1 = g_lps_other_id;
                SDL_CloseJoystick(g_lps_other);
                g_lps_other = nullptr;
                if (!SDL_DetachVirtualJoystick(g_lps_other_id))
                    return lifecycle_smoke_finish("fail", "reverse_p1_detach_failed");
                g_lps_other_id = 0;
            } else {
                SDL_CloseJoystick(g_lps_pad);
                g_lps_pad = nullptr;
                if (!SDL_DetachVirtualJoystick(g_lps_pad_id))
                    return lifecycle_smoke_finish("fail", "return_detach_failed");
                g_lps_pad_id = 0;
            }
        } else if (g_lps_mode == 1) {
            const long long id = static_cast<long long>(g_lps_pad_id);
            if (snesrecomp_desktop_product_seat_source(0) != id &&
                snesrecomp_desktop_product_seat_source(1) != id)
                return lifecycle_smoke_finish("fail", "pad_not_seated");
            SDL_CloseJoystick(g_lps_pad);
            g_lps_pad = nullptr;
            SDL_DetachVirtualJoystick(g_lps_pad_id);
            g_lps_pad_id = 0;
        } else {
            if (SDL_GetKeyboardFocus() != g_lps_window)
                return lifecycle_smoke_finish("not_exercised", "window_never_focused");
            SDL_MinimizeWindow(g_lps_window);
        }
        g_lps_stage = 2;
        return;
    }
    if (g_lps_stage == 2) {
        const auto want = g_lps_mode != 2
            ? ur::product::BaldosaLifecyclePauseReason::ControllerDisconnect
            : ur::product::BaldosaLifecyclePauseReason::FocusLoss;
        if (g_lifecycle_pauses_applied > g_lps_pauses_before) {
            if (g_lifecycle_last_reason != want ||
                !ur_modern_session_is_paused(g_modern_session))
                return lifecycle_smoke_finish("fail", "wrong_pause");
            std::memcpy(g_lps_frozen, g_ram, sizeof(g_lps_frozen));
            g_lps_stage = 3;
        } else if (g_lps_race_frames > g_lps_trigger_frame + 60) {
            lifecycle_smoke_finish("fail", "no_pause_within_60_frames");
        }
    }
#endif
}

// A separately opted-in extension of the already proven replacement route.
bool lifecycle_scope_smoke() {
    const char* v = std::getenv("UR_QA05_RETURN_SCOPE");
    return g_lps_mode == 5 && v && std::strcmp(v, "1") == 0;
}

#if SNESRECOMP_SDL3
bool lifecycle_scope_tick() {
    // Physical SDL P1 navigation, followed by P2 South press and release.
    // Never set the menu selection or call a lifecycle command directly.
    const unsigned tick = g_lps_ticks;
    const auto selected = ur_modern_pause_menu_selected(
        &g_native_pause_menu, ur_modern_session_restart_available(g_modern_session));
    const auto unchanged = [&](UrModernPauseItem row) {
        return selected == row && g_native_pause_menu.selected == row &&
            !g_pause_p2_confirm_held && !g_pause_navigation_pad[2] &&
            !g_native_quit_queued && !ur_baldosa_modern_root_pause_options_active() &&
            snesrecomp_desktop_product_is_paused() &&
            ur_modern_session_is_paused(g_modern_session) &&
            snesrecomp_desktop_product_seat_source(0) == g_lps_other_id &&
            snesrecomp_desktop_product_seat_source(1) == g_lps_pad_id &&
            std::memcmp(g_ram, g_lps_frozen, sizeof(g_lps_frozen)) == 0;
    };
    const auto nav = [&](SDL_GamepadButton button, bool pressed) {
        return SDL_SetJoystickVirtualButton(g_lps_other, button, pressed);
    };
    const auto confirm = [&](bool pressed) {
        return SDL_SetJoystickVirtualButton(g_lps_pad, SDL_GAMEPAD_BUTTON_SOUTH, pressed);
    };
    struct Row { unsigned start; UrModernPauseItem item; SDL_GamepadButton direction; };
    const Row rows[] = {
        {32, UR_MODERN_PAUSE_RESTART, SDL_GAMEPAD_BUTTON_DPAD_DOWN},
        {40, UR_MODERN_PAUSE_OPTIONS, SDL_GAMEPAD_BUTTON_DPAD_DOWN},
        {56, UR_MODERN_PAUSE_QUIT, SDL_GAMEPAD_BUTTON_DPAD_UP},
    };
    for (const auto& row : rows) {
        if (tick == row.start) return nav(row.direction, true);
        if (tick == row.start + 1) return nav(row.direction, false);
        if (tick == row.start + 2) return unchanged(row.item) && confirm(true);
        if (tick == row.start + 3) return unchanged(row.item) && confirm(false);
        if (tick == row.start + 4) {
            if (!unchanged(row.item)) return false;
            std::fprintf(stderr, "UR_QA05_RETURN_SCOPE_BLOCKED selected=%d press_release=1 frozen=1\n",
                         static_cast<int>(row.item));
            std::fflush(stderr);
            return true;
        }
    }
    if (tick == 48 || tick == 52) return nav(SDL_GAMEPAD_BUTTON_DPAD_UP, true);
    if (tick == 49 || tick == 53) return nav(SDL_GAMEPAD_BUTTON_DPAD_UP, false);
    if (tick == 50) return unchanged(UR_MODERN_PAUSE_RESTART);
    if (tick == 54) return unchanged(UR_MODERN_PAUSE_RESUME);
    if (tick == 64) return nav(SDL_GAMEPAD_BUTTON_DPAD_DOWN, true);
    if (tick == 65) return nav(SDL_GAMEPAD_BUTTON_DPAD_DOWN, false);
    if (tick == 66) return unchanged(UR_MODERN_PAUSE_RESUME);
    return true;
}
#endif

// Every host loop iteration, including while paused.
void lifecycle_pause_smoke_tick() {
#if SNESRECOMP_SDL3
    if (!lifecycle_smoke_mode()) return;
    if (g_lps_stage >= 9 && snesrecomp_desktop_product_is_paused())
        return lifecycle_smoke_finish("fail", "focus_off_unexpected_pause");
    if (g_lps_stage == 6) {
        if (++g_lps_reset_wait >= 30)
            return lifecycle_smoke_finish("fail", "reset_ordinary_pause_timeout");
        if (!snesrecomp_desktop_product_is_paused()) return;
        if (!g_modern_session || !ur_modern_session_is_paused(g_modern_session) ||
            g_pause_p2_recovery_allowed || g_pause_p2_confirm_held ||
            g_lifecycle_pauses_applied != g_lps_pauses_before + 1)
            return lifecycle_smoke_finish("fail", "reset_ordinary_pause_permission_or_cause");
        std::memcpy(g_lps_frozen, g_ram, sizeof(g_lps_frozen));
        g_lps_stage = 7;
        if (!SDL_SetJoystickVirtualButton(g_lps_other, SDL_GAMEPAD_BUTTON_START, false))
            return lifecycle_smoke_finish("fail", "reset_p1_start_release_failed");
        return;
    }
    if (g_lps_stage == 7) {
        if (!snesrecomp_desktop_product_is_paused() ||
            !ur_modern_session_is_paused(g_modern_session) ||
            g_pause_p2_recovery_allowed || g_pause_p2_confirm_held ||
            g_pause_navigation_pad[2] ||
            snesrecomp_desktop_product_seat_source(0) != g_lps_other_id ||
            snesrecomp_desktop_product_seat_source(1) != g_lps_pad_id ||
            std::memcmp(g_ram, g_lps_frozen, sizeof(g_lps_frozen)) != 0)
            return lifecycle_smoke_finish("fail", "reset_ordinary_pause_not_frozen");
        const auto tick = ++g_lps_reset_ticks;
        if (tick >= 4 && (!g_pause_panel_logged ||
            g_native_pause_menu.selected != UR_MODERN_PAUSE_RESUME))
            return lifecycle_smoke_finish("fail", "reset_resume_row_not_ready");
        if (tick == 4) {
            std::fprintf(stderr, "UR_QA05_RETURN_RESET_PAUSED selected=0 permission=0\n");
            if (!SDL_SetJoystickVirtualButton(g_lps_pad, SDL_GAMEPAD_BUTTON_SOUTH, true))
                return lifecycle_smoke_finish("fail", "reset_p2_confirm_press_failed");
        }
        if (tick == 8 &&
            !SDL_SetJoystickVirtualButton(g_lps_pad, SDL_GAMEPAD_BUTTON_SOUTH, false))
            return lifecycle_smoke_finish("fail", "reset_p2_confirm_release_failed");
        if (tick == 12) {
            std::fprintf(stderr, "UR_QA05_RETURN_RESET_BLOCKED ticks=12 frozen=1\n");
            g_lps_stage = 8;
            g_lps_reset_wait = 0;
            if (!SDL_SetJoystickVirtualButton(g_lps_other, SDL_GAMEPAD_BUTTON_SOUTH, true))
                return lifecycle_smoke_finish("fail", "reset_p1_confirm_press_failed");
        }
        return;
    }
    if (g_lps_stage == 8 && snesrecomp_desktop_product_is_paused()) {
        if (std::memcmp(g_ram, g_lps_frozen, sizeof(g_lps_frozen)) != 0 ||
            ++g_lps_reset_wait >= 20)
            return lifecycle_smoke_finish("fail", "reset_p1_resume_pending_failed");
        return;
    }
    if (g_lps_mode >= 4 && g_lps_stage == 4 &&
        snesrecomp_desktop_product_is_paused()) {
        if (std::memcmp(g_ram, g_lps_frozen, sizeof(g_lps_frozen)) != 0)
            return lifecycle_smoke_finish("fail", "guest_advanced_while_confirm_pending");
        if (++g_lps_resume_wait >= 20)
            return lifecycle_smoke_finish("fail", "return_controller_resume_timeout");
    }
    if (g_lps_stage != 3) return;
    if (std::memcmp(g_ram, g_lps_frozen, sizeof(g_lps_frozen)) != 0)
        return lifecycle_smoke_finish("fail", "guest_advanced_while_paused");
    ++g_lps_ticks;
    if (g_lps_mode == 2 && g_lps_ticks == 20) {
        SDL_RestoreWindow(g_lps_window);
        SDL_RaiseWindow(g_lps_window);
    }
    if (g_lps_mode >= 3) {
        if (!snesrecomp_desktop_product_is_paused() ||
            !ur_modern_session_is_paused(g_modern_session))
            return lifecycle_smoke_finish("fail", "return_unexpected_unpause");
        if (lifecycle_reverse_smoke()) {
            // A P1-initiated pause is owned by P1; the subsequent P2
            // departure must not widen the recovery-only Resume privilege.
            if (g_lifecycle_pauses_applied != g_lps_pauses_before + 1 ||
                g_pause_p2_recovery_allowed || g_pause_p2_confirm_held)
                return lifecycle_smoke_finish("fail", "reverse_pause_or_permission_changed");
            const auto witness = [&](long long p1, long long p2, const char* expected) {
                const char* notice = ur::product::controller_hotplug_notice_text(g_lifecycle_pause.hotplug());
                const auto a = snesrecomp_desktop_product_seat_source(0);
                const auto b = snesrecomp_desktop_product_seat_source(1);
                std::fprintf(stderr, "UR_QA05_RETURN_REVERSE tick=%u p1=%lld p2=%lld notice=%s frozen=1 permission=0\n",
                             g_lps_ticks, a, b, notice ? notice : "-");
                std::fflush(stderr);
                return a == p1 && b == p2 && notice && std::strcmp(notice, expected) == 0;
            };
            if (g_lps_ticks == 6) {
                if (!witness(-1, g_lps_pad_id, "P1 CONTROLLER DISCONNECTED"))
                    return lifecycle_smoke_finish("fail", "reverse_initial_notice");
                SDL_CloseJoystick(g_lps_pad);
                g_lps_pad = nullptr;
                if (!SDL_DetachVirtualJoystick(g_lps_pad_id))
                    return lifecycle_smoke_finish("fail", "reverse_p2_detach_failed");
                g_lps_pad_id = 0;
            }
            if (g_lps_ticks == 12) {
                if (!witness(-1, -1, "P1 CONTROLLER DISCONNECTED"))
                    return lifecycle_smoke_finish("fail", "reverse_both_vacant_notice");
                g_lps_other = lifecycle_attach_pad(g_lps_other_id, 0x5505, "UR reverse P1 replacement");
                if (!g_lps_other || g_lps_other_id == g_lps_dual_departed_p1 ||
                    g_lps_other_id == g_lps_departed_id)
                    return lifecycle_smoke_finish("fail", "reverse_p1_replacement_unavailable");
            }
            if (g_lps_ticks == 18 &&
                !witness(g_lps_other_id, -1, "P2 CONTROLLER DISCONNECTED"))
                return lifecycle_smoke_finish("fail", "reverse_disconnected_priority");
            if (g_lps_ticks == 30 &&
                (!witness(g_lps_other_id, g_lps_pad_id, "P1 CONTROLLER RECONNECTED") ||
                 g_lps_pad_id == g_lps_dual_departed_p1))
                return lifecycle_smoke_finish("fail", "reverse_reconnected_notice_or_identity");
            if (g_lps_ticks >= 32 &&
                (snesrecomp_desktop_product_seat_source(0) != g_lps_other_id ||
                 snesrecomp_desktop_product_seat_source(1) != g_lps_pad_id ||
                 !g_pause_panel_logged || g_native_pause_menu.selected != UR_MODERN_PAUSE_RESUME ||
                 g_pause_navigation_pad[2]))
                return lifecycle_smoke_finish("fail", "reverse_resume_surface_changed");
            if (g_lps_ticks == 36 &&
                !SDL_SetJoystickVirtualButton(g_lps_pad, SDL_GAMEPAD_BUTTON_SOUTH, true))
                return lifecycle_smoke_finish("fail", "reverse_p2_confirm_press_failed");
            if (g_lps_ticks == 40 &&
                !SDL_SetJoystickVirtualButton(g_lps_pad, SDL_GAMEPAD_BUTTON_SOUTH, false))
                return lifecycle_smoke_finish("fail", "reverse_p2_confirm_release_failed");
            if (g_lps_ticks == 44) {
                std::fprintf(stderr, "UR_QA05_RETURN_REVERSE_BLOCKED frozen=1 permission=0\n");
                std::fflush(stderr);
            }
        }
        if (lifecycle_dual_smoke()) {
            if (g_lifecycle_pauses_applied != g_lps_pauses_before + 1 ||
                !g_pause_p2_recovery_allowed)
                return lifecycle_smoke_finish("fail", "dual_extra_pause_or_permission_lost");
            const auto witness = [&](long long p1, long long p2, const char* expected) {
                const char* notice = ur::product::controller_hotplug_notice_text(g_lifecycle_pause.hotplug());
                const auto a = snesrecomp_desktop_product_seat_source(0);
                const auto b = snesrecomp_desktop_product_seat_source(1);
                std::fprintf(stderr, "UR_QA05_RETURN_DUAL tick=%u p1=%lld p2=%lld notice=%s frozen=1\n",
                             g_lps_ticks, a, b, notice ? notice : "-");
                std::fflush(stderr);
                return a == p1 && b == p2 && notice && std::strcmp(notice, expected) == 0;
            };
            if (g_lps_ticks == 6) {
                if (!witness(g_lps_other_id, -1, "P2 CONTROLLER DISCONNECTED"))
                    return lifecycle_smoke_finish("fail", "dual_initial_notice");
                g_lps_dual_departed_p1 = g_lps_other_id;
                SDL_CloseJoystick(g_lps_other);
                g_lps_other = nullptr;
                if (!SDL_DetachVirtualJoystick(g_lps_other_id))
                    return lifecycle_smoke_finish("fail", "dual_p1_detach_failed");
                g_lps_other_id = 0;
            }
            if (g_lps_ticks == 12) {
                if (!witness(-1, -1, "P1 CONTROLLER DISCONNECTED"))
                    return lifecycle_smoke_finish("fail", "dual_both_vacant_notice");
                g_lps_other = lifecycle_attach_pad(g_lps_other_id, 0x5505, "UR dual P1 replacement");
                if (!g_lps_other || g_lps_other_id == g_lps_dual_departed_p1 ||
                    g_lps_other_id == g_lps_departed_id)
                    return lifecycle_smoke_finish("fail", "dual_p1_replacement_unavailable");
            }
            if (g_lps_ticks == 18 &&
                !witness(g_lps_other_id, -1, "P2 CONTROLLER DISCONNECTED"))
                return lifecycle_smoke_finish("fail", "dual_disconnected_priority");
            if (g_lps_ticks == 30 &&
                (!witness(g_lps_other_id, g_lps_pad_id, "P1 CONTROLLER RECONNECTED") ||
                 g_lps_pad_id == g_lps_dual_departed_p1))
                return lifecycle_smoke_finish("fail", "dual_reconnected_notice_or_identity");
        }
        if (g_lps_ticks == 20) {
            if (snesrecomp_desktop_product_seat_source(0) != g_lps_other_id ||
                snesrecomp_desktop_product_seat_source(1) != -1)
                return lifecycle_smoke_finish("fail", "return_departure_not_observed");
            g_lps_pad = lifecycle_attach_pad(g_lps_pad_id, g_lps_repeat_cycle ? 0x5504 : 0x5503,
                                               g_lps_repeat_cycle ? "UR return replacement C" : "UR return replacement");
            if (!g_lps_pad || g_lps_pad_id == g_lps_departed_id ||
                (g_lps_repeat_cycle && g_lps_pad_id == g_lps_initial_departed_id))
                return lifecycle_smoke_finish("fail", "return_replacement_unavailable");
        }
        if (g_lps_ticks == 30) {
            const auto p1 = snesrecomp_desktop_product_seat_source(0);
            const auto p2 = snesrecomp_desktop_product_seat_source(1);
            if (p1 != g_lps_other_id || p2 != g_lps_pad_id)
                return lifecycle_smoke_finish("fail", "return_replacement_not_seated");
            std::fprintf(stderr, "UR_QA05_RETURN_SEATED p1=%lld p2=%lld\n", p1, p2);
            if (!SDL_SetJoystickVirtualButton(g_lps_pad, SDL_GAMEPAD_BUTTON_START, true))
                return lifecycle_smoke_finish("fail", "return_hold_failed");
            std::fprintf(stderr, "UR_QA05_RETURN_PHASE held\n");
            std::fflush(stderr);
        }
        if (lifecycle_scope_smoke() && g_lps_ticks >= 32 && g_lps_ticks <= 66 &&
            !lifecycle_scope_tick())
            return lifecycle_smoke_finish("fail", "return_scope_negative_or_navigation_failed");
        if (g_lps_ticks == (lifecycle_scope_smoke() ? 72u : lifecycle_reverse_smoke() ? 52u : 40u)) {
            if (snesrecomp_desktop_product_pause_presentations() < 23u)
                return lifecycle_smoke_finish("fail", "return_frozen_raster_missing");
            if (g_lps_mode >= 4) {
                if (!g_pause_panel_logged ||
                    g_native_pause_menu.selected != UR_MODERN_PAUSE_RESUME ||
                    g_pause_navigation_pad[2] || (g_pause_p2_confirm_held &&
                        (!g_lps_repeat_cycle || g_pause_p2_confirm_source != g_lps_departed_id)))
                    return lifecycle_smoke_finish("fail", "return_resume_row_not_ready");
                if (!SDL_SetJoystickVirtualButton(g_lps_mode == 5 ? g_lps_pad : g_lps_other,
                                                  SDL_GAMEPAD_BUTTON_SOUTH, true))
                    return lifecycle_smoke_finish("fail", "return_confirm_press_failed");
                if (g_lps_mode == 5) {
                    std::fprintf(stderr,
                        "UR_QA05_RETURN_CONFIRM_REQUEST selected=0 p2=%lld p1=%lld\n",
                        snesrecomp_desktop_product_seat_source(1),
                        snesrecomp_desktop_product_seat_source(0));
                } else {
                    std::fprintf(stderr, "UR_QA05_RETURN_CONFIRM_REQUEST selected=0 p1=%lld\n",
                        snesrecomp_desktop_product_seat_source(0));
                }
                std::fflush(stderr);
            } else {
                queue_escape_edge();
            }
            g_lps_stage = 4;
        }
        return;
    }
    if (g_lps_ticks == 40) {
        if (ur_modern_session_resume(g_modern_session) != UR_MODERN_SESSION_APPLIED)
            return lifecycle_smoke_finish("fail", "resume_refused");
        g_lps_stage = 4;
    }
#endif
}

bool smoke_enabled() {
    if (!g_smoke_initialized) {
        const char* env = std::getenv("UR_BALDOSA_PAUSE_SMOKE");
        g_smoke_enabled = env && std::strcmp(env, "1") == 0;
        if (g_smoke_enabled) {
            const char* frame = std::getenv("UR_BALDOSA_PAUSE_SMOKE_AT_FRAME");
            if (frame && frame[0]) {
                errno = 0;
                char* end = nullptr;
                const unsigned long n = std::strtoul(frame, &end, 10);
                if (errno != 0 || !end || end == frame || *end != '\0' ||
                    n == 0 || n > UINT_MAX) {
                    std::fprintf(stderr,
                        "UR_BALDOSA_NATIVE_PAUSE FAIL=invalid_test_frame\n");
                    std::abort();
                }
                g_pause_at_frame = static_cast<unsigned>(n);
            }
            const char* require = std::getenv("UR_BALDOSA_PAUSE_REQUIRE_RACE");
            g_require_race = require && std::strcmp(require, "1") == 0;
            const char* physical = std::getenv("UR_BALDOSA_PHYSICAL_PAUSE_SMOKE");
            g_physical_smoke = physical && std::strcmp(physical, "1") == 0;
            const char* nav = std::getenv("UR_BALDOSA_PAUSE_PANEL_NAV_SMOKE");
            g_pause_panel_nav_smoke = nav && std::strcmp(nav, "1") == 0;
            const char* options_env =
                std::getenv("UR_BALDOSA_PAUSE_OPTIONS_SMOKE");
            g_pause_options_smoke =
                options_env && std::strcmp(options_env, "1") == 0 ? 1 :
                options_env && std::strcmp(options_env, "2") == 0 ? 2 : 0;
            if (g_pause_options_smoke &&
                (!g_physical_smoke || g_pause_panel_nav_smoke)) {
                std::fprintf(stderr,
                    "UR_BALDOSA_NATIVE_PAUSE FAIL=options_smoke_requires_exclusive_physical_route\n");
                std::abort();
            }
            const char* quit = std::getenv("UR_BALDOSA_PAUSE_QUIT_SMOKE");
            g_pause_quit_smoke = quit && std::strcmp(quit, "1") == 0;
            const char* gate = std::getenv(
                "UR_BALDOSA_PAUSE_QUIT_CONFLICT_GATE");
            g_pause_quit_conflict_gate = gate && *gate ? gate : "";
            if (!g_pause_quit_conflict_gate.empty() && !g_pause_quit_smoke) {
                std::fprintf(stderr,
                    "UR_BALDOSA_NATIVE_PAUSE FAIL=quit_gate_without_quit_smoke\n");
                std::abort();
            }
            const char* delayed = std::getenv("UR_BALDOSA_DELAYED_RESTART_SMOKE");
            g_delayed_restart_enabled =
                delayed && std::strcmp(delayed, "1") == 0;
            const char* menu_restart = std::getenv("UR_BALDOSA_DELAYED_RESTART_MENU_SMOKE");
            g_delayed_restart_menu_smoke = menu_restart && std::strcmp(menu_restart, "1") == 0;
            if (g_delayed_restart_menu_smoke &&
                (!g_delayed_restart_enabled || !g_physical_smoke ||
                 g_pause_panel_nav_smoke || g_pause_options_smoke || g_pause_quit_smoke)) {
                std::fprintf(stderr,
                    "UR_BALDOSA_NATIVE_PAUSE FAIL=menu_restart_requires_exclusive_delayed_sdl_route\n");
                std::abort();
            }
            if (g_pause_quit_smoke &&
                (!g_physical_smoke || g_pause_panel_nav_smoke ||
                 g_delayed_restart_enabled)) {
                std::fprintf(stderr,
                    "UR_BALDOSA_NATIVE_PAUSE FAIL=quit_smoke_requires_exclusive_physical_route\n");
                std::abort();
            }
        }
        g_smoke_initialized = true;
    }
    return g_smoke_enabled;
}
void require(bool ok, const char* why) {
    if (!ok) {
        std::fprintf(stderr, "UR_BALDOSA_NATIVE_PAUSE FAIL=%s\n", why);
        std::fflush(stderr);
        std::abort();
    }
}
} // namespace

// Called from the ORIGINAL Baldosa SDL keyboard/gamepad processing after the
// host's physical mapping, not from a script/debug controller word. Only P1
// Escape/Start while actually racing belongs to this narrow Modern pause
// bridge; all ordinary profile/stock/menu controls retain guest authority.
// The root owns the source-verified Practice result and input edge. Reuse
// the existing immutable native rollback anchor, preserving scratch SRAM
// and invoking the same post-restore audio/input/observer reconciliation.
extern "C" int ur_baldosa_native_practice_repeat_available(void) {
    return physical_modern_enabled() && g_modern_session &&
        ur_baldosa_modern_root_practice_active() &&
        g_ram[0x009fu] == 0x99u && g_ram[0x0313u] != 1u &&
        !ur_modern_session_is_paused(g_modern_session) &&
        !snesrecomp_desktop_product_is_paused() &&
        ur_modern_session_restart_available(g_modern_session);
}
extern "C" int ur_baldosa_native_practice_repeat(void) {
    if (!ur_baldosa_native_practice_repeat_available()) return 0;
    return ur_modern_session_restart_race(g_modern_session) ==
        UR_MODERN_SESSION_APPLIED;
}

extern "C" int ur_baldosa_product_system_key(int key, int pressed) {
    if (ur_baldosa_modern_root_key(key, pressed)) return 1;
    if (!physical_modern_enabled() ||
        (smoke_enabled() && !g_physical_smoke)) return 0;
    int nav = -1;
    int opt = -1;  // paused-Options action: up down confirm back left right
    switch (key) {
    case SDLK_UP: nav = 0; opt = 0; break;
    case SDLK_DOWN: nav = 1; opt = 1; break;
    case SDLK_RETURN: nav = 2; opt = 2; break;
    case SDLK_ESCAPE: opt = 3; break;
    case SDLK_LEFT: opt = 4; break;
    case SDLK_RIGHT: opt = 5; break;
    default: break;
    }
    // Paused Options owns its presses first; releases always reach both
    // owners so neither latch can stick.
    bool options_release = false;
    if (opt >= 0) {
        const bool owned =
            pause_options_edge(pressed, g_pause_options_keys[opt], opt);
        if (owned && pressed) return 1;
        options_release = owned && !pressed;
    }
    if (nav >= 0 && pause_navigation_edge(
            pressed, g_pause_navigation_keys[nav],
            nav == 0 ? UR_MODERN_PAUSE_PREVIOUS :
            nav == 1 ? UR_MODERN_PAUSE_NEXT :
                       UR_MODERN_PAUSE_ACTIVATE,
            nav == 2 ? &g_pause_options_keys[2] : nullptr))
        return 1;
    if (options_release && key != SDLK_ESCAPE) return 1;
    if (ur_baldosa_modern_root_pause_options_active() &&
        (key == SDLK_r || key == SDLK_LEFT || key == SDLK_RIGHT))
        return 1;  // no Restart while the Options panel is open
    if (key == SDLK_r) {
        // R is a Modern Restart command only inside an acknowledged host
        // pause. Normal stock racing and menu navigation retain the key.
        if (!g_modern_session ||
            (!ur_modern_session_is_paused(g_modern_session) &&
             !g_keyboard_restart.holding())) return 0;
        const bool used = g_keyboard_restart.on_button(
            pressed, false, g_modern_session, UR_MODERN_SESSION_KEY_RESTART);
        if (used && pressed && std::getenv("UR_BALDOSA_MODERN_INPUT_DIAGNOSTICS"))
            std::fprintf(stderr,
                "UR_BALDOSA_MODERN_INPUT key=restart status=%d paused=%d\n",
                static_cast<int>(g_keyboard_restart.last_result()),
                ur_modern_session_is_paused(g_modern_session));
        return used ? 1 : 0;
    }
    if (key != SDLK_ESCAPE) return 0;
    if (pressed && g_native_live_race && !g_modern_session)
        create_modern_session();
    const bool used = g_keyboard_pause.on_button(
        pressed, g_native_live_race, g_modern_session) || options_release;
    if (used && pressed &&
        g_keyboard_pause.last_result() == UR_MODERN_SESSION_APPLIED)
        reset_native_pause_menu_on_open();
    if (used && pressed && std::getenv("UR_BALDOSA_MODERN_INPUT_DIAGNOSTICS")) {
        std::fprintf(stderr, "UR_BALDOSA_MODERN_INPUT key=escape action=%d paused=%d\n",
                     static_cast<int>(g_keyboard_pause.last_result()),
                     ur_modern_session_is_paused(g_modern_session));
    }
    return used ? 1 : 0;
}

extern "C" int ur_baldosa_product_system_gamepad(
    int player, int button, int pressed) {
    const int root_owned = ur_baldosa_modern_root_gamepad(player, button, pressed);
    if (modal_release_smoke() && player == 0 &&
        (button == kGamepadBtn_DpadRight || button == kGamepadBtn_A)) {
        std::fprintf(stderr,
            "UR_BALDOSA_MODAL_PAD_DISPATCH button=%d pressed=%d root_owned=%d paused=%d options=%d map=%d raw=0x%x\n",
            button, pressed, root_owned, snesrecomp_desktop_product_is_paused(),
            ur_baldosa_modern_root_pause_options_active(),
            FindCmdForGamepadButton(button, 1u << button),
            snesrecomp_desktop_product_pad_bits());
        std::fflush(stderr);
    }
    if (root_owned) return 1;
    // Bounded diagnostic: identify the actual host dispatch seat before
    // the independent P2 recovery and ordinary P1 menu routes.
    if (((lifecycle_smoke_mode() == 5 && g_lps_stage == 4) ||
         (lifecycle_reverse_smoke() && (g_lps_stage == 3 || g_lps_stage == 4))) &&
        button == kGamepadBtn_A) {
        std::fprintf(stderr,
            "UR_QA05_RETURN_CONFIRM_DISPATCH seat=%d pressed=%d p1=%lld p2=%lld paused=%d\n",
            player + 1, pressed, snesrecomp_desktop_product_seat_source(0),
            snesrecomp_desktop_product_seat_source(1),
            snesrecomp_desktop_product_is_paused());
        std::fflush(stderr);
    }
    if (lifecycle_reset_smoke() && g_lps_stage >= 6 && g_lps_stage <= 8 &&
        (button == kGamepadBtn_A || button == kGamepadBtn_Start)) {
        std::fprintf(stderr,
            "UR_QA05_RETURN_RESET_DISPATCH seat=%d button=%s pressed=%d p1=%lld p2=%lld paused=%d\n",
            player + 1, button == kGamepadBtn_A ? "confirm" : "start", pressed,
            snesrecomp_desktop_product_seat_source(0),
            snesrecomp_desktop_product_seat_source(1),
            snesrecomp_desktop_product_is_paused());
        std::fflush(stderr);
    }
    if (lifecycle_scope_smoke() && g_lps_stage == 3 &&
        player == 1 && button == kGamepadBtn_A) {
        std::fprintf(stderr,
            "UR_QA05_RETURN_SCOPE_DISPATCH selected=%d pressed=%d p2=%lld paused=%d\n",
            g_native_pause_menu.selected, pressed,
            snesrecomp_desktop_product_seat_source(1),
            snesrecomp_desktop_product_is_paused());
        std::fflush(stderr);
    }
    // P2's South edge can acknowledge only the visible Resume row after
    // a P2 disconnect pause. It cannot navigate, Restart, Quit, open
    // Options, or intercept P2 Start. Keep the release owned after Resume.
    if (player == 1 && button == kGamepadBtn_A && physical_modern_enabled() &&
        (!smoke_enabled() || g_physical_smoke)) {
        const auto source = snesrecomp_desktop_product_seat_source(1);
        if (g_pause_p2_confirm_held && source != g_pause_p2_confirm_source) {
            g_pause_p2_confirm_held = false;
            g_pause_p2_confirm_source = -1;
        }
        if (g_pause_p2_confirm_held) {
            if (!pressed) {
                g_pause_p2_confirm_held = false;
                g_pause_p2_confirm_source = -1;
            }
            return 1;
        }
        if (pressed && source >= 0 && g_pause_p2_recovery_allowed &&
            g_modern_session && ur_modern_session_is_paused(g_modern_session) &&
            g_pause_panel_logged && !ur_baldosa_modern_root_pause_options_active() &&
            ur_modern_pause_menu_selected(&g_native_pause_menu,
                ur_modern_session_restart_available(g_modern_session)) == UR_MODERN_PAUSE_RESUME) {
            g_pause_p2_confirm_source = source;
            return pause_navigation_edge(pressed, g_pause_p2_confirm_held,
                                         UR_MODERN_PAUSE_ACTIVATE) ? 1 : 0;
        }
        return 0;
    }
    if (!physical_modern_enabled() ||
        (smoke_enabled() && !g_physical_smoke) || player != 0) return 0;
    int nav = -1;
    int opt = -1;       // paused-Options action codes
    int opt_slot = -1;  // its physical latch
    switch (button) {
    case kGamepadBtn_DpadUp: nav = 0; opt = 0; opt_slot = 0; break;
    case kGamepadBtn_DpadDown: nav = 1; opt = 1; opt_slot = 1; break;
    case kGamepadBtn_A: nav = 2; opt = 2; opt_slot = 2; break;
    case kGamepadBtn_B: nav = 3; opt = 3; opt_slot = 3; break;
    case kGamepadBtn_Start: opt = 3; opt_slot = 4; break;
    case kGamepadBtn_DpadLeft: opt = 4; opt_slot = 5; break;
    case kGamepadBtn_DpadRight: opt = 5; opt_slot = 6; break;
    default: break;
    }
    bool options_release = false;
    if (opt >= 0) {
        const bool owned = pause_options_edge(
            pressed, g_pause_options_pad[opt_slot], opt);
        if (owned && pressed) return 1;
        options_release = owned && !pressed;
    }
    if (nav >= 0 && pause_navigation_edge(
            pressed, g_pause_navigation_pad[nav],
            nav == 0 ? UR_MODERN_PAUSE_PREVIOUS :
            nav == 1 ? UR_MODERN_PAUSE_NEXT :
            nav == 2 ? UR_MODERN_PAUSE_ACTIVATE :
                       UR_MODERN_PAUSE_CANCEL,
            nav == 2 ? &g_pause_options_pad[2] : nullptr)) return 1;
    if (options_release && button != kGamepadBtn_Start) return 1;
    if (ur_baldosa_modern_root_pause_options_active() &&
        (button == kGamepadBtn_DpadLeft || button == kGamepadBtn_DpadRight))
        return 1;
    if (button != kGamepadBtn_Start) return 0;
    if (pressed && g_native_live_race && !g_modern_session)
        create_modern_session();
    const bool used = g_p1_gamepad_pause.on_button(
        pressed, g_native_live_race, g_modern_session) || options_release;
    if (used && pressed &&
        g_p1_gamepad_pause.last_result() == UR_MODERN_SESSION_APPLIED)
        reset_native_pause_menu_on_open();
    if (used && pressed && std::getenv("UR_BALDOSA_MODERN_INPUT_DIAGNOSTICS")) {
        std::fprintf(stderr, "UR_BALDOSA_MODERN_INPUT pad=p1_start action=%d paused=%d\n",
                     static_cast<int>(g_p1_gamepad_pause.last_result()),
                     ur_modern_session_is_paused(g_modern_session));
    }
    return used ? 1 : 0;
}

// Test-only RGB witness of the actual frozen host raster, excluding alpha
// and the central pause panel. All four expanded 86px bands are outside
// the 400px panel of the 684x448 frozen renderer.
static std::vector<std::uint32_t> wide_pause_margins(
    const std::uint8_t* pixels, std::size_t pitch) {
    std::vector<std::uint32_t> rgb;
    rgb.reserve(448u * 172u);
    for (int y = 0; y < 448; ++y) {
        const auto* row = pixels + static_cast<std::size_t>(y) * pitch;
        for (int side = 0; side < 2; ++side) {
            const int first = side ? 598 : 0;
            for (int x = first; x < first + 86; ++x) {
                std::uint32_t v{};
                std::memcpy(&v, row + x * 4, 4);
                rgb.push_back(v & 0x00ffffffu);
            }
        }
    }
    return rgb;
}

// Called solely by Baldosa's ORIGINAL frozen-frame renderer after it copies
// the last raster. This operates on host pixels; no guest draw/step or SRAM.
extern "C" int ur_baldosa_product_pause_draw(
    std::uint8_t* pixels, std::size_t pitch, int width, int height) {
    if (ur_baldosa_modern_root_frozen_draw(pixels, pitch, width, height))
        return 1;
    if (!physical_modern_enabled() || !g_modern_session ||
        !ur_modern_session_is_paused(g_modern_session) ||
        !pixels || width <= 0 || height <= 0 ||
        pitch < static_cast<std::size_t>(width) * 4 ||
        pitch % 4 != 0)
        return 0;
    if (ur_baldosa_modern_root_pause_options_active())
        return ur_baldosa_modern_root_pause_options_draw(
            pixels, pitch, width, height);
    const bool wide_qa = g_armed && std::getenv("UR_BALDOSA_QA_WIDE_PAUSE");
    std::vector<std::uint32_t> before;
    if (wide_qa) {
        require(width == 684 && height == 448, "wide_pause_wrong_frozen_geometry");
        before = wide_pause_margins(pixels, pitch);
    }
    const ur::product::ModernRootOverlayPainter paint{
        &snes_ovl_fill_rect, &snes_ovl_stroke_rect, &snes_ovl_draw_text};
    if (!ur::product::render_native_modern_pause_overlay(
            paint, reinterpret_cast<std::uint32_t*>(pixels),
            static_cast<int>(pitch / 4), width, height, g_native_pause_menu,
            ur_modern_session_restart_available(g_modern_session) != 0,
            ur::product::controller_hotplug_notice_text(g_lifecycle_pause.hotplug())))
        return 0;
    if (wide_qa) {
        require(before == wide_pause_margins(pixels, pitch),
                "wide_pause_overlay_changed_world_margins");
        static std::vector<std::uint32_t> first;
        static unsigned paints = 0;
        if (first.empty()) {
            unsigned changes[2][2]{};
            for (int y = 0; y < 448; ++y)
                for (int side = 0; side < 2; ++side)
                    for (int x = 1; x < 86; ++x) {
                        const auto i = static_cast<std::size_t>(y * 172 + side * 86 + x);
                        if (before[i] != before[i - 1])
                            ++changes[y >= 224 ? 1 : 0][side];
                    }
            require(changes[0][0] && changes[0][1] &&
                    changes[1][0] && changes[1][1], "wide_pause_flat_frozen_band");
            first = before;
        }
        require(first == before, "wide_pause_frozen_margins_changed");
        if (++paints == 23)
            std::fprintf(stderr,
                "UR_BALDOSA_WIDE_PAUSE_RGB raster=684x448 paints=23 four_nonflat_bands=1 overlay_unchanged=1 frozen_unchanged=1\n");
    }
    ++g_pause_panel_paints;
    if (!g_pause_panel_logged) {
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PAUSE PANEL_RENDERED=1 pixels=%dx%d "
            "renderer=shared guest_steps=0\n", width, height);
        g_pause_panel_logged = true;
    }
    return 1;
}


// Test-only SDL3 virtual devices, never a synthetic mapped word. Seat 2's
// Start is held through actual Restart + Resume, released, then repressed.
// The actual input filter independently records the incoming and guest words.
#if SNESRECOMP_SDL3
SDL_JoystickID g_qa05_pad_ids[2]{};
SDL_Joystick* g_qa05_pads[2]{};
SDL_Joystick* g_qa05_p2 = nullptr;
unsigned g_qa05_resumed_frames = 0;
unsigned g_qa05_repress_at = 0;
unsigned g_qa05_stock_resume_at = 0;
bool g_qa05_early_go = false;
bool qa05_early_variant() {
    const char* opt = std::getenv("UR_BALDOSA_QA05_EARLY_START");
    return opt && std::strcmp(opt, "1") == 0;
}
unsigned qa05_wram16(unsigned offset) {
    return static_cast<unsigned>(g_ram[offset]) |
           (static_cast<unsigned>(g_ram[offset + 1]) << 8);
}

bool qa05_p2_enabled() {
    const char* opt = std::getenv("UR_BALDOSA_QA05_P2_RESTART_SMOKE");
    return opt && std::strcmp(opt, "1") == 0;
}
void qa05_p2_set(bool down, const char* phase) {
    require(g_qa05_p2 && SDL_SetJoystickVirtualButton(
        g_qa05_p2, SDL_GAMEPAD_BUTTON_START, down), "qa05_virtual_start_failed");
    std::fprintf(stderr, "UR_QA05_P2_PHASE %s\n", phase);
    std::fflush(stderr);
}
void qa05_p2_frame(unsigned frame) {
    if (!qa05_p2_enabled()) return;
    require(g_delayed_restart_enabled && g_physical_smoke,
            "qa05_requires_native_delayed_restart");
    if (frame == g_pause_at_frame - 52u) {
        for (unsigned i = 0; i < 2; ++i) {
            SDL_VirtualJoystickDesc desc;
            SDL_INIT_INTERFACE(&desc);
            desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
            desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
            desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
            desc.name = i ? "UR QA05 pad B" : "UR QA05 pad A";
            g_qa05_pad_ids[i] = SDL_AttachVirtualJoystick(&desc);
            g_qa05_pads[i] = g_qa05_pad_ids[i] ? SDL_OpenJoystick(g_qa05_pad_ids[i]) : nullptr;
            require(g_qa05_pads[i] != nullptr, "qa05_virtual_pad_unavailable");
        }
    }
    if (!g_armed && frame == g_pause_at_frame) {
        const auto p1 = snesrecomp_desktop_product_seat_source(0);
        const auto p2 = snesrecomp_desktop_product_seat_source(1);
        require(p1 != p2 &&
            ((p1 == g_qa05_pad_ids[0] && p2 == g_qa05_pad_ids[1]) ||
             (p1 == g_qa05_pad_ids[1] && p2 == g_qa05_pad_ids[0])),
            "qa05_two_distinct_virtual_seats_not_bound");
        g_qa05_p2 = g_qa05_pads[p2 == g_qa05_pad_ids[0] ? 0 : 1];
        std::fprintf(stderr, "UR_QA05_P2_SEATED p1=%lld p2=%lld\n", p1, p2);
        std::fflush(stderr);
    }
    if (g_frozen_ticks < 24 || !g_armed || !g_qa05_p2) return;
    // Causal control: hold/release exactly as before, but do not inject
    // the second Start edge until the source guest's existing route GO
    // predicate is true. A stalled countdown BEFORE this edge cannot be
    // caused by the re-press. Keep the original route's until/dumps/quit.
    const unsigned elapsed = ++g_qa05_resumed_frames;
    if (elapsed == 4) qa05_p2_set(false, "release");
    if (elapsed == 1 || elapsed == 4 || elapsed == 60 ||
        elapsed == 180 || elapsed == 360 || elapsed == 900) {
        std::fprintf(stderr,
            "UR_QA05_P2_GUEST elapsed=%u frame=%u race=%02x go=%02x state=%02x%02x repress_at=%u\n",
            elapsed, frame, static_cast<unsigned>(g_ram[0x0313]),
            static_cast<unsigned>(g_ram[0x0e1f]),
            static_cast<unsigned>(g_ram[0x0054]),
            static_cast<unsigned>(g_ram[0x0053]), g_qa05_repress_at);
        std::fflush(stderr);
    }
    if (qa05_early_variant()) {
        // Pinned Baldosa decomp/ram.txt; Race_UpdatePauseMenu $83F602,
        // $83F873 checks $0337 (P2 Start). Read-only sound queue witnesses.
        const unsigned cursor = qa05_wram16(0x0ee9);
        if (elapsed <= 40 || elapsed == 60 || elapsed == 180 ||
            elapsed == 360 || elapsed == 900) {
            std::fprintf(stderr,
                "UR_QA05_EARLY_STATE elapsed=%u frame=%u cursor=%04x countdown=%04x go_beep=%04x tick=%04x p2start=%04x nmi=%02x%04x snd_read=%02x snd_write=%02x snd_toggle=%02x snd_xfer=%02x\n",
                elapsed, frame, cursor, qa05_wram16(0x11bb),
                qa05_wram16(0x11c3), qa05_wram16(0x0e1f),
                qa05_wram16(0x0337), static_cast<unsigned>(g_ram[0x55]),
                qa05_wram16(0x53), static_cast<unsigned>(g_ram[0x2000]),
                static_cast<unsigned>(g_ram[0x2002]),
                static_cast<unsigned>(g_ram[0x2004]),
                static_cast<unsigned>(g_ram[0x69]));
            std::fflush(stderr);
        }
        if (elapsed == 8) {
            g_qa05_repress_at = elapsed;
            qa05_p2_set(true, "repress");
        }
        if (elapsed == 12) qa05_p2_set(false, "cleanup");
        // Continue selected and actual decoded Start released: new edge.
        if (elapsed >= 16 && elapsed <= 120 && !g_qa05_stock_resume_at &&
            cursor == 1 && qa05_wram16(0x0337) == 0) {
            g_qa05_stock_resume_at = elapsed;
            qa05_p2_set(true, "stock_resume");
        }
        if (g_qa05_stock_resume_at && elapsed == g_qa05_stock_resume_at + 4)
            qa05_p2_set(false, "stock_resume_release");
        if (elapsed > 12 && !g_qa05_early_go && cursor == 0 &&
            g_ram[0x0e1f] != 0 && qa05_wram16(0x11c3) != 0) {
            g_qa05_early_go = true;
            std::fprintf(stderr, "UR_QA05_EARLY_GO frame=%u stock_resume_at=%u\n",
                         frame, g_qa05_stock_resume_at);
            std::fflush(stderr);
        }
        if (elapsed == 900) require(g_qa05_early_go, "qa05_early_go_stalled");
        return;
    }
    if (elapsed >= 8 && !g_qa05_repress_at && g_ram[0x0e1f] != 0) {
        require(g_ram[0x0313] == 1, "qa05_go_without_live_race");
        g_qa05_repress_at = elapsed;
        std::fprintf(stderr, "UR_QA05_P2_GO_BEFORE_REPRESS frame=%u go=%02x\n",
            frame, static_cast<unsigned>(g_ram[0x0e1f]));
        std::fflush(stderr);
        qa05_p2_set(true, "repress");
    }
    if (g_qa05_repress_at && elapsed == g_qa05_repress_at + 4)
        qa05_p2_set(false, "cleanup");
    if (elapsed == 900)
        require(g_qa05_repress_at != 0, "qa05_go_stalled_before_p2_repress");
}
#endif


extern "C" int ur_baldosa_source_ghost_draw(std::uint8_t* dst, std::size_t pitch,
    const std::uint8_t* field, int width, int height) {
    auto& view = g_source_ghost;
    const auto* choice = source_ghost_mode();
    const int offset = ur::presentation::source_obj_ghost_view_offset(width, height);
    if (!choice || view.selection_mode != choice || !view.cursor || !view.trace || !dst || !field ||
        offset < 0 || pitch < static_cast<std::size_t>(width) * 4 || pitch % 4 ||
        pitch > SIZE_MAX / 224u || ur_baldosa_modern_root_guest_players() != 1u ||
        snesrecomp_desktop_product_is_paused()) return 0;
    const auto frame = view.cursor->race_frame;
    if (!frame) return 0;
    const auto* now = ur::product::completed_run_ghost_trace_sample_at(*view.trace, frame);
    const auto* prev = ur::product::completed_run_ghost_trace_sample_at(*view.trace, frame-1);
    if (!now || !prev || (now->sprite_attr&15u)!=6u ||
        !ur::presentation::source_obj_ghost_pose_supported(
            prev->composition.p1_selector, prev->composition.p1_companion_gate_word)) return 0;
    const auto xy = source_ghost_project(now->world_x, now->world_y);
    if (!xy) return 0;
    const auto& pose = prev->composition;
    const auto cells = ur::presentation::resolve_source_obj_tiles(source_obj_runtime_read, nullptr,
        {pose.p1_primary, pose.p1_companion, pose.p1_selector,
         pose.p1_companion_gate_word != 0});
    if (!cells) return 0;
    const auto pixels = ur::presentation::decode_source_obj(*cells,
        (now->sprite_attr&64u)!=0, (now->sprite_attr&128u)!=0);
    std::array<std::uint16_t,16> rgb{};
    if (!ur_baldosa_source_obj_palette(rgb.data())) return 0;
    ur::presentation::SourceObjPalette palette{};
    const auto expand = [](unsigned v) { return (v << 3) | (v >> 2); };
    for (unsigned i=1;i<16;++i) {
        unsigned v=rgb[i];
        palette[i]=0xff000000u|(expand(v&31u)<<16)|(expand((v>>5)&31u)<<8)|expand((v>>10)&31u);
    }
    // Keep stock camera admission and translate its projection into the
    // prepared Original field, including genuine calibrated side margins.
    const bool drew=ur::presentation::compose_centered_source_obj_ghost(
        dst, pitch, field, width, height, xy->first, xy->second, pixels, palette);
    const auto row_bytes = static_cast<std::size_t>(width) * 4;
    if (drew && frame != view.last_receipt && frame%60u==0u) {
        view.last_receipt=frame;
        unsigned changed=0;
        for(int y=0;y<height;++y) for(int x=0;x<width;++x)
            changed += std::memcmp(dst+std::size_t(y)*pitch+4*x,
                field+std::size_t(y)*row_bytes+4*x,3)!=0;
        std::fprintf(stderr,"UR_BALDOSA_SOURCE_GHOST drawn=1 frame=%llu pose_frame=%llu x=%d y=%d changed=%u palette=",
            static_cast<unsigned long long>(frame),static_cast<unsigned long long>(frame-1),xy->first+offset,xy->second,changed);
        for(unsigned i=1;i<16;++i) std::fprintf(stderr,"%04x",unsigned(rgb[i]));
        std::fprintf(stderr,"\n");
    }
    return drew ? 1 : 0;
}

extern "C" void ur_baldosa_product_after_run_frame(
    const SnesDesktopHostFrameStats* stats) {
    // Existing verified two-seat guest observer remains intact.
    ur_baldosa_guest_snapshot_after_run_frame(stats);
    if (stats) {
        ur_baldosa_modern_root_after_run_frame(stats->frame);
        ur_baldosa_modern_root_replay_observe(stats->frame, stats->resolved_controller_word);
        // Only the native root's source-confirmed stock handoff can arm
        // outcomes. This observes the already executed guest frame and
        // exact cartridge SRAM: no alternate timer, game-rule write or
        // durability claim. The owning Modern record publisher must still
        // provide provenance/inputs and a committed settlement separately.
        const unsigned rooted_players =
            ur_baldosa_modern_root_guest_players();
        const char* execution_mode = std::getenv("UR_EXECUTION_MODE");
        const bool authentic = execution_mode &&
            std::strcmp(execution_mode, "authentic") == 0;
        const bool circuit_owned = (authentic || rooted_players == 1u) &&
            !ur_baldosa_modern_root_practice_active() &&
            ur_baldosa_native_live_rank_save_allowed();
        const auto circuit_course = ur_uniracers_identify_course(
            g_ram + 0x10000u, 0x10000u);
        // Opt-in transition witness: diagnose why the stock-earned row
        // did not reach the observer. No guest writes or raw save dump.
        if (const char* trace = std::getenv("UR_BALDOSA_EARNED_TOUR_TRACE");
            trace && std::strcmp(trace, "1") == 0 &&
            g_sram && g_sram_size == 8192) {
            static std::array<unsigned, 12> previous{};
            static unsigned previous_frame = 0;
            static unsigned emitted = 0;
            const unsigned row = g_ram[0x00d0u];
            const unsigned rider = g_sram[0x0748u];
            unsigned flags = 0;
            unsigned medal = 0xffu;
            if (row < 9u && rider < 16u) {
                for (unsigned i = 0; i < 5; ++i)
                    flags |= unsigned(g_sram[0x1075u + row * 5u + i] != 0) << i;
                medal = g_sram[0x069cu + row * 16u + rider];
            }
            const std::array<unsigned, 12> current{
                unsigned(g_ram[0x009fu]), unsigned(g_ram[0x0313u]),
                circuit_course.valid ? unsigned(circuit_course.course_index) : 0u,
                rooted_players, unsigned(circuit_owned), unsigned(authentic),
                unsigned(ur_baldosa_modern_profile_selected_id() != nullptr),
                unsigned(ur_baldosa_modern_root_replay_only_session()),
                unsigned(g_sram[0x10adu]), row, rider, (medal << 5u) | flags};
            if (emitted < 512u &&
                (!emitted || current != previous || stats->frame != previous_frame + 1u)) {
                ++emitted;
                std::fprintf(stderr,
                    "UR_BALDOSA_EARNED_TOUR_TRACE frame=%u previous_frame=%u menu=%02x active=%u course=%u players=%u owned=%u authentic=%u named=%u replay=%u mode=%u row=%u rider=%u medal=%u flags=%02x\n",
                    stats->frame, previous_frame, current[0], current[1],
                    current[2], current[3], current[4], current[5], current[6],
                    current[7], current[8], current[9], current[10], medal, flags);
                if (emitted == 512u)
                    std::fprintf(stderr, "UR_BALDOSA_EARNED_TOUR_TRACE capped=1\n");
            }
            previous = current;
            previous_frame = stats->frame;
        }
        std::optional<ur::title::TourProgress> completed_tour;
        const auto earned_tour = g_earned_tour_progress.observe(
            !authentic && ur_baldosa_modern_profile_selected_id() != nullptr &&
                ((circuit_owned && rooted_players == 1u &&
                  !ur_baldosa_modern_root_replay_only_session()) ||
                 ur_baldosa_modern_root_next_event_observation()),
            stats->frame, circuit_course.valid ? circuit_course.course_index : 0,
            g_ram, sizeof(g_ram), g_sram,
            g_sram_size > 0 ? static_cast<std::size_t>(g_sram_size) : 0u,
            &completed_tour);
        const bool circuit_rank = g_stock_circuit_rank_observer.observe(
                circuit_owned, stats->frame, g_ram[0x009fu],
                g_ram[0x0313u] == 1u,
                ur_uniracers_read_laps_remaining(g_ram, sizeof(g_ram), 0),
                circuit_course.valid ? circuit_course.course_index : 0,
                g_sram, g_sram_size > 0 ? static_cast<std::size_t>(g_sram_size) : 0u);
        // Do not publish the raw award as an ordinary rank-only checkpoint
        // while the final-event observer is settling the retirement.
        if (g_earned_tour_progress.completion_pending() && circuit_rank)
            g_deferred_tour_circuit_rank = true;
        if (circuit_owned && completed_tour) {
            const int saved = ur_baldosa_modern_profile_checkpoint_live_tour_completion(
                &*completed_tour);
            std::fprintf(stderr,
                "UR_BALDOSA_LIVE_TOUR_COMPLETION status=%s rider=%u tour=%u host_frame=%u\n",
                saved ? "committed" : "refused",
                static_cast<unsigned>(completed_tour->rider_index),
                static_cast<unsigned>(completed_tour->tour_row), stats->frame);
            if (circuit_rank || g_deferred_tour_circuit_rank)
                std::fprintf(stderr,
                    "UR_BALDOSA_LIVE_CIRCUIT_SAVE status=%s host_frame=%u\n",
                    saved ? "committed" : "refused", stats->frame);
            std::fflush(stderr);
            g_deferred_tour_circuit_rank = false;
        } else if (!g_earned_tour_progress.completion_pending()) {
            // An interrupted final result cannot confer completion credit.
            g_deferred_tour_circuit_rank = false;
        }
        if (circuit_owned && earned_tour) {
            const int saved = ur_baldosa_modern_profile_checkpoint_live_tour(
                &*earned_tour);
            std::fprintf(stderr,
                "UR_BALDOSA_LIVE_TOUR_SAVE status=%s rider=%u tour=%u host_frame=%u\n",
                saved ? "committed" : "refused",
                static_cast<unsigned>(earned_tour->rider_index),
                static_cast<unsigned>(earned_tour->tour_row), stats->frame);
            std::fflush(stderr);
            if (circuit_rank) {
                std::fprintf(stderr,
                    "UR_BALDOSA_LIVE_CIRCUIT_SAVE status=%s host_frame=%u\n",
                    saved ? "committed" : "refused", stats->frame);
                std::fflush(stderr);
            }
        }
        if (circuit_rank && !earned_tour && !completed_tour &&
            !g_earned_tour_progress.completion_pending()) {
            const int saved = ur_baldosa_modern_profile_checkpoint_live_circuit();
            std::fprintf(stderr,
                "UR_BALDOSA_LIVE_CIRCUIT_SAVE status=%s host_frame=%u\n",
                saved ? "committed" : "refused", stats->frame);
            std::fflush(stderr);
        }
        const auto terminal = g_native_result_observer.observe(
            rooted_players, g_ram, sizeof(g_ram), g_sram,
            g_sram_size > 0 ? static_cast<std::size_t>(g_sram_size) : 0u,
            stats->frame, stats->resolved_controller_word,
            &ur_baldosa_modern_root_bind_tournament_attempt);
        witness_source_obj_runtime(g_native_result_observer.ghost_frame_cursor());
        source_ghost_observe(g_native_result_observer.ghost_frame_cursor());
        // A temporary Records lease/write failure must not silently lose
        // a legitimate native result. Retry only while the very same
        // observed 1P stock result remains visible and player-owned.
        // No pause-only presentation advances the retry clock.
        const bool had_pending = g_pending_one_player_run.pending();
        // Preserve the original P1 finish digits as retry source evidence.
        // The live shared timer is free-running and cannot be compared.
        const auto p1_line = ur_uniracers_read_line_snapshot(
            g_ram, sizeof(g_ram), 0);
        const int p1_laps = ur_uniracers_read_laps_remaining(
            g_ram, sizeof(g_ram), 0);
        const auto* retry = g_pending_one_player_run.ready_for_retry(
            rooted_players, g_ram[0x0313u] == 0x01u,
            g_ram[0x009fu], stats->frame, &p1_line, p1_laps);
        if (had_pending && !g_pending_one_player_run.pending()) {
            ur_baldosa_modern_root_set_run_save_feedback(0);
            std::fprintf(stderr,
                "UR_BALDOSA_NATIVE_RUN SAVE_ABANDONED=1 "
                "reason=left_result_surface\n");
        }
        if (retry) {
            const int saved =
                ur_baldosa_modern_publish_settled_one_player_run(retry);
            const auto outcome = g_pending_one_player_run.after_retry(
                saved == 1, stats->frame);
            ur_baldosa_modern_root_set_run_save_feedback(
                outcome == ur::product::BaldosaRunRetryOutcome::Saved ? 2u :
                outcome == ur::product::BaldosaRunRetryOutcome::Pending ? 1u : 3u);
            std::fprintf(stderr,
                "UR_BALDOSA_NATIVE_RUN SAVE_RETRY status=%s "
                "host_frame=%u\n",
                outcome == ur::product::BaldosaRunRetryOutcome::Saved
                    ? "saved" :
                outcome == ur::product::BaldosaRunRetryOutcome::Pending
                    ? "pending" : "exhausted",
                stats->frame);
        }
        // A transient two-file match receipt failure may be retried only
        // while exactly the SAME original title 0xF9 result is visible.
        // A source result is never reconstructed from the stored payload:
        // the original SRAM/result observer must still acknowledge it, and
        // the root must still expose both independently confirmed profiles.
        if (g_pending_two_player_match.pending()) {
            ur::product::HostProfileCatalogEntry current_p1{}, current_p2{};
            const bool profiles_still_bound =
                ur_baldosa_modern_root_source_bound_2p_profiles(
                    &current_p1, &current_p2) != 0;
            const auto current_result =
                profiles_still_bound && rooted_players == 2u &&
                g_ram[0x0313u] != 0x01u &&
                g_ram[0x009fu] ==
                    ur::title::kOrdinaryTwoPlayerRaceResultMenu
                    ? ur::title::observe_ordinary_two_player_race_result(
                        true, g_ram, sizeof(g_ram), g_sram,
                        g_sram_size > 0
                            ? static_cast<std::size_t>(g_sram_size) : 0u)
                    : std::nullopt;
            const auto* retry = g_pending_two_player_match.ready_for_retry(
                rooted_players, g_ram[0x0313u] == 0x01u,
                g_ram[0x009fu], stats->frame,
                current_result ? &*current_result : nullptr,
                profiles_still_bound ? &current_p1 : nullptr,
                profiles_still_bound ? &current_p2 : nullptr);
            if (!g_pending_two_player_match.pending()) {
                ur_baldosa_modern_root_abandon_tournament_attempt();
                ur_baldosa_modern_root_set_run_save_feedback(0);
                std::fprintf(stderr,
                    "UR_BALDOSA_NATIVE_MATCH SAVE_ABANDONED=1 "
                    "reason=changed_source_or_profiles\n");
            } else if (retry) {
                std::string committed_path;
                const int saved =
                    ur_baldosa_modern_publish_settled_two_player_match_with_path(
                        &retry->result, &retry->player1, &retry->player2,
                        &committed_path);
                if (saved == 1)
                    ur_baldosa_modern_root_tournament_pair_published(
                        &retry->result.tournament_capture_attempt, &committed_path,
                        retry->result.tournament_capture_refused);
                const auto outcome = g_pending_two_player_match.after_retry(
                    saved == 1, stats->frame);
                if (outcome == ur::product::BaldosaRunRetryOutcome::Exhausted)
                    ur_baldosa_modern_root_abandon_tournament_attempt();
                ur_baldosa_modern_root_set_run_save_feedback(
                    outcome == ur::product::BaldosaRunRetryOutcome::Saved ? 2u :
                    outcome == ur::product::BaldosaRunRetryOutcome::Pending ? 1u : 3u);
                std::fprintf(stderr,
                    "UR_BALDOSA_NATIVE_MATCH SAVE_RETRY status=%s "
                    "host_frame=%llu\n",
                    outcome == ur::product::BaldosaRunRetryOutcome::Saved
                        ? "saved" :
                    outcome == ur::product::BaldosaRunRetryOutcome::Pending
                        ? "pending" : "exhausted",
                    static_cast<unsigned long long>(stats->frame));
            }
        }
        if (terminal) {
            if (terminal->kind ==
                ur::product::BaldosaSettledResultKind::TimedOnePlayerRace) {
                const int published =
                    ur_baldosa_modern_publish_settled_one_player_run(
                        &*terminal);
                if (published == 1) {
                    // Only a completed canonical append means Records saved.
                    ur_baldosa_modern_root_set_run_save_feedback(2);
                } else if (ur_baldosa_modern_profile_records_directory() &&
                           g_pending_one_player_run.defer_failed_publication(
                               *terminal, stats->frame, p1_line, p1_laps)) {
                    ur_baldosa_modern_root_set_run_save_feedback(1);
                    std::fprintf(stderr,
                        "UR_BALDOSA_NATIVE_RUN SAVE_PENDING=1 "
                        "retry_while_result_visible=1\n");
                } else {
                    // Anonymous/invalid selections cannot publish to an
                    // authorized named Records archive. No false 'pending'
                    // promise, and no write into a default shared save.
                    ur_baldosa_modern_root_set_run_save_feedback(3);
                    std::fprintf(stderr,
                        "UR_BALDOSA_NATIVE_RUN NOT_SAVED=1 "
                        "reason=no_retry_authority\n");
                }
                std::fprintf(stderr,
                    "UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-1p "
                    "race_host=%llu result_host=%llu finish_ticks60=%llu "
                    "input_frames=%llu input_runs=%zu published=%d\n",
                    static_cast<unsigned long long>(
                        terminal->first_race_host_frame),
                    static_cast<unsigned long long>(
                        terminal->observed_result_host_frame),
                    static_cast<unsigned long long>(
                        terminal->p1_finish_ticks60),
                    static_cast<unsigned long long>(
                        terminal->captured_input_frames),
                    terminal->mapped_inputs.size(), published);
            } else if (terminal->two_player) {
                const auto& result = *terminal->two_player;
                ur::product::HostProfileCatalogEntry p1{}, p2{};
                int published = 0;
                if (ur_baldosa_modern_root_source_bound_2p_profiles(
                        &p1, &p2)) {
                    // The established native writer rechecks the selector,
                    // both profile states, roster, original rider result and
                    // real guest input trace under its canonical OS leases.
                    std::string committed_path;
                    published = ur_baldosa_modern_publish_settled_two_player_match_with_path(
                        &*terminal, &p1, &p2, &committed_path);
                    if (published == 1)
                        ur_baldosa_modern_root_tournament_pair_published(
                            &terminal->tournament_capture_attempt, &committed_path,
                            terminal->tournament_capture_refused);
                    if (published != 1 &&
                        g_pending_two_player_match.defer_failed_publication(
                            *terminal, p1, p2, stats->frame)) {
                        std::fprintf(stderr,
                            "UR_BALDOSA_NATIVE_MATCH SAVE_PENDING=1 "
                            "retry_while_original_result_visible=1\n");
                    }
                }
                if (published != 1 && !g_pending_two_player_match.pending())
                    ur_baldosa_modern_root_abandon_tournament_attempt();
                // A badge is truthful only after the exact atomic
                // .urrun + .urmatch publisher reports committed success.
                // An unbound or exhausted result shows NOT SAVED, not PB.
                ur_baldosa_modern_root_set_run_save_feedback(
                    published == 1 ? 2u :
                    g_pending_two_player_match.pending() ? 1u : 3u);
                std::fprintf(stderr,
                    "UR_BALDOSA_NATIVE_RESULT observed=1 mode=race-2p "
                    "race_host=%llu result_host=%llu riders=%u,%u "
                    "hundredths=%u,%u winner=%u input_frames=%llu input_runs=%zu published=%d\n",
                    static_cast<unsigned long long>(
                        terminal->first_race_host_frame),
                    static_cast<unsigned long long>(
                        terminal->observed_result_host_frame),
                    static_cast<unsigned>(result.player1_rider),
                    static_cast<unsigned>(result.player2_rider),
                    static_cast<unsigned>(result.player1_hundredths),
                    static_cast<unsigned>(result.player2_hundredths),
                    static_cast<unsigned>(result.outcome),
                    static_cast<unsigned long long>(
                        terminal->captured_input_frames),
                    terminal->mapped_inputs.size(), published);
            }
            std::fflush(stderr);
        }
    }
    // A rollback can rewind the guest's own snes_frame_counter, which the
    // stock framedump uses as its filename. A deterministic replay can
    // overwrite earlier frame_NNN.json files with their identical CRCs.
    // Record a separate APPEND-ONLY host-frame witness, measured after each
    // genuine RtlRunFrame, to distinguish a real rewind from frame filenames.
    const char* host_trace = std::getenv("UR_BALDOSA_RESTART_FRAME_TRACE");
    if (stats && host_trace && std::strcmp(host_trace, "1") == 0 &&
        stats->frame >= 1948 && stats->frame <= 1970) {
        std::uint32_t hash = 2166136261u; // full 128 KiB WRAM, FNV-1a
        for (const std::uint8_t byte : g_ram) {
            hash ^= byte;
            hash *= 16777619u;
        }
        std::fprintf(stderr,
            "UR_BALDOSA_HOST_FRAME_CRC host=%u guest=%d hash=%08x\n",
            stats->frame, snes_frame_counter, static_cast<unsigned>(hash));
        std::fflush(stderr);
    }
    if (stats) {
        g_native_live_race = g_ram[0x0313] == 0x01;
        // Create at the FIRST observed authentic racing frame, not at the
        // first human pause. That gives Restart a real immutable race anchor.
        if (physical_modern_enabled() && g_native_live_race &&
            !g_modern_session) create_modern_session();
        if (g_modern_session)
            ur_modern_session_observe_race_active(
                g_modern_session, g_native_live_race ? 1 : 0);
        apply_host_lifecycle_pause();
        adopt_live_display_change();
        lifecycle_pause_smoke_frame(stats->resolved_controller_word);

        if (smoke_enabled() && g_delayed_restart_enabled &&
            g_native_live_race && !g_native_anchor_captured) {
            require(g_modern_session &&
                        ur_modern_session_restart_available(g_modern_session),
                    "delayed_restart_anchor_unavailable");
            g_native_anchor_captured = true;
            g_native_anchor_frame = stats->frame;
            std::memcpy(g_native_anchor_ram, g_ram, sizeof(g_native_anchor_ram));
        }

        // Explicit test-only, real same-boundary native rollback round trip.
        // It must leave guest WRAM, persistent SRAM and all future 2P frame
        // CRCs unchanged; the user-facing, multi-frame Retry still needs QA.
        if (!g_restart_same_frame_checked && g_native_live_race &&
            std::getenv("UR_BALDOSA_RESTART_SAME_FRAME_SMOKE") &&
            std::strcmp(std::getenv("UR_BALDOSA_RESTART_SAME_FRAME_SMOKE"), "1") == 0) {
            g_restart_same_frame_checked = true;
            require(g_modern_session &&
                    ur_modern_session_restart_available(g_modern_session),
                    "native_restart_anchor_missing");
            std::uint8_t before_ram[0x20000];
            std::memcpy(before_ram, g_ram, sizeof(before_ram));
            require(g_sram != nullptr && g_sram_size > 0,
                    "native_restart_sram_unavailable");
            const std::vector<std::uint8_t> preserved(
                g_sram, g_sram + static_cast<std::size_t>(g_sram_size));
            require(ur_modern_session_restart_race(g_modern_session) ==
                        UR_MODERN_SESSION_APPLIED,
                    "native_rollback_restore_rejected");
            require(std::memcmp(g_ram, before_ram, sizeof(before_ram)) == 0,
                    "native_rollback_wram_changed");
            require(std::memcmp(g_sram, preserved.data(), preserved.size()) == 0,
                    "native_rollback_sram_changed");
            std::fprintf(stderr,
                "UR_BALDOSA_NATIVE_RESTART SAME_FRAME guest=%u sram_equal=1 wram_equal=1\n",
                stats->frame);
            std::fflush(stderr);
        }
    }
    if (!smoke_enabled()) return;
    require(stats != nullptr, "missing_frame_statistics");
#if SNESRECOMP_SDL3
    qa05_p2_frame(stats->frame);
    if (modal_release_smoke()) {
        require(g_physical_smoke && g_pause_options_smoke == 1 &&
                g_pause_at_frame > 16u, "modal_release_needs_practice_options");
        const unsigned frame = stats->frame;
        if (frame == g_pause_at_frame - 16u) {
            require(g_native_live_race, "modal_release_not_live");
            g_modal_release_pad = lifecycle_attach_pad(g_modal_release_id, 0x5510,
                                                       "UR modal release P1");
            require(g_modal_release_pad != nullptr, "modal_release_pad_attach");
        }
        if (frame == g_pause_at_frame - 8u) {
            require(snesrecomp_desktop_product_seat_source(0) == g_modal_release_id &&
                    (snesrecomp_desktop_product_pad_bits() & 0xfffu) == 0u,
                    "modal_release_initial_seat_not_neutral");
            require(SDL_SetJoystickVirtualButton(g_modal_release_pad,
                    SDL_GAMEPAD_BUTTON_DPAD_RIGHT, true), "modal_release_right_down");
        }
        if (frame == g_pause_at_frame - 4u) {
            g_modal_right_bits = snesrecomp_desktop_product_pad_bits() & 0xfffu;
            std::fprintf(stderr,
                "UR_BALDOSA_MODAL_PAD_PRECONDITION right_physical=%d right_map=%d raw=0x%x seat=%lld\n",
                SDL_GetJoystickButton(g_modal_release_pad, SDL_GAMEPAD_BUTTON_DPAD_RIGHT),
                FindCmdForGamepadButton(kGamepadBtn_DpadRight, 1u << kGamepadBtn_DpadRight),
                snesrecomp_desktop_product_pad_bits(),
                snesrecomp_desktop_product_seat_source(0));
            std::fflush(stderr);
            require(g_modal_right_bits != 0u, "modal_release_right_not_mapped");
            require(SDL_SetJoystickVirtualButton(g_modal_release_pad,
                    SDL_GAMEPAD_BUTTON_SOUTH, true), "modal_release_south_down");
        }
        if (frame == g_pause_at_frame) {
            const unsigned bits = snesrecomp_desktop_product_pad_bits() & 0xfffu;
            g_modal_south_bits = bits & ~g_modal_right_bits;
            require((bits & g_modal_right_bits) == g_modal_right_bits &&
                    g_modal_south_bits != 0u &&
                    !snesrecomp_desktop_product_pad_swap_ready(0),
                    "modal_release_guest_face_and_direction_not_held");
        }
    }
#endif

    if (g_resumed && stats->frame == g_guest_frame + 1) {
        require(g_frozen_ticks >= 24, "insufficient_frozen_event_pumps");
        require(snesrecomp_desktop_product_is_paused() == 0,
                "guest_not_resumed_after_event");
        if (g_delayed_restart_enabled)
            require(g_delayed_restart_verified,
                    "delayed_restart_missing_acknowledgement");
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PAUSE RESUMED previous_guest=%u "
            "new_guest=%u frozen_pumps=%u\n",
            g_guest_frame, stats->frame, g_frozen_ticks);
        std::fflush(stderr);
        // Only one synthetic acceptance pause per process; no player data
        // or host controls are modified once the observation is complete.
        g_resumed = false;
        // Keep the real Modern session and immutable race anchor alive for
        // Retry after the smoke; only guest completion/front-end owns retirement.
    }

    // Explicit test frame only. Require the actual source guest's in-race
    // byte, shared with Modern's existing title-state observer, when enabled.
    // A script advancing frames without entering a race cannot pass the gate.
    // For the cold widescreen journey use observed live 2P draw/GO
    // rather than assuming a frame number from another source route.
    const bool wide_qa = std::getenv("UR_BALDOSA_QA_WIDE_PAUSE") != nullptr;
    if (!g_armed && (wide_qa ? ur_baldosa_qa_wide_pause_ready() != 0 :
                               stats->frame == g_pause_at_frame)) {
        const bool live_race = g_ram[0x0313] == 0x01;
        if (g_require_race)
            require(live_race, "expected_live_race_state");
        if (g_delayed_restart_enabled) {
            require(g_physical_smoke, "delayed_restart_needs_sdl_input");
            require(g_native_anchor_captured &&
                        g_native_anchor_frame + 12 < stats->frame,
                    "delayed_restart_insufficient_real_guest_frames");
            require(std::memcmp(
                        g_native_anchor_ram, g_ram, sizeof(g_native_anchor_ram)) != 0,
                    "delayed_restart_guest_has_not_advanced");
            require(g_sram && g_sram_size > 0, "delayed_restart_missing_sram");
            g_paused_persistent_bytes.assign(
                g_sram, g_sram + static_cast<std::size_t>(g_sram_size));
        }
        g_armed = true;
        g_guest_frame = stats->frame;
        std::memcpy(g_frozen_ram, g_ram, sizeof(g_frozen_ram));
        if (g_physical_smoke) {
            require(physical_modern_enabled(), "physical_modern_mode_disabled");
            queue_escape_edge();  // next normal SDL event pump opens pause
        } else {
            create_modern_session();
            require(ur_modern_session_pause(g_modern_session) ==
                        UR_MODERN_SESSION_APPLIED,
                    "modern_pause_was_not_acknowledged");
            require(snesrecomp_desktop_product_is_paused() != 0,
                    "host_not_actually_paused");
        }
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PAUSE ARMED guest=%u live_race=%u modern_session=1 physical_sdl=%u\n",
            g_guest_frame, live_race ? 1U : 0U, g_physical_smoke ? 1U : 0U);
        std::fflush(stderr);
    }
}

extern "C" void ur_baldosa_product_host_tick(void) {
    ur_baldosa_modern_root_host_tick();
    // A frozen guest has no completed-frame callbacks. Keep the hotplug
    // notice model current from the real host event loop while paused.
    // The policy consumes disconnects without issuing another pause.
    if (g_modern_session && ur_modern_session_is_paused(g_modern_session))
        apply_host_lifecycle_pause();
    lifecycle_pause_smoke_tick();
    if (!smoke_enabled() || !g_armed || g_resumed ||
        (g_frozen_ticks >= 24 && !g_pause_quit_smoke)) return;
    require(snesrecomp_desktop_product_is_paused() != 0,
            "host_exited_pause_without_permission");
    if (g_physical_smoke) {
        require(g_modern_session &&
                    ur_modern_session_is_paused(g_modern_session),
                "physical_sdl_did_not_reach_modern_session");
    }
    if (g_delayed_restart_enabled && g_frozen_ticks >= 8) {
        // At the eighth frozen pump the host queued either the original
        // SDL R edge or the separately opted-in default Return menu edge.
        // Both paths must apply the same acknowledged rollback while frozen.
        const bool restart_applied = g_delayed_restart_menu_smoke
            ? (g_delayed_restart_menu_applied && !g_pause_navigation_keys[2] &&
               !g_pause_options_keys[2])
            : (g_keyboard_restart.last_result() == UR_MODERN_SESSION_APPLIED &&
               !g_keyboard_restart.holding());
        require(restart_applied && ur_modern_session_is_paused(g_modern_session),
                "delayed_restart_did_not_reach_modern_native_session");
        require(std::memcmp(
                    g_ram, g_native_anchor_ram, sizeof(g_native_anchor_ram)) == 0,
                "delayed_restart_wram_did_not_rewind_to_race_anchor");
        require(g_sram &&
                    static_cast<std::size_t>(g_sram_size) ==
                        g_paused_persistent_bytes.size() &&
                    std::memcmp(g_sram, g_paused_persistent_bytes.data(),
                                g_paused_persistent_bytes.size()) == 0,
                "delayed_restart_did_not_preserve_persistent_sram");
        if (!g_delayed_restart_verified) {
            g_delayed_restart_verified = true;
            std::fprintf(stderr,
                "UR_BALDOSA_NATIVE_RESTART DELAYED anchor_guest=%u "
                "request_guest=%u paused=1 sram_equal=1 wram_rewound=1\n",
                g_native_anchor_frame, g_guest_frame);
            std::fflush(stderr);
        }
    } else {
        require(std::memcmp(g_ram, g_frozen_ram, sizeof(g_frozen_ram)) == 0,
                "guest_wram_advanced_during_pause");
    }
    ++g_frozen_ticks;
    if (g_physical_smoke && g_pause_quit_smoke) {
        // Native CI requests the actual paused menu destination with SDL
        // keyboard edges: Up wraps Resume -> Quit, Enter commits. The
        // event loop, not this probe, decides when to close the process.
        if (g_frozen_ticks == 2) queue_key_edge(SDLK_UP);
        if (g_frozen_ticks >= 4 && !g_pause_quit_key_queued &&
            (g_pause_quit_conflict_gate.empty() ||
             std::filesystem::is_regular_file(g_pause_quit_conflict_gate))) {
            require(g_native_pause_menu.selected == UR_MODERN_PAUSE_QUIT,
                    "native_quit_not_selected_by_physical_edge");
            g_pause_quit_key_queued = true;
            queue_key_edge(SDLK_RETURN);
        }
        // The Windows driver owns a wall-clock timeout; this generous
        // tick bound guards accidentally unbounded frozen loops without
        // racing a legitimate independent process under turbo playback.
        if (g_frozen_ticks > 500000u && !g_pause_quit_key_queued)
            require(false, "native_quit_conflict_gate_timeout");
    }
    if (g_physical_smoke && g_pause_panel_nav_smoke) {
        // Test-only queued physical SDL key edges: Down then Up must
        // navigate the existing Modern model while the original guest stays
        // frozen. Never feed them into the guest controller word.
        if (g_frozen_ticks == 2) queue_key_edge(SDLK_DOWN);
        if (g_frozen_ticks == 4) {
            require(g_native_pause_menu.selected == UR_MODERN_PAUSE_RESTART,
                    "physical_down_did_not_select_restart");
            queue_key_edge(SDLK_UP);
        }
        if (g_frozen_ticks >= 6 && !g_pause_panel_nav_verified) {
            require(g_native_pause_menu.selected == UR_MODERN_PAUSE_RESUME &&
                    g_pause_panel_paints >= 4,
                    "native_paused_panel_navigation_or_paint_failed");
            g_pause_panel_nav_verified = true;
            std::fprintf(stderr,
                "UR_BALDOSA_NATIVE_PAUSE_MENU NAV=1 down_up=1 "
                "selected=0 guest_steps=0\n");
            std::fflush(stderr);
        }
    }
    if (g_physical_smoke && g_pause_options_smoke) {
#if SNESRECOMP_SDL3
        if (modal_release_smoke()) {
            const unsigned bits = snesrecomp_desktop_product_pad_bits() & 0xfffu;
            if (g_frozen_ticks == 8) {
                require(ur_baldosa_modern_root_pause_options_active() &&
                        bits == (g_modal_right_bits | g_modal_south_bits),
                        "modal_release_options_not_open_or_bits_lost");
                // D-pad release is consumed by paused Options even when its
                // original press belonged to gameplay; the host must clear it.
                require(SDL_SetJoystickVirtualButton(g_modal_release_pad,
                        SDL_GAMEPAD_BUTTON_DPAD_RIGHT, false), "modal_release_right_up");
            }
            if (g_frozen_ticks == 10)
                require(bits == g_modal_south_bits &&
                        !snesrecomp_desktop_product_pad_swap_ready(0),
                        "modal_release_direction_stuck_or_face_cleared");
            if (g_frozen_ticks == 12)
                require(SDL_SetJoystickVirtualButton(g_modal_release_pad,
                        SDL_GAMEPAD_BUTTON_SOUTH, false), "modal_release_south_up");
            if (g_frozen_ticks == 14) {
                require(bits == 0u && snesrecomp_desktop_product_pad_swap_ready(0),
                        "modal_release_face_stuck_or_remap_blocked");
                std::fprintf(stderr, "UR_BALDOSA_MODAL_PAD_RELEASE direction_cleared=1 face_preserved=1 neutral=1 ready=1\n");
            }
        }
#endif
        // Real SDL key edges through the paused menu into the shared native
        // Options panel: Down, Down (Resume -> Restart -> Options), Enter,
        // Down, Down (Display -> VSync -> Volume), Left (volume 100 -> 90),
        // Escape closes the panel (not the pause). The original guest stays
        // frozen throughout (checked every tick above); the standard release
        // at tick 24 then resumes through the ordinary Escape path.
        switch (g_frozen_ticks) {
        case 2: case 4: options_smoke_edge(SDLK_DOWN, kGamepadBtn_DpadDown); break;
        case 6:
            require(g_native_pause_menu.selected == UR_MODERN_PAUSE_OPTIONS,
                    "pause_options_row_not_selected");
            options_smoke_edge(SDLK_RETURN, kGamepadBtn_A);
            break;
        case 8:
            require(ur_baldosa_modern_root_pause_options_active() != 0,
                    "pause_options_did_not_open");
            options_smoke_edge(SDLK_DOWN, kGamepadBtn_DpadDown);
            break;
        case 10: options_smoke_edge(SDLK_DOWN, kGamepadBtn_DpadDown); break;
        case 12: options_smoke_edge(SDLK_LEFT, kGamepadBtn_DpadLeft); break;
        case 13:
            if (g_pause_options_smoke == 2)
                ur_baldosa_native_pause_keyboard_smoke();
            break;
        case 14:
            require(snesrecomp_desktop_product_get_volume() == 90,
                    "pause_options_volume_not_applied");
            options_smoke_edge(SDLK_ESCAPE, kGamepadBtn_B);
            break;
        case 16:
            require(ur_baldosa_modern_root_pause_options_active() == 0 &&
                        ur_modern_session_is_paused(g_modern_session) &&
                        snesrecomp_desktop_product_is_paused() != 0,
                    "pause_options_escape_resumed_or_stayed_open");
            if (!g_pause_options_smoke_verified) {
                g_pause_options_smoke_verified = true;
                std::fprintf(stderr,
                    "UR_BALDOSA_NATIVE_PAUSE_MENU OPTIONS=%d volume=90 "
                    "closed_by_back=1 still_paused=1 guest_steps=0\n",
                    g_pause_options_smoke);
                std::fflush(stderr);
            }
            break;
        default: break;
        }
    }
#if SNESRECOMP_SDL3
    if (qa05_p2_enabled() && g_frozen_ticks == 4)
        qa05_p2_set(true, "held");
#endif
    if (g_delayed_restart_menu_smoke && g_frozen_ticks == 4)
        queue_key_edge(SDLK_DOWN);
    if (g_delayed_restart_enabled && g_frozen_ticks == 8) {
        if (g_delayed_restart_menu_smoke) {
            require(g_native_pause_menu.selected == UR_MODERN_PAUSE_RESTART &&
                        !g_pause_navigation_keys[1],
                    "menu_restart_row_not_selected_or_down_not_released");
            queue_key_edge(SDLK_RETURN);
        } else {
            queue_restart_edge();
        }
    } // SDL processes the edge BEFORE the next host tick
    if (g_frozen_ticks == 24 && !g_pause_quit_smoke) {
        // The host's real frozen compositor must keep the window visibly
        // alive during the entire native-pause interval. Presentations run
        // without a guest frame and without executing draw_ppu_frame().
        const unsigned frozen_presentations =
            snesrecomp_desktop_product_pause_presentations();
        require(frozen_presentations >= 23u,
                "native_pause_did_not_present_frozen_raster");
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PAUSE FROZEN_PRESENT guest=%u present_count=%u "
            "no_guest_steps=1\n", g_guest_frame, frozen_presentations);
        std::fflush(stderr);
        if (g_physical_smoke) {
            // A second physical SDL edge, not a direct lifecycle call, resumes.
            // If the host fails to dispatch it, the guest remains frozen and
            // the existing bounded native route fails closed.
            queue_escape_edge();
        } else {
            require(ur_modern_session_resume(g_modern_session) ==
                        UR_MODERN_SESSION_APPLIED,
                    "modern_resume_was_not_acknowledged");
            require(snesrecomp_desktop_product_is_paused() == 0,
                    "host_still_paused_after_resume");
            ur_modern_session_destroy(g_modern_session);
            g_modern_session = nullptr;
        }
        g_resumed = true;
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PAUSE RELEASED guest=%u frozen_pumps=%u physical_sdl=%u\n",
            g_guest_frame, g_frozen_ticks, g_physical_smoke ? 1U : 0U);
        std::fflush(stderr);
    }
}
