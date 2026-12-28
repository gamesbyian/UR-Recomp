#include "uniracers_tour_resume.hpp"

#include <array>
#include <cassert>
#include <cstdint>

using namespace ur::title;

namespace {

constexpr std::size_t kWramSize = 0x20000;
constexpr std::size_t kSramSize = 0x2000;

void seed_context(
    std::array<std::uint8_t, kWramSize>& wram,
    std::array<std::uint8_t, kSramSize>& sram,
    std::uint8_t rider,
    std::uint8_t tour,
    std::uint8_t medal) {
    sram[0x0748] = rider;
    wram[0x00D0] = tour;
    sram[0x10AD] = 1;
    sram[0x069C + 16 * tour + rider] = medal;
}

}  // namespace

int main() {
    std::array<std::uint8_t, kWramSize> wram{};
    std::array<std::uint8_t, kSramSize> sram{};
    seed_context(wram, sram, 3, 4, 1);
    sram[0x1075 + 5 * 4 + 0] = 1;
    sram[0x1075 + 5 * 4 + 2] = 1;

    const auto observed =
        observe_tour_progress(wram.data(), wram.size(), sram.data(), sram.size());
    assert(observed);
    assert(observed->rider_index == 3);
    assert(observed->tour_row == 4);
    assert(observed->medal_value == 1);
    assert((observed->qualified ==
            std::array<std::uint8_t, 5>{1, 0, 1, 0, 0}));
    assert(valid_unfinished_tour_progress(*observed));

    const TourProgress continuation = *observed;
    assert(tour_resume_source_matches_sram(
        continuation, sram.data(), sram.size()));

    // Unrelated battery bytes are outside the continuation contract. Stock
    // boot is free to touch them without suppressing a valid resume.
    const auto unrelated_before = sram[0x0200];
    sram[0x0200] ^= 0x5a;
    assert(tour_resume_source_matches_sram(
        continuation, sram.data(), sram.size()));
    sram[0x0200] = unrelated_before;

    // Persisted continuation metadata must agree with its own SRAM source.
    auto stale_source = continuation;
    stale_source.medal_value = 2;
    assert(!tour_resume_source_matches_sram(
        stale_source, sram.data(), sram.size()));
    stale_source = continuation;
    stale_source.qualified[1] = 1;
    assert(!tour_resume_source_matches_sram(
        stale_source, sram.data(), sram.size()));

    sram[0x0748] = 2;
    assert(!tour_resume_source_matches_sram(
        continuation, sram.data(), sram.size()));
    sram[0x0748] = 3;
    // Settled stock main clears the in-tour play-mode byte but preserves the
    // continuation identity fields. Persisted provenance stays strict while
    // the live frontend preflight admits only stock main (0) or tour (1).
    sram[0x10AD] = 0;
    assert(!tour_resume_source_matches_sram(
        continuation, sram.data(), sram.size()));
    assert(tour_resume_frontend_source_matches_sram(
        continuation, sram.data(), sram.size()));

    sram[0x10AD] = 2;
    assert(!tour_resume_source_matches_sram(
        continuation, sram.data(), sram.size()));
    assert(!tour_resume_frontend_source_matches_sram(
        continuation, sram.data(), sram.size()));
    sram[0x10AD] = 1;
    assert(tour_resume_frontend_source_matches_sram(
        continuation, sram.data(), sram.size()));

    assert(!tour_qualification_row_empty(
        continuation.tour_row, sram.data(), sram.size()));
    assert(!tour_qualification_row_empty(
        9, sram.data(), sram.size()));
    assert(!tour_qualification_row_empty(
        continuation.tour_row, nullptr, sram.size()));

    // Model stock rider confirmation wiping all 50 in-tour flags.
    for (std::size_t i = 0; i < 50; ++i) sram[0x1075 + i] = 0;
    assert(tour_qualification_row_empty(
        continuation.tour_row, sram.data(), sram.size()));
    assert(apply_tour_resume(
               continuation,
               wram.data(),
               wram.size(),
               sram.data(),
               sram.size()) == TourResumeApplyStatus::Applied);
    assert(sram[0x1075 + 5 * 4 + 0] == 1);
    assert(sram[0x1075 + 5 * 4 + 2] == 1);
    assert(apply_tour_resume(
               continuation,
               wram.data(),
               wram.size(),
               sram.data(),
               sram.size()) == TourResumeApplyStatus::AlreadyPresent);

    // A different rider or tour cannot consume the continuation.
    sram[0x0748] = 2;
    assert(apply_tour_resume(
               continuation,
               wram.data(),
               wram.size(),
               sram.data(),
               sram.size()) == TourResumeApplyStatus::ContextMismatch);
    sram[0x0748] = 3;

    // A medal generation change makes the continuation stale.
    sram[0x069C + 16 * 4 + 3] = 2;
    assert(apply_tour_resume(
               continuation,
               wram.data(),
               wram.size(),
               sram.data(),
               sram.size()) == TourResumeApplyStatus::MedalMismatch);

    // Existing new progress is never overwritten.
    sram[0x069C + 16 * 4 + 3] = 1;
    for (std::size_t i = 0; i < 5; ++i) sram[0x1075 + 5 * 4 + i] = 0;
    sram[0x1075 + 5 * 4 + 4] = 1;
    assert(apply_tour_resume(
               continuation,
               wram.data(),
               wram.size(),
               sram.data(),
               sram.size()) == TourResumeApplyStatus::ExistingProgress);

    // VS is outside this Modern tour-resume contract.
    sram[0x10AD] = 2;
    assert(!observe_tour_progress(
        wram.data(), wram.size(), sram.data(), sram.size()));

    // Genuine chronology admission controls (simulated memory only).
    // A qualification is a one-bit 0->1 transition for the actual event
    // in an unchanged rider/tour/medal generation, not a preloaded result.
    EarnedTourProgressObserver earned;
    wram.fill(0);
    sram.fill(0);
    seed_context(wram, sram, 3, 4, 1);
    unsigned frame = 0;
    auto sample = [&](unsigned menu, bool active, int course, bool owned = true) {
        wram[0x009f] = static_cast<std::uint8_t>(menu);
        wram[0x0313] = active ? 1 : 0;
        return earned.observe(owned, ++frame, course, wram.data(), wram.size(),
                              sram.data(), sram.size());
    };
    constexpr auto row = 0x1075 + 5 * 4;
    sram[row + 2] = 1;
    assert(!sample(0x99, false, 21)); // cold result cannot arm
    assert(!sample(0xf6, false, 0));
    assert(!sample(0x16, false, 21));
    assert(!sample(0x16, true, 21));
    sram[row] = 1;
    assert(!sample(0x99, false, 21)); // result entry is not settled
    assert(!sample(0x99, false, 21));
    const auto newly_earned = sample(0x99, false, 21);
    assert(newly_earned && newly_earned->qualified[0] == 1 &&
           newly_earned->qualified[2] == 1);
    assert(!sample(0x99, false, 21)); // only one publication
    assert(!sample(0xf6, false, 21));
    assert(!sample(0x16, false, 21));
    assert(!sample(0x16, true, 21));
    assert(!sample(0x99, false, 21)); // already-qualified event
    assert(!sample(0x99, false, 21));
    assert(!sample(0x99, false, 21));
    earned.reset();
    assert(!sample(0xf6, false, 0));
    assert(!sample(0x16, false, 22));
    assert(!sample(0x16, true, 22));
    sram[row + 3] = 1; // wrong slot cannot credit the active course
    assert(!sample(0xbc, false, 22));
    assert(!sample(0xbc, false, 22));
    assert(!sample(0xbc, false, 22));
    earned.reset();
    assert(!sample(0xf6, false, 0));
    assert(!sample(0x16, false, 22));
    assert(!sample(0x16, true, 22));
    sram[row + 1] = 1;
    assert(!sample(0xbc, false, 22));
    assert(!sample(0xbc, false, 22));
    assert(!sample(0xbc, false, 22, false)); // lost career ownership
    assert(!sample(0xbc, false, 22));
    // Stock final award is a separate result, never an unfinished row.
    // Simulated memory exercises admission, not a genuine Monster win.
    for (unsigned variant = 0; variant < 8; ++variant) {
        earned.reset();
        wram.fill(0);
        sram.fill(0);
        seed_context(wram, sram, 0, 0, 0);
        for (unsigned i = 0; i < 4; ++i) sram[0x1075 + i] = 1;
        std::optional<TourProgress> completed;
        auto award_sample = [&](unsigned menu, bool active, int course, bool owned = true) {
            wram[0x009f] = static_cast<std::uint8_t>(menu);
            wram[0x0313] = active ? 1 : 0;
            assert(!earned.observe(owned, ++frame, course, wram.data(), wram.size(),
                                    sram.data(), sram.size(), &completed));
        };
        if (variant != 1) {
            award_sample(0xf6, false, 0);
            award_sample(0x16, false, 5);
            award_sample(0, true, variant == 2 ? 4 : 5);
        }
        for (unsigned i = 0; i < 5; ++i) sram[0x1075 + i] = 0;
        sram[0x069c] = variant == 3 ? 0 : variant == 4 ? 2 : 1;
        sram[0x073c] = sram[0x069c]; // settled stock medal checksum
        if (variant == 5) sram[0x0748] = 1;
        if (variant == 6) sram[0x1075] = 1;
        award_sample(0xbc, false, 5);
        assert(!completed);
        award_sample(0xbc, false, 5, variant != 7);
        assert(!completed);
        award_sample(0xbc, false, 5);
        assert(bool(completed) == (variant == 0));
        if (completed) {
            assert(completed->rider_index == 0 && completed->tour_row == 0 &&
                   completed->medal_value == 0 && completed->qualified[4] == 0);
            award_sample(0xbc, false, 5);
            assert(!completed);
        }
    }
    // Actual Bowl final award: checksum remains one behind until
    // acknowledgement. Require the original owned event and two award
    // samples; never fabricate the missing checksum or admit a cold award.
    for (unsigned variant = 0; variant < 6; ++variant) {
        earned.reset();
        wram.fill(0);
        sram.fill(0);
        seed_context(wram, sram, 0, 0, 0);
        for (unsigned i = 0; i < 5; ++i) sram[0x1075 + i] = i != 2;
        std::optional<TourProgress> completed;
        auto award_sample = [&](unsigned menu, bool active, int course, bool owned = true) {
            wram[0x009f] = static_cast<std::uint8_t>(menu);
            wram[0x0313] = active ? 1 : 0;
            assert(!earned.observe(owned, ++frame, course, wram.data(), wram.size(),
                                    sram.data(), sram.size(), &completed));
        };
        award_sample(0xf6, false, 0);
        award_sample(0x16, false, 3);
        award_sample(0, true, 3);
        award_sample(0x18, false, 3);
        for (unsigned i = 0; i < 5; ++i) sram[0x1075 + i] = 0;
        sram[0x069c] = 1;
        award_sample(0x18, false, 3);
        assert(!completed && earned.completion_pending());
        award_sample(0x18, false, 3);
        assert(!completed && earned.completion_pending());
        for (unsigned i = 0; i < 2000; ++i) {
            award_sample(0x18, false, 3);
            assert(!completed && earned.completion_pending());
        }
        if (variant == 1) award_sample(0xd7, false, 3);
        if (variant == 2) award_sample(0x18, false, 3, false);
        if (variant == 3) ++frame;
        if (variant == 4) sram[0x0748] = 1;
        if (variant != 5) sram[0x073c] = 1;
        award_sample(0x6d, false, 3);
        assert(bool(completed) == (variant == 0));
        if (completed) {
            assert(completed->qualified[2] == 0 && completed->medal_value == 0);
            assert(!earned.completion_pending());
        }
        // Invalid checksum and subsequent ownership loss cannot confer credit.
        award_sample(0x6d, false, 3, false);
        assert(!completed && !earned.completion_pending());
    }

    // Actual Dragster witness: the stock loader clears/reuses the menu
    // byte for 146 inactive frames between leaving the intro and GO.
    // Require a new flag on a settled result, not just a race finish.
    auto fresh_intro = [&] {
        earned.reset();
        wram.fill(0);
        sram.fill(0);
        seed_context(wram, sram, 0, 0, 0);
        assert(!sample(0xf6, false, 0));
        assert(!sample(0x16, false, 0));
    };
    auto loader = [&] {
        for (unsigned i = 0; i < 30; ++i)
            assert(!sample(0, false, 0));
        for (unsigned menu : {0x11u, 0x44u, 0x42u, 0x26u, 0x45u,
                              0x26u, 0x44u, 0x7cu, 0x0fu, 0x97u})
            assert(!sample(menu, false, 1));
        for (unsigned i = 0; i < 106; ++i)
            assert(!sample(0, false, 1));
    };
    fresh_intro();
    loader();
    assert(!sample(0, true, 1));
    assert(!sample(0x84, true, 1));
    assert(!sample(0x16, false, 1));
    assert(!sample(0x99, false, 1));
    sram[0x1075] = 1;
    assert(!sample(0x99, false, 1));
    const auto loaded_earned = sample(0x99, false, 1);
    assert(loaded_earned && loaded_earned->qualified[0] == 1);
    assert(!sample(0x99, false, 1));

    // Actual second-event Zoo loader: after leaving intro, the identified
    // course reuses F6 for one frame before GO. Do not discard the owned
    // intro on that isolated scratch byte; require the actual new flag.
    auto zoo_loader = [&] {
        assert(!sample(0, false, 0));
        for (unsigned menu : {0xffu, 0xc2u, 0x0fu, 0xe6u, 0x16u,
                              0xd0u, 0xbau, 0xc0u, 0x44u, 0x8au,
                              0x87u, 0xcdu, 0x32u, 0x85u, 0xbeu,
                              0xbau, 0xbdu, 0x13u, 0x5eu, 0x96u,
                              0xe2u, 0x59u, 0x9fu, 0x3fu, 0xf5u,
                              0x12u, 0xaeu, 0x9cu, 0x04u, 0xf6u,
                              0xd8u, 0xe0u, 0xd0u, 0x04u, 0xd9u,
                              0xf7u, 0x90u, 0xd9u, 0xc0u, 0x65u,
                              0x60u, 0x40u, 0x29u, 0x0fu, 0xb7u,
                              0x40u, 0x6eu, 0xe0u, 0xe7u, 0x7bu,
                              0xeeu, 0xcfu, 0x0bu, 0xd9u, 0xb7u,
                              0x16u, 0x1fu, 0xb7u, 0xd2u, 0x1au,
                              0x9eu, 0xb5u, 0xf5u})
            assert(!sample(menu, false, 2));
        for (unsigned i = 0; i < 103; ++i)
            assert(!sample(0, false, 2));
    };
    // Keep the existing Dragster SRAM for the route preservation test below.
    const auto dragster_sram = sram;
    fresh_intro();
    // The existing earned first flag belongs to the baseline at intro.
    earned.reset();
    sram[0x1075] = 1;
    assert(!sample(0xf6, false, 0));
    assert(!sample(0x16, false, 0));
    zoo_loader();
    assert(!sample(0, true, 2));
    assert(!sample(0x16, false, 2));
    assert(!sample(0xbc, false, 2));
    sram[0x1076] = 1;
    assert(!sample(0xbc, false, 2));
    const auto zoo = sample(0xbc, false, 2);
    assert(zoo && (zoo->qualified ==
                   std::array<std::uint8_t, 5>{1, 1, 0, 0, 0}));
    assert(!sample(0xbc, false, 2));

    // Fresh-profile Zoo native witness (run 52214424952): stock rider
    // was out of range through Track Select and intro, settled at inactive
    // menu 00 before the loader identified course 2, then earned flag 1.
    // This must arm only after the owned route and valid pre-GO baseline.
    for (unsigned variant = 0; variant < 9; ++variant) {
        earned.reset();
        wram.fill(0);
        sram.fill(0);
        seed_context(wram, sram, 0, 0, 0);
        sram[0x0748] = 72;
        if (variant != 1) {
            assert(!sample(0xf6, false, 0));
            assert(!sample(0xf6, false, 0));
        }
        if (variant != 2) {
            assert(!sample(0x16, false, 0));
            assert(!sample(0x16, false, 0));
        }
        if (variant == 3) assert(!sample(0xd7, false, 0));
        if (variant == 4) assert(!sample(0x16, false, 0, false));
        if (variant == 5) ++frame;
        if (variant == 6) {
            wram[0x00d0] = 1;
            assert(!sample(0x16, false, 0));
            wram[0x00d0] = 0;
        }
        if (variant == 7) {
            for (unsigned i = 0; i < 1801; ++i)
                assert(!sample(0x16, false, 0));
        }
        if (variant != 8) sram[0x0748] = 0;
        assert(!sample(0, false, 0));
        if (variant != 8) zoo_loader();
        if (variant == 8) sram[0x0748] = 0; // settlement only at GO
        assert(!sample(0, true, 2));
        assert(!sample(0x84, true, 2));
        assert(!sample(0x16, false, 2));
        assert(!sample(0xbc, false, 2));
        sram[0x1076] = 1;
        assert(!sample(0xbc, false, 2));
        const auto first_zoo = sample(0xbc, false, 2);
        assert(bool(first_zoo) == (variant == 0));
        if (first_zoo) {
            assert(first_zoo->rider_index == 0 && first_zoo->tour_row == 0);
            assert((first_zoo->qualified ==
                    std::array<std::uint8_t, 5>{0, 1, 0, 0, 0}));
            assert(!sample(0xbc, false, 2));
        }
    }

    // A sustained return to Track Select, or F6 before loader entry,
    // requires a new intro. Active/result alone cannot arm a save.
    for (unsigned early = 0; early < 2; ++early) {
        fresh_intro();
        if (!early) {
            assert(!sample(0, false, 0));
            assert(!sample(0xff, false, 2));
            assert(!sample(0xf6, false, 2));
        }
        assert(!sample(0xf6, false, 2));
        assert(!sample(0xd8, false, 2));
        assert(!sample(0, true, 2));
        assert(!sample(0xbc, false, 2));
        sram[0x1076] = 1;
        assert(!sample(0xbc, false, 2));
        assert(!sample(0xbc, false, 2));
    }
    // Actual Bowl begins with F6 -> 10 -> 16 before loader entry.
    // Its genuine Stunt result uses 18 rather than the Race/Circuit menus.
    auto bowl_start = [&] {
        fresh_intro();
        earned.reset();
        sram[0x1075] = sram[0x1076] = 1;
        assert(!sample(0xf6, false, 0));
        assert(!sample(0x10, false, 0));
    };
    auto bowl_finish = [&] {
        assert(!sample(0, false, 0));
        for (unsigned menu : {0xa6u, 0xc6u, 0xf6u, 0x8au, 0xcau,
                              0x0fu, 0x5bu, 0x04u, 0x0eu, 0x35u,
                              0x7du, 0x06u, 0xb2u, 0x0du, 0xf3u,
                              0x06u, 0xebu, 0xffu})
            assert(!sample(menu, false, 3));
        for (unsigned i = 0; i < 103; ++i)
            assert(!sample(0, false, 3));
        assert(!sample(0, true, 3));
        assert(!sample(0x84, true, 3));
        assert(!sample(0x16, false, 3));
        for (unsigned menu : {0x7au, 0xd8u, 0x2fu, 0xd8u, 0x18u})
            assert(!sample(menu, false, 3));
        sram[0x1077] = 1;
        assert(!sample(0x18, false, 3));
        return sample(0x18, false, 3);
    };
    bowl_start();
    assert(!sample(0x16, false, 0));
    const auto bowl = bowl_finish();
    assert(bowl && (bowl->qualified ==
                    std::array<std::uint8_t, 5>{1, 1, 1, 0, 0}));
    assert(!sample(0x18, false, 3));
    for (unsigned interrupted = 0; interrupted < 4; ++interrupted) {
        bowl_start();
        if (interrupted == 0) assert(!sample(0x10, false, 0));
        if (interrupted == 1) assert(!sample(0xd7, false, 0));
        if (interrupted == 2) sram[0x1076] = 0;
        if (interrupted == 3) assert(!sample(0x10, false, 0, false));
        assert(!sample(0x16, false, 0));
        assert(!bowl_finish());
    }
    // Switcher trace: F6 -> 16 -> 00; after the loader identifies
    // course 4, the menu byte contains isolated D7 and 3C samples.
    auto switcher_start = [&] {
        fresh_intro();
        earned.reset();
        sram[0x1075] = sram[0x1076] = sram[0x1077] = 1;
        assert(!sample(0xf6, false, 0));
        assert(!sample(0x16, false, 0));
    };
    auto switcher_finish = [&] {
        assert(!sample(0, false, 4));
        assert(!sample(0, true, 4));
        assert(!sample(0x84, true, 4));
        assert(!sample(0x16, false, 4));
        assert(!sample(0x99, false, 4));
        sram[0x1078] = 1;
        assert(!sample(0x99, false, 4));
        return sample(0x99, false, 4);
    };
    switcher_start();
    assert(!sample(0, false, 0));
    for (unsigned menu : {0xfdu, 0x02u, 0x42u, 0x24u, 0xdbu, 0x90u,
                          0xdeu, 0x1au, 0xd1u, 0x1du, 0xe2u, 0xebu,
                          0xd7u, 0xf1u, 0x54u, 0x9du, 0xfeu, 0xf5u,
                          0x15u, 0x8fu, 0x14u, 0xb0u, 0x3au, 0x31u,
                          0x76u, 0x6au, 0x3eu, 0xafu, 0xb9u, 0xc5u,
                          0xe0u, 0x59u, 0x15u, 0x8cu, 0x17u, 0x08u,
                          0x3cu, 0xfeu, 0xd0u, 0xafu, 0x92u, 0xc6u})
        assert(!sample(menu, false, 4));
    const auto switcher = switcher_finish();
    assert(switcher && (switcher->qualified ==
                        std::array<std::uint8_t, 5>{1, 1, 1, 1, 0}));
    assert(!sample(0x99, false, 4));

    for (unsigned collision : {0xd7u, 0x3cu}) {
        for (unsigned interrupted = 0; interrupted < 6; ++interrupted) {
            switcher_start();
            if (interrupted != 0) {
                assert(!sample(0, false, 0));
                assert(!sample(0xfd, false, 4));
            }
            assert(!sample(collision, false, 4));
            if (interrupted == 1) assert(!sample(collision, false, 4));
            if (interrupted == 2) assert(!sample(0xf1, false, 5));
            if (interrupted == 3) assert(!sample(0, true, 4));
            if (interrupted == 4) assert(!sample(0xf1, false, 4, false));
            if (interrupted == 5) assert(!sample(0x6d, false, 4));
            assert(!switcher_finish());
        }
    }
    sram = dragster_sram;

    // A selected stock wipe is allowed, but unrelated progression is not.
    const auto before_route = sram;
    const auto route_continuation = *loaded_earned;
    sram[0x1075] = 0;
    assert(tour_route_preserves_other_progression(
        route_continuation, before_route.data(), sram.data(), sram.size()));
    sram[0x107a] ^= 1;
    assert(!tour_route_preserves_other_progression(
        route_continuation, before_route.data(), sram.data(), sram.size()));
    sram[0x107a] ^= 1;
    sram[0x069d] ^= 1;
    assert(!tour_route_preserves_other_progression(
        route_continuation, before_route.data(), sram.data(), sram.size()));
    sram = before_route;
    assert(!tour_route_preserves_other_progression(
        route_continuation, before_route.data(), sram.data(), 16));

    // No admission after navigating away, changing the context, exceeding
    // the loading bound, losing ownership or skipping a host frame.
    for (unsigned interruption = 0; interruption < 5; ++interruption) {
        fresh_intro();
        if (interruption == 0) assert(!sample(0xd7, false, 0));
        if (interruption == 1) {
            sram[0x0748] = 1;
            assert(!sample(0, false, 0));
            sram[0x0748] = 0;
        }
        if (interruption == 2) {
            for (unsigned i = 0; i < 1801; ++i)
                assert(!sample(0, false, 0));
        }
        if (interruption == 3) assert(!sample(0, false, 0, false));
        if (interruption == 4) ++frame;
        loader();
        assert(!sample(0, true, 1));
        assert(!sample(0x99, false, 1));
        sram[0x1075] = 1;
        assert(!sample(0x99, false, 1));
        assert(!sample(0x99, false, 1));
        assert(!sample(0x99, false, 1));
    }
    return 0;
}
