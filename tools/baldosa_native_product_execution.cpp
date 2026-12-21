/* Native mapped-human-word seam in the pinned Baldosa SnesDesktopHostGame.
 * No gameplay, profile, SRAM, records or renderer ownership is transferred.
 * The pinned host supplies mapped human words BEFORE scripts/debug are merged. An
 * eventual Modern host must call focus/reset only at authoritative boundaries.
 */
#include "baldosa_execution_backend.hpp"
#include "quick_practice_input_mask.hpp"

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>


namespace {
ur::product::BaldosaGuestInputAuthority g_input;
std::uint16_t g_pending_stock_menu_mask;
unsigned g_host_owned_samples = 0;
unsigned g_qa05_post_restart_samples = 0;
std::uint32_t g_qa05_previous_word = 0;
bool g_qa05_trace_restart = false;
bool g_qa05_trace_return = false;
unsigned g_qa05_return_samples = 0;
std::uint32_t g_qa05_return_previous = 0;
bool g_attract_p1_physical_start_held = false;
bool g_attract_source_demo_observed = false;
// Opt-in J06 observations of actual guest-owned mapped input frames.
unsigned g_j06_samples = 0;
unsigned g_j06_nonzero = 0;
unsigned g_j06_start_only = 0;
unsigned g_j06_south_only = 0;
unsigned g_j06_right_only = 0;
unsigned g_j06_last = 0;
bool g_j06_seen = false;
bool g_j06_boundary_armed = false;
bool g_j06_resume_pending = false;
bool g_j06_guest_pending = false;
unsigned g_j06_last_filter_frame = 0;
unsigned g_j06_last_filter_p2 = 0;
bool g_j06_last_filter_owned = false;
}

extern "C" void ur_baldosa_product_j06_freeze_boundary(unsigned frozen_frame) {
    const char* mode = std::getenv("UR_BALDOSA_MODERN_ROOT_KEY_SMOKE");
    if (!mode || std::strcmp(mode, "39") != 0 ||
        std::getenv("UR_BALDOSA_QA_TOURNAMENT_COLD_VARIANT") ||
        g_j06_boundary_armed) return;
    if (!g_j06_seen) std::abort();
    g_j06_boundary_armed = g_j06_resume_pending = g_j06_guest_pending = true;
    std::fprintf(stderr,
        "UR_BALDOSA_TOURNAMENT_P2_BOUNDARY last_active frame=%u frozen=%u host_owns=%d p2=%04x\n",
        g_j06_last_filter_frame, frozen_frame,
        g_j06_last_filter_owned ? 1 : 0, g_j06_last_filter_p2);
}

extern "C" void ur_baldosa_product_j06_input_snapshot(unsigned* samples,
    unsigned* nonzero, unsigned* start_only, unsigned* south_only,
    unsigned* right_only, unsigned* last) {
    *samples = g_j06_samples;
    *nonzero = g_j06_nonzero;
    *start_only = g_j06_start_only;
    *south_only = g_j06_south_only;
    *right_only = g_j06_right_only;
    *last = g_j06_last;
}

// Only our existing host-owned stock-route may submit a discrete P1 input
// edge. The source-owned human filter remains first, before any script/debug
// words; no direct WRAM/ROM writes or synthetic result authority.
extern "C" int ur_baldosa_product_queue_stock_menu_input(std::uint16_t mask) {
    if (!g_input.host_owns_input() || g_pending_stock_menu_mask ||
        !ur::product::quick_practice_runner_mask_is_discrete_menu_input(mask))
        return 0;
    g_pending_stock_menu_mask = mask;
    return 1;
}

// The owning original-game observer reports read-only source race state once
// per guest frame; no foreign guest symbol is linked by this standalone
// input bridge, and missing/stale observation starts from a safe false.
extern "C" void ur_baldosa_product_attract_source_demo_observed(int active) {
    g_attract_source_demo_observed = active != 0;
    if (!g_attract_source_demo_observed)
        g_attract_p1_physical_start_held = false;
}

// Called ONLY from the native P1 Start down/up callback. It is intentionally
// distinct from the scripted discrete stock-menu input API: no A/keyboard/P2
// wake may masquerade as Start. The down state follows actual held duration.
extern "C" void ur_baldosa_product_attract_p1_start_event(int pressed) {
    if (!pressed) {
        g_attract_p1_physical_start_held = false;
    } else if (g_input.host_owns_input() && g_attract_source_demo_observed) {
        g_attract_p1_physical_start_held = true;
    }
}

extern "C" void ur_baldosa_product_cancel_stock_menu_input(void) {
    g_pending_stock_menu_mask = 0;
}

extern "C" std::uint32_t ur_baldosa_product_filter_human_frame_inputs(
    std::uint32_t word, unsigned frame) {
    const bool host_owned = g_input.host_owns_input();
    const std::uint32_t queued = g_pending_stock_menu_mask;
    const std::uint32_t filtered = g_input.filter(word);
    // One frame, exact original runner button bit; never leak a held menu A
    // into the first playable frame after the route releases host focus.
    // SNES 12-bit Start is 0x0008, not 0x0100 (stock-menu Accept).
    // The real P1 physical/SDL Start edge can reach the ORIGINAL running demo,
    // but never its menu, another player's word or any non-host-owned state.
    // No fixed-length synthetic press, no RAM/menu rewrites and no bypass
    // of the existing physical release latch on subsequent focus handoff.
    const std::uint32_t live_demo_start =
        host_owned && g_attract_p1_physical_start_held &&
        g_attract_source_demo_observed ? 0x0008u : 0u;
    const std::uint32_t accepted =
        filtered | static_cast<std::uint32_t>(g_pending_stock_menu_mask) |
        live_demo_start;
    g_pending_stock_menu_mask = 0;
    // J06 diagnostic: distinguish an actual held P2 bit reaching the
    // source from a misinterpreted WRAM witness. Initial tournament only;
    // bounded, read-only and separate from the strict acceptance markers.
    const char* tournament_mode = std::getenv("UR_BALDOSA_MODERN_ROOT_KEY_SMOKE");
    if (tournament_mode && std::strcmp(tournament_mode, "39") == 0 &&
        !std::getenv("UR_BALDOSA_QA_TOURNAMENT_COLD_VARIANT")) {
        static unsigned samples = 0;
        static bool previous_owned = true;
        static std::uint32_t previous_in = 0xffffffffu;
        static std::uint32_t previous_out = 0xffffffffu;
        const auto p2_in = (word >> 12) & 0x0fffu;
        const auto p2_out = (accepted >> 12) & 0x0fffu;
        g_j06_seen = true;
        g_j06_last_filter_frame = frame;
        g_j06_last_filter_p2 = p2_out;
        g_j06_last_filter_owned = host_owned;
        if (g_j06_resume_pending) {
            g_j06_resume_pending = false;
            std::fprintf(stderr,
                "UR_BALDOSA_TOURNAMENT_P2_BOUNDARY first_resumed frame=%u host_owns=%d p2=%04x\n",
                frame, host_owned ? 1 : 0, static_cast<unsigned>(p2_out));
        }
        if (!host_owned && g_j06_guest_pending) {
            g_j06_guest_pending = false;
            std::fprintf(stderr,
                "UR_BALDOSA_TOURNAMENT_P2_BOUNDARY first_guest_owned frame=%u p2=%04x\n",
                frame, static_cast<unsigned>(p2_out));
        }
        if (!host_owned) {
            ++g_j06_samples;
            g_j06_nonzero += p2_out != 0u;
            g_j06_start_only += p2_out == 0x008u;
            // SDL South maps to SNES B, observed on native Win32 in #3488.
            g_j06_south_only += p2_out == 0x001u;
            g_j06_right_only += p2_out == 0x080u;
            g_j06_last = p2_out;
        }
        if (samples < 80u && (host_owned != previous_owned ||
                p2_in != previous_in || p2_out != previous_out)) {
            ++samples;
            std::fprintf(stderr,
                "UR_BALDOSA_TOURNAMENT_P2_FILTER frame=%u host_owns=%d incoming=%03x filtered=%03x accepted=%03x\n",
                frame, host_owned ? 1 : 0, static_cast<unsigned>(p2_in),
                static_cast<unsigned>((filtered >> 12) & 0x0fffu),
                static_cast<unsigned>(p2_out));
            std::fflush(stderr);
            previous_owned = host_owned;
            previous_in = p2_in;
            previous_out = p2_out;
        }
    }
    // Bounded read-only witness at the actual mapped-human filter, BEFORE
    // scripted/debug inputs merge. No synthetic button word or guest write.
    if (g_qa05_trace_restart && !host_owned && g_qa05_post_restart_samples < 64u &&
        (g_qa05_post_restart_samples < 32u || word != g_qa05_previous_word)) {
        std::fprintf(stderr,
            "UR_QA05_P2_FILTER sample=%u frame=%u incoming=%08x filtered=%08x guest=%08x host_owns=0\n",
            ++g_qa05_post_restart_samples, frame, static_cast<unsigned>(word),
            static_cast<unsigned>(filtered), static_cast<unsigned>(accepted));
        g_qa05_previous_word = word;
        std::fflush(stderr);
    }
    if (g_qa05_trace_return && !host_owned && g_qa05_return_samples < 64u &&
        (g_qa05_return_samples < 24u || word != g_qa05_return_previous)) {
        std::fprintf(stderr,
            "UR_QA05_RETURN_FILTER sample=%u frame=%u incoming=%08x filtered=%08x guest=%08x\n",
            ++g_qa05_return_samples, frame, static_cast<unsigned>(word),
            static_cast<unsigned>(filtered), static_cast<unsigned>(accepted));
        g_qa05_return_previous = word;
        std::fflush(stderr);
    }
    // Opt-in real mapped-human-word witness. Modern-owned physical buttons
    // must be masked while presence bits survive. Count actual filter calls.
    if (host_owned) {
        ++g_host_owned_samples;
        if (std::getenv("UR_BALDOSA_PRODUCT_INPUT_ISOLATION_DIAGNOSTICS") &&
            (g_host_owned_samples % 180u == 0u ||
             // After the 900-frame idle, sample bounded live navigation
             // even when Modern consumes every SDL button before this seam.
             (g_host_owned_samples > 900u &&
              g_host_owned_samples <= 1080u &&
              g_host_owned_samples % 30u == 0u) ||
             (word & 0x00ffffffu) != 0u ||
             // Read-only actual mapped-human-word sample around the
             // stock-attract seat-2 SDL B edge, never a guest write.
             (frame >= 1642u && frame <= 1646u &&
              std::getenv("UR_BALDOSA_MODERN_TITLE_ATTRACT_PROBE")))) {
            std::fprintf(stderr,
                "UR_BALDOSA_PRODUCT_INPUT_ISOLATION sample=%u frame=%u "
                "incoming=%08x guest=%08x queued=%04x host_owns=1\n",
                g_host_owned_samples, frame, static_cast<unsigned>(word),
                static_cast<unsigned>(accepted), static_cast<unsigned>(queued));
        }
    }
    if (std::getenv("UR_BALDOSA_PRODUCT_INPUT_DIAGNOSTICS") &&
        (frame == 0 || frame == 119 || frame == 479)) {
        std::fprintf(stderr,
            "UR_BALDOSA_PRODUCT_INPUT frame=%u incoming=%08x guest=%08x "
            "host_owns=%d\n", frame, static_cast<unsigned>(word),
            static_cast<unsigned>(accepted), g_input.host_owns_input() ? 1 : 0);
    }
    return accepted;
}

// Called only by a future Modern host's modal/focus owner. This function
// does not pause emulation. Pausing requires the framework's genuine host
// execution hold before returning success from the product lifecycle hook.
extern "C" void ur_baldosa_product_set_host_focus(int owned) {
    const char* lifecycle = std::getenv("UR_BALDOSA_LIFECYCLE_PAUSE_SMOKE");
    if (!owned && g_input.host_owns_input() && lifecycle &&
        (std::strcmp(lifecycle, "return") == 0 ||
         std::strcmp(lifecycle, "return-pad") == 0 ||
         std::strcmp(lifecycle, "return-p2-pad") == 0)) {
        g_qa05_trace_return = true;
        g_qa05_return_samples = 0;
        g_qa05_return_previous = 0;
    }
    if (!owned) {
        g_pending_stock_menu_mask = 0;
        g_attract_p1_physical_start_held = false;
        g_attract_source_demo_observed = false;
    }
    if (owned && !g_input.host_owns_input()) g_host_owned_samples = 0;
    g_input.host_focus(owned != 0);
}

extern "C" void ur_baldosa_product_guest_restarted(void) {
    // A Modern Restart is legal while the acknowledged native guest is
    // paused. Reset physical latches, but keep host input ownership through
    // that transaction; dropping focus here can leak held Start on resume.
    const bool was_host_owned = g_input.host_owns_input();
    if (was_host_owned && std::getenv("UR_BALDOSA_QA05_P2_RESTART_SMOKE")) {
        g_qa05_trace_restart = true;
        g_qa05_post_restart_samples = 0;
        g_qa05_previous_word = 0;
        std::fprintf(stderr, "UR_QA05_P2_RESTART host_owns=1\n");
        std::fflush(stderr);
    }
    g_input.reset();
    g_pending_stock_menu_mask = 0;
    g_attract_p1_physical_start_held = false;
    g_attract_source_demo_observed = false;
    if (was_host_owned) g_input.host_focus(true);
}
