#include "baldosa_native_options.hpp"
#include "baldosa_face_button_swap.hpp"
#include "baldosa_keyboard_binding_edit.hpp"

#include <algorithm>

#include <cassert>
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>

namespace fs = std::filesystem;
using namespace ur::product;

namespace {

struct FakeHost {
    int fullscreen = 0;
    int vsync = 1;
    int volume = 100;
    int display_applies = 0;
    int volume_applies = 0;
    bool refuse_display = false;
    bool refuse_display_after_first_success = false;
    bool refuse_volume = false;
    bool refuse_volume_after_first_success = false;
};

bool fake_get_display(void* ctx, int* fullscreen, int* vsync) {
    auto* host = static_cast<FakeHost*>(ctx);
    *fullscreen = host->fullscreen;
    *vsync = host->vsync;
    return true;
}
bool fake_apply_display(void* ctx, int fullscreen, int vsync) {
    auto* host = static_cast<FakeHost*>(ctx);
    if (host->refuse_display ||
        (host->refuse_display_after_first_success &&
         host->display_applies >= 1)) return false;
    ++host->display_applies;
    host->fullscreen = fullscreen;
    host->vsync = vsync;
    return true;
}
int fake_get_volume(void* ctx) { return static_cast<FakeHost*>(ctx)->volume; }
int fake_set_volume(void* ctx, int percent) {
    auto* host = static_cast<FakeHost*>(ctx);
    if (host->refuse_volume || percent < 0 || percent > 100 ||
        (host->refuse_volume_after_first_success && host->volume_applies >= 1))
        return -1;
    ++host->volume_applies;
    host->volume = percent;
    return percent;
}

BaldosaOptionsHost make_host(FakeHost& fake) {
    BaldosaOptionsHost host;
    host.ctx = &fake;
    host.get_display = &fake_get_display;
    host.apply_display = &fake_apply_display;
    host.get_volume = &fake_get_volume;
    host.set_volume = &fake_set_volume;
    return host;
}

std::string slurp(const fs::path& path) {
    std::ifstream in(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), {}};
}

}  // namespace

int main() {
    const auto stamp = std::chrono::steady_clock::now()
                           .time_since_epoch().count();
    const fs::path root = fs::temp_directory_path() /
        ("ur-native-options-" + std::to_string(stamp));
    assert(fs::create_directory(root));
    const std::string path = baldosa_options_path(root).string();

    // The selected physical source remains visible across all inspection
    // groups, with its current command (including after a move to L3).
    {
        constexpr const char* names[] = {
            "SOUTH", "EAST", "WEST", "NORTH", "BACK", "GUIDE", "START",
            "L3", "R3", "L1", "R1", "D-UP", "D-DOWN", "D-LEFT", "D-RIGHT", "L2", "R2"};
        auto command = [](int button) { return button == 7 ? "SELECT" : "NONE"; };
        const auto first = baldosa_pad_selected_rows(names, 0, command);
        assert(first[0] == "> SOUTH: NONE" && first[5] == "  GUIDE: NONE");
        const auto moved = baldosa_pad_selected_rows(names, 7, command);
        assert(moved[0] == "  START: NONE" && moved[1] == "> L3: SELECT");
        const auto last = baldosa_pad_selected_rows(names, 16, command);
        assert(last[4] == "> R2: NONE" && last[5].empty());
        assert(baldosa_pad_selected_rows(names, -1, command)[0].empty());
    }

    // Preserve other seat, comments, unrelated sections and CRLF exactly.
    {
        const std::string p1 = "Controls = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,A, B,Y,X,L1,R1\r\n";
        const std::string p2 = "ControlsP2 = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,B,X,A,Y,L1,R1\r\n";
        const std::string prefix = "; comment\r\n[Sound]\r\nVolume = 17\r\n[GamepadMap]\r\n";
        const std::string suffix = "[Unrelated]\r\nControls = unchanged\r\n";
        const auto source = prefix + p1 + p2 + suffix;
        const auto one = baldosa_swap_face_buttons_ini(source, 0, 6, 7);
        const auto two = baldosa_swap_face_buttons_ini(source, 1, 8, 6);
        assert(one && *one == prefix +
            "Controls = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,B, A,Y,X,L1,R1\r\n" + p2 + suffix);
        assert(two && *two == prefix + p1 +
            "ControlsP2 = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,A,X,B,Y,L1,R1\r\n" + suffix);
        assert(baldosa_swap_face_buttons_ini(*one, 0, 7, 6) == source);
        // Different token lengths, both source orders and both seats.
        const auto direction = baldosa_swap_face_buttons_ini(source, 0, 6, 0, 0, 11);
        assert(direction && *direction == prefix +
            "Controls = A,DpadDown,DpadLeft,DpadRight,Back,Start,DpadUp, B,Y,X,L1,R1\r\n" + p2 + suffix);
        assert(baldosa_swap_face_buttons_ini(*direction, 0, 0, 6, 0, 11) == source);
        const auto shoulders = baldosa_swap_face_buttons_ini(source, 1, 10, 11, 9, 10);
        assert(shoulders && *shoulders == prefix + p1 +
            "ControlsP2 = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,B,X,A,Y,R1,L1\r\n" + suffix);
        const auto moved = baldosa_swap_face_buttons_ini(source, 0, 6, -1, 0, 7);
        assert(moved && *moved == prefix +
            "Controls = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,L3, B,Y,X,L1,R1\r\n" + p2 + suffix);
        assert(baldosa_swap_face_buttons_ini(*moved, 0, 6, -1, 7, 0) == source);
        assert(!baldosa_swap_face_buttons_ini(source, 0, 6, -1, 0, 1));
        assert(!baldosa_swap_face_buttons_ini(source, 0, 6, 0, 0, 16));
        assert(!baldosa_swap_face_buttons_ini(source, 0, 6, 0, 0, 0));
        const std::string defaults =
            "Controls =   DpadUp, DpadDown, DpadLeft, DpadRight, Back, Start, B, A, Y, X, Lb, Rb\n";
        assert(baldosa_swap_face_buttons_ini("[GamepadMap]\n" + defaults, 0, 7, 6) ==
            "[GamepadMap]\nControls =   DpadUp, DpadDown, DpadLeft, DpadRight, Back, Start, A, B, Y, X, Lb, Rb\n");
        assert(!baldosa_swap_face_buttons_ini("[GamepadMap]\nControls = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,A,B,Y,X,Lb,L1\n", 0, 6, 7));
        assert(!baldosa_swap_face_buttons_ini(source, 0, 7, 6));
        assert(!baldosa_swap_face_buttons_ini(source, 2, 6, 7));
        assert(!baldosa_swap_face_buttons_ini(prefix + p2, 0, 6, 7));
        assert(!baldosa_swap_face_buttons_ini(prefix + p1 + p1, 0, 6, 7));
        assert(!baldosa_swap_face_buttons_ini(prefix + p1 + "[GamepadMap]\r\n" + p2, 0, 6, 7));
        assert(!baldosa_swap_face_buttons_ini(prefix + p1 + "Save = Back+A\r\n", 0, 6, 7));
        assert(!baldosa_swap_face_buttons_ini(prefix +
            "Controls = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,A,A,Y,X,L1,R1\r\n", 0, 6, 7));
        assert(!baldosa_swap_face_buttons_ini(prefix +
            "Controls = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,A,B,Y,X,L1\r\n", 0, 6, 7));
    }

    // Real staged config publication with injected framework readback.
    // This tests disk and rollback boundaries, not native controller input.
    {
        using Result = BaldosaPadSwapResult;
        const auto ini = root / "pad-config.ini";
        const auto local = root / "config.local.ini";
        const std::string original =
            "[GamepadMap]\nControls = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,A,B,Y,X,L1,R1\n"
            "ControlsP2 = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,B,X,A,Y,L1,R1\n";
        const auto changed = baldosa_swap_face_buttons_ini(original, 0, 6, 7);
        assert(changed);
        const std::array<int, 8> before{106,107,109,108,208,206,207,209};
        auto live = before;
        auto wanted = before;
        std::swap(wanted[0], wanted[1]);
        auto write = [&](const std::string& bytes) {
            std::ofstream out(ini, std::ios::binary | std::ios::trunc);
            out << bytes;
            assert(out.good());
        };
        auto snapshot = [&] { return live; };
        int reloads = 0;
        auto normal_reload = [&] {
            ++reloads;
            live = slurp(ini) == *changed ? wanted : before;
        };
        write(original);
        assert(baldosa_publish_face_button_swap<4>(
            ini, local, 0, 100, before, snapshot, normal_reload) == Result::Saved);
        assert(slurp(ini) == *changed && live == wanted && reloads == 1);
        assert(baldosa_publish_face_button_swap<4>(
            ini, local, 0, 100, wanted, snapshot, normal_reload) == Result::Saved);
        assert(slurp(ini) == original && live == before && reloads == 2);
        // Stale confirmed map is refused before writing or reloading.
        assert(baldosa_publish_face_button_swap<4>(
            ini, local, 0, 100, wanted, snapshot, normal_reload) == Result::ChangedElsewhere);
        assert(slurp(ini) == original && reloads == 2);
        // A local override is excluded even if unrelated to the selected seat.
        { std::ofstream f(local); f << "[Sound]\nVolume = 10\n"; }
        assert(baldosa_publish_face_button_swap<4>(
            ini, local, 0, 100, before, snapshot, normal_reload) == Result::Unsupported);
        assert(slurp(ini) == original && reloads == 2);
        assert(fs::remove(local));
        // A parser which fails to apply the new bindings is rolled back.
        auto no_reload = [&] { ++reloads; };
        assert(baldosa_publish_face_button_swap<4>(
            ini, local, 0, 100, before, snapshot, no_reload) == Result::ReloadFailedRestored);
        assert(slurp(ini) == original && live == before && reloads == 4);
        // A newer external edit must not be overwritten by rollback.
        const std::string foreign = original + "; external edit\n";
        auto foreign_reload = [&] { ++reloads; write(foreign); };
        assert(baldosa_publish_face_button_swap<4>(
            ini, local, 0, 100, before, snapshot, foreign_reload) == Result::Uncertain);
        assert(slurp(ini) == foreign && reloads == 5);
    }

    // Vacant assignment uses the same all-seat reload/readback contract.
    {
        using Result = BaldosaPadSwapResult;
        const auto ini = root / "pad-move.ini";
        const auto local = root / "config.local.ini";
        const std::string original =
            "[GamepadMap]\nControls = DpadUp,DpadDown,DpadLeft,DpadRight,Back,Start,A,B,Y,X,L1,R1\n";
        { std::ofstream out(ini, std::ios::binary); out << original; }
        const auto changed = baldosa_swap_face_buttons_ini(original, 0, 6, -1, 0, 7);
        assert(changed);
        std::array<int, 34> live{};
        live[0] = 106;
        const auto before = live;
        auto wanted = before;
        std::swap(wanted[0], wanted[7]);
        auto snapshot = [&] { return live; };
        auto reload = [&] { live = slurp(ini) == *changed ? wanted : before; };
        assert(baldosa_publish_face_button_swap<17>(
            ini, local, 0, 100, before, snapshot, reload, 0, 7) == Result::Unsupported);
        assert(baldosa_publish_face_button_swap<17>(
            ini, local, 0, 100, before, snapshot, reload, 0, 7, 0) == Result::Saved);
        assert(slurp(ini) == *changed && live == wanted);
        assert(baldosa_publish_face_button_swap<17>(
            ini, local, 0, 100, wanted, snapshot, reload, 7, 0, 0) == Result::Saved);
        assert(slurp(ini) == original && live == before);
    }

    // No file: the framework's own configuration stays authoritative and the
    // host is never forced to defaults. Nothing is written by merely booting
    // or opening the panel.
    {
        FakeHost fake;
        fake.fullscreen = 1;  // e.g. config.ini Fullscreen = 1
        fake.vsync = 2;
        fake.volume = 40;
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, make_host(fake));
        assert(model.load == BaldosaOptionsLoad::Missing);
        assert(fake.display_applies == 0 && fake.volume_applies == 0);
        assert(model.display == HostDisplayMode::BorderlessFullscreen);
        assert(model.vsync == HostVSyncMode::Adaptive);
        assert(model.volume == 40);
        baldosa_options_open(model);
        assert(model.open && model.selected == BaldosaOptionsRow::Display);
        baldosa_options_close(model);
        assert(!model.open && !fs::exists(path));
    }

    // Changing DISPLAY applies live, persists through the typed store and is
    // restored by a new process BEFORE any window exists.
    {
        FakeHost fake;
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, make_host(fake));
        baldosa_options_open(model);
        baldosa_options_adjust(model, 1);
        assert(model.status == BaldosaOptionsStatus::Saved);
        assert(fake.fullscreen == 1 && fake.display_applies == 1);
        assert(model.display == HostDisplayMode::BorderlessFullscreen);
        assert(fs::exists(path));
        // LEFT from windowed wraps to exclusive fullscreen.
        baldosa_options_adjust(model, -1);
        assert(model.display == HostDisplayMode::Windowed);
        baldosa_options_adjust(model, -1);
        assert(model.display == HostDisplayMode::Fullscreen);
        assert(fake.fullscreen == 2);
        baldosa_options_adjust(model, 1);  // wraps back to windowed
        assert(model.display == HostDisplayMode::Windowed);
        // Move to VSYNC and cycle it.
        baldosa_options_move(model, 1);
        assert(model.selected == BaldosaOptionsRow::VSync);
        baldosa_options_activate(model);  // A cycles forward
        assert(model.vsync == HostVSyncMode::Adaptive && fake.vsync == 2);
        baldosa_options_adjust(model, 1);
        assert(model.vsync == HostVSyncMode::Off && fake.vsync == 0);
    }
    {
        FakeHost next_process;  // a fresh process begins with parsed defaults
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, make_host(next_process));
        assert(model.load == BaldosaOptionsLoad::Loaded);
        assert(next_process.display_applies == 1);
        assert(next_process.fullscreen == 0 && next_process.vsync == 0);
        assert(model.display == HostDisplayMode::Windowed);
        assert(model.vsync == HostVSyncMode::Off);
        // The persisted file is the existing typed state, with no racer
        // selector inside it.
        const auto loaded = load_host_product_state_file(path);
        assert(loaded.loaded() && !loaded.state->active_profile_id);
        assert(loaded.state->settings.vsync_mode == HostVSyncMode::Off);
    }

    // A readable saved file can still be unapplied. The live display is
    // authoritative for the rows; retain a separate warning until reconciled.
    {
        FakeHost fake;
        fake.refuse_display = true;
        BaldosaNativeOptions model;
        const auto before = slurp(path);
        baldosa_options_boot(model, path, make_host(fake));
        assert(model.load == BaldosaOptionsLoad::Loaded);
        assert(model.vsync == HostVSyncMode::On);
        assert(std::string(baldosa_options_standing_notice(model)) ==
               "SAVED DISPLAY DIFFERS");
        baldosa_options_open(model);
        assert(std::string(baldosa_options_standing_notice(model)) ==
               "SAVED DISPLAY DIFFERS");
        // Changing volume does not repair the display discrepancy.
        baldosa_options_move(model, 1);
        baldosa_options_move(model, 1);
        baldosa_options_adjust(model, -1);
        assert(model.status == BaldosaOptionsStatus::Saved);
        assert(std::string(baldosa_options_standing_notice(model)) ==
               "SAVED DISPLAY DIFFERS");
        assert(slurp(path) == before);
        // Retrying a display setting reconciles the store and live host.
        fake.refuse_display = false;
        baldosa_options_move(model, -1);
        baldosa_options_adjust(model, -1);
        assert(model.status == BaldosaOptionsStatus::Saved);
        assert(model.vsync == HostVSyncMode::Off && fake.vsync == 0);
        assert(std::string(baldosa_options_standing_notice(model)).empty());
        baldosa_options_close(model);
        baldosa_options_open(model);
        assert(std::string(baldosa_options_standing_notice(model)).empty());
        // A subsequently edited file is also detected on reopening.
        HostProductState external = *model.persisted;
        external.settings.display_mode = HostDisplayMode::BorderlessFullscreen;
        assert(save_host_product_state_file_if_current(
                   path, model.persisted, external) ==
               HostProductSaveStatus::Saved);
        baldosa_options_close(model);
        baldosa_options_open(model);
        assert(model.display == HostDisplayMode::Windowed);
        assert(std::string(baldosa_options_standing_notice(model)) ==
               "SAVED DISPLAY DIFFERS");
        // Reestablish the original fixture for the later tests.
        baldosa_options_adjust(model, 1);
        assert(std::string(baldosa_options_standing_notice(model)).empty());
        baldosa_options_adjust(model, -1);
        assert(model.display == HostDisplayMode::Windowed);
    }
    {
        FakeHost fake;
        auto host = make_host(fake);
        host.get_display = [](void*, int*, int*) { return false; };
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, host);
        baldosa_options_open(model);
        assert(!model.live_display_known);
        assert(std::string(baldosa_options_standing_notice(model)).empty());
    }

    // Volume steps by ten, clamps with LEFT/RIGHT and A wraps full -> silent.
    {
        FakeHost fake;
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, make_host(fake));
        baldosa_options_open(model);
        baldosa_options_move(model, 1);
        baldosa_options_move(model, 1);
        assert(model.selected == BaldosaOptionsRow::Volume);
        baldosa_options_adjust(model, 1);
        assert(model.volume == 100 && fake.volume == 100);  // clamp
        baldosa_options_adjust(model, -1);
        assert(model.volume == 90 && fake.volume == 90);
        baldosa_options_activate(model);
        assert(model.volume == 100);
        baldosa_options_activate(model);
        assert(model.volume == 0 && fake.volume == 0);
        baldosa_options_adjust(model, -1);
        assert(model.volume == 0);  // clamp, never negative
        fake.refuse_volume = true;
        baldosa_options_adjust(model, 1);
        assert(model.status == BaldosaOptionsStatus::ApplyFailed);
        assert(model.volume == 0);
    }

    // CONTROLS opens a read-only help page that B closes before the panel,
    // and vertical navigation is inert while it is shown.
    {
        FakeHost fake;
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, make_host(fake));
        baldosa_options_open(model);
        baldosa_options_move(model, 1);
        baldosa_options_move(model, 1);
        baldosa_options_move(model, 1);
        assert(model.selected == BaldosaOptionsRow::Controls);
        baldosa_options_adjust(model, 1);  // nothing to adjust
        assert(!model.controls_help);
        baldosa_options_activate(model);
        assert(model.controls_help && model.controls_page == 0);
        baldosa_options_adjust(model, -1);
        assert(model.controls_page == 10);
        baldosa_options_adjust(model, 1);
        assert(model.controls_page == 0);
        baldosa_options_adjust(model, 1);
        assert(model.controls_page == 1);
        for (unsigned page = 2; page <= 10; ++page) {
            baldosa_options_adjust(model, 1);
            assert(model.controls_page == page);
        }
        baldosa_options_adjust(model, 1);
        assert(model.controls_page == 0);
        baldosa_options_adjust(model, 1);
        baldosa_options_move(model, 1);
        assert(model.controls_page == 1);
        assert(model.selected == BaldosaOptionsRow::Controls);
        baldosa_options_close(model);
        assert(!model.controls_help && model.open);
        baldosa_options_close(model);
        assert(!model.open);
    }

    // DEFAULTS restores the three real settings in one action.
    {
        FakeHost fake;
        fake.fullscreen = 1;
        fake.vsync = 0;
        fake.volume = 30;
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, make_host(fake));
        baldosa_options_open(model);
        for (int i = 0; i < 4; ++i) baldosa_options_move(model, 1);
        assert(model.selected == BaldosaOptionsRow::Reset);
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::DefaultsRestored);
        assert(fake.fullscreen == 0 && fake.vsync == 1 && fake.volume == 100);
        assert(model.display == HostDisplayMode::Windowed &&
               model.vsync == HostVSyncMode::On && model.volume == 100);
        // MOTION and FOCUS PAUSE follow DEFAULTS, then wrap to DISPLAY.
        baldosa_options_move(model, 1);
        assert(model.selected == BaldosaOptionsRow::Motion);
        baldosa_options_move(model, 1);
        assert(model.selected == BaldosaOptionsRow::FocusPause);
        baldosa_options_move(model, 1);
        assert(model.selected == BaldosaOptionsRow::Display);
        baldosa_options_move(model, -1);
        assert(model.selected == BaldosaOptionsRow::FocusPause);
    }

    // DEFAULTS is all-or-nothing in both failure directions.
    {
        FakeHost fake;
        fake.fullscreen = 1;
        fake.vsync = 0;
        fake.volume = 30;
        BaldosaNativeOptions model;
        baldosa_options_boot(model, root.string() + "/reset-atomic.txt",
                             make_host(fake));
        baldosa_options_open(model);
        for (int i = 0; i < 4; ++i) baldosa_options_move(model, 1);
        fake.refuse_volume = true;  // volume cannot be applied/saved
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::ApplyFailed);
        assert(fake.fullscreen == 1 && fake.vsync == 0 && fake.volume == 30);
        assert(model.display == HostDisplayMode::BorderlessFullscreen);
        assert(!fs::exists(root / "reset-atomic.txt"));
        fake.refuse_volume = false;
        fake.refuse_display = true;  // OS refuses the window transition
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::ApplyFailed);
        assert(fake.volume == 30 && model.volume == 30);  // volume restored
        assert(fake.fullscreen == 1 && fake.vsync == 0);
        assert(!fs::exists(root / "reset-atomic.txt"));
        fake.refuse_display = false;
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::DefaultsRestored);
        assert(fake.fullscreen == 0 && fake.vsync == 1 && fake.volume == 100);
    }

    // A second host refusal during DEFAULTS must not be reported as though
    // nothing changed. Retain the live volume and distinguish double failure.
    for (bool display_rollback_fails : {false, true}) {
        FakeHost fake;
        fake.fullscreen = 1;
        fake.vsync = 0;
        fake.volume = 30;
        fake.refuse_volume_after_first_success = true;
        fake.refuse_display = !display_rollback_fails;
        fake.refuse_display_after_first_success = display_rollback_fails;
        const auto unavailable = root / "reset-rollback-missing" / "options.txt";
        BaldosaNativeOptions model;
        baldosa_options_boot(model, unavailable.string(), make_host(fake));
        baldosa_options_open(model);
        for (int i = 0; i < 4; ++i) baldosa_options_move(model, 1);
        baldosa_options_activate(model);
        assert(fake.volume_applies == 1);
        assert(fake.volume == 100 && model.volume == 100);
        assert(fake.fullscreen == (display_rollback_fails ? 0 : 1));
        assert(fake.vsync == (display_rollback_fails ? 1 : 0));
        assert(static_cast<int>(model.display) == fake.fullscreen);
        assert(static_cast<int>(model.vsync) == fake.vsync);
        const auto expected = display_rollback_fails
            ? BaldosaOptionsStatus::ResetRollbackFailed
            : BaldosaOptionsStatus::VolumeRollbackFailed;
        assert(model.status == expected);
        assert(std::string(baldosa_options_status_text(model.status)) ==
            (display_rollback_fails ? "OPTIONS NOT RESTORED" : "VOLUME NOT RESTORED"));
        assert(!fs::exists(unavailable));
    }

    // A host that refuses the change leaves everything untouched; a store
    // that cannot persist rolls the live change back and says so.
    {
        FakeHost fake;
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, make_host(fake));
        const auto before = slurp(path);
        baldosa_options_open(model);
        fake.refuse_display = true;
        baldosa_options_adjust(model, 1);
        assert(model.status == BaldosaOptionsStatus::ApplyFailed);
        assert(model.display == HostDisplayMode::Windowed);
        assert(slurp(path) == before);
        fake.refuse_display = false;

        // Unwritable destination: the data folder itself has vanished.
        const fs::path blocked_root = root / "vanished";
        FakeHost other;
        BaldosaNativeOptions blocked;
        baldosa_options_boot(
            blocked, baldosa_options_path(blocked_root).string(),
            make_host(other));
        baldosa_options_open(blocked);
        baldosa_options_adjust(blocked, 1);
        assert(blocked.status == BaldosaOptionsStatus::SaveFailed);
        assert(other.fullscreen == 0);  // rolled back
        assert(blocked.display == HostDisplayMode::Windowed);
    }

    // When persistence fails AND the OS refuses the rollback, Options must
    // show the actual live display rather than a falsely restored old value.
    {
        FakeHost fake;
        fake.refuse_display_after_first_success = true;
        BaldosaNativeOptions model;
        const auto unavailable = root / "missing-rollback-parent" / "options.txt";
        baldosa_options_boot(model, unavailable.string(), make_host(fake));
        baldosa_options_open(model);
        baldosa_options_adjust(model, 1);
        assert(fake.display_applies == 1);  // requested change did apply
        assert(fake.fullscreen == 1);       // rollback was refused
        assert(model.display == HostDisplayMode::BorderlessFullscreen);
        assert(model.vsync == HostVSyncMode::On);
        assert(model.status == BaldosaOptionsStatus::RollbackFailed);
        assert(std::string(baldosa_options_status_text(model.status)) ==
               "DISPLAY NOT RESTORED");
        assert(!fs::exists(unavailable));  // no false persisted-success claim
    }

    // Another process rewrote the file between open and change: the stale
    // writer is refused, rolled back, re-reads, and the retry succeeds.
    {
        FakeHost fake;
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, make_host(fake));
        baldosa_options_open(model);
        HostProductState external = *model.persisted;
        external.settings.vsync_mode = HostVSyncMode::Adaptive;
        assert(save_host_product_state_file_if_current(
                   path, model.persisted, external) ==
               HostProductSaveStatus::Saved);
        baldosa_options_adjust(model, 1);  // DISPLAY
        assert(model.status == BaldosaOptionsStatus::ChangedElsewhere);
        assert(fake.fullscreen == 0);
        baldosa_options_adjust(model, 1);
        assert(model.status == BaldosaOptionsStatus::Saved);
        assert(fake.fullscreen == 1);
        const auto loaded = load_host_product_state_file(path);
        assert(loaded.loaded() &&
               loaded.state->settings.vsync_mode == HostVSyncMode::Adaptive &&
               loaded.state->settings.display_mode ==
                   HostDisplayMode::BorderlessFullscreen);
    }

    // Damaged file: reported, never forced onto the host, preserved aside
    // as .damaged on the player's first explicit change, then rewritten.
    {
        {
            std::ofstream out(path, std::ios::binary | std::ios::trunc);
            out << "THIS IS NOT A HOST STATE FILE\n";
        }
        const std::string damaged_bytes = slurp(path);
        FakeHost fake;
        fake.fullscreen = 1;
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, make_host(fake));
        assert(model.load == BaldosaOptionsLoad::Damaged);
        assert(fake.display_applies == 0 && fake.fullscreen == 1);
        assert(std::string(baldosa_options_standing_notice(model)) ==
               "SAVED OPTIONS DAMAGED");
        baldosa_options_open(model);
        assert(slurp(path) == damaged_bytes);  // opening changes nothing
        baldosa_options_adjust(model, 1);
        assert(model.status == BaldosaOptionsStatus::DamagedQuarantined);
        assert(slurp(path + ".damaged") == damaged_bytes);
        assert(load_host_product_state_file(path).loaded());
        assert(model.load == BaldosaOptionsLoad::Loaded);
        assert(std::string(baldosa_options_standing_notice(model)).empty());
    }

    // Quarantine never discards an earlier quarantined copy: a second damage
    // event keeps both, and with every slot taken the change fails closed.
    {
        const std::string dpath = (root / "quarantine-options.txt").string();
        {
            std::ofstream out(dpath + ".damaged", std::ios::binary);
            out << "FIRST SENTINEL\n";
            std::ofstream bad(dpath, std::ios::binary);
            bad << "SECOND DAMAGED\n";
        }
        FakeHost fake;
        BaldosaNativeOptions model;
        baldosa_options_boot(model, dpath, make_host(fake));
        assert(model.load == BaldosaOptionsLoad::Damaged);
        baldosa_options_open(model);
        baldosa_options_adjust(model, 1);
        assert(model.status == BaldosaOptionsStatus::DamagedQuarantined);
        assert(slurp(dpath + ".damaged") == "FIRST SENTINEL\n");
        assert(slurp(dpath + ".damaged.1") == "SECOND DAMAGED\n");
        // Exhaust every slot, damage again: refused, nothing deleted.
        for (int i = 2; i < 16; ++i) {
            std::ofstream out(dpath + ".damaged." + std::to_string(i),
                              std::ios::binary);
            out << "KEEP " << i << "\n";
        }
        {
            std::ofstream bad(dpath, std::ios::binary | std::ios::trunc);
            bad << "THIRD DAMAGED\n";
        }
        FakeHost fake2;
        BaldosaNativeOptions again;
        baldosa_options_boot(again, dpath, make_host(fake2));
        baldosa_options_open(again);
        baldosa_options_adjust(again, 1);
        assert(again.status == BaldosaOptionsStatus::SaveFailed);
        assert(fake2.fullscreen == 0);  // rolled back
        assert(slurp(dpath) == "THIRD DAMAGED\n");
        assert(slurp(dpath + ".damaged") == "FIRST SENTINEL\n");
        assert(slurp(dpath + ".damaged.1") == "SECOND DAMAGED\n");
        assert(slurp(dpath + ".damaged.15") == "KEEP 15\n");
    }

    // Windows ANSI code pages cannot represent this UTF-8 user-data root.
    // Damaged Options must still be preserved and rewritten in that directory.
#if defined(_WIN32)
    {
        const fs::path unicode_dir =
            root / fs::u8path(u8"options-\u6D4B\u8BD5-\u03C0");
        assert(fs::create_directory(unicode_dir));
        const fs::path unicode_file = baldosa_options_path(unicode_dir);
        {
            std::ofstream bad(unicode_file, std::ios::binary);
            bad << "DAMAGED UTF8 OPTIONS\\n";
        }
        FakeHost fake;
        BaldosaNativeOptions model;
        const std::string utf8_path = unicode_file.u8string();
        baldosa_options_boot(model, utf8_path, make_host(fake));
        assert(model.load == BaldosaOptionsLoad::Damaged);
        baldosa_options_open(model);
        baldosa_options_adjust(model, 1);
        assert(model.status == BaldosaOptionsStatus::DamagedQuarantined);
        assert(slurp(fs::u8path(utf8_path + ".damaged")) ==
               "DAMAGED UTF8 OPTIONS\\n");
        assert(load_host_product_state_file(utf8_path).loaded());
    }
#endif

    // Row text is truthful and bounded for the shared 8-pixel painter.
    {
        FakeHost fake;
        fake.fullscreen = 2;
        fake.vsync = 2;
        fake.volume = 70;
        BaldosaNativeOptions model;
        baldosa_options_boot(model, root.string() + "/missing.txt",
                             make_host(fake));
        const auto rows = baldosa_options_row_texts(model);
        assert(rows[0].value == "FULLSCREEN" && rows[0].adjustable);
        assert(rows[1].value == "ADAPTIVE");
        assert(rows[2].value == "70%");
        assert(!rows[3].adjustable && !rows[4].adjustable);
        for (const auto& row : rows)
            assert(row.label.size() + row.value.size() <= 20);
    }

    // Motion is an additive Options preference, not a guest setting.
    {
        FakeHost fake;
        BaldosaNativeOptions model;
        const auto motion_path = (root / "motion.txt").string();
        baldosa_options_boot(model, motion_path, make_host(fake));
        baldosa_options_open(model);
        assert(!model.motion && baldosa_options_row_texts(model)[5].value == "SYSTEM");
        baldosa_options_move(model, -1);
        baldosa_options_move(model, -1);
        assert(model.selected == BaldosaOptionsRow::Motion);
        baldosa_options_adjust(model, 1);
        assert(model.status == BaldosaOptionsStatus::Saved && model.motion == true);
        BaldosaNativeOptions cold;
        baldosa_options_boot(cold, motion_path, make_host(fake));
        baldosa_options_open(cold);
        assert(cold.motion == true);
        baldosa_options_move(cold, -1);
        baldosa_options_move(cold, -1);
        baldosa_options_activate(cold);
        assert(cold.motion == false);
        baldosa_options_open(model); // reload explicit full
        assert(model.motion == false);
        model.motion_override = 1;
        baldosa_options_move(model, -1);
        baldosa_options_move(model, -1);
        const auto before = slurp(motion_path);
        baldosa_options_activate(model);
        assert(slurp(motion_path) == before && model.motion == false);
        assert(!baldosa_options_row_texts(model)[5].adjustable);
        model.motion_override = -1;
        baldosa_options_adjust(model, 1);
        assert(!model.motion && slurp(motion_path).find("reduced_motion=") == std::string::npos);
        baldosa_options_adjust(model, 1);
        assert(model.motion == true);
        baldosa_options_move(model, -1);
        baldosa_options_activate(model);
        assert(!model.motion && model.status == BaldosaOptionsStatus::DefaultsRestored);
    }

    // Focus pause is the already-consumed setting, defaulting on, with CAS
    // conflict readback and Defaults restoring it with the other host options.
    {
        FakeHost fake;
        BaldosaNativeOptions model, cold;
        const auto focus_path = (root / "focus-pause.txt").string();
        baldosa_options_boot(model, focus_path, make_host(fake));
        baldosa_options_open(model);
        baldosa_options_move(model, -1);
        assert(model.selected == BaldosaOptionsRow::FocusPause);
        assert(baldosa_options_focus_pause(model));
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::Saved);
        assert(baldosa_options_row_texts(model)[6].value == "OFF");
        baldosa_options_boot(cold, focus_path, make_host(fake));
        assert(!baldosa_options_focus_pause(cold));
        auto changed = *model.persisted;
        changed.settings.reduced_motion = true;
        assert(save_host_product_state_file_if_current(focus_path, model.persisted, changed)
               == HostProductSaveStatus::Saved);
        const auto before = slurp(focus_path);
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::ChangedElsewhere);
        assert(!baldosa_options_focus_pause(model) && slurp(focus_path) == before);
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::Saved);
        assert(baldosa_options_focus_pause(model) && model.motion == true);
        baldosa_options_activate(model);
        assert(!baldosa_options_focus_pause(model));
        baldosa_options_move(model, -1);
        baldosa_options_move(model, -1);
        assert(model.selected == BaldosaOptionsRow::Reset);
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::DefaultsRestored);
        assert(baldosa_options_focus_pause(model));
        baldosa_options_boot(cold, focus_path, make_host(fake));
        assert(baldosa_options_focus_pause(cold));
    }

    // Named-profile option is appended only when the live bridge is available.
    {
        FakeHost fake;
        auto host = make_host(fake);
        struct GhostFixture { int target = 0; bool reject = false; };
        GhostFixture state;
        // Isolate the optional callbacks; display/volume are not changed here.
        host.ctx = &state;
        host.get_display = nullptr;
        host.get_ghost = [](void* ctx) { return static_cast<GhostFixture*>(ctx)->target; };
        host.set_ghost = [](void* ctx, int value) {
            auto& f = *static_cast<GhostFixture*>(ctx);
            if (f.reject) return false;
            f.target = value;
            return true;
        };
        BaldosaNativeOptions model;
        baldosa_options_boot(model, root.string() + "/ghost-missing.txt", host);
        baldosa_options_open(model);
        assert(baldosa_options_visible_row_count(model) == 8);
        baldosa_options_move(model, -1);
        assert(model.selected == BaldosaOptionsRow::Ghost);
        baldosa_options_adjust(model, 1);
        assert(state.target == 1 && model.ghost == 1);
        baldosa_options_activate(model);
        assert(state.target == 2 && model.ghost == 2);
        assert(baldosa_options_row_texts(model)[7].value == "PERSONAL BEST");
        state.reject = true;
        baldosa_options_adjust(model, 1);
        assert(model.ghost == 2 && model.status == BaldosaOptionsStatus::SaveFailed);
        state.target = -1;
        baldosa_options_open(model);
        assert(baldosa_options_visible_row_count(model) == 7);
    }
    // Keyboard edits preserve unrelated bytes and the full two-seat snapshot.
    {
        const auto keys = root / "keybinds.ini";
        const auto decode = [](std::string_view name) -> std::optional<int> {
            if (name == "None" || name.empty()) return 0;
            if (name == "X") return 27;
            if (name == "Z") return 29;
            if (name == "Q") return 20;
            return std::nullopt;
        };
        std::string original = "# user's comment\r\n[player1]\r\n";
        for (const auto name : keyboard_edit_detail::names)
            original += std::string(name) + " \t= X \t\r\n";
        original += "\r\n[other]\r\nprivate = keep\r\n[player2]\r\n";
        for (const auto name : keyboard_edit_detail::names)
            original += std::string(name) + " = Z\n";
        const auto put = [&](const std::string& bytes) {
            std::ofstream out(keys, std::ios::binary | std::ios::trunc);
            out << bytes;
            assert(out.good());
        };
        BaldosaKeyboardSnapshot baseline{};
        std::fill_n(baseline.begin(), 12, 27);
        std::fill_n(baseline.begin() + 12, 12, 29);
        auto live = baseline;
        bool held = false, refuse_apply = false, foreign_edit = false;
        int applies = 0;
        const auto snapshot = [&] { return live; };
        const auto apply = [&](int player, int button, int code) {
            ++applies;
            if (!refuse_apply) live[(player - 1) * 12 + button] = code;
            if (foreign_edit) put("# newer external edit\n");
        };
        const auto ready = [&] { return !held; };
        using Result = BaldosaKeyboardEditResult;
        const auto edit = [&](const std::string& expected, int player = 1,
                              int button = 0) {
            return baldosa_publish_keyboard_binding(keys, player, button, 20, "Q",
                expected, baseline, decode, snapshot, apply, ready);
        };
        put(original);
        {
            TournamentLaunchPathLock busy(keys, true);
            assert(busy.acquired());
            assert(edit(original) == Result::Busy);
        }
        held = true;
        assert(edit(original) == Result::Held);
        held = false;
        assert(edit(original + "# stale") == Result::ChangedElsewhere);
        live[13] = 0;
        assert(edit(original) == Result::ChangedElsewhere);
        live = baseline;
        assert(applies == 0 && slurp(keys) == original);
        for (const auto& broken : {original + "[player2]\na = Z\n",
                                  original + "RIGHT = Z\n",
                                  original + "[broken\n",
                                  original + std::string(256, 'x') + "\n"}) {
            put(broken);
            assert(edit(broken) == Result::Unsupported);
            assert(slurp(keys) == broken && applies == 0);
        }
        put(original);
        refuse_apply = true;
        assert(edit(original) == Result::ApplyFailedRestored);
        assert(live == baseline && slurp(keys) == original && applies == 2);
        refuse_apply = false;
        assert(edit(original, 2, 11) == Result::Saved);
        auto expected = original;
        expected.replace(expected.rfind("right = Z"), 9, "right = Q");
        auto wanted = baseline;
        wanted[23] = 20;
        assert(slurp(keys) == expected && live == wanted);
        assert(keyboard_edit_detail::parse(expected, decode)->bindings == wanted);
        // A foreign write during live application must survive rollback.
        put(original);
        live = baseline;
        foreign_edit = true;
        assert(edit(original) == Result::Uncertain);
        assert(slurp(keys) == "# newer external edit\n");
    }
    // Staging a saved exclusive request is not evidence that the monitor
    // applied it. Defaults clear both the persisted and retained request.
    {
        const auto output_path = (root / "output-options.txt").string();
        HostProductState saved;
        saved.settings.display_mode = HostDisplayMode::Fullscreen;
        saved.settings.output_resolution = HostOutputResolution::explicit_size(800, 600);
        assert(save_host_product_state_file_if_current(output_path, std::nullopt, saved) ==
               HostProductSaveStatus::Saved);
        struct OutputHost : FakeHost {
            int staged_w = 0, staged_h = 0, live_w = 0, live_h = 0;
            bool forgotten = false;
        } output;
        auto host = make_host(output);
        host.stage_boot_output = [](void* ctx, int w, int h) {
            auto& f = *static_cast<OutputHost*>(static_cast<FakeHost*>(ctx));
            f.staged_w = w; f.staged_h = h;
        };
        host.get_output = [](void* ctx, int* w, int* h) {
            auto& f = *static_cast<OutputHost*>(static_cast<FakeHost*>(ctx));
            *w = f.live_w; *h = f.live_h; return true;
        };
        host.forget_windowed_output = [](void* ctx) {
            static_cast<OutputHost*>(static_cast<FakeHost*>(ctx))->forgotten = true;
        };
        BaldosaNativeOptions model;
        const auto before = slurp(output_path);
        baldosa_options_boot(model, output_path, host);
        assert(output.staged_w == 800 && output.staged_h == 600);
        assert(std::string(baldosa_options_standing_notice(model)) == "SAVED OUTPUT DIFFERS");
        output.live_w = 800; output.live_h = 600;
        assert(std::string(baldosa_options_standing_notice(model)).empty());
        assert(slurp(output_path) == before);
        model.selected = BaldosaOptionsRow::Reset;
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::DefaultsRestored && output.forgotten);
        assert(model.persisted->settings.output_resolution == HostOutputResolution::native());
        output.staged_w = output.staged_h = 0;
        baldosa_options_boot(model, output_path, host);
        assert(output.staged_w == 0 && output.staged_h == 0);
    }
    // A framework-adopted display shortcut must not cause a false conflict
    // on the next Options action, but unrelated concurrent changes still do.
    {
        const auto path = (root / "adopted-live-display.txt").string();
        FakeHost fake;
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, make_host(fake));
        baldosa_options_open(model);
        baldosa_options_activate(model); // windowed -> borderless, creates store
        assert(model.status == BaldosaOptionsStatus::Saved);
        const auto original = *model.persisted;
        fake.fullscreen = 0;
        assert(baldosa_options_adopt_live_display(path, 0, fake.vsync) ==
               BaldosaOptionsAdopt::Saved);
        const auto adopted = slurp(path);
        assert(!baldosa_options_refresh_live_display(model)); // presenter refresh
        assert(*model.persisted == original); // no per-frame store refresh
        assert(slurp(path) == adopted);
        model.selected = BaldosaOptionsRow::FocusPause;
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::Saved);
        assert(!baldosa_options_focus_pause(model));
        assert(model.persisted->settings.display_mode == HostDisplayMode::Windowed);
        assert(fake.fullscreen == 0);

        // A successor with additional changes cannot be silently adopted.
        auto foreign = *model.persisted;
        foreign.settings.display_mode = HostDisplayMode::BorderlessFullscreen;
        foreign.settings.reduced_motion = true;
        fake.fullscreen = 1;
        assert(save_host_product_state_file_if_current(path, model.persisted, foreign)
               == HostProductSaveStatus::Saved);
        const auto foreign_bytes = slurp(path);
        assert(!baldosa_options_refresh_live_display(model));
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::ChangedElsewhere);
        assert(slurp(path) == foreign_bytes && *model.persisted == foreign);
        assert(!baldosa_options_focus_pause(model));
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::Saved);
        assert(baldosa_options_focus_pause(model));
        assert(model.persisted->settings.reduced_motion == std::optional<bool>(true));
    }
    // Exclusive output is a real monitor choice, with deduplicated sizes,
    // CAS persistence, rollback on conflict, and safe re-entry.
    {
        struct OutputFixture : FakeHost {
            int w = 0, h = 0;
            bool refuse = false;
        } fake;
        fake.fullscreen = 2;
        auto host = make_host(fake);
        host.get_output = [](void* ctx, int* w, int* h) {
            auto& f = *static_cast<OutputFixture*>(static_cast<FakeHost*>(ctx));
            if (f.fullscreen != 2) return false;
            *w = f.w; *h = f.h; return true;
        };
        host.output_modes = [](void*) {
            return std::vector<HostOutputMode>{{1280,720,60000},
                {800,600,60000}, {800,600,120000}};
        };
        host.apply_output = [](void* ctx, int w, int h) {
            auto& f = *static_cast<OutputFixture*>(static_cast<FakeHost*>(ctx));
            if (f.fullscreen != 2 || f.refuse) return 0;
            f.w = w; f.h = h; return 1;
        };
        host.forget_windowed_output = [](void* ctx) {
            auto& f = *static_cast<OutputFixture*>(static_cast<FakeHost*>(ctx));
            if (f.fullscreen != 2) f.w = f.h = 0;
        };
        const auto path = (root / "output-select.txt").string();
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, host);
        baldosa_options_open(model);
        assert(baldosa_options_visible_row_count(model) == 8);
        baldosa_options_move(model, -1);
        assert(model.selected == BaldosaOptionsRow::Output);
        assert(baldosa_options_selected_index(model) == 7);
        assert(baldosa_options_row_texts(model)[7].value == "NATIVE");
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::Saved);
        assert(fake.w == 800 && fake.h == 600);
        assert(model.persisted->settings.output_resolution ==
               HostOutputResolution::explicit_size(800,600));
        assert(baldosa_options_row_texts(model)[7].value == "800x600");

        // Alt+Enter-like host changes while the panel remains open must
        // immediately remove the exclusive-only row and never turn an
        // in-flight Output confirm into a Display change.
        const auto before_shortcut = slurp(path);
        const int applies_before_shortcut = fake.display_applies;
        fake.fullscreen = 1;
        baldosa_options_activate(model);
        assert(model.selected == BaldosaOptionsRow::Display);
        assert(model.display == HostDisplayMode::BorderlessFullscreen);
        assert(baldosa_options_visible_row_count(model) == 7);
        assert(model.status == BaldosaOptionsStatus::None);
        assert(std::string(baldosa_options_standing_notice(model)) ==
               "SAVED DISPLAY DIFFERS");
        assert(fake.display_applies == applies_before_shortcut);
        assert(slurp(path) == before_shortcut);
        fake.fullscreen = 0;
        assert(!baldosa_options_refresh_live_display(model));
        assert(baldosa_options_row_texts(model)[0].value == "WINDOWED");
        // The next adjustment uses the new live state, not stale exclusive.
        baldosa_options_adjust(model, -1);
        assert(fake.fullscreen == 2 && fake.w == 800 && fake.h == 600);
        assert(baldosa_options_visible_row_count(model) == 8);
        assert(baldosa_options_standing_notice(model)[0] == '\0');
        model.selected = BaldosaOptionsRow::Output;
        fake.refuse = true;
        const auto before = slurp(path);
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::ApplyFailed);
        assert(fake.w == 800 && slurp(path) == before);
        fake.refuse = false;
        auto external = *model.persisted;
        external.settings.pause_on_focus_loss = false;
        assert(save_host_product_state_file_if_current(path, model.persisted, external)
               == HostProductSaveStatus::Saved);
        const auto newer = slurp(path);
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::ChangedElsewhere);
        assert(fake.w == 800 && slurp(path) == newer);
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::Saved && fake.w == 1280);
        assert(!model.persisted->settings.pause_on_focus_loss);
        model.selected = BaldosaOptionsRow::Display;
        baldosa_options_adjust(model, 1); // windowed
        assert(fake.fullscreen == 0 && baldosa_options_visible_row_count(model) == 7);
        baldosa_options_adjust(model, -1); // exclusive
        assert(fake.fullscreen == 2 && fake.w == 1280 && fake.h == 720);
        model.selected = BaldosaOptionsRow::Output;
        baldosa_options_activate(model);
        assert(fake.w == 0 && fake.h == 0);
        assert(model.persisted->settings.output_resolution == HostOutputResolution::native());
        baldosa_options_activate(model);
        model.selected = BaldosaOptionsRow::Reset;
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::DefaultsRestored);
        assert(fake.fullscreen == 0 && fake.w == 0 && fake.h == 0);
        assert(model.persisted->settings.output_resolution == HostOutputResolution::native());
    }
    // A capable shipping host exposes a real, stored widescreen preference.
    // Hosts without the renderer retain their existing menu topology.
    {
        FakeHost fake;
        auto host = make_host(fake);
        host.widescreen_supported = true;
        const auto path = (root / "widescreen.txt").string();
        BaldosaNativeOptions model;
        baldosa_options_boot(model, path, host);
        baldosa_options_open(model);
        assert(baldosa_options_visible_row_count(model) == 8);
        baldosa_options_move(model, -1);
        assert(model.selected == BaldosaOptionsRow::Widescreen);
        assert(baldosa_options_selected_index(model) == 7);
        assert(baldosa_options_row_texts(model)[7].value == "ORIGINAL");
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::Saved);
        assert(baldosa_options_widescreen(model) == HostWidescreenMode::Authentic16x9);
        assert(baldosa_options_row_texts(model)[7].value == "16:9");
        BaldosaNativeOptions cold;
        baldosa_options_boot(cold, path, host);
        assert(baldosa_options_widescreen(cold) == HostWidescreenMode::Authentic16x9);
        baldosa_options_open(cold);
        cold.selected = BaldosaOptionsRow::Reset;
        baldosa_options_activate(cold);
        assert(cold.status == BaldosaOptionsStatus::DefaultsRestored);
        assert(baldosa_options_widescreen(cold) == HostWidescreenMode::Original);
        const auto loaded = load_host_product_state_file(path);
        assert(loaded.loaded() && loaded.state->settings.widescreen_mode ==
               HostWidescreenMode::Original);
        model.selected = BaldosaOptionsRow::Widescreen;
        const auto bytes = slurp(path);
        baldosa_options_activate(model);
        assert(model.status == BaldosaOptionsStatus::ChangedElsewhere);
        assert(slurp(path) == bytes);
        assert(baldosa_options_widescreen(model) == HostWidescreenMode::Original);
    }
    fs::remove_all(root);
    std::puts("PASS: native Options apply, persist, roll back and recover");
    return 0;
}
