#pragma once

#include "completed_run_record.hpp"

#include <cstdint>
#include <string>

namespace ur::product {

enum class CompletedRunReplayTransition : std::uint8_t {
    None = 0,
    ReturnToBrowser = 1,
    Cancelled = 2,
};

// The Local Runs selection is a cached catalog snapshot. Confirm that the
// immutable artifact still exists with the exact selected canonical content
// and matches the current authoritative playback target before launch.
std::optional<CompletedRunRecord> reload_matching_completed_run_replay_record(
    const std::string& path,
    const CompletedRunRecord& selected,
    const RunPlaybackTarget& target);

bool stage_completed_run_replay_input_file(
    const std::string& path,
    const CompletedRunRecord& record,
    std::string* detail = nullptr);

// Reserve a private staging namespace beneath the user-data replay directory.
// Never overwrite another running game's selected replay input. The path stays
// alive through the complete playback session, then is cleaned on exit/cancel.
class CompletedRunReplayInputStage {
public:
    CompletedRunReplayInputStage() = default;
    ~CompletedRunReplayInputStage() { clear(); }
    CompletedRunReplayInputStage(const CompletedRunReplayInputStage&) = delete;
    CompletedRunReplayInputStage& operator=(const CompletedRunReplayInputStage&) = delete;

    bool reserve(const std::string& user_data_root);
    void clear() noexcept;
    const std::string& input_path() const noexcept { return input_path_; }

private:
    std::string directory_;
    std::string input_path_;
};

class CompletedRunReplayFlow {
public:
    bool begin() noexcept;
    void cancel() noexcept { active_ = false; }
    bool active() const noexcept { return active_; }

    CompletedRunReplayTransition observe(
        bool active_race,
        bool results,
        bool retired) noexcept;

private:
    bool active_ = false;
    bool saw_active_race_ = false;
};

// Native guest playback owns the recorded controller words only after the
// stock route reports the first active frame of the exact selected course.
// The host must sandbox saves and suppress career/Records publication before
// arming, and call next_guest_word only for real guest frames (never pause
// pumps). No environment, script, guest memory write or host clock authority.
enum class NativeReplayPhase : std::uint8_t {
    Idle, Armed, Playing, AwaitingResult, Completed, Diverged
};

class NativeCompletedRunReplay {
public:
    bool arm(const std::string& path, const CompletedRunRecord& selected,
             const RunPlaybackTarget& target);
    // Native Records supplies the current verified profile and the cached
    // selection's owner separately. Never arm a different profile's file,
    // even when its bytes and playback target are identical.
    bool arm_profile_record(const std::string& user_root,
                            const std::string& active_profile_id,
                            const std::string& selected_profile_id,
                            const std::string& path,
                            const CompletedRunRecord& selected,
                            const RunPlaybackTarget& target);
    bool admit_first_active_frame(const RunPlaybackTarget& observed);
    std::optional<std::uint32_t> next_guest_word(std::uint32_t mapped_word);
    bool settle(const CompletedRunRecord& observed);
    void cancel() noexcept;
    NativeReplayPhase phase() const noexcept { return phase_; }
    std::uint64_t consumed_frames() const noexcept { return cursor_; }

private:
    NativeReplayPhase phase_ = NativeReplayPhase::Idle;
    std::optional<CompletedRunRecord> record_;
    std::uint64_t cursor_ = 0;
};

}  // namespace ur::product
