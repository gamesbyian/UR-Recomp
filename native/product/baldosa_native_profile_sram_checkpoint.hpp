#pragma once

// Typed Modern profile checkpoint for a native Baldosa session.
//
// This is deliberately an API for an acknowledged native *post-save*
// lifecycle boundary. It must never be called from a mere simulated frame,
// timer expiry, renderer, or a host-side invented event outcome. The native
// framework first persists the actual cartridge SRAM; only after that may
// the owning Modern host pass its exact guest bytes and original profile
// baseline here. We reuse the shipping product/profile/catalog codecs, the
// existing CAS store, and the existing per-selector OS lock. This helper is
// inert until a native lifecycle owner explicitly wires and admits that
// boundary. No new file format and no .urrun/.urghost/receipt production.

#include "host_product_store.hpp"
#include "../title/uniracers_tour_resume.hpp"
#include "host_profile_catalog.hpp"
#include "host_profile_runtime.hpp"
#include "host_profile_store.hpp"
#include "local_tournament_launch_path_lock.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <optional>
#include <string>
#include <system_error>

namespace ur::product {

enum class BaldosaSramCheckpointStatus : std::uint8_t {
    Committed,
    Unchanged,
    InvalidContext,
    SelectionConflict,
    UnauthorizedProfile,
    NativeSaveUnverified,
    ProfileConflict,
    IoError,
};

struct BaldosaSramCheckpoint {
    // Validated existing Modern per-user root, never executable/package root.
    std::filesystem::path user_root;
    // Exact selection/profile snapshots captured when the native session
    // began. Re-read and compare them; do not accept a later selector change.
    HostProductState expected_global;
    HostProfileState expected_profile;
    // Actual guest 8192 bytes AFTER framework RtlWriteSram; still compare
    // all bytes with its on-disk native save before touching typed metadata.
    const std::uint8_t* guest_sram = nullptr;
    std::size_t guest_sram_size = 0;
    // Supplied only by the settled earned-result observer, never inferred
    // from incidental stock bytes or ordinary shutdown.
    std::optional<HostTourContinuation> earned_tour = std::nullopt;
    // Explicit confirmed Restart only, after the owning frontend verifies
    // settled TRACK_SELECT, selected row and stock wipe. Ordinary saves
    // must never infer retirement from incidental SRAM changes.
    std::optional<HostTourContinuation> retired_tour = std::nullopt;
    // Only the owned settled final-event observer may supply this.
    std::optional<HostTourContinuation> completed_tour = std::nullopt;
};

// Native Play admission is read-only. A saved continuation must match the
// selected rider and the canonical typed SRAM as well as the live frontend
// source. A stock mode reset at MAIN is legitimate; an unrelated mode or
// a wiped/mismatched qualification row is not. The host must separately
// verify the selector/catalog/profile/raw disk lease before using this.
inline std::optional<ur::title::TourProgress>
baldosa_native_saved_tour_continuation(const HostProfileState& profile) {
    if (!profile.stock_sram || !profile.racer_identity ||
        !profile.tour_continuation ||
        profile.racer_identity->rider_index !=
            profile.tour_continuation->rider_index) return std::nullopt;
    const auto& saved = *profile.tour_continuation;
    const ur::title::TourProgress progress{
        saved.rider_index, saved.tour_row, saved.medal_value, saved.qualified};
    if (!ur::title::tour_resume_frontend_source_matches_sram(
            progress, profile.stock_sram->data(), kStockSramBytes))
        return std::nullopt;
    return progress;
}

inline std::optional<ur::title::TourProgress>
baldosa_native_frontend_tour_continuation(const HostProfileState& profile,
    const std::uint8_t* live, std::size_t size) {
    const auto progress = baldosa_native_saved_tour_continuation(profile);
    if (!progress || size != kStockSramBytes ||
        !ur::title::tour_resume_frontend_source_matches_sram(
            *progress, live, size)) return std::nullopt;
    return progress;
}

// One canonical successor for pre-write intent, post-write CAS and live
// baseline adoption. A raw-identical metadata-only change has no raw
// commit discriminator, so it must not use this crash journal.
inline std::optional<HostProfileState> baldosa_sram_checkpoint_next(
    const HostProfileState& previous, const std::uint8_t* data,
    std::size_t size,
    const std::optional<HostTourContinuation>& earned = std::nullopt,
    const std::optional<HostTourContinuation>& retired = std::nullopt,
    const std::optional<HostTourContinuation>& completed = std::nullopt) {
    if (!previous.stock_sram || !data || size != kStockSramBytes)
        return std::nullopt;
    if (unsigned(bool(earned)) + unsigned(bool(retired)) +
        unsigned(bool(completed)) > 1u) return std::nullopt;
    // An ordinary save must not publish an award while retaining its
    // obsolete typed 4/5 continuation, even if stock has not yet written
    // the checksum or has already changed frontend mode/rider. Only the
    // owned completion transaction may retire this exact continuation.
    if (!earned && !retired && !completed && previous.tour_continuation) {
        const auto& saved = *previous.tour_continuation;
        const ur::title::TourProgress progress{
            saved.rider_index, saved.tour_row, saved.medal_value, saved.qualified};
        if (ur::title::tour_completion_award_bytes_match(progress, data, size))
            return std::nullopt;
    }
    if (completed) {
        const ur::title::TourProgress progress{
            completed->rider_index, completed->tour_row, completed->medal_value,
            completed->qualified};
        if (previous.tour_continuation != completed ||
            !previous.racer_identity ||
            previous.racer_identity->rider_index != completed->rider_index ||
            !ur::title::tour_resume_frontend_source_matches_sram(
                progress, previous.stock_sram->data(), kStockSramBytes) ||
            !ur::title::tour_completion_preserves_other_progression(
                progress, previous.stock_sram->data(), data, size))
            return std::nullopt;
    }
    if (retired) {
        const ur::title::TourProgress progress{
            retired->rider_index, retired->tour_row, retired->medal_value,
            retired->qualified};
        if (previous.tour_continuation != retired ||
            !previous.racer_identity ||
            previous.racer_identity->rider_index != retired->rider_index ||
            !ur::title::tour_resume_frontend_source_matches_sram(
                progress, previous.stock_sram->data(), kStockSramBytes) ||
            !ur::title::tour_restart_source_matches_sram(progress, data, size))
            return std::nullopt;
    }
    if (earned) {
        const ur::title::TourProgress progress{
            earned->rider_index, earned->tour_row, earned->medal_value,
            earned->qualified};
        if (!previous.racer_identity ||
            previous.racer_identity->rider_index != earned->rider_index ||
            !ur::title::tour_resume_source_matches_sram(progress, data, size))
            return std::nullopt;
    }
    if (std::equal(previous.stock_sram->begin(), previous.stock_sram->end(), data)) {
        if (retired || completed || (earned && previous.tour_continuation != earned))
            return std::nullopt;
        return previous;
    }
    auto next = previous;
    if (capture_stock_sram_for_profile(ExecutionMode::Modern, next, data, size) !=
        HostProfileTransferStatus::Applied) return std::nullopt;
    if (earned) next.tour_continuation = earned;
    if (retired || completed) next.tour_continuation.reset();
    return next;
}

inline bool baldosa_sram_file_matches_exact(
    const std::filesystem::path& path,
    const std::uint8_t* expected, std::size_t expected_size) {
    if (!expected || expected_size != kStockSramBytes) return false;
    std::error_code ec;
    if (std::filesystem::is_symlink(path, ec) || ec ||
        !std::filesystem::is_regular_file(path, ec) || ec ||
        std::filesystem::file_size(path, ec) != kStockSramBytes || ec)
        return false;
    std::ifstream file(path, std::ios::binary);
    if (!file) return false;
    std::array<std::uint8_t, kStockSramBytes> bytes{};
    file.read(reinterpret_cast<char*>(bytes.data()), bytes.size());
    return file.gcount() == static_cast<std::streamsize>(bytes.size()) &&
           !file.bad() &&
           std::equal(bytes.begin(), bytes.end(), expected);
}

// Check original selected-profile authority. Caller MUST hold the existing
// selector, roster and profile OS locks, in that order, before this preflight.
// These three typed authorities cannot change before raw SRAM publication.
inline bool baldosa_sram_checkpoint_request_valid(
    const BaldosaSramCheckpoint& request) {
    const auto& id = request.expected_profile.profile_id;
    return request.user_root.is_absolute() &&
        is_safe_profile_storage_id(id) &&
        request.expected_global.active_profile_id &&
        *request.expected_global.active_profile_id == id &&
        request.expected_profile.stock_sram &&
        request.expected_profile.racer_identity &&
        request.guest_sram &&
        request.guest_sram_size == kStockSramBytes;
}

inline std::optional<BaldosaSramCheckpointStatus>
baldosa_sram_checkpoint_preflight_under_lock(
    const BaldosaSramCheckpoint& request) {
    namespace fs = std::filesystem;
    if (!baldosa_sram_checkpoint_request_valid(request))
        return BaldosaSramCheckpointStatus::InvalidContext;
    const auto& id = request.expected_profile.profile_id;
    const auto decision = resolve_host_profile_save_root(
        ExecutionMode::Modern, std::optional<std::string>(id));
    if (!decision.isolated())
        return BaldosaSramCheckpointStatus::InvalidContext;
    const fs::path global_path = request.user_root / "host-state-v1.txt";
    const fs::path catalog_path = request.user_root / "profiles-v1.txt";
    const fs::path profile_path =
        request.user_root / decision.save_root / "host-profile.txt";
    const auto global = load_host_product_state_file(global_path.u8string());
    if (!global.loaded() || !(*global.state == request.expected_global))
        return BaldosaSramCheckpointStatus::SelectionConflict;
    const auto catalog = load_host_profile_catalog_file(catalog_path.u8string());
    if (!catalog ||
        !profile_catalog_authorizes_state(*catalog, request.expected_profile))
        return BaldosaSramCheckpointStatus::UnauthorizedProfile;
    const auto state = load_host_profile_state_file(
        ExecutionMode::Modern, profile_path.u8string(), id);
    if (!state.loaded() || !(*state.state == request.expected_profile))
        return BaldosaSramCheckpointStatus::ProfileConflict;
    return std::nullopt;
}

// Native host holds all three canonical OS locks, selector then roster then
// profile, from before the cartridge write through typed publication.
// Never recursively acquire a held lock here.
inline BaldosaSramCheckpointStatus checkpoint_baldosa_native_profile_sram_under_lock(
    const BaldosaSramCheckpoint& request) {
    namespace fs = std::filesystem;
    if (const auto failure =
            baldosa_sram_checkpoint_preflight_under_lock(request))
        return *failure;
    const auto& id = request.expected_profile.profile_id;
    const auto decision = resolve_host_profile_save_root(
        ExecutionMode::Modern, std::optional<std::string>(id));
    const fs::path profile_root = request.user_root / decision.save_root;
    const fs::path profile_path = profile_root / "host-profile.txt";
    const fs::path native_sram_path = profile_root / "save.srm";
    // Framework save acknowledgment is NOT inferred from a filename, from
    // a zero return code, or from a guest timer. Every one of the persisted
    // 8192 guest-written bytes must match the actual SRAM passed by native
    // ownership. Never overwrite the raw save here or fabricate progress.
    if (!baldosa_sram_file_matches_exact(
            native_sram_path, request.guest_sram, request.guest_sram_size))
        return BaldosaSramCheckpointStatus::NativeSaveUnverified;

    const auto updated = baldosa_sram_checkpoint_next(
        request.expected_profile, request.guest_sram,
        request.guest_sram_size, request.earned_tour, request.retired_tour,
        request.completed_tour);
    if (!updated) return BaldosaSramCheckpointStatus::InvalidContext;
    if (*updated == request.expected_profile)
        return BaldosaSramCheckpointStatus::Unchanged;

    const auto outcome = save_host_profile_state_file_if_current_under_lock(
        ExecutionMode::Modern, profile_path.u8string(),
        request.expected_profile, *updated);
    if (outcome == HostProfileSaveStatus::Saved)
        return BaldosaSramCheckpointStatus::Committed;
    return outcome == HostProfileSaveStatus::Conflict
        ? BaldosaSramCheckpointStatus::ProfileConflict
        : BaldosaSramCheckpointStatus::IoError;
}

// Existing standalone post-save callers use the same validated path, with
// this wrapper acquiring its own interprocess selector lock.
inline BaldosaSramCheckpointStatus checkpoint_baldosa_native_profile_sram(
    const BaldosaSramCheckpoint& request) {
    if (!baldosa_sram_checkpoint_request_valid(request))
        return BaldosaSramCheckpointStatus::InvalidContext;
    const std::filesystem::path global_path =
        request.user_root / "host-state-v1.txt";
    TournamentLaunchPathLock global_lock(global_path, true);
    if (!global_lock.acquired())
        return BaldosaSramCheckpointStatus::IoError;
    const auto decision = resolve_host_profile_save_root(
        ExecutionMode::Modern,
        std::optional<std::string>(request.expected_profile.profile_id));
    if (!decision.isolated())
        return BaldosaSramCheckpointStatus::InvalidContext;
    const std::filesystem::path profile_path =
        request.user_root / decision.save_root / "host-profile.txt";
    const std::filesystem::path catalog_path =
        request.user_root / "profiles-v1.txt";
    TournamentLaunchPathLock catalog_lock(catalog_path, true);
    if (!catalog_lock.acquired())
        return BaldosaSramCheckpointStatus::IoError;
    TournamentLaunchPathLock profile_lock(profile_path, true);
    if (!profile_lock.acquired())
        return BaldosaSramCheckpointStatus::IoError;
    return checkpoint_baldosa_native_profile_sram_under_lock(request);
}

}  // namespace ur::product
