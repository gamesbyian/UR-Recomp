#include "baldosa_native_profile_path_guard.hpp"

#include <cassert>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>

namespace fs = std::filesystem;
using ur::product::baldosa_native_selected_profile_paths_are_real;

int main() {
    const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
    const fs::path workspace = fs::temp_directory_path() /
        ("ur-profile-root-guard-" + std::to_string(stamp));
    assert(fs::create_directory(workspace));
    const fs::path real_root = workspace / "actual-user-root";
    const fs::path profile = real_root / "saves/profile-alpha";
    assert(fs::create_directories(profile));
    { std::ofstream(profile / "host-profile.txt") << "profile"; }
    { std::ofstream(profile / "save.srm") << "sram"; }
    const fs::path selected = "saves/profile-alpha";
    assert(baldosa_native_selected_profile_paths_are_real(real_root, selected));
    assert(!baldosa_native_selected_profile_paths_are_real(
        real_root, "saves/profile-alpha/../profile-alpha"));

    // symlink_status() on descendants follows a redirected ancestor.
    // Check the user root itself before trusting its child file types.
    const fs::path redirected_root = workspace / "redirected-user-root";
    std::error_code ec;
    fs::create_directory_symlink(real_root, redirected_root, ec);
    if (!ec) {
        assert(!baldosa_native_selected_profile_paths_are_real(
            redirected_root, selected));
        assert(fs::exists(profile / "save.srm"));
    } else {
        std::cout << "SKIP: symlink creation unsupported: " << ec.message() << '\n';
    }
    // The publishing bridge and cold Records readers share this check.
    // Missing canonical first-run directories remain admissible, but a
    // redirected leaf or a missing child beneath a redirect never is.
    using ur::product::baldosa_native_archive_directory;
    using Archive = ur::product::BaldosaNativeArchiveDirectory;
    const auto runs = real_root / "runs";
    const auto named_runs = runs / "alpha";
    const auto multiplayer_runs = real_root / "multiplayer-runs";
    const auto foreign = workspace / "foreign-records";
    assert(fs::create_directory(foreign));
    assert(baldosa_native_archive_directory(named_runs) == Archive::Missing);
    assert(baldosa_native_archive_directory(multiplayer_runs) == Archive::Missing);
    assert(fs::create_directories(named_runs));
    assert(fs::create_directory(multiplayer_runs));
    assert(baldosa_native_archive_directory(named_runs) == Archive::Present);
    assert(baldosa_native_archive_directory(multiplayer_runs) == Archive::Present);
    assert(fs::remove(named_runs));
    assert(fs::remove(runs));
    assert(fs::remove(multiplayer_runs));
    for (const auto& redirected : {runs, multiplayer_runs}) {
        ec.clear();
        fs::create_directory_symlink(foreign, redirected, ec);
#if !defined(_WIN32)
        assert(!ec);
#endif
        if (!ec) {
            assert(baldosa_native_archive_directory(redirected) ==
                   Archive::Unavailable);
            assert(baldosa_native_archive_directory(redirected / "alpha") ==
                   Archive::Unavailable);
            assert(fs::remove(redirected));
        }
    }
    assert(fs::create_directory(runs));
    ec.clear();
    fs::create_directory_symlink(foreign, named_runs, ec);
#if !defined(_WIN32)
    assert(!ec);
#endif
    if (!ec) {
        assert(baldosa_native_archive_directory(named_runs) ==
               Archive::Unavailable);
        assert(fs::remove(named_runs));
    }
    assert(fs::is_empty(foreign));
    assert(baldosa_native_archive_directory(named_runs) == Archive::Missing);
    { std::ofstream(multiplayer_runs) << "not an archive"; }
    assert(baldosa_native_archive_directory(multiplayer_runs) == Archive::Unavailable);
    assert(fs::remove(multiplayer_runs));

    const auto scratch = real_root / "practice-session";
    const auto scratch_save = scratch / "save.srm";
    using ur::product::baldosa_native_practice_scratch_is_private;
    assert(!baldosa_native_practice_scratch_is_private(real_root));
    assert(fs::create_directory(scratch));
    assert(baldosa_native_practice_scratch_is_private(real_root));
    { std::ofstream(scratch_save) << "private"; }
    assert(baldosa_native_practice_scratch_is_private(real_root));
    assert(fs::remove(scratch_save));
    // A linked career save looks like a normal file to symlink_status.
    fs::create_hard_link(profile / "save.srm", scratch_save);
    assert(!baldosa_native_practice_scratch_is_private(real_root));
    assert(fs::remove(scratch_save));
    assert(baldosa_native_practice_scratch_is_private(real_root));
    assert(fs::remove(scratch));
    ec.clear();
    fs::create_directory_symlink(profile, scratch, ec);
    if (!ec) {
        assert(!baldosa_native_practice_scratch_is_private(real_root));
        assert(fs::remove(scratch));
    }
    assert(fs::create_directory(scratch));
    ec.clear();
    fs::create_symlink(profile / "save.srm", scratch_save, ec);
    if (!ec) {
        assert(!baldosa_native_practice_scratch_is_private(real_root));
        assert(fs::remove(scratch_save));
    }
    assert(baldosa_native_practice_scratch_is_private(real_root));
    if (fs::is_symlink(redirected_root))
        assert(!baldosa_native_practice_scratch_is_private(redirected_root));
    std::string career;
    { std::ifstream saved(profile / "save.srm"); saved >> career; }
    assert(career == "sram");
    fs::remove_all(workspace);
    std::cout << "PASS: direct named-profile root and redirected-root guard\n";
}
