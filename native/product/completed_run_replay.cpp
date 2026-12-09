#include "completed_run_replay.hpp"
#include "local_tournament_utf8_path.hpp"
#include "baldosa_native_profile_path_guard.hpp"

#include <atomic>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <system_error>
#include <utility>

namespace ur::product {
namespace {

void set_detail(std::string* detail, const std::string& value) {
    if (detail) *detail = value;
}

}  // namespace

bool CompletedRunReplayInputStage::reserve(
    const std::string& user_data_root) {
    clear();
    if (user_data_root.empty()) return false;
    namespace fs = std::filesystem;
    const fs::path parent = host_native_path_from_utf8(user_data_root) / "replay";
    std::error_code ec;
    fs::create_directories(parent, ec);
    if (ec) return false;
    // An existing replay namespace must be a real directory. Otherwise a
    // symlink can redirect the selected input outside the user's data root.
    ec.clear();
    const auto parent_status = fs::symlink_status(parent, ec);
    if (ec || !fs::is_directory(parent_status) ||
        fs::is_symlink(parent_status)) return false;

    // Atomic directory creation is exclusive across independent processes.
    // A simultaneous name collision retries without overwriting an input.
    static std::atomic<std::uint64_t> serial{0};
    for (unsigned attempt = 0; attempt < 64; ++attempt) {
        const auto tick = std::chrono::steady_clock::now()
                              .time_since_epoch().count();
        const fs::path staging = parent /
            (".pending-replay-" + std::to_string(tick) + "-" +
             std::to_string(serial.fetch_add(1, std::memory_order_relaxed)));
        ec.clear();
        if (fs::create_directory(staging, ec)) {
            directory_ = staging.u8string();
            input_path_ = (staging / "selected-run.input").u8string();
            return true;
        }
        if (ec) return false;
    }
    return false;
}

void CompletedRunReplayInputStage::clear() noexcept {
    if (directory_.empty()) return;
    std::error_code ec;
    std::filesystem::remove_all(host_native_path_from_utf8(directory_), ec);
    directory_.clear();
    input_path_.clear();
}

std::optional<CompletedRunRecord> reload_matching_completed_run_replay_record(
    const std::string& path,
    const CompletedRunRecord& selected,
    const RunPlaybackTarget& target) {
    const std::string expected = encode_completed_run_record(selected);
    if (expected.empty()) return std::nullopt;
    // A browser scan already excludes redirected archives. Recheck the
    // direct parent and selected entry before reopening: a byte-identical
    // external file substituted by a symlink is not the selected artifact.
    // Reject special files as well (opening a FIFO could block the host).
    namespace fs = std::filesystem;
    const auto entry = host_native_path_from_utf8(path);
    const auto parent = entry.has_parent_path() ? entry.parent_path() : fs::path(".");
    std::error_code ec;
    const auto parent_status = fs::symlink_status(parent, ec);
    if (ec || !fs::is_directory(parent_status) || fs::is_symlink(parent_status))
        return std::nullopt;
    const auto entry_status = fs::symlink_status(entry, ec);
    if (ec || !fs::is_regular_file(entry_status) || fs::is_symlink(entry_status))
        return std::nullopt;
    auto loaded = load_completed_run_record_file(path, &target);
    if (!loaded.loaded() ||
        encode_completed_run_record(*loaded.record) != expected)
        return std::nullopt;
    return std::move(*loaded.record);
}

bool stage_completed_run_replay_input_file(
    const std::string& path,
    const CompletedRunRecord& record,
    std::string* detail) {
    const std::string input = encode_completed_run_input_file(record);
    if (input.empty()) {
        set_detail(detail, "record is not valid for deterministic replay");
        return false;
    }

    std::ofstream out(host_native_path_from_utf8(path), std::ios::binary | std::ios::trunc);
    if (!out) {
        set_detail(detail, "cannot open replay input path");
        return false;
    }
    out.write(input.data(), static_cast<std::streamsize>(input.size()));
    if (!out) {
        set_detail(detail, "cannot write replay input");
        return false;
    }
    // The live input loader opens this file immediately after staging.
    // Report a buffered close/flush failure rather than accepting a truncated
    // replay as the saved run's authoritative controller stream.
    out.close();
    if (!out) {
        set_detail(detail, "cannot finish replay input");
        return false;
    }
    return true;
}

bool CompletedRunReplayFlow::begin() noexcept {
    if (active_) return false;
    active_ = true;
    saw_active_race_ = false;
    return true;
}

CompletedRunReplayTransition CompletedRunReplayFlow::observe(
    bool active_race,
    bool results,
    bool retired) noexcept {
    if (!active_) return CompletedRunReplayTransition::None;
    if (active_race) saw_active_race_ = true;

    if (results && saw_active_race_) {
        active_ = false;
        return CompletedRunReplayTransition::ReturnToBrowser;
    }
    if (retired && saw_active_race_) {
        active_ = false;
        return CompletedRunReplayTransition::Cancelled;
    }
    return CompletedRunReplayTransition::None;
}

bool NativeCompletedRunReplay::arm(
    const std::string& path, const CompletedRunRecord& selected,
    const RunPlaybackTarget& target) {
    if (phase_ != NativeReplayPhase::Idle || target.game_id != "uniracers-usa" ||
        target.mode != "race-1p")
        return false;
    auto loaded = reload_matching_completed_run_replay_record(
        path, selected, target);
    if (!loaded || !loaded->frame_count) return false;
    for (const auto& run : loaded->inputs)
        if (run.p2_mask != 0u) return false;
    record_ = std::move(loaded);
    cursor_ = 0;
    phase_ = NativeReplayPhase::Armed;
    return true;
}

bool NativeCompletedRunReplay::arm_profile_record(
    const std::string& user_root, const std::string& active_profile_id,
    const std::string& selected_profile_id, const std::string& path,
    const CompletedRunRecord& selected, const RunPlaybackTarget& target) {
    namespace fs = std::filesystem;
    if (phase_ != NativeReplayPhase::Idle || active_profile_id.empty() ||
        selected_profile_id != active_profile_id ||
        active_profile_id == "." || active_profile_id == ".." ||
        active_profile_id.find_first_not_of(
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-") !=
            std::string::npos)
        return false;
    const auto root = host_native_path_from_utf8(user_root);
    const auto entry = host_native_path_from_utf8(path);
    const auto archive = root / "runs" / active_profile_id;
    // Require the exact direct archive path, not an equivalent normalized
    // traversal or a path derived from the cached record's metadata.
    // Existing native guard rejects Windows junctions/reparse ancestors too.
    if (!root.is_absolute() || !entry.is_absolute() ||
        entry.parent_path() != archive || entry.extension() != ".urrun" ||
        !baldosa_native_real_directory_chain(archive) ||
        !baldosa_native_real_file(entry))
        return false;
    return arm(path, selected, target);
}

bool NativeCompletedRunReplay::admit_first_active_frame(
    const RunPlaybackTarget& observed) {
    if (phase_ != NativeReplayPhase::Armed) return false;
    if (!compatible_for_playback(*record_, observed)) {
        phase_ = NativeReplayPhase::Diverged;
        return false;
    }
    phase_ = NativeReplayPhase::Playing;
    return true;
}

std::optional<std::uint32_t> NativeCompletedRunReplay::next_guest_word(
    std::uint32_t mapped_word) {
    // Idle and pre-admission menu navigation remain host-owned. Once playback
    // starts, no physical P1/P2 button may leak into the guest until teardown.
    if (phase_ == NativeReplayPhase::Idle || phase_ == NativeReplayPhase::Armed)
        return std::nullopt;
    const std::uint32_t presence = mapped_word & 0xff000000u;
    if (phase_ != NativeReplayPhase::Playing) {
        if (phase_ == NativeReplayPhase::AwaitingResult)
            phase_ = NativeReplayPhase::Diverged;
        return presence;
    }
    const auto masks = run_record_input_at(*record_, cursor_++);
    if (cursor_ == record_->frame_count)
        phase_ = NativeReplayPhase::AwaitingResult;
    return presence | static_cast<std::uint32_t>(masks.first);
}

bool NativeCompletedRunReplay::settle(const CompletedRunRecord& observed) {
    if (phase_ != NativeReplayPhase::Playing &&
        phase_ != NativeReplayPhase::AwaitingResult)
        return false;
    const bool matched = phase_ == NativeReplayPhase::AwaitingResult &&
        encode_completed_run_record(observed) ==
        encode_completed_run_record(*record_);
    phase_ = matched ? NativeReplayPhase::Completed : NativeReplayPhase::Diverged;
    return matched;
}

void NativeCompletedRunReplay::cancel() noexcept {
    record_.reset();
    cursor_ = 0;
    phase_ = NativeReplayPhase::Idle;
}

}  // namespace ur::product
