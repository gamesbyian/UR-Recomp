#include "baldosa_stock_circuit_rank_observer.hpp"
#include <array>
#include <cassert>
using ur::product::BaldosaStockCircuitRankObserver;
using Sram = std::array<std::uint8_t, 8192>;
static void word(Sram& s, unsigned off, unsigned v) {
    s[off] = v & 255u;
    s[off+1] = (v >> 8) & 255u;
}
static void seal(Sram& s) {
    unsigned sum = 0;
    for (unsigned i = 0; i < 150; ++i)
        sum += s[0x422+2*i] | (unsigned(s[0x423+2*i]) << 8);
    word(s, 0x54e, sum);
}
static Sram clean() {
    Sram s{};
    for (unsigned i=0; i<150; ++i) {
        word(s, 0x422+2*i, i%5 == 2 ? 0 : 60000);
        s[0x550+i] = 16;
    }
    seal(s); return s;
}
static void earn(Sram& s, unsigned col) {
    word(s, 0x422+2*col, 2510);
    s[0x550+col] = 0;
    seal(s);
}
int main() {
    auto observe = [](BaldosaStockCircuitRankObserver& o, Sram& s,
                      unsigned f, unsigned menu, bool active, int laps,
                      int course=2, bool owned=true) {
        return o.observe(owned, f, menu, active, laps, course, s.data(), s.size());
    };
    auto arm = [&](BaldosaStockCircuitRankObserver& o, Sram& s, int course=2) {
        assert(!observe(o,s,1,0xf6,false,3,course));
        assert(!observe(o,s,2,0x16,false,3,course));
        assert(!observe(o,s,3,0x16,true,3,course));
        assert(!observe(o,s,4,0xbc,false,0,course));
    };
    BaldosaStockCircuitRankObserver o;
    auto s=clean(); arm(o,s);
    assert(!observe(o,s,5,0xbc,false,0)); // result not yet settled
    earn(s,1);
    assert(!observe(o,s,6,0xf6,false,0));
    assert(observe(o,s,7,0xf6,false,0));
    assert(!observe(o,s,8,0xf6,false,0)); // once only
    o.reset(); s=clean(); arm(o,s);
    assert(!observe(o,s,5,0xbc,false,0));
    assert(!observe(o,s,6,0xf6,false,0)); // no change
    o.reset(); s=clean(); arm(o,s);
    earn(s,1); s[0x54e]^=1;
    assert(!observe(o,s,5,0xbc,false,0));
    assert(!observe(o,s,6,0xf6,false,0)); // torn checksum
    o.reset(); s=clean(); arm(o,s);
    earn(s,6);
    assert(!observe(o,s,5,0xbc,false,0));
    assert(!observe(o,s,6,0xf6,false,0)); // wrong course
    o.reset(); s=clean(); arm(o,s,7);
    earn(s,6);
    assert(!observe(o,s,5,0xbc,false,0,7));
    assert(observe(o,s,6,0xf6,false,0,7)); // another Circuit
    o.reset(); s=clean(); arm(o,s);
    earn(s,1);
    assert(!observe(o,s,5,0xbc,false,0,2,false));
    assert(!observe(o,s,6,0xf6,false,0)); // revoked ownership
    o.reset(); s=clean();
    assert(!observe(o,s,1,0x84,false,0));
    assert(!observe(o,s,2,0x16,true,3));
    earn(s,1);
    assert(!observe(o,s,3,0xbc,false,0));
    assert(!observe(o,s,4,0xf6,false,0)); // demo/bare result
    o.reset(); s=clean(); arm(o,s,1);
    earn(s,0);
    assert(!observe(o,s,5,0xbc,false,0,1));
    assert(!observe(o,s,6,0xf6,false,0,1)); // ordinary Race unaffected
    o.reset(); s=clean(); arm(o,s);
    earn(s,1);
    assert(!observe(o,s,7,0xbc,false,0));
    assert(!observe(o,s,8,0xf6,false,0)); // discontinuous timeline
}
