#pragma once

// Profile-local Ghost preference shares the native save transaction's
// existing selector -> roster -> profile leases and exact launch snapshot.
// Never rewrite raw SRAM or an unresolved recovery intent.
#include "baldosa_native_sram_recovery.hpp"

namespace ur::product {

inline std::optional<HostProfileState> set_baldosa_native_profile_ghost_target(
    const BaldosaSramCheckpoint& request, CompletedRunGhostTarget target) {
    using Target = CompletedRunGhostTarget;
    if (target != Target::Off && target != Target::Previous &&
        target != Target::PersonalBest) return std::nullopt;
    if (!baldosa_sram_checkpoint_request_valid(request)) return std::nullopt;
    const auto location = resolve_host_profile_save_root(
        ExecutionMode::Modern, request.expected_profile.profile_id);
    if (!location.isolated() ||
        !baldosa_native_selected_profile_paths_are_real(
            request.user_root, location.save_root)) return std::nullopt;
    const auto root = request.user_root / location.save_root;
    const auto selector_path = request.user_root / "host-state-v1.txt";
    const auto roster_path = request.user_root / "profiles-v1.txt";
    const auto typed_path = root / "host-profile.txt";
    if (!baldosa_native_real_file(selector_path) ||
        !baldosa_native_real_file(roster_path)) return std::nullopt;
    TournamentLaunchPathLock selector(selector_path, true);
    if (!selector.acquired()) return std::nullopt;
    TournamentLaunchPathLock roster(roster_path, true);
    if (!roster.acquired()) return std::nullopt;
    TournamentLaunchPathLock profile(typed_path, true);
    if (!profile.acquired() ||
        !baldosa_native_selected_profile_paths_are_real(
            request.user_root, location.save_root) ||
        !baldosa_native_real_file(selector_path) ||
        !baldosa_native_real_file(roster_path) ||
        !baldosa_sram_entry_missing(baldosa_sram_intent_path(root)) ||
        baldosa_sram_checkpoint_preflight_under_lock(request) ||
        !baldosa_sram_file_matches_exact(
            root / "save.srm", request.expected_profile.stock_sram->data(),
            kStockSramBytes)) return std::nullopt;
    auto next = request.expected_profile;
    if (next.ghost_target == target) return next;
    next.ghost_target = target;
    if (save_host_profile_state_file_if_current_under_lock(
            ExecutionMode::Modern, typed_path.u8string(),
            request.expected_profile, next) != HostProfileSaveStatus::Saved)
        return std::nullopt;
    return next;
}

} // namespace ur::product
