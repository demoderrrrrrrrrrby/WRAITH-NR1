#include <cassert>
#include <cstdio>
#include "room.h"

static void checkDaylight() {
    using room::daylightWeight;
    static_assert(daylightWeight(5,0) == 0 && daylightWeight(20,0) == 0);
    static_assert(daylightWeight(6,30) == 0.5f && daylightWeight(18,30) == 0.5f);
    static_assert(daylightWeight(8,0) == 1 && daylightWeight(17,0) == 1);
    static_assert(daylightWeight(-1,0) == 0 && daylightWeight(24,0) == 0);
    static_assert(daylightWeight(12,-1) == 0 && daylightWeight(12,60) == 0);
    float previous = 0;
    for (int t = 0; t < 24 * 60; ++t) {
        const float v = daylightWeight(t/60, t%60);
        assert(v >= 0 && v <= 1);
        if (t <= 300 || t >= 1200) assert(v == 0);
        if (t >= 480 && t <= 1020) assert(v == 1);
        if (t > 300 && t <= 480) assert(v > previous && v - previous < 0.009f);
        if (t > 1020 && t <= 1200) assert(v < previous && previous - v < 0.009f);
        previous = v;
    }
    room::Blend view;
    room::Daylight sun;
    int reads = 0;
    int hour = 12;
    auto tick = [&](unsigned time, int id) {
        view.advance(time);
        view.observe(id);
        return sun.sample(time, view, [&] {
            ++reads;
            return daylightWeight(hour, 30);
        });
    };
    assert(tick(0, 0) == 0 && reads == 0);
    assert(tick(125, 1) == 0 && reads == 0);
    assert(tick(250, 1) == 1 && reads == 1 && view.weight() == 0);
    hour = 0;
    assert(tick(375, 1) == 1 && reads == 1 && view.weight() < 1);
    assert(tick(500, 1) == 0 && reads == 2);
    hour = 6;
    assert(tick(750, 1) == 0.5f && reads == 3);
    hour = -1;
    assert(tick(1000, 1) == 0 && reads == 4);
    hour = 12;
    assert(tick(1250, 1) == 1 && reads == 5);
    assert(tick(1375, 0) == 1 && reads == 5);
    assert(tick(1500, 0) == 1 && reads == 5);
    assert(tick(1750, 0) == 1 && reads == 5 && view.weight() < 1);
    assert(tick(1900, 0) == 0 && reads == 5);
    assert(tick(2025, 1) == 0 && reads == 5);
    assert(tick(2150, 1) == 1 && reads == 6);
    assert(tick(3200, 1) == 0 && reads == 6);
    std::puts("Daylight tests passed for all 1440 minutes, invalid times, indoor polling, exit and stale reset.");
}

int main() {
    checkDaylight();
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
