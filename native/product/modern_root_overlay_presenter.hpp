#pragma once

// THE shared five-destination Modern root artwork, extracted from the
// existing product host. Both the original shipping executor and Baldosa
// consume this same renderer. It does not own routes, controllers, profiles,
// persistence, SDL, guest frames or any second frontend state machine.

#include "modern_root_menu.hpp"
#include "modern_stock_menu_palette.hpp"
#include "modern_menu_visual_grammar.hpp"
#include "modern_overlay_composition.hpp"
#include "modern_overlay_text_fit.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>

namespace ur::product {

// Narrow host painter ABI. The existing SNES overlay drawing functions are
// the first consumer. A native Baldosa host can bind the same primitives
// without giving this presenter any execution/presentation authority.
struct ModernRootOverlayPainter {
    void (*fill_rect)(std::uint32_t*, int, int, int, int, int, int,
                      std::uint32_t) = nullptr;
    void (*stroke_rect)(std::uint32_t*, int, int, int, int, int, int,
                        std::uint32_t) = nullptr;
    void (*draw_text)(std::uint32_t*, int, int, int, int, const char*,
                      std::uint32_t, int) = nullptr;

    constexpr bool valid() const noexcept {
        return fill_rect && stroke_rect && draw_text;
    }
};

// One native OPTIONS row as text only. The presenter never learns what a row
// does; the host supplies only controls it genuinely applies.
struct ModernRootOptionRowView {
    std::string_view label{};
    std::string_view value{};
    bool adjustable = false;
};
inline constexpr std::size_t kModernRootOptionRows = 8;

struct ModernRootOverlayView {
    ModernRootMenu menu{};
    bool europe = false;
    std::string_view racer_name = "CREATE A RACER WITH X";
    bool tour_continue_available = false;
    bool quit_confirm = false;
    // Existing Modern host retains all routes by default; a native guest
    // may narrow advertised capabilities without replacing its menu model.
    std::uint8_t available_destinations = 0x1fu;
    bool racer_shortcuts_available = true;
    bool read_only_records_open = false;
    std::string_view records_status{};
    std::string_view records_recent{};
    // Native source-only Records may switch to existing paired 2P history.
    // All older root callers default to the historical 1P RUNS view.
    bool read_only_records_two_player = false;
    bool read_only_records_pages_available = false;
    // Optional product-owned, controller-confirmed 2P profile selection;
    // hosts without this feature retain the exact same default root UI.
    bool two_seat_join_open = false;
    std::string_view join_p1_name{};
    std::string_view join_p2_name{};
    std::string_view join_p1_stock{};
    std::string_view join_p2_stock{};
    bool join_p1_confirmed = false;
    bool join_p2_confirmed = false;
    // Extra optional read-only detail, supplied by native Records only.
    // Older Modern presenters retain their exact two-line layout by default.
    std::string_view records_detail{};
    bool unbound_two_player_warning_open = false;
    // Optional native first-time preset, committed for NEXT guest process.
    bool first_racer_shortcut_available = false;
    bool second_racer_shortcut_available = false;
    bool second_racer_created = false;
    bool first_racer_is_second = false;
    bool first_racer_open = false;
    bool first_racer_created = false;
    bool first_racer_failed = false;
    std::string_view first_racer_preset_name{};
    // Only the pinned native host exposes the existing named-P1 selector.
    // Other Modern host callers leave these false and retain their layout.
    bool existing_profile_switch_available = false;
    bool existing_profile_switch_saved = false;
    bool first_racer_is_switch = false;
    // Native source-qualified Practice shares the existing root artwork.
    // The old host leaves these false; this cannot advertise unavailable
    // stock tours or change another frontend's established controls.
    bool practice_picker_open = false;
    bool practice_launch_pending = false;
    std::string_view practice_course_name{};
    std::string_view practice_tour_name{};
    std::string_view practice_kind_label{};
    // One short player-facing sentence (a refused route, a stale racer...)
    // shown in place of the racer hint until the next player action.
    std::string_view root_notice{};
    bool records_replay_available = false;
    // Courses the original game's own tour menu currently offers this rider.
    // 0 keeps the historical single-course wording for older callers.
    std::uint8_t practice_courses_open = 0;
    // Native OPTIONS (the pinned Baldosa host only). Older callers leave
    // options_open false and keep their exact layout.
    bool options_open = false;
    bool options_controls_help = false;
    bool options_pad_pages_available = false;
    std::string options_pad_page_title;
    std::array<std::string, 6> options_pad_rows{};
    std::string options_pad_notice{};
    std::string_view options_pad_hint{};
    std::size_t options_selected = 0;
    std::size_t options_row_count = 0;
    // Optional viewport metadata: default zero preserves older host layouts.
    std::size_t options_first_row = 0;
    std::size_t options_total_rows = 0;
    std::array<ModernRootOptionRowView, kModernRootOptionRows> options_rows{};
    std::string_view options_status{};
    std::string_view options_notice{};
    // Native-only explicit tournament view. Older hosts retain defaults.
    bool join_tournament_mode = false;
    bool tournament_open = false;
    std::string_view tournament_page{};
    std::array<std::string_view, 8> tournament_rows{};
    std::size_t tournament_row_count = 0;
    int tournament_selected = -1;
    std::string_view tournament_detail{};
    std::string_view tournament_help{};
    // The pinned native route enters stock rider selection, not Continue.
    bool stock_play_route = false;
    bool stock_play_medals_valid = false;
    std::array<unsigned, 3> stock_play_medals{};
    // Native Play owns an explicit modal only when the named profile's
    // continuation has passed the source-bound admission check.
    // 1 Resume, 2 Restart, 3 restart confirmation, 4 pending, 5 refused,
    // 6 Next Event (only when one unqualified slot remains).
    unsigned native_tour_panel = 0;
    bool native_tour_next_event_available = false;
    // Only hosts with genuine VS routing advertise the choice.
    bool multiplayer_vs_available = false;
    bool multiplayer_vs_selected = false;
};

// The shared native OPTIONS modal (root and in-race pause). Origin and scale
// follow the root panel geometry: a 216x137 logical modal at (12, 43).
inline void render_modern_options_modal(
    const ModernRootOverlayPainter& paint,
    std::uint32_t* pixels, int stride, int surface_height,
    int scale, int panel_w, int x, int y,
    const ModernRootOverlayView& view) {
    // This helper is public: future paused-game callers need the same
    // no-partial-render contract as the full root. Its body extends to
    // logical y+180 and logical x+panel_w-12. Validate before callbacks.
    if (!paint.valid() || !pixels || stride <= 0 || surface_height <= 0 ||
        stride > 16384 || surface_height > 16384 ||
        scale < 1 || scale > 4 || panel_w < 176 || panel_w > 512 ||
        x < 0 || y < 0 || x > stride || y > surface_height ||
        panel_w * scale > stride - x ||
        180 * scale > surface_height - y)
        return;
    const auto& palette = kModernStockMenuPalette;
        const int bx = x + 12 * scale, by = y + 43 * scale;
        const int bw = (panel_w - 24) * scale, bh = 137 * scale;
        paint.fill_rect(pixels, stride, surface_height,
                        bx, by, bw, bh, palette.background);
        paint.stroke_rect(pixels, stride, surface_height,
                          bx, by, bw, bh, palette.title_yellow);
        const auto cells = modern_overlay_text_cells(panel_w - 30);
        const auto visible_rows = view.options_row_count < kModernRootOptionRows
            ? view.options_row_count : kModernRootOptionRows;
        const bool scrollable = !view.options_controls_help &&
            visible_rows > 0 && view.options_total_rows > visible_rows &&
            view.options_first_row <= view.options_total_rows - visible_rows &&
            view.options_selected < visible_rows;
        std::string heading = "OPTIONS";
        if (scrollable)
            heading += "  " + std::to_string(view.options_first_row +
                view.options_selected + 1) + "/" + std::to_string(view.options_total_rows);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 8 * scale,
                        view.options_controls_help
                            ? (view.options_pad_page_title.empty()
                                ? "MENU CONTROLS" : view.options_pad_page_title.c_str())
                            : fit_modern_overlay_text(heading, cells).c_str(),
                        palette.title_yellow, scale);
        if (view.options_controls_help && !view.options_pad_page_title.empty()) {
            for (std::size_t i = 0; i < view.options_pad_rows.size(); ++i) {
                if (view.options_pad_rows[i].empty()) continue;
                paint.draw_text(pixels, stride, surface_height,
                                bx + 9 * scale, by + (24 + static_cast<int>(i) * 13) * scale,
                                fit_modern_overlay_text(view.options_pad_rows[i], cells).c_str(),
                                0xFFFFFFFFu, scale);
            }
            if (!view.options_pad_notice.empty())
                paint.draw_text(pixels, stride, surface_height,
                                bx + 9 * scale, by + 102 * scale,
                                fit_modern_overlay_text(view.options_pad_notice, cells).c_str(),
                                palette.title_yellow, scale);
            paint.draw_text(pixels, stride, surface_height,
                            bx + 9 * scale, by + 114 * scale,
                            fit_modern_overlay_text(view.options_pad_hint.empty()
                                ? "L/R PAGE  A/B BACK" : view.options_pad_hint, cells).c_str(),
                            palette.cursor_blue, scale);
        } else if (view.options_controls_help) {
            constexpr const char* kHelp[] = {
                "UP/DOWN  MOVE",
                "A/ENTER  SELECT",
                "B/ESC    BACK",
                "LEFT/RIGHT  CHANGE",
                "X  RACER SETUP",
            };
            const bool has_racer_setup_shortcut =
                view.racer_shortcuts_available ||
                view.first_racer_shortcut_available ||
                view.second_racer_shortcut_available ||
                view.existing_profile_switch_available;
            for (std::size_t i = 0; i < 5; ++i) {
                // On native hosts without a reachable X/F2 racer action,
                // a universal help panel must not advertise an imaginary
                // route. The old host's default true retains its copy.
                if (i == 4 && !has_racer_setup_shortcut) continue;
                paint.draw_text(pixels, stride, surface_height,
                                bx + 9 * scale,
                                by + (26 + static_cast<int>(i) * 14) * scale,
                                fit_modern_overlay_text(kHelp[i], cells).c_str(),
                                0xFFFFFFFFu, scale);
            }
            paint.draw_text(pixels, stride, surface_height,
                            bx + 9 * scale, by + 114 * scale,
                            view.options_pad_pages_available ? "L/R MAPS  A/B BACK" : "A/B BACK",
                            palette.cursor_blue, scale);
        } else {
            const std::size_t rows = view.options_row_count <
                kModernRootOptionRows ? view.options_row_count
                                      : kModernRootOptionRows;
            for (std::size_t i = 0; i < rows; ++i) {
                const bool selected = i == view.options_selected;
                const int row_y = by + (24 + static_cast<int>(i) * (rows > 7 ? 9 : rows > 6 ? 10 : rows > 5 ? 11 : 14)) * scale;
                if (selected)
                    modern_menu_paint_focus_band(
                        paint, pixels, stride, surface_height,
                        bx + 4 * scale, row_y - (rows > 7 ? 1 : 3) * scale,
                        bw - 8 * scale, (rows > 7 ? 9 : rows > 6 ? 9 : rows > 5 ? 10 : 13) * scale, scale);
                const auto& row = view.options_rows[i];
                std::string value(row.value);
                if (row.adjustable && selected) value = "< " + value + " >";
                const auto colour = selected ? palette.title_yellow :
                                               0xFFFFFFFFu;
                if (panel_w >= 320) {
                    // Match native destination's true prepared-wide layout:
                    // a stable label column and independent value column.
                    // Never turn an arbitrary large SDL window into a wide
                    // logical panel; the caller supplies panel_w explicitly.
                    // At the genuine 320px native-wide panel, the old
                    // 183px column left only 12 value cells. Selecting a
                    // ten-character value such as FULLSCREEN adds < > and
                    // silently cropped the final character and right arrow.
                    // Shift the entire column for compact-wide panels so
                    // every row retains stable alignment and full feedback.
                    const int value_column = panel_w < 340 ? 167 : 183;
                    const auto value_cells = modern_overlay_text_cells(
                        panel_w - value_column - 20);
                    paint.draw_text(pixels, stride, surface_height,
                                    bx + 9 * scale, row_y,
                                    fit_modern_overlay_text(
                                        std::string(selected ? ">" : " ") +
                                        std::string(row.label),
                                        modern_overlay_text_cells(
                                            value_column - 12)).c_str(),
                                    colour, scale);
                    // Action rows can legitimately have no value. Do not
                    // issue an empty-glyph draw on the right column.
                    if (!value.empty())
                        paint.draw_text(pixels, stride, surface_height,
                                        bx + value_column * scale, row_y,
                                        fit_modern_overlay_text(
                                            value, value_cells).c_str(),
                                        colour, scale);
                } else {
                    // Preserve the original compact 4:3 string and spacing.
                    std::string label(row.label);
                    // Prefer the established alignment, but recover padding
                    // before clipping a real setting or its change arrows.
                    const auto natural = label.size() + 1;
                    auto padded = natural < 9 ? std::size_t{9} : natural;
                    if (1 + padded + value.size() > cells) padded = natural;
                    label.append(padded - label.size(), ' ');
                    paint.draw_text(pixels, stride, surface_height,
                                    bx + 9 * scale, row_y,
                                    fit_modern_overlay_text(
                                        std::string(selected ? ">" : " ") +
                                        label + value, cells).c_str(),
                                    colour, scale);
                }
            }
            const bool has_status = !view.options_status.empty();
            const bool has_notice = !view.options_notice.empty();
            // The boot/load warning and the latest action result are separate
            // facts. Keep both visible when they coexist: the final row's
            // focus band ends at +90, and the footer starts at +114.
            if (has_notice)
                paint.draw_text(pixels, stride, surface_height,
                                bx + 9 * scale,
                                by + (has_status ? (rows > 6 ? 94 : 91) : 98) * scale,
                                fit_modern_overlay_text(view.options_notice,
                                                        cells).c_str(),
                                kModernMenuCheckerLegibleGrey, scale);
            if (has_status)
                paint.draw_text(pixels, stride, surface_height,
                                bx + 9 * scale,
                                by + (has_notice ? (rows > 6 ? 104 : 102) : 98) * scale,
                                fit_modern_overlay_text(view.options_status,
                                                        cells).c_str(),
                                palette.title_yellow, scale);
            // An action row (for example CONTROLS) opens with Confirm;
            // Left/Right only changes rows the product actually marks
            // adjustable. Match the native destination's contextual hint.
            const bool has_selection = view.options_selected < rows;
            const bool adjustable = has_selection &&
                view.options_rows[view.options_selected].adjustable;
            paint.draw_text(pixels, stride, surface_height,
                            bx + 9 * scale, by + 114 * scale,
                            fit_modern_overlay_text(
                                !has_selection ? "B BACK" : adjustable
                                    ? (scrollable ? "UP/DN L/R CHANGE B BACK"
                                                  : "L/R CHANGE  B BACK")
                                    : (scrollable ? "UP/DN A SELECT B BACK"
                                                  : "A SELECT  B BACK"),
                                cells).c_str(),
                            palette.cursor_blue, scale);
        }
}

inline bool render_modern_root_overlay(
    const ModernRootOverlayPainter& paint,
    std::uint32_t* pixels, int stride, int surface_height,
    int scale, int panel_w, HostOverlayRect rect,
    const ModernRootOverlayView& view,
    const ModernMenuSourcePixels* source_heading = nullptr) {
    // No partial drawing on an invalid layout or absent host primitives.
    // Reject the entire host draw before a pixel is changed if the logical
    // Modern menu does not fit its assigned framebuffer rectangle. The root
    // uses copy down to y+193 and a 204px stock shell, including the 16:9
    // secondary preview. Previously a narrow/short rectangle could pass the
    // outer bounds test and forward out-of-panel writes to painter callbacks.
    if (!paint.valid() || !pixels || stride <= 0 || surface_height <= 0 ||
        stride > 16384 || surface_height > 16384 ||
        scale < 1 || scale > 4 || panel_w < 176 || panel_w > 512 ||
        rect.width <= 0 || rect.height <= 0 ||
        rect.x < 0 || rect.y < 0 || rect.x > stride ||
        rect.y > surface_height || rect.width > stride - rect.x ||
        rect.height > surface_height - rect.y ||
        panel_w * scale > rect.width ||
        204 * scale > rect.height)
        return false;

    const int x = rect.x;
    const int y = rect.y;
    const auto& palette = kModernStockMenuPalette;
    const bool wide = panel_w >= 320;
    const int list_w = wide ? 168 : panel_w - 16;
    modern_menu_paint_checker_backdrop(
        paint, pixels, stride, surface_height,
        x, y, rect.width, rect.height, scale, true);
    paint.fill_rect(pixels, stride, surface_height,
        x, y, rect.width, 27 * scale, palette.header_band);
    paint.stroke_rect(pixels, stride, surface_height,
        x, y, rect.width, rect.height, palette.frame_grey);
    const char* title = view.europe ? "UNIRALLY" : "UNIRACERS";
    // Optional caller-owned, previously verified ORIGINAL BG2 raster.
    // No ROM bytes, PNG decoding, asset I/O or rights decisions live here.
    // The stock image already includes its yellow fill, black outline and
    // source grey shadow, so painting the synthetic host shadow over it would
    // double-ink the heading. The old host fallback remains the default.
    const bool drew_source_heading = source_heading &&
        modern_menu_paint_source_text(
            *source_heading, ModernMenuSourceSheet::Heading,
            pixels, static_cast<std::size_t>(stride) *
                    static_cast<std::size_t>(surface_height),
            stride, surface_height,
            x + 9 * scale, y + 6 * scale, title, scale);
    if (!drew_source_heading)
        modern_menu_paint_shadowed_heading(
            paint, pixels, stride, surface_height,
            x + 9 * scale, y + 6 * scale, title, 2, scale);
    // These exact product-status sentinels are not user-entered names.
    // Native 4:3 SDL evidence showed a clipped first-racer instruction
    // "RESTART TO USE NEW..." losing its final word. Abbreviate only
    // recognized status text when the stock 240-wide budget requires it.
    const auto identity_cells = modern_overlay_text_cells(panel_w);
    const auto too_long = [identity_cells](std::string_view status) noexcept {
        return std::string_view("RACER: ").size() + status.size() >
            identity_cells;
    };
    const std::string_view racer_name =
        view.racer_name == "STOCK RACER - NO PROFILE"
            ? std::string_view("NO PROFILE")
        : view.racer_name == "PROFILE CHANGED - RESTART APP" &&
          too_long(view.racer_name)
            ? std::string_view("CHANGED - RESTART APP")
        : view.racer_name == "RESTART TO USE NEW RACER" &&
          too_long(view.racer_name)
            ? std::string_view("RESTART FOR NEW RACER")
        : view.racer_name == "SECOND RACER SAVED - RESTART" &&
          too_long(view.racer_name)
            ? std::string_view("P2 SAVED - RESTART")
        : view.racer_name == "P1 SWITCH QUEUED - QUIT TO SAVE" &&
          too_long(view.racer_name)
            ? std::string_view("SWITCH: QUIT TO SAVE")
        : view.racer_name;
    std::string identity = std::string("RACER: ") + std::string(racer_name);
    if (identity.size() > identity_cells) {
        // Never silently present a clipped prefix as a complete racer name.
        // Keep the fixed identity label and mark unusually long names.
        if (identity_cells >= 3) {
            identity.resize(identity_cells - 3);
            identity += "...";
        } else {
            identity = fit_modern_overlay_text(identity, identity_cells);
        }
    }
    // The stock BG1 checker is too bright behind secondary-grey racer text.
    // Give the identity a fully opaque stock-grey inset, including at 4x,
    // without changing the checker elsewhere or touching guest/Authentic art.
    // 31..49 stays clear of the first focus band (54..71).
    paint.fill_rect(pixels, stride, surface_height,
        x + 5 * scale, y + 31 * scale,
        (panel_w - 10) * scale, 18 * scale, kModernMenuGreyRamp[4]);
    paint.draw_text(pixels, stride, surface_height,
        x + 8 * scale, y + 36 * scale,
        identity.c_str(), kModernMenuCheckerLegibleGrey, scale);
    constexpr int kRootFirstRow = 57;
    constexpr int kRootRowStride = 21;
    for (std::size_t i = 0; i < kModernRootDestinationCount; ++i) {
        const auto destination = modern_root_destination_from_index(i);
        const bool selected =
            destination == modern_root_menu_selected(view.menu);
        const bool available = (view.available_destinations & (1u << i)) != 0;
        const int row_y = y + (kRootFirstRow +
            static_cast<int>(i) * kRootRowStride) * scale;
        if (selected) {
            modern_menu_paint_focus_band(
                paint, pixels, stride, surface_height,
                x + 5 * scale, row_y - 3 * scale,
                list_w * scale, 17 * scale, scale);
        }
        const std::string label = std::string(selected ? "> " : "  ") +
            modern_root_destination_label(destination);
        paint.draw_text(pixels, stride, surface_height,
            x + 9 * scale, row_y,
            label.c_str(),
            !available ? kModernMenuCheckerLegibleGrey :
            selected ? palette.title_yellow : 0xFFFFFFFFu, scale);
        if (!available)
            paint.draw_text(pixels, stride, surface_height,
                x + (list_w - 43) * scale, row_y,
                "SOON", kModernMenuCheckerLegibleGrey, scale);
    }
    constexpr const char* kDetails[] = {
        "TOUR AND CONTINUE",
        "CHOOSE A COURSE",
        "LOCAL TWO PLAYER",
        "RUNS AND BEST TIMES",
        "DISPLAY AND CONTROLS"
    };
    // The right-side preview at a 320px panel offers just 13 ASCII cells.
    // Intentional two-line copy preserves each route's full meaning. This is
    // a layout vocabulary, not a route or guest-state change.
    constexpr const char* kWideDetails[][2] = {
        {"TOUR AND", "CONTINUE"},
        {"CHOOSE A", "COURSE"},
        {"LOCAL", "TWO PLAYER"},
        {"RUNS AND", "BEST TIMES"},
        {"DISPLAY AND", "CONTROLS"}
    };
    const auto selected_index = modern_root_destination_index(
        modern_root_menu_selected(view.menu));
    if (wide) {
        paint.fill_rect(pixels, stride, surface_height,
            x + 184 * scale, y + 52 * scale,
            (panel_w - 191) * scale, 109 * scale, palette.header_band);
        // The preview already has an active destination from the product
        // menu. Name that destination instead of a generic SELECTED label;
        // all five stock names fit the 13-cell native-wide header budget.
        paint.draw_text(pixels, stride, surface_height,
            x + 193 * scale, y + 64 * scale,
            modern_root_destination_label(
                modern_root_destination_from_index(selected_index)),
            palette.title_yellow, scale);
        const bool preview_available =
            (view.available_destinations & (1u << selected_index)) != 0;
        const char* const* preview = preview_available
            ? kWideDetails[selected_index] : nullptr;
        const auto preview_cells = modern_overlay_text_cells(panel_w - 193);
        // These two words/lines are deliberately short, not truncated
        // source status. Never print an incomplete route as if complete.
        for (int line = 0; line < 2; ++line) {
            const char* copy = preview_available
                ? (selected_index == 0 && view.stock_play_route
                    ? (line == 0 ? "SELECT A" : "TOUR") : preview[line])
                : (line == 0 ? "NOT YET" : "AVAILABLE");
            paint.draw_text(pixels, stride, surface_height,
                x + 193 * scale, y + (85 + 12 * line) * scale,
                fit_modern_overlay_text(copy, preview_cells).c_str(),
                0xFFFFFFFFu, scale);
        }
        if (selected_index == 0 && preview_available && view.stock_play_route &&
            view.stock_play_medals_valid) {
            constexpr const char* labels[] = {"BRONZE ", "SILVER ", "GOLD "};
            for (int i = 0; i < 3; ++i) {
                const auto copy = std::string(labels[i]) +
                    std::to_string(view.stock_play_medals[i]) + "/8";
                paint.draw_text(pixels, stride, surface_height,
                    x + 193 * scale, y + (111 + 12 * i) * scale,
                    fit_modern_overlay_text(copy, preview_cells).c_str(),
                    palette.title_yellow, scale);
            }
        } else if (selected_index == 0 && !view.stock_play_route && view.tour_continue_available) {
            paint.draw_text(pixels, stride, surface_height,
                x + 193 * scale, y + 111 * scale,
                "CONTINUE READY", palette.cursor_blue, scale);
        }
    } else {
        std::string detail = (view.available_destinations & (1u << selected_index))
            ? kDetails[selected_index] : "NOT YET AVAILABLE";
        if (selected_index == 0 && (view.available_destinations & 1u) &&
            view.stock_play_route) {
            detail = "SELECT A TOUR";
            if (view.stock_play_medals_valid) {
                detail = "BRONZE " + std::to_string(view.stock_play_medals[0]) +
                    " SILVER " + std::to_string(view.stock_play_medals[1]) +
                    " GOLD " + std::to_string(view.stock_play_medals[2]);
            }
        }
        paint.draw_text(pixels, stride, surface_height,
            x + 8 * scale, y + 165 * scale,
            fit_modern_overlay_text(
                detail,
                modern_overlay_text_cells(panel_w)).c_str(),
            palette.title_yellow, scale);
    }
    // An inline modal owns the controls: inside it B/ESC means BACK, and each
    // modal prints its own legend. Leaving the root's "B/ESC QUIT" visible
    // below it advertised the opposite of what B does.
    const bool inline_modal_open =
        view.practice_picker_open || view.practice_launch_pending ||
        view.options_open || view.read_only_records_open ||
        view.two_seat_join_open || view.first_racer_open || view.quit_confirm ||
        view.unbound_two_player_warning_open || view.native_tour_panel != 0;
    if (!inline_modal_open)
        paint.draw_text(pixels, stride, surface_height,
            x + 8 * scale, y + 181 * scale,
            fit_modern_overlay_text(
                "A/ENTER SELECT   B/ESC QUIT",
                modern_overlay_text_cells(panel_w)).c_str(),
            0xFFFFFFFFu, scale);
    const std::string racer_hint = std::string(
        !view.root_notice.empty()
            ? view.root_notice
            : view.existing_profile_switch_saved
            ? "RESTART TO USE NEW P1"
            : view.first_racer_created || view.second_racer_created
            ? "RESTART FOR NEW RACER"
            : view.first_racer_shortcut_available
                ? "X CREATE RACER"
                : view.existing_profile_switch_available
                    ? "X SWITCH ACTIVE P1"
                    : view.second_racer_shortcut_available
                    ? "X ADD SECOND RACER"
                    : view.racer_shortcuts_available
                    ? "X/F2 RACERS   F1 HELP"
                    : ""); // No nonexistent button or internal engineering status.
    // Empty means this host has no available setup shortcut. The selected
    // racer's identity is already displayed above, and navigation help is
    // already at y+181; do not paint a fabricated/duplicated footer.
    // A child modal owns navigation. Do not advertise root-only
    // racer shortcuts or pending root notices behind that modal.
    if (!inline_modal_open && !racer_hint.empty())
        paint.draw_text(pixels, stride, surface_height,
            x + 8 * scale, y + 193 * scale,
            fit_modern_overlay_text(racer_hint, modern_overlay_text_cells(panel_w))
                .c_str(),
            !view.root_notice.empty() ? palette.title_yellow
                                      : palette.cursor_blue, scale);
    if (view.native_tour_panel) {
        const int bx = x + 12 * scale, by = y + 43 * scale;
        const int bw = (panel_w - 24) * scale, bh = 137 * scale;
        paint.fill_rect(pixels, stride, surface_height,
                        bx, by, bw, bh, palette.background);
        paint.stroke_rect(pixels, stride, surface_height,
                          bx, by, bw, bh, palette.title_yellow);
        const auto cells = modern_overlay_text_cells(panel_w - 42);
        const auto line = [&](int at, std::string_view value, std::uint32_t ink) {
            paint.draw_text(pixels, stride, surface_height,
                bx + 9 * scale, by + at * scale,
                fit_modern_overlay_text(value, cells).c_str(), ink, scale);
        };
        line(10, "PLAY - UNFINISHED TOUR", palette.title_yellow);
        if (view.native_tour_panel <= 2 || view.native_tour_panel == 6) {
            line(35, "RESUME TOUR", view.native_tour_panel == 1
                ? palette.title_yellow : 0xFFFFFFFFu);
            line(55, "RESTART TOUR", view.native_tour_panel == 2
                ? palette.title_yellow : 0xFFFFFFFFu);
            if (view.native_tour_next_event_available)
                line(75, "NEXT EVENT", view.native_tour_panel == 6
                    ? palette.title_yellow : 0xFFFFFFFFu);
            line(90, "UP/DOWN CHOOSE", 0xFFFFFFFFu);
            line(108, "A/ENTER SELECT B/ESC BACK", 0xFFFFFFFFu);
        } else if (view.native_tour_panel == 3) {
            line(35, "RESTART THIS TOUR?", palette.title_yellow);
            line(55, "CURRENT EVENT FLAGS LOST", 0xFFFFFFFFu);
            line(75, "EARNED MEDALS KEPT", 0xFFFFFFFFu);
            line(108, "A CONFIRM B/ESC BACK", 0xFFFFFFFFu);
        } else if (view.native_tour_panel == 4) {
            line(45, "OPENING ORIGINAL TOUR", palette.title_yellow);
            line(108, "B/ESC CANCEL", 0xFFFFFFFFu);
        } else {
            line(35, "TOUR NOT STARTED", palette.title_yellow);
            line(55, "REOPEN GAME TO RETRY", 0xFFFFFFFFu);
            line(108, "B/ESC QUIT", 0xFFFFFFFFu);
        }
    }
    if (view.practice_picker_open || view.practice_launch_pending) {
        const int bx = x + 12 * scale, by = y + 43 * scale;
        const int bw = (panel_w - 24) * scale, bh = 137 * scale;
        paint.fill_rect(pixels, stride, surface_height,
                        bx, by, bw, bh, palette.background);
        paint.stroke_rect(pixels, stride, surface_height,
                          bx, by, bw, bh, palette.title_yellow);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 10 * scale,
                        "QUICK PRACTICE", palette.title_yellow, scale);
        const auto cells = modern_overlay_text_cells(panel_w - 30);
        const std::string name = fit_modern_overlay_text(
            view.practice_launch_pending ? "STARTING PRACTICE"
                                         : std::string(view.practice_course_name),
            cells);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 37 * scale,
                        name.c_str(), 0xFFFFFFFFu, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 62 * scale,
                        view.practice_launch_pending
                            ? "WAIT FOR GO"
                            : fit_modern_overlay_text(
                                  std::string(view.practice_tour_name) + " - " +
                                      std::string(view.practice_kind_label),
                                  cells).c_str(),
                        kModernMenuCheckerLegibleGrey, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 89 * scale,
                        view.practice_courses_open >= 40
                            ? (std::to_string(view.practice_courses_open) +
                               " COURSES OPEN").c_str()
                            : view.practice_courses_open > 1
                            // Stock unlocks more tours as medals are earned.
                            ? (std::to_string(view.practice_courses_open) +
                               " OPEN - MORE FROM MEDALS").c_str()
                            : "1 VERIFIED COURSE", palette.cursor_blue, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 115 * scale,
                        view.practice_launch_pending
                            ? "B CANCEL"
                            : view.practice_courses_open > 1
                                ? "A START L/R TOUR B BACK"
                                : "A START  B BACK",
                        0xFFFFFFFFu, scale);
    }
    if (view.options_open)
        render_modern_options_modal(paint, pixels, stride, surface_height,
                                    scale, panel_w, x, y, view);
    if (view.quit_confirm) {
        const int qx = x + 12 * scale, qy = y + 65 * scale;
        const int qw = (panel_w - 24) * scale;
        paint.fill_rect(pixels, stride, surface_height,
            qx, qy, qw, 67 * scale, palette.background);
        paint.stroke_rect(pixels, stride, surface_height,
            qx, qy, qw, 67 * scale, palette.title_yellow);
        paint.draw_text(pixels, stride, surface_height,
            qx + 8 * scale, qy + 10 * scale,
            "QUIT TO DESKTOP?", palette.title_yellow, scale);
        paint.draw_text(pixels, stride, surface_height,
            qx + 8 * scale, qy + 37 * scale,
            "A/ENTER YES   B/ESC NO", 0xFFFFFFFFu, scale);
    }
    if (view.read_only_records_open) {
        // One existing Modern root painter, with the archive as a modal
        // read-only child. The established host's non-native UI is unchanged.
        const int bx = x + 12 * scale, by = y + 43 * scale;
        const int bw = (panel_w - 24) * scale, bh = 137 * scale;
        paint.fill_rect(pixels, stride, surface_height,
                        bx, by, bw, bh, palette.background);
        paint.stroke_rect(pixels, stride, surface_height,
                          bx, by, bw, bh, palette.title_yellow);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 9 * scale,
                        view.read_only_records_two_player
                            ? "TWO PLAYER RECORDS" : "STORED RUNS",
                        palette.title_yellow, scale);
        // The 216-logical-pixel modal has a 9-pixel text inset on each
        // side. At 8 logical pixels/glyph, 24 cells fit safely. A previous
        // 22-cell limit silently truncated the last run's hundredths digit.
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 38 * scale,
                        fit_modern_overlay_text(
                            view.records_status, modern_overlay_text_cells(
                                panel_w - 30)).c_str(),
                        0xFFFFFFFFu, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 60 * scale,
                        fit_modern_overlay_text(
                            view.records_recent, modern_overlay_text_cells(
                                panel_w - 30)).c_str(),
                        kModernMenuCheckerLegibleGrey, scale);
        if (!view.records_detail.empty() &&
            view.read_only_records_two_player) {
            paint.draw_text(pixels, stride, surface_height,
                            bx + 9 * scale, by + 82 * scale,
                            fit_modern_overlay_text(
                                view.records_detail,
                                modern_overlay_text_cells(panel_w - 30)).c_str(),
                            0xFFFFFFFFu, scale);
        }
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale,
                        by + (view.read_only_records_two_player &&
                              !view.records_detail.empty() ? 99 : 85) * scale,
                        "REPLAY UNAVAILABLE", palette.cursor_blue, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 114 * scale,
                        !view.read_only_records_pages_available
                            ? "B/ESC BACK  READ ONLY"
                            : view.read_only_records_two_player
                                ? "UP/DOWN 1P  B BACK"
                                : "UP/DOWN 2P  B BACK",
                        0xFFFFFFFFu, scale);
    }
    if (view.two_seat_join_open) {
        // The same shared Modern root painter owns the 2P child modal.
        // Baldosa only supplies catalog-backed names and pad acknowledgments.
        const int bx = x + 12 * scale, by = y + 43 * scale;
        const int bw = (panel_w - 24) * scale, bh = 137 * scale;
        paint.fill_rect(pixels, stride, surface_height,
                        bx, by, bw, bh, palette.background);
        paint.stroke_rect(pixels, stride, surface_height,
                          bx, by, bw, bh, palette.title_yellow);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 9 * scale,
                        "TWO PLAYER PROFILES", palette.title_yellow, scale);
        const auto cells = modern_overlay_text_cells(panel_w - 34);
        const std::string p1 = fit_modern_overlay_text(
            std::string("P1 ") + std::string(view.join_p1_name) +
            (view.join_p1_confirmed ? " READY" : " ACTIVE"), cells);
        const std::string p2 = fit_modern_overlay_text(
            std::string("P2 ") + std::string(view.join_p2_name) +
            (view.join_p2_confirmed ? " READY" : " CHOOSE"), cells);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 37 * scale, p1.c_str(),
                        view.join_p1_confirmed
                            ? palette.title_yellow : 0xFFFFFFFFu, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 63 * scale, p2.c_str(),
                        view.join_p2_confirmed
                            ? palette.title_yellow : 0xFFFFFFFFu, scale);
        const std::string stock = fit_modern_overlay_text(
            std::string("RACE AS: ") + std::string(view.join_p1_stock) +
            " / " + std::string(view.join_p2_stock), cells);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 83 * scale,
                        stock.c_str(), palette.cursor_blue, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 98 * scale,
                        "P1 A READY / B BACK", kModernMenuCheckerLegibleGrey, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 113 * scale,
                        "P2 DPAD+A / B CLEAR", kModernMenuCheckerLegibleGrey, scale);
    }
    if (view.first_racer_open) {
        // Shared Modern painter; Baldosa supplies the existing stock preset,
        // never a speculative rider name or in-process SRAM hot-swap.
        const int bx = x + 12 * scale, by = y + 43 * scale;
        const int bw = (panel_w - 24) * scale, bh = 137 * scale;
        paint.fill_rect(pixels, stride, surface_height,
                        bx, by, bw, bh, palette.background);
        paint.stroke_rect(pixels, stride, surface_height,
                          bx, by, bw, bh, palette.title_yellow);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 10 * scale,
                        view.first_racer_is_switch
                            ? "SWITCH ACTIVE P1"
                            : view.first_racer_is_second
                            ? "SECOND RACER" : "FIRST RACER",
                        palette.title_yellow, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 40 * scale,
                        fit_modern_overlay_text(
                            std::string(view.first_racer_is_switch
                                ? "NEXT P1: " : "PRESET: ") +
                            std::string(view.first_racer_preset_name),
                            modern_overlay_text_cells(panel_w - 33)).c_str(),
                        0xFFFFFFFFu, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 67 * scale,
                        view.first_racer_created
                            ? "SAVED FOR NEXT LAUNCH"
                            : view.first_racer_failed
                                ? "NOT SAVED - CHECK DATA"
                                : view.first_racer_is_switch
                                    ? "UP/DOWN CHOOSE RACER"
                                    : "NEW SEPARATE PROGRESS",
                        kModernMenuCheckerLegibleGrey, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 94 * scale,
                        view.first_racer_created
                            ? "QUIT AND RESTART GAME"
                            : view.first_racer_is_switch
                                ? (view.second_racer_shortcut_available
                                    ? "X ADD RACER" : "RESTART TO SWITCH RACER")
                                : "UP/DOWN CHOOSE PRESET",
                        palette.cursor_blue, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 116 * scale,
                        view.first_racer_created
                            ? "B BACK / QUIT"
                            : view.first_racer_is_switch
                                ? "A SWITCH  B CANCEL"
                                : "A CREATE  B CANCEL",
                        0xFFFFFFFFu, scale);
    }
    if (view.unbound_two_player_warning_open) {
        // An unbound stock session is playable, but not attributable.
        const int bx = x + 12 * scale, by = y + 43 * scale;
        const int bw = (panel_w - 24) * scale, bh = 137 * scale;
        paint.fill_rect(pixels, stride, surface_height,
                        bx, by, bw, bh, palette.background);
        paint.stroke_rect(pixels, stride, surface_height,
                          bx, by, bw, bh, palette.title_yellow);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 12 * scale,
                        "UNRECORDED TWO PLAYER", palette.title_yellow, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 43 * scale,
                        "NEED TWO NAMED RACERS", 0xFFFFFFFFu, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 63 * scale,
                        "2P RESULTS NOT SAVED", kModernMenuCheckerLegibleGrey, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 92 * scale,
                        "PLAY LOCAL 2P ANYWAY?", 0xFFFFFFFFu, scale);
        paint.draw_text(pixels, stride, surface_height,
                        bx + 9 * scale, by + 115 * scale,
                        "P1 A YES  B BACK", palette.cursor_blue, scale);
    }
    return true;
}

}  // namespace ur::product
