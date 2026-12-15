#pragma once

#include "local_tournament_session_coordinator.hpp"
#include <optional>
#include <string>
#include <string_view>
#include <utility>

namespace ur::product {

// Native host lifetime only; the coordinator remains the durable authority.
// Explicit UI arm precedes source capture and exact ordinary Records append.
class BaldosaNativeTournamentHost {
public:
    using Status = LocalTournamentCoordinatorStatus;
    BaldosaNativeTournamentHost() = default;
    BaldosaNativeTournamentHost(const BaldosaNativeTournamentHost&) = delete;
    BaldosaNativeTournamentHost& operator=(const BaldosaNativeTournamentHost&) = delete;

    Status arm(LocalTournamentCoordinator session, std::size_t fixture,
               std::string_view token, std::string_view p1,
               std::string_view p2) {
        if (session.launch.pending || session.live_fixture_lock ||
            (session_ && session_->launch.pending))
            return Status::InvalidRequest;
        const auto status = arm_local_tournament_fixture(
            session, fixture, token, p1, p2);
        if (status == Status::Armed) session_ = std::move(session);
        return status;
    }
    const LocalTournamentCoordinator* session() const noexcept {
        return session_ ? &*session_ : nullptr;
    }
    bool awaiting_capture() const noexcept {
        return session_ && session_->launch.pending && !captured_ && !receipt_path_;
    }
    std::optional<std::string> bind(std::string_view p1, std::string_view p2,
                                    int course_index) {
        if (!awaiting_capture()) return std::nullopt;
        if (course_index < 1 || course_index > 45) {
            cancel();
            return std::nullopt;
        }
        std::string course = "course:00";
        course[7] = static_cast<char>('0' + course_index / 10);
        course[8] = static_cast<char>('0' + course_index % 10);
        captured_ = local_tournament_capture_attempt_for(
            *session_, p1, p2, course);
        if (!captured_) cancel();
        return captured_;
    }
    Status published(const std::optional<std::string>& token,
                     const std::string& exact_committed_run_path) {
        if (!session_ || !captured_ || !token || *token != *captured_ ||
            exact_committed_run_path.empty() || receipt_path_)
            return Status::InvalidRequest;
        // Never retry the ordinary Records writer after a successful append.
        receipt_path_ = exact_committed_run_path;
        return retry_receipt();
    }
    bool receipt_pending() const noexcept { return receipt_path_.has_value(); }
    Status retry_receipt() {
        if (!session_ || !captured_ || !receipt_path_)
            return Status::InvalidRequest;
        const auto status = commit_local_tournament_capture(
            *session_, *captured_, *receipt_path_);
        if (status == Status::Committed) {
            captured_.reset();
            receipt_path_.reset();
        } else if (status != Status::StorageFailed) {
            cancel(); // permanent refusal cannot become a different attempt
        }
        return status;
    }
    // Returning from an unfinished race revokes its token. A settled
    // ordinary pair awaiting receipt I/O remains available for deliberate
    // receipt-only retry/cancel; no new fixture can arm meanwhile.
    void abandon_unsettled() {
        if (!receipt_path_) cancel();
    }
    void cancel() {
        if (session_ && session_->launch.pending) {
            const auto token = session_->launch.pending->attempt_id;
            if (cancel_local_tournament_capture(*session_, token) !=
                    Status::Cancelled) {
                // Release the lease even if checkpoint retirement fails.
                // Never resume a stale pending file from a dead owner.
                session_.reset();
            }
        }
        captured_.reset();
        receipt_path_.reset();
    }
private:
    std::optional<LocalTournamentCoordinator> session_;
    std::optional<std::string> captured_;
    std::optional<std::string> receipt_path_;
};
} // namespace ur::product
