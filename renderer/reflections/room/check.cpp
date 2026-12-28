#ifdef NDEBUG
#error Build the room tests with assertions enabled.
#endif
#include <cassert>
#include <cstdio>
#include "room.h"

int main() {
    int calls = 0;
    auto player = [&] { ++calls; return 12; };
    assert(room::select(0, player) == 0);
    assert(room::select(42, player) == 42);
    assert(calls == 0);
    assert(room::select(-1, player) == 12 && calls == 1);

    room::Blend b;
    auto poll = [&](unsigned ms, int id) {
        b.advance(ms);
        b.observe(id);
        assert(b.weight() >= 0.0f && b.weight() <= 1.0f);
        return b.weight();
    };
    assert(poll(0, 1) == 0 && !b.moving());
    assert(poll(125, 0) == 0 && !b.moving());
    assert(poll(250, 1) == 0 && !b.moving());
    assert(poll(375, 2) == 0 && b.moving());
    assert(poll(500, 2) > 0);
    b.advance(575);
    assert(b.weight() == 0.5f);
    assert(poll(625, 2) > 0.5f);
    assert(poll(750, 2) < 1);
    b.advance(775);
    assert(b.weight() == 1 && !b.moving());
    assert(poll(875, -1) == 1 && !b.moving());
    assert(poll(1000, 0) == 1 && !b.moving());
    assert(poll(1125, 2) == 1 && !b.moving());
    assert(poll(1250, 0) == 1 && !b.moving());
    assert(poll(1375, 0) == 1 && b.moving());
    const float reverse = poll(1500, 4);
    assert(poll(1625, 4) < reverse && b.moving());
    assert(poll(1750, -1) == reverse);
    assert(poll(1875, -1) == 1 && !b.moving());
    assert(poll(2000, -1) == 1 && !b.moving());
    assert(poll(2125, -1) == 1 && b.moving());
    assert(poll(2525, 4) == 0 && !b.moving());
    assert(poll(2650, 4) == 0 && b.moving());
    assert(poll(3050, 4) == 1);
    assert(poll(4200, 4) == 0 && !b.moving());
    std::puts("Room tests passed: view priority, fallback, debounce, fade, reversal, invalid samples, stale reset.");
}
