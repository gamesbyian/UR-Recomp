#include "local_tournament_session_coordinator.hpp"
#include "local_tournament_predecessor_fixture.hpp"
#include "baldosa_native_tournament_host.hpp"
#include "local_tournament_launch_path_lock.hpp"
#include "local_tournament_atomic_replace.hpp"
#include <iterator>
#include <map>

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <optional>
#include <string>
#include <vector>

using namespace ur::product;
using namespace ur::title;
namespace fs = std::filesystem;
using Status = LocalTournamentCoordinatorStatus;

void check(bool ok, const char* why) {
    if (!ok) {
        std::fprintf(stderr, "FAIL: %s\n", why);
        std::exit(1);
    }
}

void write_real_pair(const LocalTournamentCoordinator& session,
                     const std::vector<HostProfileCatalogEntry>& catalog,
                     std::size_t fixture_index, std::uint16_t guest_input,
                     std::string* stored_path) {
    const auto& fixture = session.results.fixtures.at(fixture_index);
    CompletedRunRecord run;
    run.provenance = {
        "uniracers-usa",
        "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
        "native-sim-v1",
        fixture.course_id,
        "race-2p",
    };
    run.elapsed_ticks60 = 1726;
    run.frame_count = 2;
    run.inputs = {{0, 2, guest_input, 0x001}};

    OrdinaryTwoPlayerRaceResult observed;
    const auto catalog_entry = [&](std::size_t slot) {
        const auto& expected = session.results.entrants[slot];
        for (const auto& entry : catalog) {
            if (entry.profile_id == expected) return entry;
        }
        check(false, "fixture entrant must stay bound to real catalog identity");
        return HostProfileCatalogEntry{};
    };
    const auto actual_p1 = catalog_entry(fixture.player1);
    const auto actual_p2 = catalog_entry(fixture.player2);
    observed.player1_rider = actual_p1.identity.rider_index;
    observed.player2_rider = actual_p2.identity.rider_index;
    observed.player1_hundredths = 2876;
    observed.player2_hundredths = kOrdinaryTwoPlayerNoTimeHundredths;
    observed.outcome = OrdinaryTwoPlayerRaceOutcome::Player1Win;
    const int ordinal =
        (fixture.course_id[7] - '0') * 10 + (fixture.course_id[8] - '0');
    const auto bound = bind_local_multiplayer_match_context(
        observed,
        actual_p1, actual_p2,
        UrUniracersCourseIdentity{1, ordinal});
    check(bound.bound(), "stock 2P result binds actual scheduled identities");
    const auto record = make_multiplayer_match_record(run, *bound.context);
    check(bool(record), "canonical 2P metadata made from stored run");
    std::string detail;
    check(append_multiplayer_match_pair(
        session.paths.multiplayer_runs_directory,
        run, *record, stored_path, &detail),
        "authoritative run and match pair actually published");
}

// Separate OS processes exercise the production live lease. These are
// codec-valid synthetic storage witnesses, not guest races or release QA.
int live_lease_process(const std::string& mode) {
    const auto root = fs::current_path() / fs::u8path(u8"lease-测试-🎮");
    const auto tour = root / "local-tournaments";
    const auto records = root / "multiplayer-runs";
    const LocalTournamentCoordinatorPaths paths{tour.u8string(), records.u8string()};
    const std::string instance(32, 'a'), owner(32, 'b'), retry(32, 'c');
    const std::vector<HostProfileCatalogEntry> catalog{
        {"alpha", {"MIKE", 0}}, {"beta", {"ANDREW", 1}}};
    if (mode == "lease-seed") {
        check(fs::create_directories(records), "isolated live lease Records root");
        check(create_local_tournament_coordinator(paths, instance,
              {"alpha", "beta"}, catalog, {"course:01"}, false, 1).usable(),
              "seed shared event");
        return 0;
    }
    auto restored = restore_local_tournament_coordinator(paths, catalog);
    check(restored.usable(), "fresh process restores shared event");
    auto& state = *restored.session;
    check(state.definition.instance_id == instance && !state.launch.pending &&
          state.results.fixtures.size() == 1, "shared event and no resumed stale attempt");
    const auto& fixture = state.results.fixtures.at(0);
    const auto p1 = state.results.entrants.at(fixture.player1);
    const auto p2 = state.results.entrants.at(fixture.player2);
    if (mode == "lease-restore") {
        check(state.results.results[0].has_value() &&
              local_tournament_coordinator_complete(state), "exactly one cold credited fixture");
        check(arm_local_tournament_fixture(state, 0, owner, p1, p2) != Status::Armed,
              "cold completed fixture cannot arm again");
        return 0;
    }
    check(!state.results.results[0], "unplayed fixture has no credit");
    if (mode == "lease-owner") {
        check(arm_local_tournament_fixture(state, 0, owner, p1, p2) == Status::Armed,
              "first process owns live fixture lease");
        std::ofstream ready(fs::current_path() / "owner-ready");
        ready << "armed\n";
        ready.close();
        check(bool(ready), "publish owner readiness");
        // The parent retains stdin and externally kills this process.
        (void)std::getchar();
        return 2;
    }
    if (mode == "lease-busy") {
        check(arm_local_tournament_fixture(state, 0, retry, p1, p2) == Status::Busy &&
              !state.launch.pending && !state.live_fixture_lock &&
              !state.results.results[0], "separate process cannot supersede live owner");
        return 0;
    }
    if (mode == "lease-retry") {
        check(arm_local_tournament_fixture(state, 0, retry, p1, p2) == Status::Armed &&
              state.launch.pending && state.launch.pending->attempt_id == retry,
              "external process death releases lease for explicit new attempt");
        std::string saved;
        write_real_pair(state, catalog, 0, 0x080, &saved);
        check(commit_local_tournament_capture(state, retry, saved) == Status::Committed &&
              !state.launch.pending && local_tournament_coordinator_complete(state),
              "new owner commits one admitted pair and fixture");
        return 0;
    }
    return 2;
}

// Independent OS processes use the same exact launch pathname lock and
// production checkpoint writer/retirer. This is a storage witness, not gameplay.
int launch_retirement_process(const std::string& mode) {
    const auto root = fs::current_path() / fs::u8path(u8"launch-测试-🎮");
    const auto path = root / "pending.urlaunch";
    const auto filename = path.u8string();
    using LaunchStatus = LocalTournamentLaunchFileStatus;
    const auto model = make_local_round_robin(
        {"alpha", "beta"}, {"course:01"});
    check(bool(model), "valid launch retirement model");
    const std::string instance(32, 'a'), old_id(32, 'b'), new_id(32, 'c');
    LocalTournamentLaunchState issued;
    check(local_tournament_arm_fixture(issued, *model, instance, old_id, 0) ==
              LocalTournamentLaunchStatus::Armed && issued.pending.has_value(),
          "old launch fixture armed");
    const auto old = *issued.pending;
    auto newer = old;
    newer.attempt_id = new_id;
    const auto ready = [](const char* name) {
        std::ofstream marker(fs::current_path() / name);
        marker << "ready\n";
        marker.close();
        check(bool(marker), "process readiness marker");
    };
    if (mode == "launch-seed") {
        check(fs::create_directory(root), "isolated launch root");
        check(save_local_tournament_launch_file(filename, old) == LaunchStatus::Saved,
              "old launch saved through production API");
        return 0;
    }
    if (mode == "launch-publisher") {
        TournamentLaunchPathLock lock(path);
        check(lock.acquired(), "publisher holds exact OS launch lock");
        ready("publisher-ready");
        check(std::getchar() == 'P', "parent authorizes replacement");
        // The same staging primitive invoked by save(), while holding the
        // exact same lock. No alternate serialization or direct overwrite.
        check(write_host_replace_staged(path,
                  encode_local_tournament_pending_fixture(newer), "urlaunch"),
              "publisher replaces launch under lock");
        return 0;
    }
    if (mode == "launch-stale-retire") {
        {
            TournamentLaunchPathLock probe(path, true);
            check(!probe.acquired() && probe.busy(),
                  "separate retire process sees publisher lock busy");
        }
        ready("retire-ready");
        check(retire_local_tournament_launch_file(filename, old) == LaunchStatus::Rejected,
              "stale retirement rejects replacement after lock release");
        return 0;
    }
    if (mode == "launch-exact-retire") {
        const auto restored = load_local_tournament_launch_file(filename, *model, instance);
        check(restored.loaded() && restored.pending->attempt_id == new_id &&
                  encode_local_tournament_pending_fixture(*restored.pending) ==
                      encode_local_tournament_pending_fixture(newer),
              "replacement restores exact canonical attempt");
        std::ifstream input(path, std::ios::binary);
        const std::string disk{std::istreambuf_iterator<char>(input),
                               std::istreambuf_iterator<char>()};
        check(bool(input) && disk == encode_local_tournament_pending_fixture(newer),
              "replacement bytes are canonical");
        input.close();
        check(retire_local_tournament_launch_file(filename, newer) == LaunchStatus::Saved &&
                  !fs::exists(path),
              "exact retirement succeeds after external lock-holder death");
        check(retire_local_tournament_launch_file(filename, newer) == LaunchStatus::Missing,
              "exact retirement remains idempotent");
        return 0;
    }
    return 2;
}

// Exercise actual bytes emitted by the predecessor writer, without running
// the current serializer to construct the input. This fixture is ROM-free.
void predecessor_migration(const fs::path& root) {
    const auto tour = root / "local-tournaments";
    const auto records = root / "multiplayer-runs";
    const LocalTournamentCoordinatorPaths paths{tour.u8string(), records.u8string()};
    const std::vector<HostProfileCatalogEntry> catalog{
        {"alpha", {"MIKE", 0}}, {"beta", {"ANDREW", 1}}, {"gamma", {"ANNA", 2}}};
    const auto snapshot = [&] {
        std::map<fs::path, std::string> bytes;
        for (const auto& entry : fs::recursive_directory_iterator(root)) {
            if (!entry.is_regular_file()) continue;
            std::ifstream input(entry.path(), std::ios::binary);
            check(bool(input), "read historical fixture bytes");
            bytes.emplace(entry.path().lexically_relative(root),
                          std::string(std::istreambuf_iterator<char>(input),
                                      std::istreambuf_iterator<char>()));
            check(!input.bad(), "historical fixture byte read succeeds");
        }
        return bytes;
    };
    std::map<fs::path, std::string> original;
    for (const auto& file : predecessor_fixture::files) {
        const auto relative = fs::path(file.path);
        const auto destination = root / relative;
        fs::create_directories(destination.parent_path());
        std::ofstream output(destination, std::ios::binary | std::ios::trunc);
        output << file.bytes;
        output.close();
        check(bool(output), "write predecessor's exact emitted bytes");
        original.emplace(relative, file.bytes);
    }
    check(original.size() == 10 && snapshot() == original,
          "all ten original predecessor artifacts present");
    const auto archive = tour / "0123456789abcdef0123456789abcdef" /
        "session.urtournament";
    const auto sidecar = records / "run-0001797943079575-0000.urrun.urmatch";
    const auto held = root.parent_path() / "held-predecessor-sidecar";
    check(!fs::exists(archive), "predecessor had no archived session");
    fs::rename(sidecar, held);
    auto incomplete = original;
    incomplete.erase(sidecar.lexically_relative(root));
    const auto rejected = restore_local_tournament_coordinator(paths, catalog);
    check(rejected.status == Status::EvidenceRejected && !rejected.usable() &&
          !fs::exists(archive) && snapshot() == incomplete,
          "missing historical sidecar cannot publish archive or alter old data");
    fs::rename(held, sidecar);
    const auto verify_restored = [&] {
        const auto restored = restore_local_tournament_coordinator(paths, catalog);
        check(restored.usable() &&
              local_tournament_coordinator_complete(*restored.session),
              "actual predecessor event restores as complete");
        const auto& state = restored.session->results;
        check(state.results.size() == 3 &&
              state.entrants == std::vector<std::string>{"alpha", "beta", "gamma"},
              "all three predecessor fixtures and entrants restored");
        for (const auto& result : state.results)
            check(bool(result), "each predecessor fixture remains credited");
        std::size_t points = 0;
        for (const auto& row : local_tournament_standings(state))
            points += row.points;
        check(points == 9, "predecessor standings total nine points");
        const auto history = load_completed_local_tournament_history(paths);
        check(history.scanned && !history.truncated &&
              history.unavailable_instances == 0 && history.completed.size() == 1 &&
              history.completed[0].definition.instance_id ==
                  restored.session->definition.instance_id &&
              local_tournament_coordinator_complete(history.completed[0]),
              "historical event recovered in History");
    };
    verify_restored();
    const auto migrated = snapshot();
    for (const auto& file : original) {
        const auto it = migrated.find(file.first);
        check(it != migrated.end() && it->second == file.second,
              "migration preserves each original predecessor artifact");
    }
    check(migrated.at(archive.lexically_relative(root)) ==
          original.at(fs::path("local-tournaments/active.urtournament")),
          "migration publishes byte-identical historical plan");
    verify_restored();
    check(snapshot() == migrated, "repeat cold restore leaves bytes unchanged");
}

int main(int argc, char** argv) {
    if (argc == 2) {
        const std::string mode = argv[1];
        if (mode.rfind("launch-", 0) == 0) return launch_retirement_process(mode);
        return live_lease_process(mode);
    }
    if (argc != 1) return 2;
    const auto unique =
        std::chrono::steady_clock::now().time_since_epoch().count();
    const auto root = fs::temp_directory_path() /
        ("ur-tournament-coordinator-" + std::to_string(unique)) /
        fs::u8path(u8"coordinator-测试-🎮");
    const auto tour = root / "local-tournaments";
    const auto records = root / "multiplayer-runs";
    check(fs::create_directories(records), "multiplayer Records root");
    const LocalTournamentCoordinatorPaths paths{
        tour.u8string(), records.u8string()};
    const std::string instance = "0123456789abcdef0123456789abcdef";
    const std::string other_instance = "abcdef0123456789abcdef0123456789";
    const std::vector<HostProfileCatalogEntry> catalog{
        {"alpha", {"MIKE", 0}},
        {"beta", {"ANDREW", 1}},
        {"gamma", {"ANNA", 2}},
    };
    auto missing = restore_local_tournament_coordinator(paths, catalog);
    check(!missing.usable() && missing.status == Status::Unavailable,
          "no synthetic active tournament on a fresh install");
    auto created = create_local_tournament_coordinator(
        paths, instance, {"alpha", "beta", "gamma"}, catalog,
        {"course:01", "course:04"});
    check(created.usable() && created.status == Status::Created,
          "catalog-authorized tournament created explicitly");
    check(fs::exists(tour / "active.urtournament") &&
          fs::exists(tour / instance / "session.urtournament"),
          "UTF-8 tournament root preserves native active and archive paths");
    auto state = *created.session;
    // Once a tournament's instance ID owns an archived plan, an unrelated
    // creator must not overwrite that durable schedule through a stale
    // exists() preflight. The coordinator now uses this exact create-only
    // store operation for its *first* immutable archive publication.
    const auto archive_path =
        (tour / instance / "session.urtournament").u8string();
    const auto native_archive_path = fs::u8path(archive_path);
    const auto incumbent_archive =
        load_historical_local_tournament_session_definition(archive_path);
    check(incumbent_archive.loaded(), "new tournament has a full archive");
    const auto conflicting_plan = make_local_tournament_session_definition(
        instance, {"alpha", "beta"}, catalog, {"course:01"});
    check(bool(conflicting_plan), "construct alternative valid same-ID plan");
    check(save_local_tournament_session_definition_if_current(
              archive_path, std::nullopt, *conflicting_plan) ==
              LocalTournamentSessionFileStatus::Conflict,
          "immutable instance archive rejects another valid creator");
    const auto preserved_archive =
        load_historical_local_tournament_session_definition(archive_path);
    check(preserved_archive.loaded() &&
          encode_local_tournament_session_definition(
              *preserved_archive.session) ==
          encode_local_tournament_session_definition(
              *incumbent_archive.session),
          "conflicting archive claim preserves original bytes and schedule");
    // Old builds could have a valid active pointer without an instance
    // archive. Migration must create-only claim that absent archive, and
    // must fail closed on a foreign/malformed archive rather than replace it.
    check(fs::remove(native_archive_path), "simulate pre-archive old build");
    const auto migrated = restore_local_tournament_coordinator(paths, catalog);
    check(migrated.usable(), "valid historical active session migrates archive");
    const auto migrated_archive =
        load_historical_local_tournament_session_definition(archive_path);
    check(migrated_archive.loaded() &&
          encode_local_tournament_session_definition(*migrated_archive.session) ==
          encode_local_tournament_session_definition(*incumbent_archive.session),
          "migration restores exact canonical session, not new results");
    // Another restorer may have won the exact same create-only claim.
    // A later normal restore must accept that identical complete archive.
    check(restore_local_tournament_coordinator(paths, catalog).usable(),
          "subsequent restorer accepts identical archive");
    check(fs::remove(native_archive_path), "prepare foreign archive migration denial");
    check(save_local_tournament_session_definition(
              archive_path, *conflicting_plan) ==
              LocalTournamentSessionFileStatus::Saved,
          "store alternative valid archive for migration refusal");
    check(restore_local_tournament_coordinator(paths, catalog).status ==
              Status::EvidenceRejected,
          "foreign archived schedule does not inherit current active result");
    const auto still_foreign =
        load_historical_local_tournament_session_definition(archive_path);
    check(still_foreign.loaded() &&
          encode_local_tournament_session_definition(*still_foreign.session) ==
              encode_local_tournament_session_definition(*conflicting_plan),
          "migration refuses to clobber the foreign archive");
    check(fs::remove(native_archive_path), "prepare corrupt archive migration denial");
    {
        std::ofstream damaged(fs::u8path(archive_path), std::ios::binary);
        damaged << "corrupt-future-archive\n";
        check(bool(damaged), "write unsupported archive bytes");
    }
    const auto prior_corrupt_bytes = fs::file_size(native_archive_path);
    check(restore_local_tournament_coordinator(paths, catalog).status ==
              Status::EvidenceRejected,
          "corrupt archive is not silently overwritten by migration");
    check(fs::file_size(native_archive_path) == prior_corrupt_bytes,
          "corrupt existing archive preserved for salvage");
    check(fs::remove(native_archive_path), "remove corrupt fixture before continuation");
    check(save_local_tournament_session_definition_if_current(
              archive_path, std::nullopt, *incumbent_archive.session) ==
              LocalTournamentSessionFileStatus::Saved,
          "restore known canonical archive before fixture gameplay");
    check(state.results.fixtures.size() == 3 &&
          local_tournament_next_unplayed_fixture(state) == 0 &&
          !local_tournament_coordinator_complete(state),
          "three real pairings and no fabricated completed tournament");

    auto duplicate = create_local_tournament_coordinator(
        paths, other_instance, {"alpha", "beta"}, catalog, {"course:01"});
    check(!duplicate.usable() && duplicate.status == Status::AlreadyExists,
          "existing active tournament cannot be replaced without user intent");
    const auto reused = create_local_tournament_coordinator(
        paths, instance, {"alpha", "beta", "gamma"}, catalog,
        {"course:01", "course:04"}, true);
    check(!reused.usable() && reused.status == Status::AlreadyExists,
          "even explicit replacement cannot reuse receipt-bearing instance ID");

    const std::string token0 = "11111111111111111111111111111111";
    const std::string token1 = "22222222222222222222222222222222";
    const std::string token2 = "33333333333333333333333333333333";

    const auto& first = state.results.fixtures[0];
    const std::string p1 = state.results.entrants[first.player1];
    const std::string p2 = state.results.entrants[first.player2];
    check(arm_local_tournament_fixture(state, 0, token0, "other", p2) ==
            Status::InvalidRequest && !state.launch.pending,
          "wrong Modern profile cannot preauthorize fixture launch");
    check(arm_local_tournament_fixture(state, 0, token0, p1, p2) ==
            Status::Armed && state.launch.pending,
          "explicit selected fixture persisted BEFORE guest route");
    check(fs::exists(tour / instance / "pending.urlaunch.live.urmutex"),
          "live fixture lease uses native Unicode directory");
    check(!local_tournament_capture_attempt_for(
        state, p1, p2, "course:04") &&
          !local_tournament_capture_attempt_for(
              state, "unrelated", p2, first.course_id),
          "guest course and Modern participant mismatch never tags capture");
    const auto live = local_tournament_capture_attempt_for(
        state, p2, p1, first.course_id);
    check(live && *live == token0,
          "real capture owns exact pre-race token even when seats reversed");
    auto pending_restart = restore_local_tournament_coordinator(paths, catalog);
    check(pending_restart.usable() &&
          !pending_restart.session->launch.pending &&
          !pending_restart.session->results.results[0],
          "relaunching process never invents points or resumes stale race");

    std::string stored0;
    write_real_pair(state, catalog, 0, 0x080, &stored0);
    check(commit_local_tournament_capture(state, token1, stored0) ==
            Status::InvalidRequest &&
          state.launch.pending && !state.results.results[0],
          "mismatched live capture token cannot award tournament points");
    const auto prior_checkpoint = *state.launch.pending;
    const auto checkpoint_file = (tour / instance / "pending.urlaunch").u8string();
    auto newer_checkpoint = prior_checkpoint;
    newer_checkpoint.attempt_id = token1;
    check(save_local_tournament_launch_file(checkpoint_file, newer_checkpoint) ==
              LocalTournamentLaunchFileStatus::Saved,
          "second process replaced disk launch checkpoint while owner raced");
    check(commit_local_tournament_capture(state, token0, stored0) ==
              Status::EvidenceRejected &&
          state.launch.pending && !state.results.results[0],
          "stale live attempt cannot claim receipt after checkpoint superseded");
    check(restore_local_tournament_coordinator(paths, catalog).usable() &&
          !restore_local_tournament_coordinator(paths, catalog)
               .session->results.results[0],
          "fresh recovery does not falsely credit superseded attempt");
    check(save_local_tournament_launch_file(checkpoint_file, prior_checkpoint) ==
              LocalTournamentLaunchFileStatus::Saved,
          "restore originally authorized checkpoint for next native test");
    const auto after_pair_before_receipt =
        restore_local_tournament_coordinator(paths, catalog);
    check(after_pair_before_receipt.usable() &&
          !after_pair_before_receipt.session->launch.pending &&
          !after_pair_before_receipt.session->results.results[0],
          "C14: saved run and match without fixture receipt award zero points");
    check(commit_local_tournament_capture(state, token0, stored0) ==
            Status::Committed &&
          !state.launch.pending && state.results.results[0],
          "exact saved 2P pair credits only the attempted fixture");
    check(!fs::exists(tour / instance / "pending.urlaunch"),
          "completed fixture retires exact launch checkpoint");
    check(fs::exists(tour / instance / "pending.urlaunch.urmutex"),
          "commit lock shares native Unicode checkpoint path");

    const auto fresh = restore_local_tournament_coordinator(paths, catalog);
    check(fresh.usable() && fresh.session->results.results[0] &&
          !fresh.session->results.results[1],
          "fresh load restores only exact persisted receipt-linked result");
    check(local_tournament_next_unplayed_fixture(*fresh.session) == 1,
          "continuation exposes first genuinely unfinished fixture");
    auto standings = local_tournament_standings(fresh.session->results);
    std::size_t points = 0;
    for (const auto& row : standings) points += row.points;
    check(points == 3, "validated stock win awards exactly 3 Modern points");

    state = *fresh.session;
    const auto& second = state.results.fixtures[1];
    const auto a = state.results.entrants[second.player1];
    const auto b = state.results.entrants[second.player2];
    check(arm_local_tournament_fixture(state, 1, token1, a, b) == Status::Armed,
          "next fixture opens with distinct attempt ID");
    check(cancel_local_tournament_capture(state, token0) ==
            Status::InvalidRequest && state.launch.pending,
          "stale cancellation cannot abort another fixture");
    check(cancel_local_tournament_capture(state, token1) ==
            Status::Cancelled && !state.launch.pending &&
          !state.results.results[1],
          "cancel retires checkpoint and makes no points");
    check(!fs::exists(tour / instance / "pending.urlaunch"),
          "cancel actually retires durable launch checkpoint");

    check(arm_local_tournament_fixture(state, 1, token1, a, b) == Status::Armed,
          "same incomplete fixture can be explicitly retried");
    std::string stored1;
    write_real_pair(state, catalog, 1, 0x100, &stored1);
    check(commit_local_tournament_capture(state, token1, stored0) ==
            Status::EvidenceRejected && !state.results.results[1] &&
          state.launch.pending,
          "a different already-saved race cannot inherit new fixture authority");
    const auto prior_fixture1_checkpoint = *state.launch.pending;
    // C15 crash cut: commit the real immutable fixture receipt without
    // calling coordinator's exact checkpoint retirement. This is the same
    // production receipt-publish operation at the boundary before cleanup.
    check(commit_saved_local_tournament_fixture(
              (tour / instance / "fixtures").u8string(), records.u8string(),
              stored1, instance, token1, state.launch, state.results) ==
              LocalTournamentResultLinkStatus::Committed &&
          state.results.results[1] &&
          fs::exists(tour / instance / "pending.urlaunch"),
          "C15: receipt is authoritative before pending retirement");
    const auto after_receipt_before_retire =
        restore_local_tournament_coordinator(paths, catalog);
    check(after_receipt_before_retire.usable() &&
          after_receipt_before_retire.session->results.results[1] &&
          !after_receipt_before_retire.session->launch.pending,
          "C15: restart credits exactly the receipt and never rearms old token");
    const auto restore_twice = restore_local_tournament_coordinator(paths, catalog);
    check(restore_twice.usable() &&
          restore_twice.session->results.results[1] &&
          !restore_twice.session->launch.pending,
          "C15: repeated restarts cannot duplicate the fixture result");
    check(retire_local_tournament_launch_file(
              checkpoint_file, prior_fixture1_checkpoint) ==
              LocalTournamentLaunchFileStatus::Saved,
          "retiring exact checkpoint after receipt preserves credit");
    // This C15 fixture deliberately bypassed the normal coordinator's
    // commit/retire method to stop at an exact crash boundary. Its simulated
    // recovery has now completed that cleanup, including the live OS lease.
    // A real process death would release the handle automatically.
    state.live_fixture_lock.reset();

    const auto& third = state.results.fixtures[2];
    check(arm_local_tournament_fixture(
        state, 2, token2,
        state.results.entrants[third.player1],
        state.results.entrants[third.player2]) == Status::Armed,
        "final unplayed fixture explicitly armed");
    std::string stored2;
    write_real_pair(state, catalog, 2, 0x200, &stored2);
    check(commit_local_tournament_capture(state, token2, stored2) ==
            Status::Committed, "final saved stock match committed");
    check(local_tournament_coordinator_complete(state) &&
          !local_tournament_next_unplayed_fixture(state),
          "completed tournament is based on ALL validated fixture results");

    auto completed = restore_local_tournament_coordinator(paths, catalog);
    check(completed.usable() &&
          local_tournament_coordinator_complete(*completed.session) &&
          local_tournament_standings(completed.session->results).size() == 3,
          "fresh process has complete ranked tournament after real disk loading");
    // History enumerates the shared root before validating ASCII instance
    // tokens. A directory with a name outside the Windows narrow code page
    // must not abort the scan or hide the genuine completed event.
    const auto unrelated_unicode = tour / fs::u8path(u8"unrelated-测试-🎮");
    check(fs::create_directory(unrelated_unicode),
          "create unrelated Unicode directory in tournament root");
    const auto initial_history =
        load_completed_local_tournament_history(paths);
    check(initial_history.scanned && !initial_history.truncated &&
          initial_history.unavailable_instances == 0 &&
          initial_history.incomplete_instances == 0 &&
          initial_history.completed.size() == 1 &&
          initial_history.completed[0].definition.instance_id == instance &&
          local_tournament_coordinator_complete(initial_history.completed[0]),
          "completed tournament remains visible with unrelated Unicode directory");
    check(fs::is_directory(unrelated_unicode),
          "History ignores unrelated Unicode directory without modifying it");
    const fs::path fixture_directory = tour / instance / "fixtures";
    check(fs::exists(fixture_directory), "instance receipt directory exists");
    const fs::path hidden_directory = tour / instance / "hidden-fixtures";
    fs::rename(fixture_directory, hidden_directory);
    const auto missing_evidence = restore_local_tournament_coordinator(
        paths, catalog);
    check(!missing_evidence.usable() &&
          missing_evidence.status == Status::EvidenceRejected,
          "missing receipt directory cannot present phantom empty standings");
    fs::rename(hidden_directory, fixture_directory);
    check(restore_local_tournament_coordinator(paths, catalog).usable(),
          "restored instance-owned receipt directory is readable again");

    // Pre-archive installations have an active pointer and receipt directory
    // but no immutable instance plan. An incomplete transfer must not publish
    // that plan until the same receipt-backed results are actually restorable.
    const auto read_bytes = [](const fs::path& path) {
        std::ifstream input(path, std::ios::binary);
        check(bool(input), "read persisted migration witness");
        return std::string(std::istreambuf_iterator<char>(input),
                           std::istreambuf_iterator<char>());
    };
    const auto active_path = tour / "active.urtournament";
    const auto active_bytes = read_bytes(active_path);
    const auto archive_bytes = read_bytes(native_archive_path);
    const auto migration_evidence = [&] {
        std::map<fs::path, std::string> bytes;
        for (const auto& dir : {records, fixture_directory}) {
            for (const auto& entry : fs::directory_iterator(dir)) {
                if (entry.is_regular_file()) {
                    bytes.emplace(entry.path(), read_bytes(entry.path()));
                }
            }
        }
        return bytes;
    };
    const auto evidence_before_migration = migration_evidence();
    check(fs::remove(native_archive_path), "model legacy completed active plan");
    fs::rename(fixture_directory, hidden_directory);
    check(restore_local_tournament_coordinator(paths, catalog).status ==
              Status::EvidenceRejected &&
          !fs::exists(native_archive_path) &&
          read_bytes(active_path) == active_bytes,
          "incomplete legacy transfer cannot publish an immutable plan");
    fs::rename(hidden_directory, fixture_directory);
    const auto missing_run = fs::u8path(stored0);
    const auto hidden_run = root / "held-migration-run";
    fs::rename(missing_run, hidden_run);
    check(restore_local_tournament_coordinator(paths, catalog).status ==
              Status::EvidenceRejected &&
          !fs::exists(native_archive_path) &&
          read_bytes(active_path) == active_bytes,
          "unresolvable legacy receipt cannot publish an immutable plan");
    fs::rename(hidden_run, missing_run);
    check(migration_evidence() == evidence_before_migration,
          "failed migration preserves all original receipt and race bytes");
    const auto recovered_legacy = restore_local_tournament_coordinator(paths, catalog);
    check(recovered_legacy.usable() &&
          local_tournament_coordinator_complete(*recovered_legacy.session) &&
          read_bytes(native_archive_path) == archive_bytes &&
          read_bytes(active_path) == active_bytes &&
          migration_evidence() == evidence_before_migration,
          "complete legacy evidence migrates exact archive and restores results");
    const auto recovered_history = load_completed_local_tournament_history(paths);
    check(recovered_history.scanned && recovered_history.completed.size() == 1 &&
          local_tournament_coordinator_complete(recovered_history.completed[0]),
          "migrated complete legacy event is visible in History");

    // An old completed tournament must not leak receipts into a newly
    // requested one even when it uses the same roster and ordinary courses.
    auto replacement = create_local_tournament_coordinator(
        paths, other_instance, {"alpha", "beta", "gamma"}, catalog,
        {"course:01", "course:04"}, true, 1, instance);
    check(replacement.usable() &&
          replacement.session->definition.instance_id == other_instance &&
          !replacement.session->results.results[0],
          "explicit replacement selects independent instance directory");
    auto replaced_reload = restore_local_tournament_coordinator(paths, catalog);
    check(replaced_reload.usable() &&
          replaced_reload.session->definition.instance_id == other_instance &&
          !replaced_reload.session->results.results[0],
          "old completed tournament never grants new-instance standings");

    // Stale UI must never replace the new active event; even its exact ID
    // is insufficient while its own fixtures are still unplayed.
    const auto stale_successor = create_local_tournament_coordinator(
        paths, instance, {"alpha", "beta", "gamma"}, catalog,
        {"course:01", "course:04"}, true, 1, instance);
    check(stale_successor.status == Status::InvalidRequest,
          "stale completed incumbent cannot replace a different active event");
    const auto premature_successor = create_local_tournament_coordinator(
        paths, instance, {"alpha", "beta", "gamma"}, catalog,
        {"course:01", "course:04"}, true, 1, other_instance);
    check(premature_successor.status == Status::InvalidRequest,
          "unfinished active event cannot be replaced via completed-event UI");
    // Explicit End Event is a distinct, identity-pinned replacement path.
    // A stale UI cannot replace the incumbent, even with explicit intent.
    const std::string ended_successor(32, 'e');
    const auto stale_end = create_local_tournament_coordinator(
        paths, ended_successor, {"alpha", "beta"}, catalog,
        {"course:01"}, true, 1, {}, instance);
    check(stale_end.status == Status::InvalidRequest,
          "stale End Event cannot replace a different active event");
    // Exercise the explicit end path in a disposable independent store,
    // leaving the main History and corruption scenarios unchanged.
    const auto end_root = tour / "end-event-witness";
    const LocalTournamentCoordinatorPaths end_paths{
        end_root.u8string(), paths.multiplayer_runs_directory};
    auto end_incumbent = create_local_tournament_coordinator(
        end_paths, other_instance, {"alpha", "beta"}, catalog, {"course:01"});
    check(end_incumbent.usable(), "create unfinished End Event incumbent");
    if (end_incumbent.usable()) {
        auto& live = *end_incumbent.session;
        const std::string attempt(32, 'd');
        check(arm_local_tournament_fixture(live, 0, attempt, "alpha", "beta") ==
              Status::Armed, "arm incumbent before replacement");
        const auto busy_end = create_local_tournament_coordinator(
            end_paths, ended_successor, {"alpha", "beta"}, catalog,
            {"course:01"}, true, 1, {}, other_instance);
        check(busy_end.status == Status::Busy,
              "End Event cannot supersede a live fixture owner");
        check(cancel_local_tournament_capture(live, attempt) == Status::Cancelled,
              "ordinary cancellation retires exact launch");
        const auto ended = create_local_tournament_coordinator(
            end_paths, ended_successor, {"alpha", "beta"}, catalog,
            {"course:01"}, true, 1, {}, other_instance);
        check(ended.usable(), "explicit End Event replaces exact unfinished instance");
        const auto cold = restore_local_tournament_coordinator(end_paths, catalog);
        check(cold.usable() && cold.session->definition.instance_id == ended_successor &&
              !cold.session->results.results[0], "cold reopen selects unplayed successor");
        const auto old_plan = end_root / other_instance / "session.urtournament";
        check(fs::exists(old_plan), "ended archive remains");
        const auto history = load_completed_local_tournament_history(end_paths);
        check(history.scanned && history.completed.empty() &&
              history.incomplete_instances == 2, "neither unfinished event enters History");
    }
    fs::remove_all(end_root);
    const auto after_replacement =
        load_completed_local_tournament_history(paths);
    check(after_replacement.scanned && !after_replacement.truncated &&
          after_replacement.completed.size() == 1 &&
          after_replacement.incomplete_instances == 1 &&
          after_replacement.completed[0].definition.instance_id == instance &&
          after_replacement.completed[0].results.results[0] &&
          after_replacement.completed[0].results.results[1] &&
          after_replacement.completed[0].results.results[2],
          "old completed event stays restorable after active instance changes");
    const auto deleted_profiles_history =
        load_completed_local_tournament_history(paths);
    check(deleted_profiles_history.scanned &&
          deleted_profiles_history.completed.size() == 1 &&
          deleted_profiles_history.completed[0].definition.instance_id == instance &&
          deleted_profiles_history.completed[0].results.results[0] &&
          deleted_profiles_history.completed[0].results.results[1] &&
          deleted_profiles_history.completed[0].results.results[2],
          "archived completed results remain visible after profile deletion");
    check(!restore_local_tournament_coordinator(paths, {}).usable(),
          "active tournament still requires current authorized profiles");
    // A valid stored plan moved under another random instance name cannot
    // give that instance somebody else's completed tournament result.
    const fs::path wrong_instance =
        tour / "ffffffffffffffffffffffffffffffff";
    fs::create_directories(wrong_instance / "fixtures");
    fs::copy_file(
        tour / instance / "session.urtournament",
        wrong_instance / "session.urtournament");
    const auto mislabeled = load_completed_local_tournament_history(paths);
    check(mislabeled.scanned && mislabeled.completed.size() == 1 &&
          mislabeled.unavailable_instances == 1,
          "archive directory must match its canonical embedded instance ID");
    fs::remove_all(wrong_instance);

    // A damaged immutable plan must remove that whole completed event from
    // visible history even though underlying general Multiplayer Records
    // still contain the old (otherwise valid) run/match pairs.
    {
        std::ofstream damaged(
            tour / instance / "session.urtournament",
            std::ios::binary | std::ios::trunc);
        damaged << "damaged tournament identity\n";
        check(bool(damaged), "damage test archived session");
    }
    const auto rejected_history =
        load_completed_local_tournament_history(paths);
    check(rejected_history.scanned &&
          rejected_history.completed.empty() &&
          rejected_history.unavailable_instances == 1 &&
          rejected_history.incomplete_instances == 1,
          "corrupt archive cannot receive retrospective standings credit");
    check(restore_local_tournament_coordinator(paths, catalog).usable(),
          "unrelated active tournament remains readable after archive damage");

    // Native host receipt-only retry, using the actual coordinator and
    // pair store. This is not a guest-play witness.
    auto native = restore_local_tournament_coordinator(paths, catalog);
    check(native.usable(), "native host restores active schedule");
    const auto& nf = native.session->results.fixtures[0];
    const auto np1 = native.session->results.entrants[nf.player1];
    const auto np2 = native.session->results.entrants[nf.player2];
    const int nc = (nf.course_id[7] - '0') * 10 + nf.course_id[8] - '0';
    BaldosaNativeTournamentHost host;
    check(!host.bind(np1, np2, nc), "ordinary 2P cannot auto-arm");
    check(host.arm(*native.session, 0, token0, np1, np2) == Status::Armed,
          "explicit native arm");
    check(!host.bind(np1, np2, nc == 1 ? 4 : 1),
          "wrong source course revokes attempt");
    check(host.published(token0, stored0) == Status::InvalidRequest,
          "wrong-course result cannot grant credit");
    check(host.arm(*native.session, 0, token1, np1, np2) == Status::Armed,
          "fresh explicit retry arm");
    const auto native_token = host.bind(np1, np2, nc);
    check(native_token && *native_token == token1 &&
          !host.bind(np1, np2, nc), "bind only at first source race entry");
    host.abandon_unsettled();
    check(host.published(native_token, stored0) == Status::InvalidRequest,
          "abandoned live result cannot credit");
    check(host.arm(*native.session, 0, token2, np1, np2) == Status::Armed,
          "next explicit arm");
    const auto exact_token = host.bind(np1, np2, nc);
    std::string native_pair;
    write_real_pair(*host.session(), catalog, 0, 0x400, &native_pair);
    // Independent byte census, including any invalid/duplicate artifacts.
    // No additional archive-catalog linker dependency in this fixture.
    const auto record_bytes = [&] {
        std::map<fs::path, std::string> bytes;
        for (const auto& entry : fs::directory_iterator(records)) {
            const auto ext = entry.path().extension();
            if (ext != ".urrun" && ext != ".urmatch") continue;
            std::ifstream input(entry.path(), std::ios::binary);
            check(bool(input), "ordinary pair artifact must be readable");
            bytes.emplace(entry.path(), std::string(
                std::istreambuf_iterator<char>(input),
                std::istreambuf_iterator<char>()));
            check(!input.bad(), "ordinary pair artifact read succeeds");
        }
        return bytes;
    };
    const auto pairs_before = record_bytes();
    check(pairs_before.count(fs::u8path(native_pair)) == 1 &&
          pairs_before.count(fs::u8path(
              multiplayer_match_record_path_for_run(native_pair))) == 1,
          "committed pair is present in raw-byte census");
    const auto native_fixtures = tour / other_instance / "fixtures";
    const auto saved_fixtures = tour / other_instance / "fixtures-saved";
    fs::rename(native_fixtures, saved_fixtures);
    { std::ofstream obstruction(native_fixtures); obstruction << "blocked"; }
    check(host.published(token1, native_pair) == Status::InvalidRequest,
          "stale token cannot attach pair");
    check(host.published(exact_token, native_pair) == Status::StorageFailed &&
          host.receipt_pending() && !host.session()->results.results[0],
          "receipt refusal retains exact pair and no standings");
    check(host.published(exact_token, stored0) == Status::InvalidRequest,
          "receipt retry path cannot be substituted");
    host.abandon_unsettled();
    check(host.receipt_pending() &&
          host.arm(*native.session, 0, token0, np1, np2) == Status::InvalidRequest,
          "settled receipt remains retryable and blocks new arm");
    fs::remove(native_fixtures);
    fs::rename(saved_fixtures, native_fixtures);
    check(host.retry_receipt() == Status::Committed &&
          !host.receipt_pending() && host.session()->results.results[0],
          "same committed path credited once after storage repair");
    check(host.retry_receipt() == Status::InvalidRequest &&
          record_bytes() == pairs_before,
          "receipt retry cannot duplicate ordinary Records");
    const auto native_cold = restore_local_tournament_coordinator(paths, catalog);
    check(native_cold.usable() && native_cold.session->results.results[0],
          "native receipt survives cold restore");

    predecessor_migration(root / "historical-predecessor");
    fs::remove_all(root);
    std::puts("local_tournament_session_coordinator_test: ok");
    return 0;
}
