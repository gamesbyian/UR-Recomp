#include "local_tournament_session_store.hpp"

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>
#include <vector>

using namespace ur::product;
namespace fs = std::filesystem;

void require(bool ok, const char* message) {
    if (!ok) {
        std::fprintf(stderr, "FAIL: %s\n", message);
        std::exit(1);
    }
}

std::string read_bytes(const fs::path& path) {
    std::ifstream in(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(in),
            std::istreambuf_iterator<char>()};
}

void put_bytes(const fs::path& path, const std::string& content) {
    std::ofstream out(path, std::ios::binary | std::ios::trunc);
    out.write(content.data(), static_cast<std::streamsize>(content.size()));
    require(bool(out), "test fixture writes");
}

void test_multi_leg_codec(const std::vector<HostProfileCatalogEntry>& catalog,
                         const std::string& id) {
    const auto three = make_local_tournament_session_definition(
        id, {"alice", "bob"}, catalog, {"course:01", "course:04"}, 3);
    require(bool(three) && three->empty_schedule.legs == 3 &&
            three->empty_schedule.fixtures.size() == 3,
            "two racers best of three");
    const std::string encoded = encode_local_tournament_session_definition(*three);
    require(encoded.rfind("UR-LOCAL-TOURNAMENT-SESSION/2\ninstance " + id +
                "\nlegs 3\nentrants 2\n", 0) == 0,
            "multi-leg sessions use v2 with an explicit legs record");
    const auto decoded = decode_local_tournament_session_definition(encoded, catalog);
    require(bool(decoded) && decoded->empty_schedule.legs == 3 &&
            decoded->empty_schedule.fixtures.size() == 3 &&
            encode_local_tournament_session_definition(*decoded) == encoded,
            "v2 round trip rebuilds the multi-leg schedule");
    const auto historical =
        decode_local_tournament_historical_session_definition(encoded);
    require(bool(historical) && historical->empty_schedule.legs == 3,
            "historical decode keeps legs");

    auto as_v1 = encoded;
    as_v1.replace(0, 29, "UR-LOCAL-TOURNAMENT-SESSION/1");
    require(!decode_local_tournament_session_definition(as_v1, catalog),
            "v1 header cannot carry a legs record");
    auto wrong_legs = encoded;
    wrong_legs.replace(wrong_legs.find("legs 3"), 6, "legs 2");
    require(!decode_local_tournament_session_definition(wrong_legs, catalog),
            "legs are sealed by the schedule digest and checksum");

    const auto one = make_local_tournament_session_definition(
        id, {"alice", "bob"}, catalog, {"course:01"}, 1);
    const std::string v1 = encode_local_tournament_session_definition(*one);
    require(v1.rfind("UR-LOCAL-TOURNAMENT-SESSION/1\n", 0) == 0 &&
            v1.find("legs") == std::string::npos,
            "single-leg sessions keep the original v1 bytes");
    require(!make_local_tournament_session_definition(
                id, {"alice", "bob"}, catalog, {"course:01"}, 4),
            "legs above the cap are refused");
}

int main() {
    const std::vector<HostProfileCatalogEntry> catalog{
        {"alice", {}}, {"bob", {}}, {"carol", {}}, {"other", {}},
    };
    const std::string id = "0123456789abcdef0123456789abcdef";
    test_multi_leg_codec(catalog, id);
    const auto session = make_local_tournament_session_definition(
        id, {"alice", "bob", "carol"}, catalog,
        {"course:01", "course:04"});
    require(bool(session), "explicit catalog-authorized session");
    require(session->empty_schedule.fixtures.size() == 3,
            "canonical odd-roster round robin");
    const std::string canonical =
        encode_local_tournament_session_definition(*session);
    require(canonical.rfind("UR-LOCAL-TOURNAMENT-SESSION/1\n", 0) == 0,
            "canonical session magic");
    const auto decoded = decode_local_tournament_session_definition(
        canonical, catalog);
    require(bool(decoded) && decoded->instance_id == id &&
            decoded->empty_schedule.fixtures.size() == 3 &&
            encode_local_tournament_session_definition(*decoded) == canonical,
            "session reload reconstitutes identical fixture schedule");
    require(!decoded->empty_schedule.results[0],
            "session never stores invented result cells");
    const auto historical =
        decode_local_tournament_historical_session_definition(canonical);
    require(bool(historical) &&
            encode_local_tournament_session_definition(*historical) == canonical,
            "read-only historic decoder preserves strict canonical identity");
    require(!decode_local_tournament_session_definition(canonical, {}),
            "active tournament cannot inherit deleted profile roster");
    require(bool(decode_local_tournament_historical_session_definition(canonical)),
            "completed history retains schedule after all profiles are deleted");

    require(!make_local_tournament_session_definition(
        id, {"alice", "intruder"}, catalog, {"course:01"}),
        "selected entrant must appear in authoritative catalog");
    require(!make_local_tournament_session_definition(
        id, {"alice", "ALICE"}, catalog, {"course:01"}),
        "Windows-equivalent profile cannot occupy distinct entries");
    require(!make_local_tournament_session_definition(
        id, {"alice", "bob"}, catalog, {"course:02"}),
        "non-Race course cannot become tournament fixture");
    require(!make_local_tournament_session_definition(
        id, {"alice", "bob"}, catalog, {"course:01", "course:01"}),
        "duplicate course pool rejected");
    require(!make_local_tournament_session_definition(
        "not-an-instance", {"alice", "bob"}, catalog, {"course:01"}),
        "instance token cannot derive from arbitrary names");
    require(!decode_local_tournament_session_definition(
        canonical, {catalog[0], catalog[1]}),
        "deleted roster profile prevents session restore");
    std::string changed = canonical;
    changed[changed.find("course:04")] = 'x';
    require(!decode_local_tournament_session_definition(changed, catalog) &&
            !decode_local_tournament_historical_session_definition(changed),
            "mutated course invalidates active AND historical canonical payload");
    changed = canonical + "\n";
    require(!decode_local_tournament_session_definition(changed, catalog),
            "extra trailing bytes rejected");
    changed = canonical;
    changed.replace(0, 2, "xx");
    require(!decode_local_tournament_session_definition(changed, catalog),
            "unknown version rejected");

    auto finished = *session;
    finished.empty_schedule.results[0] = LocalTournamentRecordedResult{
        "1111111111111111", ur::title::OrdinaryTwoPlayerRaceOutcome::Draw, false, "1111111111111111.urrun", "a", "b"};
    require(encode_local_tournament_session_definition(finished).empty(),
            "completed results cannot be smuggled into immutable session");
    auto drifted = *session;
    drifted.empty_schedule.fixtures[0].course_id = "course:39";
    require(encode_local_tournament_session_definition(drifted).empty(),
            "authored fixture drift rejected");

    const auto unique =
        std::chrono::steady_clock::now().time_since_epoch().count();
    const fs::path root = fs::temp_directory_path() /
        ("ur-local-tournament-session-" + std::to_string(unique));
    require(fs::create_directory(root), "test directory");
    const fs::path path = root / "active.urtournament";
    using S = LocalTournamentSessionFileStatus;
    require(load_local_tournament_session_definition(
        path.string(), catalog).status == S::Missing,
        "unstarted session remains absent, not implicit");
    require(save_local_tournament_session_definition(
        path.string(), *session) == S::Saved,
        "session published through same-directory replacement");
    require(read_bytes(path) == canonical && !fs::exists(path.string() + ".tmp"),
            "disk bytes exactly canonical and no temporary residue");
    const auto fresh = load_local_tournament_session_definition(
        path.string(), catalog);
    require(fresh.loaded() &&
            fresh.session->instance_id == id &&
            fresh.session->empty_schedule.fixtures.size() == 3,
            "fresh filesystem load reconstructs active fixture plan");
    require(load_local_tournament_session_definition(
        path.string(), {catalog[0],catalog[1]}).status == S::Rejected,
        "fresh active load refuses missing roster member");
    const auto archived_without_profiles =
        load_historical_local_tournament_session_definition(path.string());
    require(archived_without_profiles.loaded() &&
            archived_without_profiles.session->instance_id == id,
            "fresh completed-event load preserves canonical plan without catalog");
    require(save_local_tournament_session_definition(
        path.string(), finished) == S::Rejected &&
        read_bytes(path) == canonical,
        "invalid replacement leaves previous session intact");
    put_bytes(path, canonical.substr(0, canonical.size() - 1));
    require(load_local_tournament_session_definition(
        path.string(), catalog).status == S::Rejected &&
        load_historical_local_tournament_session_definition(
            path.string()).status == S::Rejected,
        "truncation rejected in both active and historical file readers");
    put_bytes(path, std::string(4097, 'x'));
    require(load_local_tournament_session_definition(
        path.string(), catalog).status == S::Rejected,
        "oversized disk input bounded before allocation");
    require(save_local_tournament_session_definition(
        path.string(), *session) == S::Saved,
        "canonical session can replace a damaged disk payload");
    require(read_bytes(path) == canonical, "repaired session byte exact");


    // SDL-style UTF-8 directory names must survive the same Windows native
    // filesystem boundary for the writer, CAS mutex and both file readers.
    const fs::path unicode_dir = root / fs::u8path(u8"session-测试-🎮");
    require(fs::create_directory(unicode_dir), "Unicode session fixture");
    const fs::path unicode_file = unicode_dir / "active.urtournament";
    const std::string utf8_file = unicode_file.u8string();
    require(save_local_tournament_session_definition_if_current(
                utf8_file, std::nullopt, *session) == S::Saved,
            "UTF-8 session create-only CAS");
    require(fs::is_regular_file(unicode_file) &&
            fs::is_regular_file(fs::path(unicode_file).concat(".urmutex")) &&
            read_bytes(unicode_file) == canonical,
            "UTF-8 session and mutex occupy native Unicode directory");
    const auto unicode_loaded =
        load_local_tournament_session_definition(utf8_file, catalog);
    const auto unicode_historical =
        load_historical_local_tournament_session_definition(utf8_file);
    require(unicode_loaded.loaded() && unicode_historical.loaded() &&
            encode_local_tournament_session_definition(
                *unicode_loaded.session) == canonical &&
            encode_local_tournament_session_definition(
                *unicode_historical.session) == canonical,
            "UTF-8 session active and historical readers agree");
    require(save_local_tournament_session_definition_if_current(
                utf8_file, std::nullopt, *session) == S::Conflict &&
            read_bytes(unicode_file) == canonical,
            "UTF-8 create-only CAS cannot overwrite incumbent session");
    require(save_local_tournament_session_definition_if_current(
                utf8_file, *session, *session) == S::Saved &&
            read_bytes(unicode_file) == canonical,
            "UTF-8 matching CAS preserves canonical session bytes");

    fs::remove_all(root);
    std::puts("local_tournament_session_store_test: ok");
    return 0;
}
