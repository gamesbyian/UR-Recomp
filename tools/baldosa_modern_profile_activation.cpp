/* Existing Modern product state -> pinned Baldosa host's own SRAM root.
 *
 * No new profile store, loader, router, or file format. The exact
 * after_config hook runs after framework cwd is anchored to the existing
 * per-user root, before RtlReadSram or guest initialization.
 *
 * This is an opt-in native backend integration seam until the existing
 * visible Modern root launches Baldosa itself. It deliberately refuses an
 * incomplete or invalid selected profile instead of silently loading the
 * default/another player's save. New-profile seeding still belongs to the
 * full existing Modern activation transaction.
 */
#include "host_product_store.hpp"
#include "host_profile_runtime.hpp"
#include "host_profile_store.hpp"
#include "host_profile_catalog.hpp"
#include "baldosa_native_profile_sram_checkpoint.hpp"
#include "baldosa_native_sram_recovery.hpp"
#include "baldosa_native_profile_ghost_preference.hpp"
#include "baldosa_native_manual_sram_recovery.hpp"
#include "baldosa_native_profile_path_guard.hpp"
#include "baldosa_native_first_profile.hpp"
#include "baldosa_native_second_profile.hpp"
#include "baldosa_native_existing_profile_next_boot.hpp"
#include "baldosa_native_run_record_admission.hpp"
#include "completed_run_store.hpp"
#include "completed_run_ghost_trace.hpp"
#include "local_multiplayer_match_binding.hpp"
#include "multiplayer_match_record.hpp"
#include "local_tournament_utf8_path.hpp"
extern "C" void ur_baldosa_modern_root_set_racer_name(const char* name);
extern "C" int ur_baldosa_modern_root_practice_active(void);
extern "C" int ur_baldosa_modern_root_restore_practice_on_shutdown(void);
extern "C" int ur_baldosa_modern_root_replay_only_session(void);
extern "C" int ur_baldosa_modern_root_ghost_options_only_session(void);
extern "C" int ur_baldosa_modern_root_switch_only_session(void);
extern "C" int ur_baldosa_modern_root_revoked_join_only_session(void);
extern "C" int ur_baldosa_modern_root_records_only_session(void);
extern "C" int ur_baldosa_modern_root_tour_frontend_only_session(void);

#include <cstdio>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <optional>
#include <memory>
#include <string>
#include <string_view>
#include <utility>
#include <system_error>
#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

extern "C" void RtlSetSaveRoot(const char*);
extern "C" const char* RtlSaveRoot(void);
extern "C" void RtlEnsureSaveDir(void);
extern "C" int RtlWriteSram(void);
extern "C" int ur_baldosa_native_live_rank_save_allowed(void);
extern "C" int ur_baldosa_modern_root_tour_restart_authorized(
    const ur::title::TourProgress*);
extern "C" unsigned char* g_sram;
extern "C" int g_sram_size;

namespace {

std::string g_verified_native_profile_id;
std::filesystem::path g_native_user_root;
std::optional<ur::product::HostProductState> g_launch_global;
std::optional<ur::product::HostProfileState> g_launch_profile;
// Only a successful explicit native X/A existing-P1 transaction may set this.
// A stale external writer can never acquire this in-process authorization.
std::optional<std::string> g_owned_next_boot_profile_id;
std::optional<std::pair<std::uint64_t, std::uint64_t>>
    g_last_published_one_player_event;
std::optional<std::pair<std::uint64_t, std::uint64_t>>
    g_last_published_two_player_event;
// Shutdown-scoped owners of the existing selector, catalog, profile locks.
// Never hold them across gameplay or reacquire them inside the typed CAS.
std::unique_ptr<ur::product::TournamentLaunchPathLock>
    g_native_shutdown_selector_lock;
std::unique_ptr<ur::product::TournamentLaunchPathLock>
    g_native_shutdown_profile_lock;
std::unique_ptr<ur::product::TournamentLaunchPathLock>
    g_native_shutdown_catalog_lock;

// Win32 narrow getenv() uses the active ANSI code page. Preserve the
// native UTF-16 user-data root through profile creation and recovery.
std::optional<std::filesystem::path> native_user_data_root() {
#if defined(_WIN32)
    const wchar_t* value = _wgetenv(L"SNESRECOMP_USER_DATA_DIR");
    if (!value || !*value) return std::nullopt;
    return std::filesystem::path(value);
#else
    const char* value = std::getenv("SNESRECOMP_USER_DATA_DIR");
    if (!value || !*value) return std::nullopt;
    return std::filesystem::path(value);
#endif
}

int reject(const char* why) {
    std::fprintf(stderr, "UR_BALDOSA_NATIVE_PROFILE REJECTED reason=%s\n", why);
    std::fflush(stderr);
    return 0;
}

bool activated() {
    const char* enabled = std::getenv("UR_BALDOSA_MODERN_PROFILE_SELECT");
    const char* mode = std::getenv("UR_EXECUTION_MODE");
    return enabled && std::strcmp(enabled, "1") == 0 &&
        !(mode && std::strcmp(mode, "authentic") == 0);
}

}  // namespace

// This single-use management command belongs to the SAME original Baldosa
// executable and to its normal after_config pre-guest initialization path.
// It can be reached only through an explicit recovery choice; mere startup
// and unrecognized action never replace a save. Exit 89 means a validated
// mutation completed, 88 is a refusal (possibly after a preserved archive),
// and 0 means ordinary gameplay may proceed. Never enter the guest on either
// nonzero return. A separate already-running native process is not reused.
extern "C" int ur_baldosa_modern_run_recovery_command(void) {
    const char* action = std::getenv("UR_BALDOSA_RECOVERY_ACTION");
    if (!action || !*action) return 0;
    if (!activated()) return 88;
    const auto native_root = native_user_data_root();
    if (!native_root || !native_root->is_absolute() ||
        !ur::product::baldosa_native_real_directory(*native_root))
        return 88;
    const std::filesystem::path& user_root = *native_root;
    const char* override_selector = std::getenv("UR_HOST_STATE_PATH");
    if (override_selector && *override_selector &&
        std::strcmp(override_selector, "host-state-v1.txt") != 0)
        return 88;
    const auto global = ur::product::load_host_product_state_file(
        (user_root / "host-state-v1.txt").u8string());
    if (!global.loaded() || !global.state->active_profile_id ||
        !ur::product::is_safe_profile_storage_id(
            *global.state->active_profile_id))
        return 88;
    const auto& active = *global.state->active_profile_id;
    bool committed = false;
    const char* outcome = "refused";
    if (std::strcmp(action, "raw") == 0 ||
        std::strcmp(action, "typed") == 0) {
        const bool raw = std::strcmp(action, "raw") == 0;
        const auto status = ur::product::recover_baldosa_legacy_sram_explicit(
            user_root, active,
            raw ? ur::product::BaldosaManualSramChoice::TrustGuestRaw
                : ur::product::BaldosaManualSramChoice::RestoreCommitted);
        committed =
            status == ur::product::BaldosaManualSramRecoveryStatus::RestoredRaw ||
            status == ur::product::BaldosaManualSramRecoveryStatus::RestoredCommitted ||
            status == ur::product::BaldosaManualSramRecoveryStatus::AlreadyConsistent;
        outcome = raw ? "raw" : "typed";
        std::fprintf(stderr,
            "UR_BALDOSA_RECOVERY_CHOICE choice=%s status=%u "
            "active_profile=%s completed=%d\n",
            outcome, static_cast<unsigned>(status), active.c_str(),
            committed ? 1 : 0);
    } else if (std::strcmp(action, "healthy") == 0) {
        const char* target = std::getenv("UR_BALDOSA_RECOVERY_PROFILE_ID");
        if (!target || !*target ||
            !ur::product::is_safe_profile_storage_id(target))
            return 88;
        const auto result =
            ur::product::select_baldosa_healthy_profile_from_damaged_for_next_boot(
                user_root, active, target);
        committed = result.selected();
        outcome = "healthy";
        std::fprintf(stderr,
            "UR_BALDOSA_RECOVERY_CHOICE choice=healthy status=%u "
            "active_profile=%s next_profile=%s completed=%d\n",
            static_cast<unsigned>(result.status), active.c_str(), target,
            committed ? 1 : 0);
    } else {
        return 88;
    }
    std::fflush(stderr);
    return committed ? 89 : 88;
}

/* Return 1 only when it is safe to enter the normal upstream native host.
 * Callers must fail closed on 0; the guest has not started at this point.
 */
extern "C" int ur_baldosa_modern_try_activate_profile(void) {
    if (!activated()) return 1;

    // The same root the existing portable Windows launcher validates.
    // Do not interpret an executable-relative host-state file as a profile.
    const auto user_root = native_user_data_root();
    if (!user_root)
        return reject("modern_user_root_absent");
    const std::filesystem::path& native_root = *user_root;
    if (!native_root.is_absolute())
        return reject("modern_user_root_not_absolute");

    // The post-save writer uses the canonical selector in this exact root.
    // An alternate selector pathname cannot authorize a native publication.
    const char* override_path = std::getenv("UR_HOST_STATE_PATH");
    if (override_path && *override_path &&
        std::string_view(override_path) != "host-state-v1.txt")
        return reject("noncanonical_selector_override");
    const std::string state_path =
        override_path && *override_path ? override_path : "host-state-v1.txt";
    const auto global =
        ur::product::load_host_product_state_file(state_path);
    if (global.status == ur::product::HostProductLoadStatus::Missing) {
        // Identical to the old Modern host's fresh-install default root.
        RtlSetSaveRoot(nullptr);
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE DEFAULT no_host_state=1\n");
        return 1;
    }
    if (!global.loaded()) return reject("host_state_invalid");

    const auto& id = global.state->active_profile_id;
    if (!id) {
        RtlSetSaveRoot(nullptr);
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE DEFAULT no_active_profile=1\n");
        return 1;
    }

    const auto decision = ur::product::resolve_host_profile_save_root(
        ur::product::ExecutionMode::Modern, id);

    if (!decision.isolated())
        return reject("active_profile_id_invalid");

    // A durable pre-write intent only authorizes the exact original guest
    // SRAM transition whose old typed snapshot is still catalogued. Cold
    // replay occurs before guest boot, under existing product locks.
    const auto recovery =
        ur::product::recover_baldosa_sram_intent_on_cold_boot(
            native_root, *id);
    if (recovery != ur::product::BaldosaSramIntentStatus::NoIntent &&
        recovery != ur::product::BaldosaSramIntentStatus::Cleared &&
        recovery != ur::product::BaldosaSramIntentStatus::Reconciled) {
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE RECOVERY_REJECTED status=%u "
            "raw_and_typed_preserved=1\n",
            static_cast<unsigned>(recovery));
        std::fflush(stderr);
        return reject("native_sram_recovery_unsafe");
    }
    if (recovery == ur::product::BaldosaSramIntentStatus::Cleared) {
        // A crash after intent persistence but BEFORE RtlWriteSram can leave
        // the only durable NEW guest SRAM inside the old/old journal. Archive
        // it before unlink, keep the original typed/raw authoritative, and
        // surface an explicit message instead of silently losing evidence.
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE PREWRITE_GUEST_INTENT_ARCHIVED "
            "uncommitted_guest_sram_preserved=1 "
            "old_raw_and_typed_authoritative=1 no_records=1\n");
        std::fflush(stderr);
    }
    if (recovery == ur::product::BaldosaSramIntentStatus::Reconciled)
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE RECOVERY_RECONCILED "
            "exact_staged_guest_sram=1 no_records=1\n");

    // A regular SRAM file can still be reached through a symlinked parent.
    // Admit the complete existing Modern profile path before reading data.
    if (!ur::product::baldosa_native_selected_profile_paths_are_real(
            native_root, decision.save_root))
        return reject("selected_profile_path_redirected_or_incomplete");
    const std::string profile_path = decision.save_root + "/host-profile.txt";
    const auto profile = ur::product::load_host_profile_state_file(
        ur::product::ExecutionMode::Modern, profile_path, *id);
    if (!profile.loaded())
        return reject("selected_profile_state_missing_or_invalid");

    // A named Modern profile is not a legacy anonymous SRAM slot.
    // The existing visible Modern frontend ALWAYS requires a catalog
    // membership backed by both a racer identity and a stock SRAM snapshot.
    // A partially created, unregistered or identity-less file must not be
    // launched as though it were an authorized active player.
    const auto roster = ur::product::load_host_profile_catalog_file(
        "profiles-v1.txt");
    if (!roster || !ur::product::profile_catalog_authorizes_state(
            *roster, *profile.state))
        return reject("selected_profile_catalog_mismatch");

    // First-activation seeding and profile SRAM synchronization are NOT
    // exposed by this seam yet. Refuse to boot a fresh named profile from
    // empty SRAM or to overwrite an existing progression file by accident.
    // Use only a durable 8 KiB native SRAM image from Modern's real store.
    std::error_code ec;
    const std::filesystem::path sram_path =
        decision.save_root + "/save.srm";
    if (std::filesystem::is_symlink(sram_path, ec) || ec)
        return reject("selected_profile_sram_not_initialized");
    if (!ur::product::baldosa_sram_file_matches_exact(
            sram_path, profile.state->stock_sram->data(),
            ur::product::kStockSramBytes)) {
        // A missing/short initial save is not the same as a full-size raw
        // image contradicting the previously committed Modern profile.
        // Never silently make the raw copy authoritative or repair it:
        // a crash after RtlWriteSram and before typed CAS can cause this,
        // but so can corruption or an out-of-band writer.
        ec.clear();
        if (std::filesystem::is_regular_file(sram_path, ec) && !ec &&
            std::filesystem::file_size(sram_path, ec) ==
                ur::product::kStockSramBytes && !ec) {
            std::fprintf(stderr,
                "UR-BALDOSA-SAVE-MISMATCH: Named racer SRAM differs from "
                "committed profile data. Preserve both files; recovery "
                "requires an explicit decision. No guest started.\n");
            std::fflush(stderr);
        }
        return reject("selected_profile_sram_not_initialized");
    }

    RtlSetSaveRoot(decision.save_root.c_str());
    if (!RtlSaveRoot() ||
        std::string_view(RtlSaveRoot()) != decision.save_root)
        return reject("native_save_root_mismatch");
    RtlEnsureSaveDir();
    g_verified_native_profile_id = *id;
    g_native_user_root = native_root;
    g_launch_global = *global.state;
    g_launch_profile = *profile.state;
    ur_baldosa_modern_root_set_racer_name(
        g_launch_profile->racer_identity->name.c_str());
    std::fprintf(stderr,
        "UR_BALDOSA_NATIVE_PROFILE APPLIED profile=%s root=%s\n",
        id->c_str(), RtlSaveRoot());
    std::fflush(stderr);
    return 1;
}


// First-run Modern preset, committed ONLY for the next native process.
// Never hot-swap the already-running anonymous guest's SRAM or profile root.
extern "C" int ur_baldosa_modern_create_first_preset(unsigned index) {
    if (!activated() || !g_verified_native_profile_id.empty() ||
        g_launch_global || g_launch_profile) return 0;
    const auto user_root = native_user_data_root();
    if (!user_root) return 0;
    auto result =
        ur::product::create_baldosa_first_preset_for_next_boot(*user_root, index);
    if (result.status == ur::product::BaldosaFirstRacerStatus::ExistingData) {
        // A process can die after committing a complete catalog/typed/raw
        // first-racer triplet but BEFORE publishing its active selector.
        // The user's explicit X/preset/A action may finish that transaction
        // only after canonical locks and exact state+SRAM revalidation.
        // Never adopt arbitrary orphan directories or repair corrupt data.
        result = ur::product::recover_baldosa_first_preset_for_next_boot(
            *user_root, index);
    }
    std::fprintf(stderr,
        "UR_BALDOSA_NATIVE_FIRST_RACER status=%u preset=%u id=%s "
        "activation=next_process\n",
        static_cast<unsigned>(result.status), index,
        result.profile_id.c_str());
    if (result.status == ur::product::BaldosaFirstRacerStatus::Recovered)
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_FIRST_RACER_RECOVERY restored=1 "
            "catalog_and_sram_unchanged=1 activation=next_process\n");
    return result.created() ? 1 : 0;
}

// Create one independent stock P2 with canonical Modern typed+raw SRAM.
// No active P1 selector or live cartridge switch. Requires clean new guest
// process before admitting bound paired result identity.
extern "C" int ur_baldosa_modern_create_second_preset(unsigned index) {
    if (!activated() || g_verified_native_profile_id.empty() ||
        !g_launch_global || !g_launch_profile) return 0;
    const auto user_root = native_user_data_root();
    if (!user_root) return 0;
    auto result = ur::product::create_baldosa_second_preset_for_next_boot(
        *user_root, g_verified_native_profile_id, index, true);
    if (result.status == ur::product::BaldosaSecondRacerStatus::ExistingData) {
        // Resume ONLY a complete initial typed/raw P2 whose catalog append
        // was interrupted. Explicit user X/preset/A is required; no directory
        // scan, raw SRAM repair, hot swap or synthetic identity is permitted.
        result = ur::product::recover_baldosa_second_preset_for_next_boot(
            *user_root, g_verified_native_profile_id, index, true);
    }
    if (result.status == ur::product::BaldosaSecondRacerStatus::Recovered)
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_SECOND_RACER_RECOVERY restored=1 "
            "catalog_only=1 p1_unchanged=1 activation=next_process\n");
    std::fprintf(stderr,
        "UR_BALDOSA_NATIVE_SECOND_RACER status=%u preset=%u id=%s "
        "activation=next_process\n",
        static_cast<unsigned>(result.status), index,
        result.profile_id.c_str());
    return result.created() ? 1 : 0;
}

// User-confirmed X/A selection of an ALREADY EXISTING catalogued racer.
// The production profile transaction locks selector/catalog/typed/raw and
// updates ONLY the next-boot selector. Live guest SRAM remains old P1, so
// the native root must latch no-new-races until process restart.
extern "C" int ur_baldosa_modern_select_existing_p1_next_boot(
    const char* requested_profile) {
    using namespace ur::product;
    if (!activated() || !requested_profile || !*requested_profile ||
        !is_safe_profile_storage_id(requested_profile) ||
        g_verified_native_profile_id.empty() || !g_launch_global ||
        !g_launch_profile || g_native_user_root.empty())
        return 0;
    const auto selected = select_baldosa_existing_profile_for_next_boot(
        g_native_user_root, g_verified_native_profile_id,
        requested_profile, false, true); // validate only; queue until safe shutdown
    std::fprintf(stderr,
        "UR_BALDOSA_NATIVE_P1_SWITCH status=%u from=%s to=%s "
        "activation=next_process\n",
        static_cast<unsigned>(selected.status),
        g_verified_native_profile_id.c_str(), requested_profile);
    if (selected.selected()) g_owned_next_boot_profile_id = requested_profile;
    return selected.selected() ? 1 : 0;
}

// Read-only admission used solely to display P2 profile choices in the
// real native root. A catalog name is not enough: the opponent must have
// independently initialized typed identity and exactly matching raw SRAM.
// This does not authorize a future result or cache a file capability; the
// pair writer must revalidate under its own selector/profile OS locks.
extern "C" int ur_baldosa_modern_profile_can_join_opponent(
    const ur::product::HostProfileCatalogEntry* entry) {
    namespace fs = std::filesystem;
    using namespace ur::product;
    if (!entry || !activated() || !g_launch_global ||
        !g_launch_profile || g_verified_native_profile_id.empty() ||
        g_native_user_root.empty() ||
        entry->profile_id == g_verified_native_profile_id ||
        !is_safe_profile_storage_id(entry->profile_id) ||
        !valid_racer_identity(entry->identity))
        return 0;
    const auto location = resolve_host_profile_save_root(
        ExecutionMode::Modern, entry->profile_id);
    if (!location.isolated()) return 0;
    const auto root = g_native_user_root / location.save_root;
    // Same canonical profile-path admission as P1 native boot and writer.
    if (!baldosa_native_selected_profile_paths_are_real(
            g_native_user_root, location.save_root)) return 0;
    const auto profile = load_host_profile_state_file(
        ExecutionMode::Modern, (root / "host-profile.txt").u8string(),
        entry->profile_id);
    if (!profile.loaded() ||
        !catalog_entry_matches_profile_state(*entry, *profile.state) ||
        !profile.state->stock_sram)
        return 0;
    return baldosa_sram_file_matches_exact(
        root / "save.srm", profile.state->stock_sram->data(),
        kStockSramBytes) ? 1 : 0;
}

// A named Modern player is not safe to start another race if an external
// instance changed the selected catalog, typed profile or raw SRAM after
// this native process booted. Reuse the original canonical CAS preflight and
// nonblocking OS leases; never write/save anything during this check.
// Anonymous and Authentic stock play retain their existing execution path.
// Profile-local preference is available only to the currently loaded named
// Modern career. The setter changes only the typed Ghost target and adopts
// the exact committed snapshot for later native result/save CAS.
extern "C" int ur_baldosa_modern_profile_get_ghost_target(void) {
    if (!activated() || !g_launch_profile ||
        g_verified_native_profile_id.empty() ||
        g_verified_native_profile_id != g_launch_profile->profile_id ||
        ur_baldosa_modern_root_practice_active() ||
        ur_baldosa_modern_root_replay_only_session()) return -1;
    return static_cast<int>(g_launch_profile->ghost_target);
}
extern "C" int ur_baldosa_modern_profile_set_ghost_target(int target) {
    using namespace ur::product;
    if (!activated() || !g_launch_global || !g_launch_profile ||
        g_verified_native_profile_id.empty() || g_native_user_root.empty() ||
        g_verified_native_profile_id != g_launch_profile->profile_id ||
        ur_baldosa_modern_root_practice_active() ||
        ur_baldosa_modern_root_replay_only_session() ||
        g_native_shutdown_selector_lock || g_native_shutdown_catalog_lock ||
        g_native_shutdown_profile_lock || g_owned_next_boot_profile_id ||
        !g_sram || g_sram_size != static_cast<int>(kStockSramBytes) ||
        target < 0 || target > 2) return 0;
    const BaldosaSramCheckpoint request{
        g_native_user_root, *g_launch_global, *g_launch_profile,
        g_sram, static_cast<std::size_t>(g_sram_size)};
    auto next = set_baldosa_native_profile_ghost_target(
        request, static_cast<CompletedRunGhostTarget>(target));
    if (!next) return 0;
    g_launch_profile = std::move(next);
    return 1;
}

extern "C" int ur_baldosa_modern_profile_can_begin_race(void) {
    using namespace ur::product;
    if (!activated() || g_verified_native_profile_id.empty()) return 1;
    if (!g_launch_global || !g_launch_profile ||
        !g_launch_profile->stock_sram || g_native_user_root.empty() ||
        !g_sram || g_sram_size != static_cast<int>(kStockSramBytes))
        return 0;
    const auto location = resolve_host_profile_save_root(
        ExecutionMode::Modern, g_verified_native_profile_id);
    if (!location.isolated() ||
        !baldosa_native_selected_profile_paths_are_real(
            g_native_user_root, location.save_root)) return 0;
    const auto typed_path = g_native_user_root / location.save_root /
                            "host-profile.txt";
    TournamentLaunchPathLock selector(
        (g_native_user_root / "host-state-v1.txt"), true);
    if (!selector.acquired()) return 0;
    TournamentLaunchPathLock roster(
        (g_native_user_root / "profiles-v1.txt"), true);
    if (!roster.acquired()) return 0;
    TournamentLaunchPathLock profile(typed_path, true);
    if (!profile.acquired() ||
        !baldosa_native_selected_profile_paths_are_real(
            g_native_user_root, location.save_root)) return 0;
    const BaldosaSramCheckpoint source{
        g_native_user_root, *g_launch_global, *g_launch_profile,
        g_sram, static_cast<std::size_t>(g_sram_size)};
    if (baldosa_sram_checkpoint_preflight_under_lock(source))
        return 0;
    return baldosa_sram_file_matches_exact(
        g_native_user_root / location.save_root / "save.srm",
        g_launch_profile->stock_sram->data(), kStockSramBytes) ? 1 : 0;
}

// Play captures this exact earned continuation before any stock navigation.
// Rechecking ownership after rider confirmation must use the saved source,
// not the temporarily wiped live flags. Both calls reuse canonical leases.
extern "C" int ur_baldosa_modern_profile_frontend_tour(
    ur::title::TourProgress* out) {
    using namespace ur::product;
    // Tri-state: no persisted continuation, admitted continuation, or a
    // persisted continuation that cannot currently be admitted. The last
    // must not fall through to a destructive stock rider confirmation.
    if (!g_launch_profile || !g_launch_profile->tour_continuation) return 0;
    if (!out || !activated() || g_verified_native_profile_id.empty() ||
        g_owned_next_boot_profile_id ||
        ur_baldosa_modern_root_practice_active() ||
        !ur_baldosa_modern_profile_can_begin_race()) return -1;
    const auto progress = baldosa_native_frontend_tour_continuation(
        *g_launch_profile, g_sram, static_cast<std::size_t>(g_sram_size));
    if (!progress) return -1;
    *out = *progress;
    return 1;
}

extern "C" int ur_baldosa_modern_profile_tour_route_owner(
    const ur::title::TourProgress* expected) {
    using namespace ur::product;
    if (!expected || !activated() || g_verified_native_profile_id.empty() ||
        !g_launch_profile || g_owned_next_boot_profile_id ||
        ur_baldosa_modern_root_practice_active() ||
        !ur_baldosa_modern_profile_can_begin_race()) return 0;
    const auto progress = baldosa_native_saved_tour_continuation(*g_launch_profile);
    return progress && *progress == *expected ? 1 : 0;
}

// Read-only native Modern root adapter: expose only the verified profile's
// canonical archive directory. Never infer identity from a display name or
// enumerate a different root. Records inspection has NO write authority.
// Source-authenticated P1 result -> existing immutable Records writer.
// A synthetic result, default save, stale selector or lost profile must not
// acquire a write capability. Guest result and input sampling remain elsewhere.
extern "C" int ur_baldosa_modern_publish_settled_one_player_run(
    const ur::product::BaldosaSettledResult* result) {
    namespace fs = std::filesystem;
    if (!result || ur_baldosa_modern_root_practice_active() ||
        !activated() || g_verified_native_profile_id.empty() ||
        !g_launch_global || !g_launch_profile || g_native_user_root.empty() ||
        !g_sram ||
        g_sram_size != static_cast<int>(ur::product::kStockSramBytes))
        return 0;
    if (result->kind !=
        ur::product::BaldosaSettledResultKind::TimedOnePlayerRace)
        return 0;
    const auto event = std::make_pair(
        result->first_race_host_frame, result->observed_result_host_frame);
    if (g_last_published_one_player_event == event) return 0;
    const auto run = ur::product::assemble_baldosa_native_run_record(
        *result, {true, false});
    if (!run || g_verified_native_profile_id != g_launch_profile->profile_id ||
        !ur::product::is_safe_profile_storage_id(g_verified_native_profile_id))
        return 0;

    const auto selected_root = ur::product::resolve_host_profile_save_root(
        ur::product::ExecutionMode::Modern, g_verified_native_profile_id);
    if (!selected_root.isolated()) return 0;
    const fs::path profile_root = g_native_user_root / selected_root.save_root;
    const fs::path profile_path = profile_root / "host-profile.txt";
    // Refuse redirected P1 profile path before acquiring any lock handles.
    if (!ur::product::baldosa_native_selected_profile_paths_are_real(
            g_native_user_root, selected_root.save_root)) return 0;
    ur::product::TournamentLaunchPathLock selector(
        (g_native_user_root / "host-state-v1.txt"), true);
    if (!selector.acquired()) return 0;
    ur::product::TournamentLaunchPathLock roster(
        (g_native_user_root / "profiles-v1.txt"), true);
    if (!roster.acquired()) return 0;
    ur::product::TournamentLaunchPathLock profile(profile_path, true);
    if (!profile.acquired()) return 0;
    if (!ur::product::baldosa_native_selected_profile_paths_are_real(
            g_native_user_root, selected_root.save_root)) return 0;

    // Recheck all three typed sources while their existing nonblocking OS
    // leases remain owned across immutable run publication.
    const ur::product::BaldosaSramCheckpoint selected{
        g_native_user_root, *g_launch_global, *g_launch_profile,
        g_sram, static_cast<std::size_t>(g_sram_size)};
    if (ur::product::baldosa_sram_checkpoint_preflight_under_lock(selected))
        return 0;
    if (!ur::product::baldosa_sram_file_matches_exact(
            profile_root / "save.srm",
            g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes))
        return 0;

    // Refuse preexisting symlinked Records roots or profile directories.
    // This is an explicit no-follow preflight atop the canonical append
    // writer; it does not claim race-free path opening against malicious
    // directory replacements by an uncooperating process.
    const fs::path parent = g_native_user_root / "runs";
    const fs::path directory = parent / g_verified_native_profile_id;
    const auto safe_directory = [](const fs::path& candidate) {
        std::error_code ec;
        // Inspect the entry, not its target: exists() follows a dangling
        // symlink and wrongly accepts it as an absent first-run directory.
        const auto status = fs::symlink_status(candidate, ec);
        if (status.type() == fs::file_type::not_found)
            return !ec || ec == std::errc::no_such_file_or_directory;
        return !ec && !fs::is_symlink(status) &&
               fs::is_directory(status);
    };
    if (!safe_directory(parent) || !safe_directory(directory)) return 0;

    std::string path, detail;
    if (!ur::product::append_completed_run_record(
            directory.u8string(), *run, &path, &detail)) {
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_RUN PUBLISH_REJECTED reason=%s\n",
            detail.c_str());
        std::fflush(stderr);
        return 0;
    }
    g_last_published_one_player_event = event;
    // The archive is already committed under the named-profile leases.
    // Optional presentation failure must not change its result authority.
    if (!result->ghost_samples.empty()) {
        ur::product::CompletedRunGhostTrace trace;
        trace.run_artifact_checksum = ur::product::completed_run_record_artifact_checksum(*run);
        trace.samples = result->ghost_samples;
        std::string ghost_detail;
        const bool saved = ur::product::validate_completed_run_ghost_trace(
            trace, &*run, &ghost_detail) &&
            ur::product::save_completed_run_ghost_trace_file(
                path + ".urghost", trace, &ghost_detail);
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_GHOST saved=%d samples=%zu reason=%s\n",
            saved ? 1 : 0, trace.samples.size(), ghost_detail.c_str());
    }
    std::fprintf(stderr,
        "UR_BALDOSA_NATIVE_RUN CAPTURED=1 mode=race-1p "
        "profile=%s course=%s input_frames=%llu inputs=%zu path=%s\n",
        g_verified_native_profile_id.c_str(),
        run->provenance.course_id.c_str(),
        static_cast<unsigned long long>(run->frame_count),
        run->inputs.size(), path.c_str());
    std::fflush(stderr);
    return 1;
}

// Publish only an actual stock 2P Race result that belongs to two named
// profiles explicitly confirmed by distinct real host gamepad seats.
// The root's borrowed entries are NEVER sufficient authority by themselves:
// re-read all current persisted identities under the same canonical OS locks
// used by the existing 1P run and native SRAM publication paths.
// Return the exact committed run path to the host that owns the live attempt.
// No archive scan, and no stale identity on a rejected/duplicate publication.
extern "C" int ur_baldosa_modern_publish_settled_two_player_match_with_path(
    const ur::product::BaldosaSettledResult* result,
    const ur::product::HostProfileCatalogEntry* p1,
    const ur::product::HostProfileCatalogEntry* p2,
    std::string* committed_run_path) {
    if (committed_run_path) committed_run_path->clear();
    namespace fs = std::filesystem;
    using namespace ur::product;
    if (!result || !p1 || !p2 || !activated() || !g_launch_global ||
        !g_launch_profile || g_native_user_root.empty() ||
        g_verified_native_profile_id.empty() ||
        result->kind != BaldosaSettledResultKind::OrdinaryTwoPlayerRace ||
        !result->two_player || !g_sram ||
        g_sram_size != static_cast<int>(kStockSramBytes) ||
        p1->profile_id != g_verified_native_profile_id ||
        p1->profile_id != g_launch_profile->profile_id ||
        !g_launch_profile->racer_identity ||
        !(p1->identity == *g_launch_profile->racer_identity))
        return 0;
    const auto event = std::make_pair(
        result->first_race_host_frame, result->observed_result_host_frame);
    if (g_last_published_two_player_event == event) return 0;
    const auto course = UrUniracersCourseIdentity{1, result->course_index};
    const auto bound = bind_local_multiplayer_match_context(
        *result->two_player, *p1, *p2, course);
    if (!bound.bound()) return 0;
    const auto run = assemble_baldosa_native_run_record(
        *result, {true, true});
    if (!run) return 0;
    const auto match = make_multiplayer_match_record(
        *run, *bound.context);
    if (!match) return 0;

    const auto first = resolve_host_profile_save_root(
        ExecutionMode::Modern, p1->profile_id);
    const auto second = resolve_host_profile_save_root(
        ExecutionMode::Modern, p2->profile_id);
    if (!first.isolated() || !second.isolated()) return 0;
    const fs::path first_root = g_native_user_root / first.save_root;
    const fs::path second_root = g_native_user_root / second.save_root;
    const fs::path first_state = first_root / "host-profile.txt";
    const fs::path second_state = second_root / "host-profile.txt";
    // The common no-follow check covers both participants before any
    // profile lock handle is opened, including dangling parent symlinks.
    if (!baldosa_native_selected_profile_paths_are_real(
            g_native_user_root, first.save_root) ||
        !baldosa_native_selected_profile_paths_are_real(
            g_native_user_root, second.save_root))
        return 0;
    TournamentLaunchPathLock selector(
        (g_native_user_root / "host-state-v1.txt"), true);
    if (!selector.acquired()) return 0;
    TournamentLaunchPathLock catalog(
        (g_native_user_root / "profiles-v1.txt"), true);
    if (!catalog.acquired()) return 0;
    TournamentLaunchPathLock profile1(first_state, true);
    if (!profile1.acquired()) return 0;
    TournamentLaunchPathLock profile2(second_state, true);
    if (!profile2.acquired()) return 0;
    if (!baldosa_native_selected_profile_paths_are_real(
            g_native_user_root, first.save_root) ||
        !baldosa_native_selected_profile_paths_are_real(
            g_native_user_root, second.save_root))
        return 0;

    // Still-authorized P1 has the exact selector, catalog, typed profile and
    // raw named SRAM from process start. Do not replace it with new metadata.
    const BaldosaSramCheckpoint selected{
        g_native_user_root, *g_launch_global, *g_launch_profile,
        g_sram, static_cast<std::size_t>(g_sram_size)};
    if (baldosa_sram_checkpoint_preflight_under_lock(selected))
        return 0;
    if (!baldosa_sram_file_matches_exact(
            first_root / "save.srm",
            g_launch_profile->stock_sram->data(), kStockSramBytes))
        return 0;
    const auto roster = load_host_profile_catalog_file(
        (g_native_user_root / "profiles-v1.txt").u8string());
    const auto opponent = load_host_profile_state_file(
        ExecutionMode::Modern, second_state.u8string(), p2->profile_id);
    if (!roster || !opponent.loaded() ||
        !catalog_entry_matches_profile_state(*p1, *g_launch_profile) ||
        !catalog_entry_matches_profile_state(*p2, *opponent.state) ||
        !profile_catalog_authorizes_state(*roster, *g_launch_profile) ||
        !profile_catalog_authorizes_state(*roster, *opponent.state) ||
        !opponent.state->stock_sram ||
        !baldosa_sram_file_matches_exact(
            second_root / "save.srm",
            opponent.state->stock_sram->data(), kStockSramBytes))
        return 0;

    // One canonical namespace and one two-artifact atomic commit. Reject
    // substituted shared Records directories, including broken symlinks.
    const fs::path archive = g_native_user_root / "multiplayer-runs";
    std::error_code ec;
    const auto status = fs::symlink_status(archive, ec);
    if (ec && ec != std::errc::no_such_file_or_directory) return 0;
    if (status.type() != fs::file_type::not_found &&
        (fs::is_symlink(status) || !fs::is_directory(status))) return 0;
    std::string path, detail;
    if (!append_multiplayer_match_pair(
            archive.u8string(), *run, *match, &path, &detail)) {
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_MATCH PUBLISH_REJECTED reason=%s\n",
            detail.c_str());
        return 0;
    }
    g_last_published_two_player_event = event;
    std::fprintf(stderr,
        "UR_BALDOSA_NATIVE_MATCH CAPTURED=1 profile1=%s profile2=%s "
        "course=%s frames=%llu path=%s\n",
        p1->profile_id.c_str(), p2->profile_id.c_str(),
        run->provenance.course_id.c_str(),
        static_cast<unsigned long long>(run->frame_count),
        path.c_str());
    if (committed_run_path) committed_run_path->swap(path);
    return 1;
}

extern "C" int ur_baldosa_modern_publish_settled_two_player_match(
    const ur::product::BaldosaSettledResult* result,
    const ur::product::HostProfileCatalogEntry* p1,
    const ur::product::HostProfileCatalogEntry* p2) {
    return ur_baldosa_modern_publish_settled_two_player_match_with_path(
        result, p1, p2, nullptr);
}

// The existing product's single shared ordinary-2P match archive is
// user-rooted (not inside either player's SRAM or 1P run directory).
// This is read-only from native Records; no 2P publication authority.
extern "C" const char*
ur_baldosa_modern_profile_multiplayer_records_directory(void) {
    static std::string path;
    if (!activated() || g_verified_native_profile_id.empty() ||
        g_native_user_root.empty()) return nullptr;
    path = (g_native_user_root / "multiplayer-runs").u8string();
    return path.c_str();
}

// The native Modern root must read the same absolute catalog already
// verified by profile activation. No cwd-relative second profile namespace.
extern "C" const char* ur_baldosa_modern_profile_catalog_path(void) {
    static std::string path;
    if (!activated() || g_verified_native_profile_id.empty() ||
        g_native_user_root.empty()) return nullptr;
    path = (g_native_user_root / "profiles-v1.txt").u8string();
    return path.c_str();
}

extern "C" const char* ur_baldosa_modern_profile_selected_id(void) {
    return activated() && !g_verified_native_profile_id.empty()
        ? g_verified_native_profile_id.c_str() : nullptr;
}

extern "C" const char* ur_baldosa_modern_profile_records_directory(void) {
    static std::string path;
    if (!activated() || g_verified_native_profile_id.empty() ||
        g_native_user_root.empty()) return nullptr;
    path = (g_native_user_root / "runs" /
            g_verified_native_profile_id).u8string();
    return path.c_str();
}


/* Called through the original game's optional title before_run_frame hook.
 * At this point the native host has called RtlReadSram from the selected
 * profile root, but has not run the first guest simulation frame yet.
 * Diagnostics only; zero guest writes, enabled solely by QA environment.
 */
extern "C" void ur_baldosa_modern_profile_before_run_frame(void) {
    static bool witnessed = false;
    const char* probe = std::getenv("UR_BALDOSA_PROFILE_BOOT_SRAM_WITNESS");
    if (witnessed || !probe || std::strcmp(probe, "1") != 0 ||
        !activated() || g_verified_native_profile_id.empty()) return;
    witnessed = true;
    if (!g_sram ||
        g_sram_size != static_cast<int>(ur::product::kStockSramBytes)) {
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE BOOT_SRAM_FAIL missing_or_wrong_size\n");
        std::abort();
    }
    std::uint32_t hash = 2166136261u;
    for (int i = 0; i < g_sram_size; ++i) {
        hash ^= g_sram[i];
        hash *= 16777619u;
    }
    std::fprintf(stderr,
        "UR_BALDOSA_NATIVE_PROFILE BOOT_SRAM profile=%s bytes=%d fnv=%08x\n",
        g_verified_native_profile_id.c_str(), g_sram_size,
        static_cast<unsigned>(hash));
    std::fflush(stderr);
}


// Called by the pinned framework immediately BEFORE its real RtlWriteSram.
// This eliminates the previous selector-change race where raw 8-KiB SRAM was
// written before the Modern CAS checked which profile still owned the slot.
// Successful preflight keeps the existing selector OS lock through the native
// write and the one typed post-save publication. No save or metadata mutation
// happens when selection/profile/catalog authority has been lost.
static int before_native_save(bool live,
    std::optional<ur::product::HostTourContinuation> earned = std::nullopt,
    std::optional<ur::product::HostTourContinuation> retired = std::nullopt,
    std::optional<ur::product::HostTourContinuation> completed = std::nullopt) {
    // The first-party Quick Practice contract owns a temporary SRAM image
    // and scratch save root. BEFORE any ordinary native RtlWriteSram, return
    // to the exact active P1/anonymous original SRAM and save-root bytes.
    // A failed restore rejects the write instead of committing practice
    // medals to the player's actual profile.
    if (completed && (!live || earned || retired || !activated() ||
                      g_verified_native_profile_id.empty()))
        return reject("live_completion_no_career_authority");
    if (retired) {
        const ur::title::TourProgress progress{
            retired->rider_index, retired->tour_row, retired->medal_value,
            retired->qualified};
        // Explicit, settled Restart is the only frontend action allowed to
        // publish a live retirement before handing career input to the guest.
        if (!live || earned || !activated() ||
            g_verified_native_profile_id.empty() ||
            !ur_baldosa_modern_root_tour_restart_authorized(&progress) ||
            ur_baldosa_modern_root_practice_active() ||
            g_owned_next_boot_profile_id)
            return reject("live_restart_no_route_authority");
    } else if (live) {
        if (!ur_baldosa_native_live_rank_save_allowed() ||
            ur_baldosa_modern_root_practice_active() ||
            ur_baldosa_modern_root_replay_only_session() ||
            ur_baldosa_modern_root_records_only_session() ||
            ur_baldosa_modern_root_ghost_options_only_session() ||
            ur_baldosa_modern_root_switch_only_session() ||
            ur_baldosa_modern_root_revoked_join_only_session() ||
            g_owned_next_boot_profile_id)
            return reject("live_save_no_career_authority");
    } else if (!ur_baldosa_modern_root_restore_practice_on_shutdown()) {
        return reject("practice_sram_restore_failed");
    }
    if (!activated() || g_verified_native_profile_id.empty()) return 1;
    if (g_native_shutdown_selector_lock || g_native_shutdown_catalog_lock ||
        g_native_shutdown_profile_lock)
        return reject("save_lease_reentry");
    if (!g_launch_global || !g_launch_profile ||
        g_native_user_root.empty() || !g_sram ||
        g_sram_size != static_cast<int>(ur::product::kStockSramBytes))
        return reject("save_preflight_missing_context");

    const auto profile_root = ur::product::resolve_host_profile_save_root(
        ur::product::ExecutionMode::Modern, g_verified_native_profile_id);
    if (!profile_root.isolated() ||
        (live && (!RtlSaveRoot() ||
                  std::string_view(RtlSaveRoot()) != profile_root.save_root)))
        return reject("save_profile_root_invalid");
    if (!ur::product::baldosa_native_selected_profile_paths_are_real(
            g_native_user_root, profile_root.save_root))
        return reject("save_profile_path_redirected_or_incomplete");
    // Keep native UTF-16 paths for Win32 OS locks; narrow paths use ACP.
    auto candidate = std::make_unique<ur::product::TournamentLaunchPathLock>(
        (g_native_user_root / "host-state-v1.txt"), true);
    if (!candidate->acquired())
        return reject("save_selector_lock_unavailable");
    // The existing selector, catalog and profile CAS writers own distinct
    // persistent OS locks. Acquire nonblocking in canonical order and retain
    // all three until the raw SRAM write and typed publication have finished.
    auto catalog_candidate =
        std::make_unique<ur::product::TournamentLaunchPathLock>(
            (g_native_user_root / "profiles-v1.txt"), true);
    if (!catalog_candidate->acquired())
        return reject("save_catalog_lock_unavailable");
    const auto profile_path = g_native_user_root /
        profile_root.save_root / "host-profile.txt";
    auto profile_candidate =
        std::make_unique<ur::product::TournamentLaunchPathLock>(
            profile_path, true);
    if (!profile_candidate->acquired())
        return reject("save_profile_lock_unavailable");
    if (!ur::product::baldosa_native_selected_profile_paths_are_real(
            g_native_user_root, profile_root.save_root))
        return reject("save_profile_path_changed_under_lock");
    const ur::product::BaldosaSramCheckpoint request{
        g_native_user_root, *g_launch_global, *g_launch_profile,
        g_sram, static_cast<std::size_t>(g_sram_size), earned, retired, completed};
    if (const auto error =
            ur::product::baldosa_sram_checkpoint_preflight_under_lock(request)) {
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE PREFLIGHT_REJECTED status=%u\n",
            static_cast<unsigned>(*error));
        std::fflush(stderr);
        return 0;
    }
    // The selected profile's raw 8-KiB disk image must still agree with its
    // launch-time typed baseline BEFORE the original RtlWriteSram overwrites
    // it. Neither an external raw writer nor a swapped symlink is trusted.
    // This is deliberately a pre-write check; post-write compares guest SRAM.
    const auto sram_path = g_native_user_root /
        profile_root.save_root / "save.srm";
    if (!ur::product::baldosa_sram_file_matches_exact(
            sram_path, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes))
        return reject("save_baseline_mismatch");
    // A pure archive visit owns no career write. Even a byte-identical raw
    // save can rotate save.srm.bak; skip the framework write entirely after
    // the canonical lease and raw/typed preflight. Local RAII leases release
    // on return; no intent, checkpoint or deferred selector is published.
    if (ur_baldosa_modern_root_records_only_session()) {
        const bool changed = std::memcmp(g_sram, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes) != 0;
        std::memcpy(g_sram, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes);
        std::fprintf(stderr,
            "UR_BALDOSA_RECORDS_ONLY career_baseline_preserved=1 discarded_background_delta=%d raw_write_skipped=1\n",
            changed ? 1 : 0);
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT profile=%s status=unchanged\n",
            g_verified_native_profile_id.c_str());
        return 2;  // validated read-only shutdown; no RtlWriteSram or finish
    }
    // Declining or interrupting an earned tour, or simply leaving the title
    // idle, owns no career write. The original attract can change the live
    // rider and mode long after a panel closes. Preserve the exact durable
    // source under the same selector/catalog/profile lease as Records.
    // Do not suppress an authorized LIVE Restart publication.
    if (!live && g_launch_profile->tour_continuation &&
        ur_baldosa_modern_root_tour_frontend_only_session()) {
        const bool changed = std::memcmp(g_sram, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes) != 0;
        std::memcpy(g_sram, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes);
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_TOUR frontend_baseline_preserved=1 discarded_background_delta=%d raw_write_skipped=1\n",
            changed ? 1 : 0);
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT profile=%s status=unchanged\n",
            g_verified_native_profile_id.c_str());
        return 2;
    }
    // The stock guest can mutate live SRAM while the host owns the title/menu
    // before a replay begins. The sandbox restores that live snapshot, not the
    // persisted career baseline. In a replay-only session, no career handoff
    // has occurred, so do not publish those incidental mutations. Use the
    // already-verified launch baseline under the existing save leases, and
    // leave normal career-then-replay sessions on their live restored bytes.
    if (ur_baldosa_modern_root_replay_only_session()) {
        const bool changed = std::memcmp(g_sram, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes) != 0;
        std::memcpy(g_sram, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes);
        std::fprintf(stderr, "UR_BALDOSA_PRIVATE_REPLAY career_baseline_preserved=1 discarded_background_delta=%d\\n",
            changed ? 1 : 0);
    }
    // A cold Modern title may autonomously mutate guest SRAM before the
    // player visits Ghost Options. That menu changes only typed preference;
    // do not publish incidental guest bytes without stock career handoff.
    // As with private replay, restore only the already CAS-verified baseline
    // under all three save leases, retaining the committed Ghost preference.
    if (ur_baldosa_modern_root_ghost_options_only_session()) {
        const bool changed = std::memcmp(g_sram, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes) != 0;
        std::memcpy(g_sram, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes);
        std::fprintf(stderr,
            "UR_BALDOSA_GHOST_OPTIONS career_baseline_preserved=1 discarded_background_delta=%d\n",
            changed ? 1 : 0);
    }
    // A next-boot selector queued in the Modern frontend has no stock
    // career handoff. Preserve the validated retiring profile's baseline,
    // rather than publishing incidental title/menu SRAM. The ordinary
    // locked native save and subsequent selector transaction still run.
    if (ur_baldosa_modern_root_switch_only_session()) {
        const bool changed = std::memcmp(g_sram, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes) != 0;
        std::memcpy(g_sram, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes);
        std::fprintf(stderr,
            "UR_BALDOSA_PROFILE_SWITCH career_baseline_preserved=1 discarded_background_delta=%d\n",
            changed ? 1 : 0);
    }
    // Rejected frontend joins have no stock career authority either.
    if (ur_baldosa_modern_root_revoked_join_only_session()) {
        const bool changed = std::memcmp(g_sram, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes) != 0;
        std::memcpy(g_sram, g_launch_profile->stock_sram->data(),
            ur::product::kStockSramBytes);
        std::fprintf(stderr,
            "UR_BALDOSA_REVOKED_JOIN career_baseline_preserved=1 discarded_background_delta=%d\n",
            changed ? 1 : 0);
    }
    // Sync the authorized old/new typed snapshots before any native raw
    // write. A preexisting intent is *never* replaced by a new attempt.
    // Preserve the historical _Exit(86) *unjournaled* Windows fault witness.
    // This is QA-only and must be paired with the existing explicit process
    // death switch. Production never skips a changed-SRAM intent.
    const char* legacy = std::getenv("UR_BALDOSA_QA_LEGACY_UNJOURNALED_CRASH");
    const char* fault = std::getenv("UR_BALDOSA_QA_CRASH_AFTER_NATIVE_SRAM_WRITE");
    const bool legacy_qa_crash = !live && legacy && std::strcmp(legacy, "1") == 0 &&
        fault && std::strcmp(fault, "1") == 0;
    if (!legacy_qa_crash) {
        const auto intent =
            ur::product::prepare_baldosa_sram_intent_under_lock(request);
        if (intent != ur::product::BaldosaSramIntentStatus::Prepared &&
            intent != ur::product::BaldosaSramIntentStatus::NoIntent)
            return reject("native_sram_intent_not_durable");
        // QA only: original native guest reached its legitimate save point,
        // and durable old/new intent exists, but RtlWriteSram has NOT been
        // invoked. A next cold boot must ARCHIVE this uncommitted new-guest
        // intent, retaining its exact 8192-byte SRAM for forensic recovery,
        // while keeping the old typed/raw authoritative. No auto-promotion.
        const char* pre_raw_cut =
            std::getenv("UR_BALDOSA_QA_CRASH_AFTER_INTENT_BEFORE_RAW");
        if (!live && intent == ur::product::BaldosaSramIntentStatus::Prepared &&
            pre_raw_cut && std::strcmp(pre_raw_cut, "1") == 0) {
            std::fprintf(stderr,
                "UR_BALDOSA_NATIVE_PROFILE QA_CRASH_PRE_RAW "
                "exit=84 intent_durable=1 raw_not_written=1\n");
            std::fflush(stderr);
            std::_Exit(84);
        }
    }
    g_native_shutdown_selector_lock = std::move(candidate);
    g_native_shutdown_catalog_lock = std::move(catalog_candidate);
    g_native_shutdown_profile_lock = std::move(profile_candidate);
    return 1;
}


// Invoked only after the existing native RtlWriteSram, whether at shutdown
// or after a source-observed, settled stock Circuit result.
// The existing typed Modern CAS/selector lock remains the only publication
// authority. This cannot manufacture Records, a run, or a progression medal.
static int finish_native_save(int saved, bool live,
    std::optional<ur::product::HostTourContinuation> earned = std::nullopt,
    std::optional<ur::product::HostTourContinuation> retired = std::nullopt,
    std::optional<ur::product::HostTourContinuation> completed = std::nullopt) {
    if (!activated() || g_verified_native_profile_id.empty()) return saved ? 1 : 0;
    // Release on EVERY path, including native write failure. This local RAII
    // owner holds the selector lease through the typed CAS below.
    auto selector_guard = std::move(g_native_shutdown_selector_lock);
    auto catalog_guard = std::move(g_native_shutdown_catalog_lock);
    auto profile_guard = std::move(g_native_shutdown_profile_lock);
    if (!selector_guard || !selector_guard->acquired() ||
        !catalog_guard || !catalog_guard->acquired() ||
        !profile_guard || !profile_guard->acquired()) {
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT status=missing_save_lease\n");
        return 0;
    }
    if (!saved) {
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE native_save_failed\n");
        return 0;
    }
#if defined(_WIN32)
    // Original Windows guest OS-fault witness. Native RtlWriteSram
    // has succeeded while the exact old/new intent and all canonical
    // path locks remain in place. Another process installs a real NTFS
    // denied-write ACL, then releases this file gate. The unchanged typed
    // CAS tests the actual operating-system failure, not a fake status.
    const char* post_raw_gate =
        std::getenv("UR_BALDOSA_QA_POSTRAW_TYPED_DENIAL_GATE");
    if (!live && post_raw_gate && *post_raw_gate) {
        const std::filesystem::path gate =
            ur::product::host_native_path_from_utf8(std::string(post_raw_gate));
        if (!gate.is_absolute() || std::filesystem::exists(gate))
            return reject("qa_postraw_gate_invalid");
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE QA_POSTRAW_TYPED_GATE "
            "native_raw_written=1 typed_not_attempted=1\n");
        std::fflush(stderr);
        bool release = false;
        for (int attempt = 0; attempt < 4500; ++attempt) {
            std::error_code ec;
            // Some standard libraries return ENOENT for a pending gate.
            // File absence is expected; wait until the external process
            // has verified the actual NTFS refusal.
            if (std::filesystem::is_regular_file(gate, ec) && !ec) {
                release = true;
                break;
            }
            ::Sleep(10);
        }
        if (!release) return reject("qa_postraw_gate_timeout");
    }
#endif
    if (!g_launch_global || !g_launch_profile ||
        g_native_user_root.empty() || !g_sram ||
        g_sram_size != static_cast<int>(ur::product::kStockSramBytes)) {
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT status=invalid_context\n");
        std::fflush(stderr);
        return 0;
    }
    const auto save_root = ur::product::resolve_host_profile_save_root(
        ur::product::ExecutionMode::Modern, g_verified_native_profile_id);
    if (!save_root.isolated() ||
        !ur::product::baldosa_native_selected_profile_paths_are_real(
            g_native_user_root, save_root.save_root)) {
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT status=profile_path_redirected\n");
        return 0;
    }
    const ur::product::BaldosaSramCheckpoint request{
        g_native_user_root, *g_launch_global, *g_launch_profile,
        g_sram, static_cast<std::size_t>(g_sram_size), earned, retired, completed};
    const auto result = ur::product::checkpoint_baldosa_native_profile_sram_under_lock(
        request);
    const char* verdict = "rejected";
    switch (result) {
    case ur::product::BaldosaSramCheckpointStatus::Committed:
        verdict = "committed";
        break;
    case ur::product::BaldosaSramCheckpointStatus::Unchanged:
        verdict = "unchanged";
        break;
    case ur::product::BaldosaSramCheckpointStatus::InvalidContext:
        verdict = "invalid_context";
        break;
    case ur::product::BaldosaSramCheckpointStatus::SelectionConflict:
        verdict = "selection_conflict";
        break;
    case ur::product::BaldosaSramCheckpointStatus::UnauthorizedProfile:
        verdict = "unauthorized_profile";
        break;
    case ur::product::BaldosaSramCheckpointStatus::NativeSaveUnverified:
        verdict = "native_save_unverified";
        break;
    case ur::product::BaldosaSramCheckpointStatus::ProfileConflict:
        verdict = "profile_conflict";
        break;
    case ur::product::BaldosaSramCheckpointStatus::IoError:
        verdict = "io_error";
        break;
    }
    std::fprintf(stderr,
        "UR_BALDOSA_NATIVE_PROFILE CHECKPOINT profile=%s status=%s\n",
        g_verified_native_profile_id.c_str(), verdict);
    std::fflush(stderr);
    if (result != ur::product::BaldosaSramCheckpointStatus::Committed &&
        result != ur::product::BaldosaSramCheckpointStatus::Unchanged)
        return 0;  // keep the intent for a cold restart investigation
    // QA-only genuine process-death cut AFTER the canonical typed CAS has
    // durably published, but BEFORE the corresponding intent is retired.
    // A new process must recognize exact new/raw + new/typed and archive
    // and retire without incrementing its generation a second time.
    // No synthetic result or alternative SRAM writer is involved.
    if (result == ur::product::BaldosaSramCheckpointStatus::Committed) {
        const char* typed_cut =
            std::getenv("UR_BALDOSA_QA_CRASH_AFTER_TYPED_PROFILE_COMMIT");
        if (!live && typed_cut && std::strcmp(typed_cut, "1") == 0) {
            std::fprintf(stderr,
                "UR_BALDOSA_NATIVE_PROFILE QA_CRASH_AFTER_TYPED_COMMIT "
                "exit=87 intent_retained=1\n");
            std::fflush(stderr);
            std::_Exit(87);
        }
    }
    if (!ur::product::finish_baldosa_sram_intent_under_lock(request))
        return reject("native_sram_intent_cleanup_failed");
    if (live) {
        // Adopt only the exact new baseline already committed by the same
        // typed CAS, under the original leases. Later career checks and
        // shutdown must compare against OUR live commit, not launch bytes.
        if (result == ur::product::BaldosaSramCheckpointStatus::Committed) {
            auto next = ur::product::baldosa_sram_checkpoint_next(
                request.expected_profile, request.guest_sram,
                request.guest_sram_size, request.earned_tour, request.retired_tour,
                request.completed_tour);
            if (!next) return reject("live_save_baseline_capture_failed");
            g_launch_profile = std::move(*next);
        }
        return 1; // never enact a deferred next-boot selection mid-game
    }
    if (g_owned_next_boot_profile_id) {
        // Strict lock handoff: after the REAL native SRAM write and typed
        // checkpoint are both complete, RELEASE current triplet in reverse
        // order before the existing four-owner switch CAS acquires it.
        // Never recurse a path lock or switch a dirty/failed guest.
        profile_guard.reset();
        catalog_guard.reset();
        selector_guard.reset();
        const auto target = *g_owned_next_boot_profile_id;
        // CI-only real Win32 deterministic interleaving: old source SRAM
        // and typed metadata have fully committed and original locks have
        // been released; an independent source fixture may now win the
        // canonical selector transaction before the queued UI request.
#if defined(_WIN32)
        const char* before_switch_gate =
            std::getenv("UR_BALDOSA_QA_POSTSAVE_NEXT_BOOT_GATE");
        if (before_switch_gate && *before_switch_gate) {
            const std::filesystem::path gate =
                ur::product::host_native_path_from_utf8(std::string(before_switch_gate));
            if (!gate.is_absolute() || std::filesystem::exists(gate))
                return 2; // old save remains committed; selector not ours
            std::fprintf(stderr,
                "UR_BALDOSA_NATIVE_PROFILE QA_POSTSAVE_NEXT_BOOT_GATE "
                "source_raw_typed_saved=1 selector_not_yet_committed=1\n");
            std::fflush(stderr);
            bool released = false;
            for (int attempt = 0; attempt < 4500; ++attempt) {
                std::error_code ec;
                if (std::filesystem::is_regular_file(gate, ec) && !ec) {
                    released = true;
                    break;
                }
                ::Sleep(10);
            }
            if (!released) return 2;
        }
#endif
        const auto selected =
            ur::product::select_baldosa_existing_profile_for_next_boot(
                g_native_user_root, g_verified_native_profile_id, target);
        if (!selected.selected()) {
            std::fprintf(stderr,
                "UR_BALDOSA_NATIVE_PROFILE NEXT_BOOT_COMMIT_FAILED "
                "from=%s to=%s status=%u saved_old_racer=1\n",
                g_verified_native_profile_id.c_str(), target.c_str(),
                static_cast<unsigned>(selected.status));
            std::fflush(stderr);
            return 2; // distinct: old save committed; next P1 switch refused
        }
        std::fprintf(stderr,
            "UR_BALDOSA_NATIVE_PROFILE NEXT_BOOT_COMMITTED "
            "from=%s to=%s original_raw_typed_saved=1\n",
            g_verified_native_profile_id.c_str(), target.c_str());
        std::fflush(stderr);
        g_owned_next_boot_profile_id.reset();
    }
    return 1;
}

// Preserve the established shutdown ABI and its deterministic fault witnesses.
extern "C" int ur_baldosa_modern_profile_before_native_save(void) {
    return before_native_save(false);
}
extern "C" int ur_baldosa_modern_profile_finish_native_save(int saved) {
    return finish_native_save(saved, false);
}

// Called by the completed guest-frame Circuit rank observer and the
// named Modern tour-result wrapper. The existing cartridge writer owns
// the raw save; named profiles use the same selector/catalog/profile
// transaction and intent.
extern "C" int ur_baldosa_modern_profile_checkpoint_live_circuit(void) {
    if (!g_sram || g_sram_size != static_cast<int>(ur::product::kStockSramBytes) ||
        before_native_save(true) != 1) return 0;
    return finish_native_save(RtlWriteSram(), true) == 1 ? 1 : 0;
}

// Only a named Modern racer whose stock rider matches the independently
// observed earned result may use this additional live checkpoint.
extern "C" int ur_baldosa_modern_profile_checkpoint_live_tour(
    const ur::title::TourProgress* progress) {
    if (!progress || !activated() || g_verified_native_profile_id.empty() ||
        !g_launch_profile || !g_launch_profile->racer_identity ||
        g_launch_profile->racer_identity->rider_index != progress->rider_index)
        return 0;
    const ur::product::HostTourContinuation earned{
        progress->rider_index, progress->tour_row, progress->medal_value,
        progress->qualified};
    if (before_native_save(true, earned) != 1) return 0;
    return finish_native_save(RtlWriteSram(), true, earned) == 1 ? 1 : 0;
}

// The source route owns this action only at its settled, matching stock
// Track Select. Keep the same leases and crash-recoverable journal as earned
// autosave; no early career handoff just to satisfy the rank observer.
extern "C" int ur_baldosa_modern_profile_checkpoint_live_tour_restart(
    const ur::title::TourProgress* progress) {
    if (!progress || !ur_baldosa_modern_profile_tour_route_owner(progress) ||
        !ur::title::tour_restart_source_matches_sram(
            *progress, g_sram, static_cast<std::size_t>(g_sram_size)))
        return 0;
    const ur::product::HostTourContinuation retired{
        progress->rider_index, progress->tour_row, progress->medal_value,
        progress->qualified};
    if (before_native_save(true, std::nullopt, retired) != 1) return 0;
    return finish_native_save(RtlWriteSram(), true, std::nullopt, retired) == 1
        ? 1 : 0;
}

// Called only from the owned consecutive-frame final-event observer.
extern "C" int ur_baldosa_modern_profile_checkpoint_live_tour_completion(
    const ur::title::TourProgress* progress) {
    if (!progress || !g_sram || g_sram_size != 8192 ||
        !ur::title::tour_completion_source_matches_sram(
            *progress, g_sram, static_cast<std::size_t>(g_sram_size)))
        return 0;
    const ur::product::HostTourContinuation completed{
        progress->rider_index, progress->tour_row, progress->medal_value,
        progress->qualified};
    if (before_native_save(true, std::nullopt, std::nullopt, completed) != 1)
        return 0;
    return finish_native_save(RtlWriteSram(), true, std::nullopt,
                              std::nullopt, completed) == 1 ? 1 : 0;
}
