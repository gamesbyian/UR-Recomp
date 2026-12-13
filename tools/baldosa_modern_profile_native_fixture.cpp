/* Native QA ONLY: produce one authentic Modern profile using the same
 * codecs/stores and path scheme as the shipping frontend. No fake serialization,
 * sample user directory, new persistent format, or game-specific test mode.
 *
 * Usage: ur-baldosa-profile-fixture EMPTY_USER_ROOT EXISTING_8192B_SRM
 */
#include "host_product_store.hpp"
#include "host_profile_store.hpp"
#include "host_profile_catalog.hpp"
#include "host_profile_runtime.hpp"
#include "completed_run_record.hpp"
#include "multiplayer_match_record.hpp"
#include "local_multiplayer_match_binding.hpp"
#include "baldosa_native_existing_profile_next_boot.hpp"
#include "baldosa_native_manual_sram_recovery.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

/* Isolated QA-only selector transition. Never mint a second persistent
 * profile grammar: use the established catalog, profile-state and global
 * CAS writers with existing Modern format validation.
 */
static int add_second_named_profile(const std::filesystem::path& root,
                                    const std::filesystem::path& seed,
                                    bool activate_second = true,
                                    bool add_third = false) {
    namespace fs = std::filesystem;
    using namespace ur::product;
    constexpr const char* kFirst = "native-ci-rider";
    constexpr const char* kSecond = "native-ci-second";
    constexpr const char* kThird = "native-ci-third";
    const char* added_id = add_third ? kThird : kSecond;
    if (add_third && activate_second) return 20;
    std::error_code ec;
    if (!fs::is_directory(root, ec) || ec ||
        !fs::is_regular_file(seed, ec) || ec ||
        fs::file_size(seed, ec) != kStockSramBytes || ec) return 21;
    const auto global_path = (root / "host-state-v1.txt").string();
    const auto roster_path = (root / "profiles-v1.txt").string();
    const auto original = load_host_product_state_file(global_path);
    auto roster = load_host_profile_catalog_file(roster_path);
    if (!original.loaded() || original.state->active_profile_id != kFirst ||
        !roster || roster->size() != (add_third ? 2u : 1u) ||
        (*roster)[0].profile_id != kFirst ||
        (add_third && (*roster)[1].profile_id != kSecond)) return 22;
    const auto first_root = resolve_host_profile_save_root(
        ExecutionMode::Modern, std::string(kFirst));
    const auto second_root = resolve_host_profile_save_root(
        ExecutionMode::Modern, std::string(added_id));
    if (!first_root.isolated() || !second_root.isolated() ||
        first_root.save_root == second_root.save_root) return 23;
    const auto first_state = load_host_profile_state_file(
        ExecutionMode::Modern,
        (root / first_root.save_root / "host-profile.txt").string(), kFirst);
    if (!first_state.loaded() ||
        !profile_catalog_authorizes_state(*roster, *first_state.state))
        return 24;
    const auto second_dir = root / second_root.save_root;
    if (fs::exists(second_dir, ec) || ec) return 25;

    // Preserve the existing --add-second ANDREW/index 1 for boot tests.
    // The separate played-stock-2P route presses P2 Down in the original
    // picker, selecting source rider index 2. A bound saved match must
    // reflect that actual guest identity without modifying guest rules.
    auto identity = make_legacy_racer_identity(
        add_third ? 3u : (activate_second ? 1u : 2u));
    auto second = make_default_host_profile_state(added_id);
    if (!identity || !second) return 26;
    std::array<std::uint8_t, kStockSramBytes> bytes{};
    {
        std::ifstream in(seed, std::ios::binary);
        if (!in.read(reinterpret_cast<char*>(bytes.data()), bytes.size()))
            return 27;
    }
    // A harmless, test-owned discriminator in a separate SRAM namespace.
    // The actual native callback observes these bytes before the first
    // guest frame; this does NOT assert a valid completed course result.
    bytes[bytes.size() - 1] ^=
        add_third ? static_cast<std::uint8_t>(0xA3u)
                  : static_cast<std::uint8_t>(0x5Au);
    second->racer_identity = *identity;
    if (capture_stock_sram_for_profile(ExecutionMode::Modern, *second,
        bytes.data(), bytes.size()) != HostProfileTransferStatus::Applied)
        return 28;
    if (!fs::create_directories(second_dir, ec) || ec) return 29;
    if (save_host_profile_state_file(
            ExecutionMode::Modern, (second_dir / "host-profile.txt").string(),
            *second) != HostProfileSaveStatus::Saved) return 30;
    {
        std::ofstream out(second_dir / "save.srm", std::ios::binary);
        if (!out.write(reinterpret_cast<const char*>(bytes.data()),
                       bytes.size())) return 31;
    }
    const auto before_roster = *roster;
    roster->push_back({added_id, *identity});
    if (save_host_profile_catalog_file_if_current(
            roster_path, before_roster, *roster) !=
            HostProfileCatalogSaveStatus::Saved) return 32;

    if (activate_second) {
        auto next = *original.state;
        next.active_profile_id = kSecond;
        // Existing historical fixture transition. Preserve the exact same
        // CAS and failure behavior for all previous 2P/boot consumers.
        if (save_host_product_state_file_if_current(
                global_path, *original.state, next) !=
                HostProductSaveStatus::Saved) return 33;
        std::fprintf(stdout,
            "UR_BALDOSA_NATIVE_PROFILE_FIXTURE switched=%s sram=%zu distinct=1\n",
            added_id, bytes.size());
    } else {
        // A played 2P match requires the P1 stock rider to match the selected
        // Modern P1 identity, not the incidental second registered profile.
        // Retain the first profile selector; no synthetic guest memory or
        // duplicate save files are introduced.
        std::fprintf(stdout,
            "UR_BALDOSA_NATIVE_PROFILE_FIXTURE registered=%s "
            "selected=%s sram=%zu distinct=1\n",
            added_id, kFirst, bytes.size());
    }
    return 0;
}

/* QA-only read-back through the original product stores. Establish that
 * the complete native save was published to the very same Modern profile
 * state, preserving the single existing persistence namespace.
 */
static int verify_native_checkpoint(const std::filesystem::path& root,
                                    const std::string& id) {
    namespace fs = std::filesystem;
    using namespace ur::product;
    if (!root.is_absolute() || !is_safe_profile_storage_id(id)) return 41;
    const auto decision = resolve_host_profile_save_root(
        ExecutionMode::Modern, std::optional<std::string>(id));
    if (!decision.isolated()) return 42;
    const auto profile = load_host_profile_state_file(
        ExecutionMode::Modern,
        (root / decision.save_root / "host-profile.txt").string(), id);
    const auto catalog = load_host_profile_catalog_file(
        (root / "profiles-v1.txt").string());
    if (!profile.loaded() || !catalog ||
        !profile_catalog_authorizes_state(*catalog, *profile.state) ||
        !profile.state->stock_sram) return 43;
    const auto native = root / decision.save_root / "save.srm";
    std::error_code ec;
    if (!fs::is_regular_file(native, ec) || ec ||
        fs::file_size(native, ec) != kStockSramBytes || ec)
        return 44;
    std::array<std::uint8_t, kStockSramBytes> bytes{};
    std::ifstream file(native, std::ios::binary);
    if (!file.read(reinterpret_cast<char*>(bytes.data()), bytes.size()))
        return 45;
    if (bytes != *profile.state->stock_sram) return 46;
    std::printf(
        "UR_BALDOSA_NATIVE_PROFILE VERIFIED profile=%s sram=%zu generation=%llu\n",
        id.c_str(), bytes.size(),
        static_cast<unsigned long long>(profile.state->autosave_generation));
    return 0;
}

// A QA-only archive fixture: saved with the existing canonical .urrun
// writer, unrelated to any game event completed by the current process.
// Read-only Records must display it but never treat it as Baldosa-compatible
// replay, a personal best, a win, or freshly published guest output.
static int seed_readonly_records_archive(
    const std::filesystem::path& root, const std::string& id) {
    namespace fs = std::filesystem;
    using namespace ur::product;
    if (!root.is_absolute() || !is_safe_profile_storage_id(id)) return 61;
    const auto roster =
        load_host_profile_catalog_file((root / "profiles-v1.txt").string());
    const auto selected = load_host_product_state_file(
        (root / "host-state-v1.txt").string());
    const auto target = resolve_host_profile_save_root(
        ExecutionMode::Modern, std::optional<std::string>(id));
    if (!roster || !selected.loaded() ||
        selected.state->active_profile_id != id || !target.isolated())
        return 62;
    const auto state = load_host_profile_state_file(
        ExecutionMode::Modern,
        (root / target.save_root / "host-profile.txt").string(), id);
    if (!state.loaded() ||
        !profile_catalog_authorizes_state(*roster, *state.state))
        return 63;
    const auto dir = root / "runs" / id;
    std::error_code ec;
    if (fs::exists(dir, ec) || ec || !fs::create_directories(dir, ec) || ec)
        return 64;
    CompletedRunRecord archived{};
    archived.provenance = {
        "uniracers-usa",
        "859ec99fdc25dd9b239d9085bf656e4f49c93a32faa5bb248da83efd68ebd478",
        "fixture-historical-backend",
        "course:01",
        "race-1p",
    };
    archived.elapsed_ticks60 = 930;
    archived.frame_count = 1600;
    if (!save_completed_run_record_file(
            (dir / "0001.urrun").string(), archived))
        return 65;
    {
        std::ofstream malformed(dir / "0002.urrun", std::ios::binary);
        malformed << "QA-corrupt-not-a-run\n";
        if (!malformed) return 66;
    }
    std::printf(
        "UR_BALDOSA_RECORDS_FIXTURE profile=%s valid=1 unavailable=1 scope=read_only\n",
        id.c_str());
    return 0;
}


/* QA-only canonical historical 2P pair. The real native Windows Records
 * path reads it but must never claim a guest-completed match. The incomplete
 * run exercises fail-closed unavailable accounting on the same archive.
 */
static int seed_readonly_two_player_archive(
    const std::filesystem::path& root, const std::string& id) {
    namespace fs = std::filesystem;
    using namespace ur::product;
    using namespace ur::title;
    if (!root.is_absolute() || !is_safe_profile_storage_id(id)) return 71;
    const auto selected = load_host_product_state_file(
        (root / "host-state-v1.txt").string());
    const auto roster =
        load_host_profile_catalog_file((root / "profiles-v1.txt").string());
    const auto profile_root = resolve_host_profile_save_root(
        ExecutionMode::Modern, std::optional<std::string>(id));
    if (!selected.loaded() || selected.state->active_profile_id != id ||
        !roster || !profile_root.isolated()) return 72;
    const auto saved = load_host_profile_state_file(
        ExecutionMode::Modern,
        (root / profile_root.save_root / "host-profile.txt").string(), id);
    if (!saved.loaded() ||
        !profile_catalog_authorizes_state(*roster, *saved.state))
        return 73;
    auto opponent = make_legacy_racer_identity(1);
    if (!opponent || !saved.state->racer_identity) return 74;
    const auto directory = root / "multiplayer-runs";
    std::error_code ec;
    if (fs::exists(directory, ec) || ec ||
        !fs::create_directories(directory, ec) || ec) return 75;

    CompletedRunRecord run{};
    run.provenance = {
        "uniracers-usa",
        "859ec99fdc25dd9b239d9085bf656e4f49c93a32faa5bb248da83efd68ebd478",
        "fixture-historical-2p-not-played",
        "course:01",
        "race-2p",
    };
    run.elapsed_ticks60 = 1720;
    run.frame_count = 200;
    run.inputs = {{0, 200, 0x10u, 0x20u}};
    OrdinaryTwoPlayerRaceResult source{};
    source.player1_rider = saved.state->racer_identity->rider_index;
    source.player2_rider = opponent->rider_index;
    source.player1_hundredths = 2866;
    source.player2_hundredths = 2977;
    source.outcome = OrdinaryTwoPlayerRaceOutcome::Player1Win;
    const auto bound = bind_local_multiplayer_match_context(
        source,
        HostProfileCatalogEntry{id, *saved.state->racer_identity},
        HostProfileCatalogEntry{"historical-qa-opponent", *opponent},
        UrUniracersCourseIdentity{1, 1});
    if (!bound.bound()) return 76;
    const auto pair = make_multiplayer_match_record(run, *bound.context);
    if (!pair) return 77;
    const auto valid_path = directory / "0001-match.urrun";
    if (!save_completed_run_record_file(valid_path.string(), run) ||
        !save_multiplayer_match_record_for_run(
            valid_path.string(), run, *pair)) return 78;
    // Deliberately incomplete second run: never invent match authority.
    if (!save_completed_run_record_file(
            (directory / "0002-incomplete.urrun").string(), run)) return 79;
    std::printf(
        "UR_BALDOSA_2P_RECORDS_FIXTURE selected=%s paired=1 unavailable=1 "
        "scope=read_only_historical_not_played\n", id.c_str());
    return 0;
}


namespace {
// Native Win32 fixture for the *real* create-only file API path, not an
// injected disk-full, true physical torn-write, or two-game-process oracle.
std::filesystem::path g_late_receipt_path;
bool g_late_receipt_written = false;
void publish_late_receipt_for_test() {
    std::ofstream out(g_late_receipt_path, std::ios::binary);
    out << "external prior receipt";
    out.flush();
    g_late_receipt_written = out.good();
}
int verify_immutable_recovery_archive_on_host(
    const std::filesystem::path& root) {
    namespace fs = std::filesystem;
    if (!fs::is_directory(root)) return 90;
    const auto read = [](const fs::path& path) {
        std::ifstream file(path, std::ios::binary);
        std::string content;
        std::getline(file, content);
        return content;
    };
    const auto first = root / "first-recovery-receipt.bin";
    if (!ur::product::write_host_create_staged(
            first.string(), "first evidence", "archive-win32")) return 91;
    if (read(first) != "first evidence") return 92;
    if (ur::product::write_host_create_staged(
            first.string(), "later evidence", "archive-win32")) return 93;
    if (read(first) != "first evidence") return 94;
    g_late_receipt_path = root / "late-collision-receipt.bin";
    g_late_receipt_written = false;
    if (ur::product::write_host_create_staged(
            g_late_receipt_path.string(), "not allowed", "archive-win32",
            publish_late_receipt_for_test)) return 95;
    if (!g_late_receipt_written ||
        read(g_late_receipt_path) != "external prior receipt") return 96;
    std::puts("UR_WIN32_SRAM_ARCHIVE_NO_REPLACE_PASS");
    return 0;
}
} // namespace

int main(int argc, char** argv) {
    namespace fs = std::filesystem;
    using namespace ur::product;
    constexpr const char* kProfile = "native-ci-rider";
    if (argc == 4 && std::strcmp(argv[3], "--verify-archive-no-replace") == 0)
        return verify_immutable_recovery_archive_on_host(argv[1]);
    if (argc == 4 && std::strcmp(argv[3], "--seed-readonly-records") == 0)
        return seed_readonly_records_archive(argv[1], argv[2]);
    if (argc == 4 && std::strcmp(argv[3], "--seed-readonly-2p") == 0)
        return seed_readonly_two_player_archive(argv[1], argv[2]);
    // QA-only explicit recovery tools use precisely the product backend.
    // No implicit repair on a normal native launch, and no guessed choice.
    if (argc == 4 &&
        (std::strcmp(argv[3], "--recover-keep-raw") == 0 ||
         std::strcmp(argv[3], "--recover-keep-typed") == 0)) {
        const bool keep_raw =
            std::strcmp(argv[3], "--recover-keep-raw") == 0;
        const auto status = recover_baldosa_legacy_sram_explicit(
            fs::path(argv[1]), argv[2],
            keep_raw ? BaldosaManualSramChoice::TrustGuestRaw
                     : BaldosaManualSramChoice::RestoreCommitted);
        std::printf("UR_BALDOSA_MANUAL_RECOVERY profile=%s choice=%s status=%u "
                    "user_choice_required=1 archive_before_repair=1\n",
                    argv[2], keep_raw ? "raw" : "typed",
                    static_cast<unsigned>(status));
        return status == BaldosaManualSramRecoveryStatus::RestoredRaw ||
                       status == BaldosaManualSramRecoveryStatus::RestoredCommitted ||
                       status == BaldosaManualSramRecoveryStatus::AlreadyConsistent
            ? 0 : 87;
    }
    if (argc == 4 && std::strcmp(argv[3], "--verify-native-save") == 0)
        return verify_native_checkpoint(argv[1], argv[2]);
    if (argc == 4 && std::strcmp(argv[3], "--add-second") == 0)
        return add_second_named_profile(argv[1], argv[2]);
    if (argc == 4 && std::strcmp(argv[3], "--add-second-keep-first") == 0)
        return add_second_named_profile(argv[1], argv[2], false);
    // QA-only valid third canonical racer: avoid inventing separate store
    // codecs and preserve selected first racer throughout publication.
    if (argc == 4 && std::strcmp(argv[3], "--add-third-keep-first") == 0)
        return add_second_named_profile(argv[1], argv[2], false, true);
    // QA-only entrypoint for a user-confirmed emergency target. Unlike the
    // ordinary UI selector, the old active profile may have a broken typed
    // sidecar/raw SRAM. Both remain untouched. Never auto-pick a destination.
    if (argc == 5 &&
        std::strcmp(argv[4], "--recover-select-healthy") == 0) {
        const auto result =
            select_baldosa_healthy_profile_from_damaged_for_next_boot(
                fs::path(argv[1]), argv[2], argv[3]);
        if (!result.selected()) return 85;
        std::printf("UR_BALDOSA_NATIVE_PROFILE_FIXTURE "
                    "recovered_healthy_next_boot=%s damaged=%s "
                    "damaged_files_unchanged=1\n",
                    result.next_profile_id.c_str(), argv[2]);
        return 0;
    }
    // TEST ONLY: explicit next-process selector, never create either identity.
    // Reuse exact production locked profile/catalog/typed/raw SRAM authority.
    if (argc == 5 &&
        std::strcmp(argv[4], "--select-existing-next-boot") == 0) {
        const auto result = select_baldosa_existing_profile_for_next_boot(
            fs::path(argv[1]), argv[2], argv[3]);
        if (!result.selected()) return 85;
        std::printf("UR_BALDOSA_NATIVE_PROFILE_FIXTURE "
                    "existing_next_boot=%s previous=%s no_guest_swap=1\n",
                    result.next_profile_id.c_str(), argv[2]);
        return 0;
    }
    if (argc != 3) return 2;

    const fs::path root(argv[1]);
    const fs::path seed(argv[2]);
    std::error_code ec;
    if (!fs::is_directory(root, ec) || ec ||
        !fs::is_regular_file(seed, ec) || ec ||
        fs::file_size(seed, ec) != kStockSramBytes || ec ||
        fs::exists(root / "host-state-v1.txt", ec) || ec) return 3;

    auto profile = make_default_host_profile_state(kProfile);
    auto identity = make_legacy_racer_identity(0);
    if (!profile || !identity) return 4;
    std::array<std::uint8_t, kStockSramBytes> source{};
    {
        std::ifstream in(seed, std::ios::binary);
        if (!in.read(reinterpret_cast<char*>(source.data()), source.size()))
            return 5;
    }
    if (capture_stock_sram_for_profile(
            ExecutionMode::Modern, *profile,
            source.data(), source.size()) != HostProfileTransferStatus::Applied)
        return 6;
    profile->racer_identity = *identity;

    const auto resolved = resolve_host_profile_save_root(
        ExecutionMode::Modern, std::string(kProfile));
    if (!resolved.isolated()) return 7;
    const fs::path save_root = root / resolved.save_root;
    if (!fs::create_directories(save_root, ec) || ec) return 8;
    if (save_host_profile_state_file(
            ExecutionMode::Modern, (save_root / "host-profile.txt").string(),
            *profile) != HostProfileSaveStatus::Saved) return 9;
    if (!fs::copy_file(seed, save_root / "save.srm",
                       fs::copy_options::none, ec) || ec) return 10;
    if (!save_host_profile_catalog_file(
            (root / "profiles-v1.txt").string(),
            {{kProfile, *identity}})) return 11;
    HostProductState global{};
    global.active_profile_id = kProfile;
    if (save_host_product_state_file(
            (root / "host-state-v1.txt").string(), global) !=
            HostProductSaveStatus::Saved) return 12;

    const auto reread = load_host_profile_state_file(
        ExecutionMode::Modern, (save_root / "host-profile.txt").string(),
        kProfile);
    const auto roster = load_host_profile_catalog_file(
        (root / "profiles-v1.txt").string());
    if (!reread.loaded() || !roster ||
        !profile_catalog_authorizes_state(*roster, *reread.state)) return 13;

    std::fprintf(stdout,
        "UR_BALDOSA_NATIVE_PROFILE_FIXTURE id=%s state=1 catalog=1 sram=%zu\n",
        kProfile, source.size());
    return 0;
}
