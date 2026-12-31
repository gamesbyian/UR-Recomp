#include "local_tournament_result_link_store.hpp"

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>
#include <thread>
#include <vector>
#include <array>

using namespace ur::product;
using namespace ur::title;
namespace fs = std::filesystem;
using Status = LocalTournamentResultLinkStatus;

void check(bool ok, const char* why) {
    if (!ok) {
        std::fprintf(stderr, "FAIL: %s\n", why);
        std::exit(1);
    }
}

CompletedRunRecord make_run(std::string course, std::uint16_t inputs) {
    CompletedRunRecord run;
    run.provenance = {
        "uniracers-usa",
        "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
        "native-sim-v1",
        std::move(course),
        "race-2p",
    };
    run.elapsed_ticks60 = 1726;
    run.frame_count = 2;
    run.inputs = {{0, 2, inputs, 0x001}};
    return run;
}

MultiplayerMatchRecord make_match(
    const CompletedRunRecord& run,
    const LocalTournamentState& tournament,
    std::size_t fixture_index) {
    const auto& fixture = tournament.fixtures[fixture_index];
    OrdinaryTwoPlayerRaceResult observed;
    observed.player1_rider = 0;
    observed.player2_rider = 1;
    observed.player1_hundredths = 2876;
    observed.player2_hundredths = kOrdinaryTwoPlayerNoTimeHundredths;
    observed.outcome = OrdinaryTwoPlayerRaceOutcome::Player1Win;
    const auto context = bind_local_multiplayer_match_context(
        observed,
        {tournament.entrants[fixture.player1], {"MIKE", 0}},
        {tournament.entrants[fixture.player2], {"ANDREW", 1}},
        UrUniracersCourseIdentity{
            1, static_cast<int>((fixture.course_id[7] - '0') * 10 +
                                (fixture.course_id[8] - '0'))});
    check(context.bound(), "real bound match from fixture identities");
    const auto match = make_multiplayer_match_record(run, *context.context);
    check(bool(match), "valid 2P pair metadata");
    return *match;
}

int main() {
    const auto initial = make_local_round_robin(
        {"alpha", "beta", "gamma"}, {"course:01", "course:04"});
    check(bool(initial), "canonical 3-entrant round robin");
    const std::string instance = "0123456789abcdef0123456789abcdef";
    const std::string first_attempt = "11111111111111111111111111111111";
    const std::string second_attempt = "22222222222222222222222222222222";
    const auto unique =
        std::chrono::steady_clock::now().time_since_epoch().count();
    const auto root = fs::temp_directory_path() /
        ("ur-local-fixture-link-test-" + std::to_string(unique));
    const auto run_root = root / "multiplayer-runs";
    const auto link_root = root / "fixtures";
    fs::create_directories(run_root);
    fs::create_directories(link_root);
    const auto run0 = make_run(initial->fixtures[0].course_id, 0x080);
    const auto match0 = make_match(run0, *initial, 0);
    std::string path0;
    std::string detail;
    check(append_multiplayer_match_pair(
        run_root.string(), run0, match0, &path0, &detail),
        "authoritative pair published to actual disk");

    // A validated general-Records pair alone cannot confer tournament points.
    auto no_links = restore_saved_local_tournament_fixtures(
        link_root.string(), run_root.string(), instance, *initial);
    check(no_links.restored() && !no_links.state->results[0],
          "fresh process does not infer tournament membership from race history");

    auto active = *initial;
    LocalTournamentLaunchState launch;
    check(local_tournament_arm_fixture(
        launch, active, instance, first_attempt, 0) ==
        LocalTournamentLaunchStatus::Armed, "explicit fixture launch token");
    check(commit_saved_local_tournament_fixture(
        link_root.string(), run_root.string(), path0, instance,
        second_attempt, launch, active) == Status::MatchRejected &&
        launch.pending && !active.results[0],
        "other live capture attempt cannot steal a saved result");
    check(commit_saved_local_tournament_fixture(
        link_root.string(), run_root.string(),
        (root / "outside.urrun").string(), instance,
        first_attempt, launch, active) == Status::InvalidInput &&
        launch.pending && !active.results[0],
        "outside run path rejected before evidence admission");
    check(commit_saved_local_tournament_fixture(
        link_root.string(), run_root.string(), path0, instance,
        first_attempt, launch, active) == Status::Committed &&
        !launch.pending && active.results[0],
        "exact live attempt + real admitted pair commits one fixture link");
    const auto link0 = link_root / "fixture-0.urfixture";
    check(fs::exists(link0) && !fs::exists(link0.string() + ".tmp"),
          "durable fixture link committed and no temporary residue");

#if !defined(_WIN32)
    // A byte-identical pair reached through an alias is not a canonical
    // Records pair. Exercise real filesystem redirects, without changing
    // the underlying run, sidecar or receipt.
    const auto alias_root = root / "redirected-runs";
    fs::create_directory_symlink(run_root, alias_root);
    const auto alias_links = root / "alias-fixtures";
    fs::create_directory(alias_links);
    auto alias_state = *initial;
    LocalTournamentLaunchState alias_launch;
    check(local_tournament_arm_fixture(
        alias_launch, alias_state, instance, first_attempt, 0) ==
        LocalTournamentLaunchStatus::Armed, "alias test fixture armed");
    const auto alias_path = alias_root / fs::path(path0).filename();
    check(commit_saved_local_tournament_fixture(
        alias_links.string(), alias_root.string(), alias_path.string(),
        instance, first_attempt, alias_launch, alias_state) ==
        Status::MatchRejected && alias_launch.pending &&
        !alias_state.results[0] &&
        fs::is_empty(alias_links),
        "redirected archive cannot mint a fixture receipt");
    const auto check_unavailable = [&](const fs::path& runs) {
        const auto unavailable = restore_saved_local_tournament_fixtures(
            link_root.string(), runs.string(), instance, *initial);
        check(!unavailable.restored() && !unavailable.state &&
              unavailable.status == Status::MatchRejected,
              "redirected pair cannot restore tournament standings");
    };
    check_unavailable(alias_root);
    const auto alias_parent = root / "redirected-parent";
    fs::create_directory_symlink(root, alias_parent);
    check_unavailable(alias_parent / run_root.filename());
    fs::remove(alias_parent);
    fs::remove(alias_root);
    for (const fs::path& artifact : std::array<fs::path, 2>{
            fs::path(path0),
            fs::path(multiplayer_match_record_path_for_run(path0))}) {
        const auto preserved = root / artifact.filename();
        fs::rename(artifact, preserved);
        fs::create_symlink(preserved, artifact);
        check_unavailable(run_root);
        check(commit_saved_local_tournament_fixture(
            alias_links.string(), run_root.string(), path0, instance,
            first_attempt, alias_launch, alias_state) ==
            Status::MatchRejected && alias_launch.pending &&
            !alias_state.results[0] && fs::is_empty(alias_links),
            "redirected individual artifact cannot mint fixture credit");
        fs::remove(artifact);
        fs::rename(preserved, artifact);
    }
    const auto direct_restore = restore_saved_local_tournament_fixtures(
        link_root.string(), run_root.string(), instance, *initial);
    check(direct_restore.restored() && direct_restore.state->results[0] &&
          !direct_restore.state->results[1],
          "restoring direct files recovers exactly the original fixture");
    check(commit_saved_local_tournament_fixture(
        alias_links.string(), run_root.string(), path0, instance,
        first_attempt, alias_launch, alias_state) == Status::Committed &&
        alias_state.results[0] && !alias_launch.pending,
        "direct pair remains eligible for independently armed fixture");
#endif

    // A Unicode Windows profile root must survive fixture publication,
    // Records pair lookup and cold restoration without an ANSI round trip.
    const fs::path unicode_links = root / fs::u8path(u8"fixtures-测试-🎮");
    const fs::path unicode_runs = root / fs::u8path(u8"runs-测试-🎮");
    fs::create_directories(unicode_links);
    fs::create_directories(unicode_runs);
    std::string unicode_run_path;
    check(append_multiplayer_match_pair(
        unicode_runs.u8string(), run0, match0, &unicode_run_path, &detail),
        "Unicode Records pair published through native filesystem path");
    auto unicode_state = *initial;
    LocalTournamentLaunchState unicode_launch;
    check(local_tournament_arm_fixture(
        unicode_launch, unicode_state, instance, first_attempt, 0) ==
        LocalTournamentLaunchStatus::Armed, "Unicode fixture armed");
    check(commit_saved_local_tournament_fixture(
        unicode_links.u8string(), unicode_runs.u8string(),
        unicode_run_path, instance, first_attempt, unicode_launch,
        unicode_state) == Status::Committed &&
        unicode_state.results[0] && !unicode_launch.pending,
        "Unicode fixture link commits exact Unicode-root saved pair");
    const fs::path unicode_link = unicode_links / "fixture-0.urfixture";
    check(fs::is_regular_file(unicode_link),
          "Unicode fixture link exists at native path");
    const auto unicode_restore = restore_saved_local_tournament_fixtures(
        unicode_links.u8string(), unicode_runs.u8string(), instance, *initial);
    check(unicode_restore.restored() &&
          unicode_restore.state->results[0] &&
          !unicode_restore.state->results[1],
          "Unicode fixture cold restoration credits exact saved result");
    check(restore_saved_local_tournament_fixtures(
        unicode_links.u8string(), (root / "unrelated-runs").u8string(), instance,
        *initial).status == Status::MatchRejected,
        "Unicode fixture cannot resolve a pair from the wrong Records root");

    // A second, separately valid process attempt for the same scheduled
    // fixture must NEVER overwrite the already published receipt. A prior
    // exists() check is not a concurrency transaction, so publication itself
    // must atomically reject an occupied final name.
    const auto alternate_run = make_run(initial->fixtures[0].course_id, 0x040);
    const auto alternate_match = make_match(alternate_run, *initial, 0);
    std::string alternate_path;
    check(append_multiplayer_match_pair(
        run_root.string(), alternate_run, alternate_match,
        &alternate_path, &detail), "competing valid pair published");
    std::ifstream before_link(link0, std::ios::binary);
    const std::string incumbent_bytes{
        std::istreambuf_iterator<char>(before_link),
        std::istreambuf_iterator<char>()};
    before_link.close();
    check(!incumbent_bytes.empty(), "incumbent receipt byte witness");
    auto competing = *initial;
    LocalTournamentLaunchState competitor_launch;
    const std::string competitor_attempt =
        "33333333333333333333333333333333";
    check(local_tournament_arm_fixture(
        competitor_launch, competing, instance, competitor_attempt, 0) ==
            LocalTournamentLaunchStatus::Armed,
        "independent second process could arm the same earlier fixture");
    check(commit_saved_local_tournament_fixture(
        link_root.string(), run_root.string(), alternate_path, instance,
        competitor_attempt, competitor_launch, competing) ==
            Status::Conflict && competitor_launch.pending &&
            !competing.results[0],
        "second valid fixture result cannot replace first, or commit memory");
    std::ifstream after_link(link0, std::ios::binary);
    const std::string preserved_bytes{
        std::istreambuf_iterator<char>(after_link),
        std::istreambuf_iterator<char>()};
    after_link.close();
    check(preserved_bytes == incumbent_bytes,
          "immutable published receipt remains byte exact after conflict");

    // Competing processes can pass the old exists() preflight concurrently.
    // Exercise actual parallel commits from independently armed in-memory
    // sessions: the file system, not preflight, must select the single winner.
    const auto race_links = root / "race-fixtures";
    fs::create_directory(race_links);
    constexpr std::size_t kWriters = 8;
    std::array<LocalTournamentLaunchState, kWriters> race_launches{};
    std::array<LocalTournamentState, kWriters> race_states{};
    std::array<std::string, kWriters> race_attempts{};
    std::array<Status, kWriters> race_statuses{};
    for (std::size_t i = 0; i < kWriters; ++i) {
        race_states[i] = *initial;
        race_attempts[i] = std::string(32, "12345678"[i]);
        check(local_tournament_arm_fixture(
            race_launches[i], race_states[i], instance,
            race_attempts[i], 0) == LocalTournamentLaunchStatus::Armed,
            "independent competitor is eligible");
    }
    std::atomic<std::size_t> at_start{0};
    std::atomic<bool> go{false};
    std::vector<std::thread> workers;
    for (std::size_t i = 0; i < kWriters; ++i) {
        workers.emplace_back([&, i] {
            at_start.fetch_add(1, std::memory_order_release);
            while (!go.load(std::memory_order_acquire)) {
                std::this_thread::yield();
            }
            race_statuses[i] = commit_saved_local_tournament_fixture(
                race_links.string(), run_root.string(), path0,
                instance, race_attempts[i], race_launches[i], race_states[i]);
        });
    }
    while (at_start.load(std::memory_order_acquire) != kWriters) {
        std::this_thread::yield();
    }
    go.store(true, std::memory_order_release);
    for (auto& worker : workers) worker.join();
    std::size_t winners = 0, conflicts = 0;
    for (std::size_t i = 0; i < kWriters; ++i) {
        if (race_statuses[i] == Status::Committed) {
            ++winners;
            check(race_states[i].results[0] && !race_launches[i].pending,
                  "only winning process changes its in-memory fixture");
        } else if (race_statuses[i] == Status::Conflict) {
            ++conflicts;
            check(!race_states[i].results[0] && race_launches[i].pending,
                  "losers retain their outstanding launch and fixture");
        } else {
            check(false, "concurrent fixture writer returned unexpected I/O status");
        }
    }
    check(winners == 1 && conflicts == kWriters - 1,
          "one atomic fixture receipt winner among eight concurrent writers");
    const auto race_restore = restore_saved_local_tournament_fixtures(
        race_links.string(), run_root.string(), instance, *initial);
    check(race_restore.restored() && race_restore.state->results[0],
          "single published contender restores as one valid fixture");
    for (const auto& entry : fs::directory_iterator(race_links)) {
        check(entry.path().filename().string().rfind(
            ".pending-urfixture-", 0) != 0,
            "all completed concurrent staging directories removed");
    }

    // A process killed before the atomic final-name claim can leave staging
    // debris. It must never become evidence or poison a valid fixture restore.
    const auto abandoned = link_root / ".pending-urfixture-abandoned";
    fs::create_directory(abandoned);
    {
        std::ofstream pending(abandoned / "fixture.tmp", std::ios::binary);
        pending << "unfinished alternate receipt";
    }

    const auto restored = restore_saved_local_tournament_fixtures(
        link_root.string(), run_root.string(), instance, *initial);
    check(restored.restored() && restored.state->results[0] &&
          !restored.state->results[1] && !restored.state->results[2],
          "fresh filesystem restoration credits exact fixture only");
    const auto rankings = local_tournament_standings(*restored.state);
    std::size_t points = 0;
    for (const auto& row : rankings) points += row.points;
    check(points == 3, "standings award actual validated result once");

    const auto run1 = make_run(initial->fixtures[1].course_id, 0x100);
    const auto match1 = make_match(run1, *initial, 1);
    std::string path1;
    check(append_multiplayer_match_pair(
        run_root.string(), run1, match1, &path1, &detail),
        "second ordinary 2P pair published");
    check(local_tournament_arm_fixture(
        launch, active, instance, second_attempt, 1) ==
        LocalTournamentLaunchStatus::Armed, "next incomplete fixture armed");
    check(commit_saved_local_tournament_fixture(
        link_root.string(), run_root.string(), path0, instance,
        second_attempt, launch, active) == Status::MatchRejected &&
        launch.pending && !active.results[1],
        "old fixture result cannot be credited to a new fixture");
    // A checksummed pair from a different title can be valid to the generic
    // codec yet must never earn Uniracers tournament credit.
    auto foreign_run = run1;
    foreign_run.provenance.game_id = "foreign-game";
    const auto foreign_match = make_match(foreign_run, *initial, 1);
    std::string foreign_path;
    check(append_multiplayer_match_pair(
        run_root.string(), foreign_run, foreign_match, &foreign_path, &detail),
        "foreign pair is internally valid and saved");
    const auto foreign_loaded = load_completed_run_record_file(foreign_path);
    check(foreign_loaded.loaded() && bool(load_multiplayer_match_record_for_run(
        foreign_path, *foreign_loaded.record)), "generic codec admits foreign pair");
    const auto read_bytes = [](const fs::path& file) {
        std::ifstream in(file, std::ios::binary);
        check(bool(in), "artifact available for byte witness");
        return std::string{std::istreambuf_iterator<char>(in),
                           std::istreambuf_iterator<char>()};
    };
    const auto foreign_raw = read_bytes(foreign_path);
    const auto foreign_sidecar = read_bytes(
        multiplayer_match_record_path_for_run(foreign_path));
    const auto link1_path = link_root / "fixture-1.urfixture";
    check(commit_saved_local_tournament_fixture(
        link_root.string(), run_root.string(), foreign_path, instance,
        second_attempt, launch, active) == Status::MatchRejected &&
        launch.pending && active.results[0] && !active.results[1] &&
        !fs::exists(link1_path) && read_bytes(link0) == incumbent_bytes,
        "foreign title denied without changing launch or incumbent receipt");
    check(commit_saved_local_tournament_fixture(
        link_root.string(), run_root.string(), path1, instance,
        second_attempt, launch, active) == Status::Committed &&
        active.results[1], "second actual 2P pair captured");
    const auto two = restore_saved_local_tournament_fixtures(
        link_root.string(), run_root.string(), instance, *initial);
    check(two.restored() && two.state->results[0] && two.state->results[1] &&
          !two.state->results[2], "multiple receipts restored all or nothing");
    check(restore_saved_local_tournament_fixtures(
        link_root.string(), run_root.string(),
        "abcdef0123456789abcdef0123456789", *initial).status ==
            Status::MatchRejected,
        "wrong active tournament ID cannot inherit saved fixture links");

    // Model a legacy receipt written by the previously permissive reader:
    // all seals, course, participants and outcome match the foreign pair.
    // A current restore must reject the whole projection, preserve the bytes
    // and recover the exact legitimate standings when the link is restored.
    const auto good_link1 = read_bytes(link1_path);
    const auto good_raw1 = read_bytes(path1);
    const auto good_sidecar1 = read_bytes(
        multiplayer_match_record_path_for_run(path1));
    const StoredMultiplayerMatch good_pair{path1, run1, match1};
    auto legacy_receipt = make_local_tournament_receipt(
        active, instance, 1, good_pair);
    check(bool(legacy_receipt), "valid incumbent receipt");
    legacy_receipt->run_checksum = foreign_match.run_artifact_checksum;
    const auto legacy_bytes = encode_local_tournament_receipt(*legacy_receipt);
    check(!legacy_bytes.empty(), "legacy receipt has canonical seal");
    const std::string legacy_body =
        "UR-LOCAL-TOURNAMENT-RESULT-LINK/1\nrun " +
        local_tournament_hex_bytes(fs::path(foreign_path).filename().string()) +
        "\nreceipt " + local_tournament_hex_bytes(legacy_bytes) + "\n";
    const auto foreign_link = legacy_body + "checksum " +
        local_tournament_hex64(local_tournament_fnv64(legacy_body)) + "\n";
    const auto write_link = [&](const std::string& bytes) {
        std::ofstream out(link1_path, std::ios::binary | std::ios::trunc);
        out << bytes;
        out.close();
        check(bool(out), "test link bytes written");
    };
    write_link(foreign_link);
    const auto foreign_restore = restore_saved_local_tournament_fixtures(
        link_root.string(), run_root.string(), instance, *initial);
    check(!foreign_restore.restored() && !foreign_restore.state &&
        foreign_restore.status == Status::MatchRejected &&
        foreign_restore.detail == "fixture run and match pair unavailable",
        "sealed legacy foreign link cannot award standings");
    check(read_bytes(link0) == incumbent_bytes &&
        read_bytes(link1_path) == foreign_link &&
        read_bytes(foreign_path) == foreign_raw &&
        read_bytes(multiplayer_match_record_path_for_run(foreign_path)) ==
            foreign_sidecar &&
        read_bytes(path1) == good_raw1 &&
        read_bytes(multiplayer_match_record_path_for_run(path1)) == good_sidecar1,
        "failed restore preserves valid and unavailable artifacts byte exact");
    write_link(good_link1);
    const auto recovered = restore_saved_local_tournament_fixtures(
        link_root.string(), run_root.string(), instance, *initial);
    check(recovered.restored() && recovered.state->results[0] &&
        recovered.state->results[1] && !recovered.state->results[2],
        "restoring the legitimate link restores both legitimate fixtures");

    // Independently validated match history remains valid, but a damaged
    // receipt cannot silently be skipped in otherwise valid standings.
    const auto link1 = link_root / "fixture-1.urfixture";
    {
        std::ofstream bad(link1, std::ios::binary | std::ios::trunc);
        bad << "corrupt receipt\n";
    }
    const auto failed = restore_saved_local_tournament_fixtures(
        link_root.string(), run_root.string(), instance, *initial);
    check(!failed.restored() && !failed.state &&
          failed.status == Status::MatchRejected,
          "corrupt later fixture invalidates entire standings restore");
    fs::remove(link1);
    const auto first_only = restore_saved_local_tournament_fixtures(
        link_root.string(), run_root.string(), instance, *initial);
    check(first_only.restored() && first_only.state->results[0] &&
          !first_only.state->results[1],
          "absent receipt cannot gain points from matching general Records");
    fs::remove(path0 + ".urmatch");
    check(restore_saved_local_tournament_fixtures(
        link_root.string(), run_root.string(), instance, *initial).status ==
            Status::MatchRejected,
        "missing bound match sidecar invalidates receipt");

    fs::remove_all(root);
    std::puts("local_tournament_result_link_store_test: ok");
    return 0;
}
