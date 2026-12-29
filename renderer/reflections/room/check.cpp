#include <cassert>
#include <cstdio>
#include <initializer_list>
#include <limits>
#include "room.h"

#ifdef NDEBUG
#error Room tests require assertions.
#endif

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
    // Start in daylight outside. Changing the room never resets the clock.
    assert(tick(0, 0) == 1 && reads == 1 && view.weight() == 0);
    hour = 0;
    assert(tick(125, 0) == 1 && reads == 1);
    assert(tick(249, 0) == 1 && reads == 1);
    assert(tick(250, 0) == 0 && reads == 2);
    hour = 6;
    assert(tick(375, 1) == 0 && reads == 2);
    assert(tick(500, 1) == 0.5f && reads == 3 && view.inside());
    assert(tick(625, 1) == 0.5f && reads == 3 && view.moving());
    hour = 12;
    assert(tick(750, 1) == 1 && reads == 4 && view.moving());
    hour = -1;
    assert(tick(1000, 1) == 0 && reads == 5 && view.weight() == 1);
    hour = 12;
    assert(tick(1250, 1) == 1 && reads == 6);
    assert(tick(1375, 0) == 1 && reads == 6);
    assert(tick(1500, 0) == 1 && reads == 7 && !view.inside());
    hour = 18;
    assert(tick(1750, 0) == 0.5f && reads == 8 && view.moving());
    assert(tick(1900, 0) == 0.5f && reads == 8 && view.weight() == 0);
    hour = -1;
    assert(tick(2000, 0) == 0 && reads == 9);
    // Resume after missing polls. Sample the current time once, without a burst.
    hour = 12;
    assert(tick(3200, -1) == 1 && reads == 10 && view.weight() == 0);
    assert(tick(3449, 0) == 1 && reads == 10);
    hour = 0;
    assert(tick(3450, 0) == 0 && reads == 11);

    // A busy fiber on either side of the door must obey the same rate limit.
    for (int id : {0, 1}) {
        room::Daylight clock;
        room::Blend camera;
        int count = 0;
        for (unsigned ms = 0; ms < 10000; ++ms) {
            camera.advance(ms);
            if (ms % room::period == 0) camera.observe(id);
            assert(clock.sample(ms, camera, [&] { ++count; return 1.0f; }) == 1.0f);
            assert(count == 1 + static_cast<int>(ms / 250));
        }
        assert(count == 40 && camera.weight() == static_cast<float>(id));
    }
    std::puts("Daylight tests passed for all 1440 minutes, invalid times, 4 Hz indoors and outdoors, entry, exit and resume.");
}

static void checkShelter() {
    using room::Point;
    using room::covered;
    constexpr Point cam{321.0f, -122.0f, 7.0f};
    const float nan = std::numeric_limits<float>::quiet_NaN();
    const float inf = std::numeric_limits<float>::infinity();
    int probes = 0;
    auto marker = [&](Point p) {
        ++probes;
        assert(p.x >= cam.x-2.25f && p.x <= cam.x+2.25f);
        assert(p.y >= cam.y-2.25f && p.y <= cam.y+2.25f);
        assert(p.z == cam.z || p.z == cam.z+24);
        return p.z > cam.z ? 1 : 0;
    };
    for (Point bad : {Point{}, Point{nan,2,3}, Point{1,inf,0}, Point{1,2,-inf},
                      Point{32761,0,4}, Point{-1,-32761,10}, Point{1,2,2001}, Point{1,2,-1001}}) {
        assert(!covered(bad, marker) && probes == 0);
    }
    assert(covered(cam, marker) && probes == 6);
    for (int value : {-1,0,1,2}) assert(!covered(cam,[=](Point) { return value; }));
    for (int fail = 0; fail < 6; ++fail) {
        int index = 0;
        assert(!covered(cam,[&](Point p) {
            const int result = marker(p);
            return index++ == fail ? 1-result : result;
        }));
        assert(index == fail+1);  // the first open point terminates the test
    }
    room::Shelter s;
    int calls = 0;
    bool roof = true;
    auto tick = [&](unsigned now, int camera = 0, float sun = 1, float base = 0) {
        return s.weight(now,base,camera,sun,[&] { ++calls; return roof; });
    };
    assert(tick(0,0,0) == 0 && tick(125,0,nan) == 0 && tick(250,-1) == 0);
    assert(tick(375,8,1,0.25f) == .25f && tick(500,8,1,1) == 1 && calls == 0);
    assert(tick(625) == 0 && tick(874) == 0 && !s.confirmed() && calls == 1);
    roof = false;
    assert(tick(875) == 0 && !s.confirmed());
    roof = true;
    assert(tick(1125) == 0 && !s.confirmed());
    assert(tick(1375) == 0 && s.confirmed() && s.moving());
    assert(tick(1575) == .4f && tick(1775) == .8f && !s.moving());
    assert(tick(1800,0,.5f) == .4f && calls == 5);
    roof = false;
    assert(tick(2025) == .8f && !s.confirmed());
    assert(tick(2225) == .4f && tick(2425) == 0);
    roof = true;
    assert(tick(2675) == 0 && tick(2925) == 0 && tick(3325) == .8f);
    assert(tick(3450,8,1,0) == .8f && tick(3650,8,1,.5f) > .8f);
    assert(tick(3850,8,1,1) == 1 && !s.confirmed());
    assert(tick(3975) == 0 && tick(4225) == 0 && tick(4625) == .8f);
    assert(tick(4750,0,0) == 0 && !s.confirmed());
    assert(tick(4875) == 0 && tick(5125) == 0 && tick(5525) == .8f);
    assert(tick(6525) == 0 && !s.confirmed());
    room::Shelter open;
    int ticks = 0;
    for (unsigned ms = 0; ms < 10000; ++ms) {
        assert(open.weight(ms,0,0,1,[&] { ++ticks; return false; }) == 0);
    }
    assert(ticks == 40);
    std::puts("Shelter tests passed for invalid positions, collision markers, open sky, edges, 4 Hz probes, fades, interiors, night and stale state.");
}

static void checkRoof() {
    using room::Point;
    using room::Probe;
    using room::Hit;
    using room::classify;
    constexpr Point cam{-415.921f,-596.484f,8.408f};
    const float nan = std::numeric_limits<float>::quiet_NaN();
    const float inf = std::numeric_limits<float>::infinity();
    auto deck = [](Point at) {
        return Hit{1,false,{at.x,at.y,at.z+2},{0,0,-1}};
    };
    auto h = deck(cam);
    assert(classify(cam,h) == Probe::ceiling);
    h.entity = true;
    assert(classify(cam,h) == Probe::dynamicObject);
    h.status = 0;
    assert(classify(cam,h) == Probe::miss);
    h.status = -1;
    assert(classify(cam,h) == Probe::rayFailed);
    h.status = 2;
    assert(classify(cam,h) == Probe::rayFailed);
    h = deck(cam);
    for (float dz : {8.01f,-0.2f,0.24f,nan,inf}) {
        h.pos.z = cam.z+dz;
        assert(classify(cam,h)==Probe::badPosition);
    }
    for (float dz : {0.25f,8.0f}) {
        h.pos.z = cam.z+dz;
        assert(classify(cam,h)==Probe::ceiling);
    }
    h.pos.y += 0.075f;
    assert(classify(cam,h)==Probe::badPosition);
    h = deck(cam);
    h.pos.x = nan;
    assert(classify(cam,h)==Probe::badPosition);
    h = deck(cam);
    for (Point bad : {Point{},Point{0,0,1},Point{1,0,0},Point{0.8f,0,-0.6f},
                      Point{nan,0,-1},Point{0,inf,-1},Point{0,0,nan},Point{0,0,-2}}) {
        h.normal = bad;
        assert(classify(cam,h)==Probe::badNormal);
    }

    room::Roof roof;
    int calls = 0;
    bool open = false;
    Point last{};
    auto cast = [&](Point from,Point to) {
        ++calls;
        last = from;
        assert(from.x==to.x && from.y==to.y && from.z+8==to.z);
        return open ? Hit{} : deck(from);
    };
    for (Point bad : {Point{},Point{nan,2,2},Point{1,-inf,2},Point{10,5,2500}}) {
        assert(roof.sample(0,bad,cast)==Probe::invalidPosition && calls==0);
    }
    for (unsigned i=0; i<8; ++i) {
        assert(roof.sample(i*250,cam,cast)==Probe::ceiling);
        assert(calls==static_cast<int>(i+1));
        assert(last.x==cam.x+(i==1 ? 1.5f : i==3 ? -1.5f : 0));
        assert(last.y==cam.y+(i==5 ? 1.5f : i==7 ? -1.5f : 0));
    }
    assert(roof.sample(2000,cam,cast)==Probe::ceiling);
    open = true;
    assert(roof.sample(2250,cam,cast)==Probe::miss && last.x!=cam.x);
    open = false;
    assert(roof.sample(2500,cam,cast)==Probe::ceiling && last.x==cam.x);
    assert(roof.sample(3500,cam,cast)==Probe::ceiling && last.x==cam.x);
    const Point warp{100,100,5};
    assert(roof.sample(3750,warp,cast)==Probe::ceiling && last.x==warp.x);

    roof.clear();
    room::Shelter s;
    calls = 0;
    auto tick = [&](unsigned at, int camera=0, float sun=1) {
        return s.weight(at,0,camera,sun,[&] {
            return roof.sample(at,cam,cast)==Probe::ceiling;
        });
    };
    assert(tick(0)==0 && tick(249)==0 && !s.confirmed() && calls==1);
    assert(tick(250)==0 && s.confirmed() && calls==2);
    assert(tick(450)==.4f && tick(650)==.8f && calls==3);
    open = true;
    assert(tick(900)==.8f && !s.confirmed() && calls==4);
    assert(tick(1300)==0 && calls==5);
    assert(tick(1550,-1)==0 && tick(1800,2)==0 && tick(2050,0,0)==0 && calls==5);
    for (unsigned t=2300; t<12300; ++t) assert(tick(t)==0);
    assert(calls==45);
    room::Change reason;
    assert(reason.due(0,0) && !reason.due(4999,1) && reason.due(5000,1));
    assert(!reason.due(12000,1) && reason.due(12000,2));
    std::puts("Roof tests passed for finite static hits, entity rejection, ray failures, neighbours, warp, fade, daylight, 4 Hz bound and diagnostic throttle.");
}

static void checkRamp(){
    using namespace room;
    RampRoof detector;
    Point cam{50.f, 25.f, 5.f};
    unsigned calls=0;
    float clearance=.03f;
    bool open=false, moving=false, failed=false;
    float lastX=0.f;
    auto cast=[&](Point from,Point to) {
        ++calls;
        assert((from.z==cam.z-.25f && to.z==from.z+8.f)||(from.z==cam.z-1.25f && to.z==from.z+13.25f));
        lastX=from.x;
        return Hit{failed?-1:open?0:1,moving,{from.x,from.y,cam.z+clearance},{0.f,.6f,-.8f}};
    };
    auto read=[&](std::uint64_t now){return detector.sample(now,cam,cast);};
    assert(read(0)==Probe::ceiling && read(250)==Probe::ceiling);
    assert(read(500)==Probe::ceiling);
    open=true;
    assert(read(750)==Probe::ceiling && lastX!=cam.x);
    open=false;
    assert(read(1000)==Probe::ceiling && lastX==cam.x);
    open=true;
    assert(read(1250)==Probe::ceiling && read(1500)==Probe::miss);
    assert(read(1750)==Probe::miss);
    open=false;
    clearance=-.025f;
    assert(read(2000)==Probe::badPosition);
    clearance=1.f;
    assert(read(2250)==Probe::ceiling && read(2500)==Probe::ceiling);
    moving=true;
    assert(read(2750)==Probe::dynamicObject);
    moving=false;
    assert(read(3000)==Probe::ceiling && read(3250)==Probe::ceiling);
    failed=true;
    assert(read(3500)==Probe::rayFailed);
    failed=false;
    assert(read(3750)==Probe::ceiling && read(4000)==Probe::ceiling);
    cam.x+=20;
    open=true;
    assert(read(4250)==Probe::miss);
    open=false;
    assert(read(4500)==Probe::ceiling && read(4750)==Probe::ceiling);
    open=true;
    assert(read(5400)==Probe::miss);
    assert(calls==21);
    Shelter shelter;
    detector.clear();
    calls=0;
    for (unsigned i=0; i<40; ++i) {
        cam.x+=2.30f;
        cam.z+=.38f;
        clearance=.02f+.05f*static_cast<float>(i%6);
        open=i%4==3;
        float t=shelter.weight(i*250,0,0,1,[&]{return read(6000+i*250)==Probe::ceiling;});
        if (i>=3) assert(t==.8f);
    }
    assert(calls==40);
    open=true;
    for (unsigned i=40; i<=44; ++i) {
        float t=shelter.weight(i*250,0,0,1,[&]{return read(6000+i*250)==Probe::ceiling;});
        if (i>=42) assert(t==0);
    }
    assert(calls==45);
    std::puts("Ramp checks passed for close sloped deck, rejected lower hits, side gap, centre confirmation, exit, warp, stale data, failed casts and dynamic rejection.");
}

static void checkGrade(){
    using namespace room;
    RampRoof r;
    Point lens{150,200,9};
    unsigned calls=0, extended=0;
    float offset=1.f;
    bool vehicle=false;
    auto sample=[&](unsigned i) {
        auto cast=[&](Point a,Point b) {
            ++calls;
            const bool wide=b.z-a.z>10.f;
            if (wide) ++extended;
            if (offset> b.z-lens.z || offset<a.z-lens.z) return Hit{};
            return Hit{1,vehicle,{a.x,a.y,lens.z+offset},{0,.6f,-.8f}};
        };
        return r.sample(250*i,lens,cast);
    };
    for (float height : {-.23f,11.5f}) {
        r.clear();
        offset=1.f;
        extended=calls=0;
        for (unsigned i=0;i<16;++i){
            lens.x+=1.6f;
            lens.z+=.21f;
            if (i==3) offset=height;
            if (i==14) offset=2.f;
            assert(sample(i)==Probe::ceiling);
        }
        assert(calls==16 && extended==11);
        offset=30;
        assert(sample(16)==Probe::ceiling && sample(17)==Probe::miss);
        for(unsigned i=18;i<30;++i) assert(sample(i)==Probe::miss);
    }
    // An unbroken elevated signal cannot renew the time anchor indefinitely.
    r.clear();
    offset=1;
    assert(sample(0)==Probe::ceiling && sample(1)==Probe::ceiling);
    offset=10;
    for(unsigned i=2;i<=14;++i) assert(sample(i)==Probe::ceiling);
    assert(sample(15)==Probe::miss);
    // Without a grade no ceiling may be inferred below the camera.
    r.clear();
    offset=1;
    assert(sample(0)==Probe::ceiling && sample(1)==Probe::ceiling);
    offset=-.2f;
    assert(sample(2)==Probe::ceiling && sample(3)==Probe::badPosition);
    // Reject a vehicle, even if its hit falls in the expanded range.
    r.clear();
    offset=1;
    assert(sample(0)==Probe::ceiling && sample(1)==Probe::ceiling);
    offset=10;
    assert(sample(2)==Probe::ceiling);
    vehicle=true;
    assert(sample(3)==Probe::dynamicObject);
    std::puts("Grade tests passed for 2.75 s clipped and high clearance, recovery, true exit, timeout, flat deck rejection and dynamic-object rejection.");
}

static void checkOccluder() {
    using namespace room;
    assert(!supportsCover(Probe::held,false));
    assert(!supportsCover(Probe::dynamicObject,true));
    assert(supportsCover(Probe::held,true));
    assert(supportsCover(Probe::ceiling,false));
    assert(supportsCover(Probe::marker,false));
    constexpr Point start{125.f,78.f,9.f};
    RampRoof roof;
    Point lens=start, last{};
    unsigned casts=0;
    auto read=[&](unsigned t,int status=1,bool entity=false) {
        const unsigned initial=casts;
        Probe v=roof.sample(t,lens,[&](Point a,Point b){
            ++casts;
            last=a;
            assert(b.z==a.z+8.f);
            return Hit{status,entity,{a.x,a.y,a.z+2},{0,0,-1}};
        });
        assert(casts==initial+1);
        return v;
    };
    auto prepare=[&]{
        roof.clear();
        lens=start;
        assert(read(1000)==Probe::ceiling);
        assert(read(1250)==Probe::ceiling);
        assert(read(1500)==Probe::ceiling);
    };
    for(unsigned i=0;i<10;++i) assert(read(i*250,1,true)==Probe::dynamicObject);
    prepare();
    assert(read(1851,1,true)==Probe::dynamicObject); // too old
    prepare();
    lens.x+=.36f;
    assert(read(1750,1,true)==Probe::dynamicObject);
    prepare();
    lens.z-=.36f;
    assert(read(1750,1,true)==Probe::dynamicObject);
    prepare();
    lens.y+=.34f;
    assert(read(1750,1,true)==Probe::held);
    assert(last.x!=lens.x);
    assert(read(2000)==Probe::ceiling);
    assert(last.x==lens.x && last.y==lens.y && last.z==lens.z-.25f);
    assert(read(2250,1,true)==Probe::dynamicObject);
    prepare();
    assert(read(1750,1,true)==Probe::held && read(2000,0)==Probe::miss);
    prepare();
    assert(read(1750,1,true)==Probe::held && read(2000,-1)==Probe::rayFailed);
    prepare();
    assert(read(1750,1,true)==Probe::held && read(2000,1,true)==Probe::dynamicObject);
    // Drive the actual 4 Hz controller including its envelope.
    roof.clear();
    Shelter s;
    casts=0;
    auto tick=[&](unsigned t,bool vehicle) {
        return s.weight(t,0,0,1,[&] {
            return supportsCover(read(t,1,vehicle),s.confirmed());
        });
    };
    assert(tick(0,false)==0 && !s.confirmed());
    assert(tick(250,false)==0 && s.confirmed());
    assert(tick(500,false)>.4f);
    assert(tick(750,true)==.8f && s.confirmed());
    assert(tick(999,true)==.8f && casts==4);
    assert(tick(1000,false)==.8f && s.confirmed());
    assert(tick(1250,false)==.8f && tick(1500,false)==.8f);
    assert(tick(1750,true)==.8f && s.confirmed());
    assert(tick(2000,true)==.8f && !s.confirmed());
    assert(tick(2250,true)<.4f && tick(2400,true)==0.f && !s.confirmed());
    assert(casts==10);
    std::puts("Occlusion passed: 3 static hits, confirmed only, time and motion bounds, single hold, centre retry, immediate second rejection, 4 Hz and 0.8 unchanged.");
}

int main() { checkOccluder(); checkRamp(); checkGrade();
    checkDaylight();
    checkShelter();
    checkRoof();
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
