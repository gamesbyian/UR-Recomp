// Actual shipping Modern typed stores, with a small deterministic simulated
// guest SRAM *after* a native RtlWriteSram checkpoint. No synthetic file
// formats or fake CAS; only the native host/guest execution is replaced here.
#include "baldosa_native_manual_sram_recovery.hpp"
#include "baldosa_native_profile_ghost_preference.hpp"

#include <array>
#include <cassert>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <string>

using namespace ur::product;

namespace {
void write_raw(const std::filesystem::path& path,
               const std::array<std::uint8_t, kStockSramBytes>& bytes) {
    std::ofstream out(path, std::ios::binary | std::ios::trunc);
    assert(out);
    out.write(reinterpret_cast<const char*>(bytes.data()), bytes.size());
    assert(out.good());
}

struct Fixture {
    std::filesystem::path root;
    HostProductState global;
    HostProfileState profile;
    std::array<std::uint8_t, kStockSramBytes> initial{};
    std::array<std::uint8_t, kStockSramBytes> live{};
    std::filesystem::path profile_path;
    std::filesystem::path native_path;

    explicit Fixture(const std::filesystem::path& dir) : root(dir) {
        constexpr const char* id = "checkpoint-rider";
        std::filesystem::create_directories(root / "saves/profile-checkpoint-rider");
        profile_path = root / "saves/profile-checkpoint-rider/host-profile.txt";
        native_path = root / "saves/profile-checkpoint-rider/save.srm";
        initial.fill(0x35);
        live = initial;
        profile = *make_default_host_profile_state(id);
        profile.racer_identity = *make_legacy_racer_identity(0);
        assert(capture_stock_sram_for_profile(
            ExecutionMode::Modern, profile, initial.data(), initial.size())
                == HostProfileTransferStatus::Applied);
        global.active_profile_id = id;
        assert(save_host_product_state_file(
            (root / "host-state-v1.txt").u8string(), global) ==
            HostProductSaveStatus::Saved);
        assert(save_host_profile_catalog_file(
            (root / "profiles-v1.txt").u8string(), {{id, *profile.racer_identity}}));
        assert(save_host_profile_state_file(
            ExecutionMode::Modern, profile_path.u8string(), profile) ==
            HostProfileSaveStatus::Saved);
        write_raw(native_path, initial);
    }

    BaldosaSramCheckpoint request() {
        return {root, global, profile, live.data(), live.size()};
    }

    HostProfileState read() const {
        const auto current = load_host_profile_state_file(
            ExecutionMode::Modern, profile_path.u8string(), profile.profile_id);
        assert(current.loaded());
        return *current.state;
    }
};
}  // namespace

int main() {
    namespace fs = std::filesystem;
    const auto root = fs::temp_directory_path() /
        ("ur-baldosa-typed-sram-checkpoint-test-" +
            std::to_string(
                static_cast<std::uint64_t>(
                    fs::file_time_type::clock::now().time_since_epoch().count())));
    fs::create_directories(root);

    {
        Fixture f(root / "unchanged");
        const auto baseline = f.read();
        assert(checkpoint_baldosa_native_profile_sram(f.request()) ==
               BaldosaSramCheckpointStatus::Unchanged);
        assert(f.read() == baseline);
    }
    {
        Fixture f(root / "real-post-save");
        const auto baseline = f.read();
        f.live[0x0748] = 7;
        f.live[0x0300] = 0xCC;
        // Caller MUST observe the native framework's completed SRAM write;
        // unsaved guest bytes are not permission to update the typed profile.
        assert(checkpoint_baldosa_native_profile_sram(f.request()) ==
               BaldosaSramCheckpointStatus::NativeSaveUnverified);
        assert(f.read() == baseline);
        write_raw(f.native_path, f.live);

        const auto actual = checkpoint_baldosa_native_profile_sram(f.request());
        assert(actual == BaldosaSramCheckpointStatus::Committed);
        const auto committed = f.read();
        assert(committed.autosave_generation ==
               baseline.autosave_generation + 1);
        assert(committed.stock_sram &&
               *committed.stock_sram == f.live);
        assert(committed.racer_identity == baseline.racer_identity);
        assert(committed.tour_continuation == baseline.tour_continuation);
        assert(committed.ghost_target == baseline.ghost_target);
        // A stale callback must not replay its own 8 KiB or generation over
        // another process's concurrently committed profile-state version.
        assert(checkpoint_baldosa_native_profile_sram(f.request()) ==
               BaldosaSramCheckpointStatus::ProfileConflict);
        assert(f.read() == committed);
        assert(fs::file_size(f.native_path) == kStockSramBytes);
    }
    {
        Fixture f(root / "selector-changed");
        f.live[22] = 9;
        write_raw(f.native_path, f.live);
        HostProductState newer = f.global;
        newer.active_profile_id.reset();
        assert(save_host_product_state_file(
            (f.root / "host-state-v1.txt").u8string(), newer) ==
            HostProductSaveStatus::Saved);
        assert(checkpoint_baldosa_native_profile_sram(f.request()) ==
               BaldosaSramCheckpointStatus::SelectionConflict);
        assert(f.read() == f.profile);
    }
    {
        Fixture f(root / "profile-concurrent");
        f.live[22] = 9;
        write_raw(f.native_path, f.live);
        auto newer = f.profile;
        newer.recent_track = 7;
        assert(save_host_profile_state_file(
            ExecutionMode::Modern, f.profile_path.u8string(), newer) ==
            HostProfileSaveStatus::Saved);
        assert(checkpoint_baldosa_native_profile_sram(f.request()) ==
               BaldosaSramCheckpointStatus::ProfileConflict);
        assert(f.read() == newer);
    }
    {
        Fixture f(root / "not-authorized");
        f.live[22] = 9;
        write_raw(f.native_path, f.live);
        assert(save_host_profile_catalog_file(
            (f.root / "profiles-v1.txt").u8string(), {}) );
        assert(checkpoint_baldosa_native_profile_sram(f.request()) ==
               BaldosaSramCheckpointStatus::UnauthorizedProfile);
        assert(f.read() == f.profile);
    }
    {
        Fixture f(root / "corrupt-native-save");
        f.live[22] = 9;
        write_raw(f.native_path, f.live);
        {
            std::ofstream out(f.native_path, std::ios::binary | std::ios::trunc);
            out << "SHORT";
        }
        assert(checkpoint_baldosa_native_profile_sram(f.request()) ==
               BaldosaSramCheckpointStatus::NativeSaveUnverified);
        assert(f.read() == f.profile);
    }
    {
        Fixture f(root / "invalid-size");
        auto bad = f.request();
        bad.guest_sram_size = 64;
        assert(checkpoint_baldosa_native_profile_sram(bad) ==
               BaldosaSramCheckpointStatus::InvalidContext);
        bad = f.request();
        bad.expected_global.active_profile_id = "another-rider";
        assert(checkpoint_baldosa_native_profile_sram(bad) ==
               BaldosaSramCheckpointStatus::InvalidContext);
        assert(f.read() == f.profile);
    }
    // A live career may have unsaved guest progress. Changing the Ghost
    // preference does not publish it, change its generation or touch raw.
    {
        Fixture f(root / "ghost-preference");
        f.live[22] = 0x73;
        const auto before = f.read();
        const auto selected = set_baldosa_native_profile_ghost_target(
            f.request(), CompletedRunGhostTarget::Previous);
        assert(selected);
        auto expected = before;
        expected.ghost_target = CompletedRunGhostTarget::Previous;
        assert(*selected == expected && f.read() == expected);
        assert(baldosa_sram_file_matches_exact(
            f.native_path, f.initial.data(), f.initial.size()));
        // A stale process cannot overwrite the newly chosen target.
        assert(!set_baldosa_native_profile_ghost_target(
            f.request(), CompletedRunGhostTarget::PersonalBest));
        assert(f.read() == expected);
        f.profile = *selected;
        assert(set_baldosa_native_profile_ghost_target(
            f.request(), CompletedRunGhostTarget::Previous) == selected);
        assert(!set_baldosa_native_profile_ghost_target(
            f.request(), static_cast<CompletedRunGhostTarget>(255)));
        // Once the legitimate guest save completes, the ordinary typed
        // checkpoint preserves the new preference rather than losing it.
        write_raw(f.native_path, f.live);
        assert(checkpoint_baldosa_native_profile_sram(f.request()) ==
               BaldosaSramCheckpointStatus::Committed);
        assert(f.read().ghost_target == CompletedRunGhostTarget::Previous);
        assert(f.read().stock_sram == f.live);
    }
    {
        Fixture f(root / "ghost-pending-intent");
        f.live[22] = 0x73;
        const auto pending = baldosa_sram_intent_path(f.native_path.parent_path());
        {
            TournamentLaunchPathLock selector(f.root / "host-state-v1.txt", true);
            TournamentLaunchPathLock roster(f.root / "profiles-v1.txt", true);
            TournamentLaunchPathLock profile(f.profile_path, true);
            assert(selector.acquired() && roster.acquired() && profile.acquired());
            assert(prepare_baldosa_sram_intent_under_lock(f.request()) ==
                   BaldosaSramIntentStatus::Prepared);
        }
        const auto intent = read_baldosa_sram_intent(pending, f.profile.profile_id);
        assert(intent);
        assert(!set_baldosa_native_profile_ghost_target(
            f.request(), CompletedRunGhostTarget::PersonalBest));
        assert(f.read() == f.profile);
        const auto retained = read_baldosa_sram_intent(pending, f.profile.profile_id);
        assert(retained && retained->exact_bytes == intent->exact_bytes);
    }
    {
        Fixture f(root / "ghost-raw-conflict");
        f.live[22] = 0x73;
        write_raw(f.native_path, f.live);
        assert(!set_baldosa_native_profile_ghost_target(
            f.request(), CompletedRunGhostTarget::PersonalBest));
        assert(f.read() == f.profile);
        assert(baldosa_sram_file_matches_exact(
            f.native_path, f.live.data(), f.live.size()));
    }
    {
        Fixture f(root / "ghost-selector-conflict");
        auto newer = f.global;
        newer.active_profile_id.reset();
        assert(save_host_product_state_file(
            (f.root / "host-state-v1.txt").u8string(), newer) ==
            HostProductSaveStatus::Saved);
        assert(!set_baldosa_native_profile_ghost_target(
            f.request(), CompletedRunGhostTarget::PersonalBest));
        assert(f.read() == f.profile);
    }
    // The native crash journal must survive a non-ANSI profile directory on
    // both genuine cold-restart cuts. No synthetic save format is introduced.
    for (int raw_written = 0; raw_written != 2; ++raw_written) {
        Fixture f(root / fs::u8path(raw_written
            ? u8"unicode-new-路径-🌈" : u8"unicode-old-路径-🌈"));
        f.live[22] = 0x73;
        const fs::path profile_dir = f.native_path.parent_path();
        const fs::path pending = baldosa_sram_intent_path(profile_dir);
        {
            TournamentLaunchPathLock selector(f.root / "host-state-v1.txt", true);
            TournamentLaunchPathLock catalog(f.root / "profiles-v1.txt", true);
            TournamentLaunchPathLock profile(f.profile_path, true);
            assert(selector.acquired() && catalog.acquired() && profile.acquired());
            assert(prepare_baldosa_sram_intent_under_lock(f.request()) ==
                   BaldosaSramIntentStatus::Prepared);
        }
        assert(fs::is_regular_file(pending));
        if (raw_written) write_raw(f.native_path, f.live);
        const auto result = recover_baldosa_sram_intent_on_cold_boot(
            f.root, f.profile.profile_id);
        assert(result == (raw_written ? BaldosaSramIntentStatus::Reconciled
                                      : BaldosaSramIntentStatus::Cleared));
        assert(!fs::exists(pending));
        const auto current = f.read();
        assert(current.stock_sram &&
               *current.stock_sram == (raw_written ? f.live : f.initial));
        unsigned archive_count = 0;
        for (const auto& item : fs::directory_iterator(profile_dir)) {
            const auto name = item.path().filename().u8string();
            const auto prefix = raw_written ? "native-sram-recovered-"
                                            : "native-sram-uncommitted-";
            if (name.rfind(prefix, 0) == 0) {
                assert(item.is_regular_file());
                ++archive_count;
            }
        }
        assert(archive_count == 1);
    }
    // Earned continuation accompanies the exact raw/typed transaction.
    // Simulated guest bytes exercise storage, not actual gameplay credit.
    for (int cut = 0; cut != 3; ++cut) {
        Fixture f(root / ("earned-tour-" + std::to_string(cut)));
        f.live[0x0748] = 0;
        f.live[0x10ad] = 1;
        f.live[0x069c] = 0;
        for (std::size_t i = 0; i < 5; ++i) f.live[0x1075 + i] = 0;
        f.live[0x1075] = 1;
        auto request = f.request();
        request.earned_tour = HostTourContinuation{0, 0, 0, {1, 0, 0, 0, 0}};
        const auto next = baldosa_sram_checkpoint_next(
            f.profile, f.live.data(), f.live.size(), request.earned_tour);
        assert(next && next->tour_continuation == request.earned_tour);
        const auto pending = baldosa_sram_intent_path(f.native_path.parent_path());
        {
            TournamentLaunchPathLock selector(f.root / "host-state-v1.txt", true);
            TournamentLaunchPathLock roster(f.root / "profiles-v1.txt", true);
            TournamentLaunchPathLock profile(f.profile_path, true);
            assert(selector.acquired() && roster.acquired() && profile.acquired());
            auto bad = request;
            bad.earned_tour->rider_index = 1;
            assert(prepare_baldosa_sram_intent_under_lock(bad) ==
                   BaldosaSramIntentStatus::Rejected);
            bad = request;
            bad.earned_tour->qualified[1] = 1;
            assert(prepare_baldosa_sram_intent_under_lock(bad) ==
                   BaldosaSramIntentStatus::Rejected);
            assert(prepare_baldosa_sram_intent_under_lock(request) ==
                   BaldosaSramIntentStatus::Prepared);
            const auto intent = read_baldosa_sram_intent(pending, f.profile.profile_id);
            assert(intent && intent->next == *next);
            auto forged = *next;
            forged.ghost_target = CompletedRunGhostTarget::Previous;
            assert(!decode_baldosa_sram_intent(
                encode_baldosa_sram_intent(f.profile, forged), f.profile.profile_id));
            if (cut != 0) {
                write_raw(f.native_path, f.live);
                assert(!finish_baldosa_sram_intent_under_lock(request));
            }
            if (cut == 2) {
                assert(checkpoint_baldosa_native_profile_sram_under_lock(request) ==
                       BaldosaSramCheckpointStatus::Committed);
                auto wrong = request;
                wrong.earned_tour.reset();
                assert(!finish_baldosa_sram_intent_under_lock(wrong));
                assert(finish_baldosa_sram_intent_under_lock(request));
            }
        }
        if (cut != 2)
            assert(recover_baldosa_sram_intent_on_cold_boot(f.root, f.profile.profile_id) ==
                   (cut == 0 ? BaldosaSramIntentStatus::Cleared :
                               BaldosaSramIntentStatus::Reconciled));
        assert(!fs::exists(pending));
        assert(f.read() == (cut == 0 ? f.profile : *next));
        if (cut != 0) {
            // Ordinary later saves preserve the earned typed snapshot,
            // even when stock frontend resets the play-mode byte.
            f.profile = *next;
            f.live[0x10ad] = 0;
            write_raw(f.native_path, f.live);
            assert(checkpoint_baldosa_native_profile_sram(f.request()) ==
                   BaldosaSramCheckpointStatus::Committed);
            assert(f.read().tour_continuation == request.earned_tour);
        }
    }
    // Confirmed Restart uses the existing exact old/new crash journal.
    // These simulated bytes exercise storage, not actual frontend routing.
    for (int cut = 0; cut != 3; ++cut) {
        Fixture f(root / ("retired-tour-" + std::to_string(cut)));
        f.live[0x0748] = 0;
        f.live[0x10ad] = 1;
        f.live[0x069c] = 0;
        for (std::size_t i = 0; i < 5; ++i) f.live[0x1075 + i] = 0;
        f.live[0x1075] = 1;
        const HostTourContinuation earned{0, 0, 0, {1, 0, 0, 0, 0}};
        auto earned_request = f.request();
        earned_request.earned_tour = earned;
        write_raw(f.native_path, f.live);
        assert(checkpoint_baldosa_native_profile_sram(earned_request) ==
               BaldosaSramCheckpointStatus::Committed);
        f.profile = f.read();
        // The genuine cold frontend leaves the flags but resets mode to 0.
        f.live[0x10ad] = 0;
        write_raw(f.native_path, f.live);
        assert(checkpoint_baldosa_native_profile_sram(f.request()) ==
               BaldosaSramCheckpointStatus::Committed);
        f.profile = f.read();
        const auto baseline = f.profile;
        const ur::title::TourProgress expected{0, 0, 0, {1, 0, 0, 0, 0}};
        assert(baldosa_native_saved_tour_continuation(baseline) == expected);
        assert(baldosa_native_frontend_tour_continuation(
            baseline, f.live.data(), f.live.size()) == expected);
        auto mode_one = f.live;
        mode_one[0x10ad] = 1;
        assert(baldosa_native_frontend_tour_continuation(
            baseline, mode_one.data(), mode_one.size()) == expected);
        for (const auto offset : {0x0748u, 0x069cu, 0x1075u, 0x1076u}) {
            auto wrong = f.live;
            wrong[offset] ^= 1;
            assert(!baldosa_native_frontend_tour_continuation(
                baseline, wrong.data(), wrong.size()));
            auto corrupt_saved = baseline;
            (*corrupt_saved.stock_sram)[offset] ^= 1;
            assert(!baldosa_native_saved_tour_continuation(corrupt_saved));
        }
        auto wrong_mode = f.live;
        wrong_mode[0x10ad] = 2;
        assert(!baldosa_native_frontend_tour_continuation(
            baseline, wrong_mode.data(), wrong_mode.size()));
        assert(!baldosa_native_frontend_tour_continuation(
            baseline, f.live.data(), f.live.size() - 1));
        assert(!baldosa_native_frontend_tour_continuation(
            baseline, nullptr, f.live.size()));
        auto wrong_identity = baseline;
        wrong_identity.racer_identity = *make_legacy_racer_identity(1);
        assert(!baldosa_native_saved_tour_continuation(wrong_identity));
        auto no_continuation = baseline;
        no_continuation.tour_continuation.reset();
        assert(!baldosa_native_saved_tour_continuation(no_continuation));
        f.live[0x10ad] = 1;
        f.live[0x1075] = 0;
        // Stock wiped the live row; admission must fail, but the saved
        // identity remains available for the route's ownership recheck.
        assert(!baldosa_native_frontend_tour_continuation(
            baseline, f.live.data(), f.live.size()));
        assert(baldosa_native_saved_tour_continuation(baseline) == expected);
        auto request = f.request();
        request.retired_tour = earned;
        const auto next = baldosa_sram_checkpoint_next(
            baseline, f.live.data(), f.live.size(), std::nullopt, earned);
        assert(next && !next->tour_continuation &&
               next->stock_sram == f.live &&
               next->autosave_generation == baseline.autosave_generation + 1 &&
               next->racer_identity == baseline.racer_identity);
        const auto ordinary = baldosa_sram_checkpoint_next(
            baseline, f.live.data(), f.live.size());
        assert(ordinary && ordinary->tour_continuation == earned);
        assert(!baldosa_sram_checkpoint_next(
            baseline, f.live.data(), f.live.size(), earned, earned));
        assert(!baldosa_sram_checkpoint_next(
            baseline, baseline.stock_sram->data(), kStockSramBytes,
            std::nullopt, earned));
        auto stale = earned;
        stale.qualified[1] = 1;
        assert(!baldosa_sram_checkpoint_next(
            baseline, f.live.data(), f.live.size(), std::nullopt, stale));
        for (const auto offset : {0x0748u, 0x069cu, 0x1075u, 0x1076u, 0x10adu}) {
            auto wrong = f.live;
            wrong[offset] ^= 1;
            assert(!baldosa_sram_checkpoint_next(
                baseline, wrong.data(), wrong.size(), std::nullopt, earned));
        }
        auto forged_baseline = baseline;
        (*forged_baseline.stock_sram)[0x1075] = 0;
        assert(!baldosa_sram_checkpoint_next(
            forged_baseline, f.live.data(), f.live.size(), std::nullopt, earned));
        auto forged_next = *next;
        forged_next.ghost_target = CompletedRunGhostTarget::Previous;
        assert(!decode_baldosa_sram_intent(
            encode_baldosa_sram_intent(baseline, forged_next), baseline.profile_id));
        const auto pending = baldosa_sram_intent_path(f.native_path.parent_path());
        {
            TournamentLaunchPathLock selector(f.root / "host-state-v1.txt", true);
            TournamentLaunchPathLock roster(f.root / "profiles-v1.txt", true);
            TournamentLaunchPathLock profile(f.profile_path, true);
            assert(selector.acquired() && roster.acquired() && profile.acquired());
            assert(prepare_baldosa_sram_intent_under_lock(request) ==
                   BaldosaSramIntentStatus::Prepared);
            const auto intent = read_baldosa_sram_intent(pending, baseline.profile_id);
            assert(intent && intent->previous == baseline && intent->next == *next);
            if (cut != 0) {
                write_raw(f.native_path, f.live);
                assert(!finish_baldosa_sram_intent_under_lock(request));
            }
            if (cut == 2) {
                assert(checkpoint_baldosa_native_profile_sram_under_lock(request) ==
                       BaldosaSramCheckpointStatus::Committed);
                auto wrong = request;
                wrong.retired_tour.reset();
                assert(!finish_baldosa_sram_intent_under_lock(wrong));
                assert(finish_baldosa_sram_intent_under_lock(request));
            }
        }
        if (cut != 2)
            assert(recover_baldosa_sram_intent_on_cold_boot(f.root, baseline.profile_id) ==
                   (cut == 0 ? BaldosaSramIntentStatus::Cleared :
                               BaldosaSramIntentStatus::Reconciled));
        assert(!fs::exists(pending));
        assert(f.read() == (cut == 0 ? baseline : *next));
        assert(baldosa_sram_file_matches_exact(
            f.native_path, f.read().stock_sram->data(), kStockSramBytes));
    }
    // Final award retires only the exact saved 4/5 continuation. Exercise
    // the existing raw/typed crash journal on both sides of publication.
    for (int cut = 0; cut != 3; ++cut) {
        Fixture f(root / ("completed-tour-" + std::to_string(cut)));
        f.live[0x0748] = 0;
        f.live[0x10ad] = 1;
        f.live[0x069c] = 0;
        for (unsigned i = 0; i < 5; ++i) f.live[0x1075 + i] = i < 4 ? 1 : 0;
        const HostTourContinuation earned{0, 0, 0, {1, 1, 1, 1, 0}};
        auto initial = f.request();
        initial.earned_tour = earned;
        write_raw(f.native_path, f.live);
        assert(checkpoint_baldosa_native_profile_sram(initial) ==
               BaldosaSramCheckpointStatus::Committed);
        f.profile = f.read();
        const auto baseline = f.profile;
        f.live[0x069c] = 1;
        for (unsigned i = 0; i < 5; ++i) f.live[0x1075 + i] = 0;
        auto checksum = [](auto& bytes) {
            unsigned sum = 0;
            for (unsigned i = 0x05e8; i < 0x073c; i += 2)
                sum += unsigned(bytes[i]) | (unsigned(bytes[i + 1]) << 8);
            bytes[0x073c] = static_cast<std::uint8_t>(sum);
            bytes[0x073d] = static_cast<std::uint8_t>(sum >> 8);
        };
        checksum(f.live);
        auto request = f.request();
        request.completed_tour = earned;
        const auto next = baldosa_sram_checkpoint_next(
            baseline, f.live.data(), f.live.size(), std::nullopt, std::nullopt, earned);
        assert(next && !next->tour_continuation && next->stock_sram == f.live &&
               next->autosave_generation == baseline.autosave_generation + 1);
        assert(!baldosa_sram_checkpoint_next(
            baseline, f.live.data(), f.live.size()));
        auto unsettled_award = f.live;
        unsettled_award[0x073c] ^= 1;
        assert(!baldosa_sram_checkpoint_next(
            baseline, unsettled_award.data(), unsettled_award.size()));
        unsettled_award[0x10ad] = 0;
        assert(!baldosa_sram_checkpoint_next(
            baseline, unsettled_award.data(), unsettled_award.size()));
        assert(!baldosa_sram_checkpoint_next(
            baseline, f.live.data(), f.live.size(), std::nullopt, earned));
        for (unsigned offset : {0x0748u, 0x069cu, 0x069du, 0x1075u, 0x107au, 0x10adu}) {
            auto wrong = f.live;
            wrong[offset] ^= 1;
            checksum(wrong);
            assert(!baldosa_sram_checkpoint_next(
                baseline, wrong.data(), wrong.size(), std::nullopt, std::nullopt, earned));
        }
        auto wrong_checksum = f.live;
        wrong_checksum[0x073c] ^= 1;
        assert(!baldosa_sram_checkpoint_next(
            baseline, wrong_checksum.data(), wrong_checksum.size(),
            std::nullopt, std::nullopt, earned));
        auto forged = *next;
        forged.ghost_target = CompletedRunGhostTarget::Previous;
        assert(!decode_baldosa_sram_intent(
            encode_baldosa_sram_intent(baseline, forged), baseline.profile_id));
        const auto pending = baldosa_sram_intent_path(f.native_path.parent_path());
        {
            TournamentLaunchPathLock selector(f.root / "host-state-v1.txt", true);
            TournamentLaunchPathLock roster(f.root / "profiles-v1.txt", true);
            TournamentLaunchPathLock profile(f.profile_path, true);
            assert(selector.acquired() && roster.acquired() && profile.acquired());
            assert(prepare_baldosa_sram_intent_under_lock(request) ==
                   BaldosaSramIntentStatus::Prepared);
            const auto intent = read_baldosa_sram_intent(pending, baseline.profile_id);
            assert(intent && intent->previous == baseline && intent->next == *next);
            if (cut != 0) {
                write_raw(f.native_path, f.live);
                assert(!finish_baldosa_sram_intent_under_lock(request));
            }
            if (cut == 2) {
                assert(checkpoint_baldosa_native_profile_sram_under_lock(request) ==
                       BaldosaSramCheckpointStatus::Committed);
                auto wrong = request;
                wrong.completed_tour.reset();
                assert(!finish_baldosa_sram_intent_under_lock(wrong));
                assert(finish_baldosa_sram_intent_under_lock(request));
            }
        }
        if (cut != 2)
            assert(recover_baldosa_sram_intent_on_cold_boot(f.root, baseline.profile_id) ==
                   (cut == 0 ? BaldosaSramIntentStatus::Cleared :
                               BaldosaSramIntentStatus::Reconciled));
        assert(!fs::exists(pending));
        assert(f.read() == (cut == 0 ? baseline : *next));
        assert(baldosa_sram_file_matches_exact(
            f.native_path, f.read().stock_sram->data(), kStockSramBytes));
    }
    // Explicit manual-recovery evidence archives also stay inside the
    // non-ANSI profile root and remain immutable across repeated attempts.
    {
        Fixture f(root / fs::u8path(u8"unicode-manual-路径-🌈"));
        const fs::path profile_dir = f.native_path.parent_path();
        const auto typed = encode_host_profile_state(f.profile);
        const std::string raw(
            reinterpret_cast<const char*>(f.initial.data()), f.initial.size());
        assert(archive_baldosa_manual_sram_choice(
            profile_dir, f.profile, typed, true, raw));
        assert(archive_baldosa_manual_sram_choice(
            profile_dir, f.profile, typed, true, raw));
        const std::string opaque("malformed\0intent", 16);
        assert(archive_baldosa_untrusted_sram_intent(
            profile_dir, f.profile, opaque));
        assert(archive_baldosa_untrusted_sram_intent(
            profile_dir, f.profile, opaque));
        unsigned manual_count = 0, untrusted_count = 0;
        for (const auto& item : fs::directory_iterator(profile_dir)) {
            const auto name = item.path().filename().u8string();
            if (name.rfind("native-sram-manual-archive-", 0) == 0) {
                assert(item.is_regular_file());
                ++manual_count;
            }
            if (name.rfind("native-sram-untrusted-intent-", 0) == 0) {
                assert(item.is_regular_file());
                ++untrusted_count;
            }
        }
        assert(manual_count == 1 && untrusted_count == 1);
    }
    fs::remove_all(root);
    std::puts("PASS: exact native SRAM post-write typed Modern profile CAS; unchanged, selector change, races and invalid saves fail closed");
}
