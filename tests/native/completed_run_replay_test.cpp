#include "completed_run_replay.hpp"
#include "local_tournament_utf8_path.hpp"

#include <cassert>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>

using namespace ur::product;

namespace {

CompletedRunRecord record() {
    CompletedRunRecord out;
    out.provenance = {
        "uniracers-usa",
        "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
        "native-sim-v1",
        "course:01",
        "race-1p",
    };
    out.elapsed_ticks60 = 1713;
    out.frame_count = 168;
    out.splits = {{"finish", 1713}};
    out.inputs = {
        {0, 120, 0x80, 0},
        {120, 24, 0x81, 0},
        {144, 24, 0x80, 0},
    };
    return out;
}

}  // namespace

int main(int argc, char** argv) {
    assert(argc == 2);
    const std::filesystem::path path(argv[1]);

    std::string detail;
    const auto run = record();
    assert(stage_completed_run_replay_input_file(path.string(), run, &detail));

    std::ifstream in(path, std::ios::binary);
    std::ostringstream text;
    text << in.rdbuf();
    assert(text.str() == encode_completed_run_input_file(run));

    // Independent game processes can share a data root. Reservations must
    // never alias, stage different streams without clobbering one another,
    // and clean up only their own lifetime-owned directory.
    const auto user_root = path.parent_path() / "replay-isolation";
    CompletedRunReplayInputStage first_stage;
    CompletedRunReplayInputStage second_stage;
    assert(!first_stage.reserve(""));
    assert(first_stage.input_path().empty());
    assert(first_stage.reserve(user_root.string()));
    assert(second_stage.reserve(user_root.string()));
    const std::string first_path = first_stage.input_path();
    const std::string second_path = second_stage.input_path();
    assert(!first_path.empty() && first_path != second_path);
    assert(std::filesystem::is_directory(
        std::filesystem::path(first_path).parent_path()));
    auto other_run = run;
    other_run.inputs[0].p1_mask = 0x40;
    assert(stage_completed_run_replay_input_file(first_path, run, &detail));
    assert(stage_completed_run_replay_input_file(second_path, other_run, &detail));
    {
        std::ifstream first_input(first_path, std::ios::binary);
        std::ifstream second_input(second_path, std::ios::binary);
        std::ostringstream first_bytes, second_bytes;
        first_bytes << first_input.rdbuf();
        second_bytes << second_input.rdbuf();
        assert(first_bytes.str() == encode_completed_run_input_file(run));
        assert(second_bytes.str() == encode_completed_run_input_file(other_run));
        assert(first_bytes.str() != second_bytes.str());
    }
    first_stage.clear();
    assert(!std::filesystem::exists(first_path));
    assert(std::filesystem::exists(second_path));
    second_stage.clear();
    assert(!std::filesystem::exists(second_path));
    assert(first_stage.input_path().empty());
    assert(second_stage.input_path().empty());

    // Reject an existing replay namespace that redirects staged input to a
    // different directory. Symlink creation may need privilege on Windows.
    const auto redirected_root = path.parent_path() / "replay-redirected-root";
    const auto foreign_replay = path.parent_path() / "foreign-replay";
    std::filesystem::create_directories(redirected_root);
    std::filesystem::create_directories(foreign_replay);
    std::error_code link_error;
    std::filesystem::create_directory_symlink(
        foreign_replay, redirected_root / "replay", link_error);
#if !defined(_WIN32)
    assert(!link_error);
#endif
    if (!link_error) {
        CompletedRunReplayInputStage redirected;
        assert(!redirected.reserve(redirected_root.string()));
        assert(redirected.input_path().empty());
        assert(std::filesystem::is_empty(foreign_replay));
    }

    // The product and SDL paths are UTF-8, even when Windows' active code
    // page cannot represent the directory. Keep both reserved paths and the
    // staged input file round-trippable through the native filesystem.
    const auto unicode_root = path.parent_path() /
        std::filesystem::u8path(u8"replay-資料-🚲");
    CompletedRunReplayInputStage unicode_stage;
    assert(unicode_stage.reserve(unicode_root.u8string()));
    const std::string unicode_input = unicode_stage.input_path();
    assert(!unicode_input.empty());
    assert(std::filesystem::is_directory(
        host_native_path_from_utf8(unicode_input).parent_path()));
    assert(stage_completed_run_replay_input_file(unicode_input, run, &detail));
    {
        std::ifstream staged(host_native_path_from_utf8(unicode_input),
                             std::ios::binary);
        std::ostringstream staged_bytes;
        staged_bytes << staged.rdbuf();
        assert(staged_bytes.str() == encode_completed_run_input_file(run));
    }
    unicode_stage.clear();
    assert(!std::filesystem::exists(host_native_path_from_utf8(unicode_input)));

#if defined(__linux__)
    // A buffered stream may accept write() but fail on flush/close. Never
    // report a staged replay as ready if the disk could not receive it.
    detail.clear();
    assert(!stage_completed_run_replay_input_file("/dev/full", run, &detail));
    assert(detail == "cannot write replay input" ||
           detail == "cannot finish replay input");
#endif

    auto invalid = run;
    invalid.inputs[1].start_frame = 10;
    assert(!stage_completed_run_replay_input_file(
        (path.string() + ".invalid"), invalid, &detail));

    // A browser selection remains a snapshot, never persistent authority.
    // Revalidate the on-disk record before staging it into the next race.
    const auto saved_path = path.string() + ".urrun";
    const RunPlaybackTarget target{
        run.provenance.game_id, run.provenance.rom_sha256,
        run.provenance.build_compat_id, run.provenance.course_id,
        run.provenance.mode,
    };
    assert(save_completed_run_record_file(saved_path, run, &detail));
    const auto reloaded = reload_matching_completed_run_replay_record(
        saved_path, run, target);
    assert(reloaded);
    assert(encode_completed_run_input_file(*reloaded) ==
           encode_completed_run_input_file(run));

    // A selected file or its direct archive can be replaced after the
    // browser scan. Matching record bytes alone cannot grant authority to
    // a redirected artifact. The source and foreign copy stay untouched.
    {
        namespace fs = std::filesystem;
        const auto scope = path.parent_path() / "replay-selection-scope";
        const auto archive = scope / "profile";
        const auto external = scope / "other-profile";
        fs::create_directories(archive);
        fs::create_directories(external);
        const auto selected = archive / "selected.urrun";
        const auto foreign = external / "selected.urrun";
        assert(save_completed_run_record_file(selected.u8string(), run));
        assert(save_completed_run_record_file(foreign.u8string(), run));
        assert(reload_matching_completed_run_replay_record(
            selected.u8string(), run, target));
        assert(fs::remove(selected));
        std::error_code ec;
        fs::create_symlink(foreign, selected, ec);
#if !defined(_WIN32)
        assert(!ec);
#endif
        if (!ec) {
            NativeCompletedRunReplay redirected;
            assert(!redirected.arm(selected.u8string(), run, target));
            assert(redirected.phase() == NativeReplayPhase::Idle);
            assert(fs::remove(selected));
        }
        ec.clear();
        const auto alias = scope / "redirected-profile";
        fs::create_directory_symlink(external, alias, ec);
#if !defined(_WIN32)
        assert(!ec);
#endif
        if (!ec) {
            assert(!reload_matching_completed_run_replay_record(
                (alias / "selected.urrun").u8string(), run, target));
            assert(fs::remove(alias));
        }
        assert(load_completed_run_record_file(foreign.u8string()).loaded());
        assert(save_completed_run_record_file(selected.u8string(), run));
        assert(reload_matching_completed_run_replay_record(
            selected.u8string(), run, target));
        fs::remove_all(scope);
    }

    // Native Records cannot arm an identical artifact from a different
    // profile, a stale cached owner, a traversal or a redirected ancestor.
    {
        namespace fs = std::filesystem;
        const auto root = fs::absolute(path.parent_path() / "scoped-native-replay");
        const auto archive = root / "runs" / "racer-a";
        const auto other = root / "runs" / "racer-b";
        fs::create_directories(archive);
        fs::create_directories(other);
        const auto selected = archive / "0001.urrun";
        const auto foreign = other / "0001.urrun";
        assert(save_completed_run_record_file(selected.u8string(), run));
        assert(save_completed_run_record_file(foreign.u8string(), run));
        NativeCompletedRunReplay scoped;
        const auto arm = [&](const std::string& owner, const fs::path& entry,
                             const RunPlaybackTarget& requested) {
            return scoped.arm_profile_record(root.u8string(), "racer-a",
                owner, entry.u8string(), run, requested);
        };
        assert(!arm("racer-b", selected, target));
        assert(!arm("racer-a", foreign, target));
        assert(!arm("racer-a", archive / ".." / "racer-a" / "0001.urrun", target));
        auto stale_build = target;
        stale_build.build_compat_id = "different-build";
        assert(!arm("racer-a", selected, stale_build));
        assert(scoped.phase() == NativeReplayPhase::Idle);
        assert(arm("racer-a", selected, target));
        scoped.cancel();

        const auto real_runs = root / "real-runs";
        fs::rename(root / "runs", real_runs);
        std::error_code ec;
        fs::create_directory_symlink(real_runs, root / "runs", ec);
#if !defined(_WIN32)
        assert(!ec);
#endif
        if (!ec) {
            assert(!arm("racer-a", selected, target));
            assert(fs::remove(root / "runs"));
        }
        fs::rename(real_runs, root / "runs");
        assert(arm("racer-a", selected, target));
        scoped.cancel();
        assert(encode_completed_run_record(*load_completed_run_record_file(
            selected.u8string()).record) == encode_completed_run_record(run));
        assert(encode_completed_run_record(*load_completed_run_record_file(
            foreign.u8string()).record) == encode_completed_run_record(run));
        fs::remove_all(root);
    }

    auto modified = run;
    ++modified.elapsed_ticks60;
    assert(save_completed_run_record_file(saved_path, modified, &detail));
    assert(!reload_matching_completed_run_replay_record(
        saved_path, run, target));
    auto wrong_course = target;
    wrong_course.course_id = "course:02";
    assert(!reload_matching_completed_run_replay_record(
        saved_path, modified, wrong_course));
    assert(std::filesystem::remove(saved_path));
    assert(!reload_matching_completed_run_replay_record(
        saved_path, run, target));

    // Native playback is explicitly armed from the immutable browser snapshot,
    // not an environment path. Admission is source-qualified and sample zero
    // comes AFTER the first active frame, matching the native result observer.
    NativeCompletedRunReplay native;
    assert(!native.arm(saved_path, run, target)); // removed artifact
    assert(save_completed_run_record_file(saved_path, run, &detail));
    assert(native.arm(saved_path, run, target));
    assert(!native.arm(saved_path, run, target));
    assert(!native.next_guest_word(0xa5000081u)); // stock menu not intercepted
    assert(!native.admit_first_active_frame(wrong_course));
    assert(native.phase() == NativeReplayPhase::Diverged);
    assert(native.next_guest_word(0xa5ffffffu) == 0xa5000000u);
    assert(!native.settle(run));
    native.cancel();
    assert(native.phase() == NativeReplayPhase::Idle);
    assert(native.arm(saved_path, run, target));
    assert(native.admit_first_active_frame(target));
    assert(!native.admit_first_active_frame(target));
    // Even held physical P1 and P2 inputs cannot contaminate the replay.
    for (std::uint64_t frame = 0; frame < run.frame_count; ++frame) {
        const auto mask = run_record_input_at(run, frame).first;
        assert(native.next_guest_word(0xa5ffffffu) == (0xa5000000u | mask));
        assert(native.consumed_frames() == frame + 1);
    }
    assert(native.phase() == NativeReplayPhase::AwaitingResult);
    assert(native.settle(run));
    assert(native.phase() == NativeReplayPhase::Completed);
    assert(native.next_guest_word(0xa5ffffffu) == 0xa5000000u);
    assert(!native.settle(run));
    assert(load_completed_run_record_file(saved_path).loaded());
    native.cancel();

    assert(native.arm(saved_path, run, target));
    assert(native.admit_first_active_frame(target));
    assert(!native.settle(run)); // premature guest finish
    assert(native.phase() == NativeReplayPhase::Diverged);
    native.cancel();

    assert(native.arm(saved_path, run, target));
    assert(native.admit_first_active_frame(target));
    for (std::uint64_t frame = 0; frame < run.frame_count; ++frame)
        assert(native.next_guest_word(0u));
    assert(native.next_guest_word(0xffffffffu) == 0xff000000u);
    assert(native.phase() == NativeReplayPhase::Diverged);
    assert(!native.settle(run));
    native.cancel();

    assert(native.arm(saved_path, run, target));
    assert(native.admit_first_active_frame(target));
    for (std::uint64_t frame = 0; frame < run.frame_count; ++frame)
        assert(native.next_guest_word(0u));
    assert(!native.settle(modified)); // exact bytes, not merely same course
    native.cancel();
    assert(!native.next_guest_word(0xffffffffu));
    auto p2_run = run;
    p2_run.inputs[0].p2_mask = 1;
    assert(save_completed_run_record_file(saved_path, p2_run, &detail));
    assert(!native.arm(saved_path, p2_run, target));
    assert(native.phase() == NativeReplayPhase::Idle);
    assert(std::filesystem::remove(saved_path));

    CompletedRunReplayFlow flow;
    assert(flow.begin());
    assert(!flow.begin());
    assert(flow.observe(false, false, false) ==
           CompletedRunReplayTransition::None);
    assert(flow.observe(true, false, false) ==
           CompletedRunReplayTransition::None);
    assert(flow.observe(false, true, false) ==
           CompletedRunReplayTransition::ReturnToBrowser);
    assert(!flow.active());

    assert(flow.begin());
    assert(flow.observe(true, false, false) ==
           CompletedRunReplayTransition::None);
    assert(flow.observe(false, false, true) ==
           CompletedRunReplayTransition::Cancelled);
    assert(!flow.active());


    assert(flow.begin());
    assert(flow.observe(true, false, false) ==
           CompletedRunReplayTransition::None);
    flow.cancel();
    assert(!flow.active());
    assert(flow.observe(false, true, false) ==
           CompletedRunReplayTransition::None);
    assert(flow.begin());
    flow.cancel();
    assert(!flow.active());

    return 0;
}
