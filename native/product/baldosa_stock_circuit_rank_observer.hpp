#pragma once

// Read-only stock Circuit rank admission, not the Race Records publisher.
// Source: probe_track_records_sram.py (150 words, checksum, 150 holders),
// probe_original_event_complete.py (TRACK F6 -> intro 16 -> active -> BC),
// and the independently captured Zoo result/followthrough (49659174806).
// A completed result can precede the table write. Require a changed, valid
// insertion and a second identical completed-frame table observation.
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>

namespace ur::product {
class BaldosaStockCircuitRankObserver {
    static constexpr std::size_t kStart = 0x0422, kEnd = 0x05e6;
    using Table = std::array<std::uint8_t, kEnd - kStart>;
    enum class Stage { Idle, Track, Intro, Active, Result, Done };
    Stage stage_ = Stage::Idle;
    unsigned frame_ = 0;
    bool have_frame_ = false;
    int course_ = 0;
    bool positive_laps_ = false;
    bool candidate_ = false;
    Table before_{}, previous_{};

    static unsigned word(const Table& t, std::size_t at) {
        return t[at] | (static_cast<unsigned>(t[at + 1]) << 8);
    }
    static bool valid(const Table& t) {
        unsigned sum = 0;
        for (unsigned i = 0; i < 150; ++i) sum += word(t, 2 * i);
        return (sum & 0xffffu) == word(t, 300);
    }
    static bool same_rank(const Table& a, unsigned ai, const Table& b, unsigned bi) {
        return word(a, 2 * ai) == word(b, 2 * bi) &&
               a[302 + ai] == b[302 + bi];
    }
    bool earned_insertion(const Table& current) const {
        if (!valid(current) || current == before_) return false;
        const unsigned col = static_cast<unsigned>(course_ - 1);
        for (unsigned i = 0; i < 150; ++i)
            if (i % 50 != col && !same_rank(before_, i, current, i))
                return false;
        for (unsigned rank = 0; rank < 3; ++rank) {
            const unsigned at = col + 50 * rank;
            const unsigned time = word(current, 2 * at);
            if (!time || time >= 60000 || current[302 + at] >= 16) continue;
            bool insertion = true;
            for (unsigned r = 0; r < 3; ++r) {
                if (r == rank) continue;
                const unsigned old = col + 50 * (r < rank ? r : r - 1);
                if (!same_rank(before_, old, current, col + 50 * r))
                    insertion = false;
            }
            if (rank && word(current, 2 * (at - 50)) > time) insertion = false;
            if (rank < 2 && word(current, 2 * (at + 50)) < time) insertion = false;
            if (insertion) return true;
        }
        return false;
    }
public:
    void reset() noexcept {
        stage_ = Stage::Idle;
        have_frame_ = false;
        course_ = 0;
        positive_laps_ = candidate_ = false;
    }
    // owned: explicit Authentic stock play or verified Modern 1P handoff;
    // offline and not practice. Course is the decoded 7F header identity.
    bool observe(bool owned, unsigned frame, unsigned menu, bool active,
                 int laps, int course, const std::uint8_t* sram, std::size_t size) {
        if (!owned || !sram || size != 8192) { reset(); return false; }
        if (have_frame_ && frame != frame_ + 1u) reset();
        have_frame_ = true;
        frame_ = frame;
        // Do not allow a title/demo or preloaded result to arm a write.
        if (!active && (menu == 0xd7u || menu == 0x84u)) {
            stage_ = Stage::Idle;
            candidate_ = false;
            return false;
        }
        if (stage_ == Stage::Result) {
            if (active || (menu != 0xbcu && menu != 0xf6u) || laps != 0) {
                stage_ = Stage::Idle;
                candidate_ = false;
                return false;
            }
            Table current{};
            std::copy_n(sram + kStart, current.size(), current.begin());
            if (!earned_insertion(current)) { candidate_ = false; return false; }
            if (candidate_ && current == previous_) {
                stage_ = Stage::Done;
                return true;
            }
            previous_ = current;
            candidate_ = true;
            return false;
        }
        if (!active && menu == 0xf6u) {
            stage_ = Stage::Track;
            return false;
        }
        if (!active && menu == 0x16u && stage_ == Stage::Track) {
            stage_ = Stage::Intro;
            return false;
        }
        if (active && stage_ == Stage::Intro && course >= 1 && course <= 45 &&
            (course - 1) % 5 == 1) {
            std::copy_n(sram + kStart, before_.size(), before_.begin());
            if (!valid(before_)) return false;
            stage_ = Stage::Active;
            course_ = course;
            positive_laps_ = laps > 0;
            candidate_ = false;
        }
        if (stage_ == Stage::Active) {
            if (active && course == course_) {
                positive_laps_ = positive_laps_ || laps > 0;
            } else if (!active && menu == 0xbcu && laps == 0 && positive_laps_) {
                stage_ = Stage::Result;
                candidate_ = false;
            }
        }
        return false;
    }
};
} // namespace ur::product
