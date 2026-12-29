#pragma once
#include <cstdint>

namespace room {
constexpr std::uint32_t period = 125;  // millisecond lower bound between native probes

// A camera outside looking in is an outdoor view, even when the ped is indoors.
template<class ReadPlayer>
int select(int camera, ReadPlayer readPlayer) {
    return camera >= 0 ? camera : readPlayer();
}

class Blend {
    static constexpr unsigned duration = 400;
    unsigned position = 0;
    unsigned invalid = 0;
    bool indoors = false;
    bool pending = false;
    std::uint64_t previous = 0;

public:
    // Call before sampling. Time before a confirmed change belongs to the
    // previous state. Reversing mid-fade retraces the same smoothstep.
    void advance(std::uint64_t now) {
        const auto dt = now - previous;
        if (dt >= 1000) {
            *this = Blend{};  // the renderer already expired this heartbeat
        } else if (indoors) {
            position += static_cast<unsigned>(dt);
            if (position > duration) position = duration;
        } else {
            position = dt >= position ? 0 : position - static_cast<unsigned>(dt);
        }
        previous = now;
    }

    void observe(int id) {
        if (id < 0) {
            pending = false;
            if (invalid < 4) ++invalid;
            if (invalid == 4) indoors = false;
            return;
        }
        invalid = 0;
        const bool inside = id > 0;
        if (inside == indoors) {
            pending = false;
        } else if (pending) {
            indoors = inside;  // two consecutive readings agree
            pending = false;
        } else {
            pending = true;
        }
    }

    bool inside() const { return indoors; }
    bool moving() const { return position != (indoors ? duration : 0u); }
    void release() { indoors = pending = false; invalid = 0; }
    float weight() const {
        const float t = static_cast<float>(position) / duration;
        return t * t * (3.0f - 2.0f * t);
    }
};

constexpr float daylightWeight(int hour, int minute) {
    if (hour < 0 || hour >= 24 || minute < 0 || minute >= 60) return 0.0f;
    const int t = hour * 60 + minute;
    if (t <= 5 * 60 || t >= 20 * 60) return 0.0f;
    if (t >= 8 * 60 && t <= 17 * 60) return 1.0f;
    const int elapsed = t < 8 * 60 ? t - 5 * 60 : 20 * 60 - t;
    const float x = static_cast<float>(elapsed) / 180.0f;
    return x * x * (3.0f - 2.0f * x);
}

// The script fiber reads one clock for both views. The renderer applies
// the camera weight separately, including during doorway transitions.
class Daylight {
    std::uint64_t next = 0;
    float value = 0.0f;
public:
    template<class ReadClock>
    float sample(std::uint64_t now, const Blend&, ReadClock read) {
        if (now >= next) {
            value = read();
            next = now + 250;
        }
        return value;
    }
};

struct Point { float x, y, z; };

inline bool validPoint(Point p) {
    return p.x >= -32760 && p.x <= 32760 && p.y >= -32760 && p.y <= 32760 &&
           p.z >= -1000 && p.z <= 2000 && p.x*p.x + p.y*p.y + p.z*p.z >= 1;
}

// Require a differential collision marker. A native that returns a constant
// (including a failed query yielding zero) cannot establish cover. Do not
// sample near the origin during loading or pass unbounded positions to the VM.
template<class Outside>
bool covered(Point p, Outside outside) {
    if (!validPoint(p)) return false;
    if (outside(p) != 0 || outside(Point{p.x,p.y,p.z+24}) != 1) return false;
    // Require a surrounding patch too. A camera near an open edge, even
    // while looking in, should not be sufficient to enable this treatment.
    constexpr float span = 2.25f;
    return outside(Point{p.x+span,p.y,p.z}) == 0 && outside(Point{p.x-span,p.y,p.z}) == 0 &&
           outside(Point{p.x,p.y+span,p.z}) == 0 && outside(Point{p.x,p.y-span,p.z}) == 0;
}

// One ray only, on the script tick. The SDK's raycast is synchronous and
// shares the game's query slots. Do not retry on a failed tick.
struct Hit {
    int status;     // 1 hit, 0 miss, -1 unavailable
    bool entity;
    Point pos, normal;
};
enum class Probe { unknown, indoor, night, noView, noPosition, invalidPosition,
                   marker, rayUnavailable, rayFailed, miss, dynamicObject,
                   badPosition, badNormal, ceiling, held };
inline bool supportsCover(Probe reading, bool alreadyConfirmed) {
    return reading==Probe::marker || reading==Probe::ceiling ||
           (reading==Probe::held && alreadyConfirmed);
}
inline Probe classify(Point at, Hit hit, float minZ=.25f, float maxZ=8.f) {
    if (hit.status != 1) return hit.status == 0 ? Probe::miss : Probe::rayFailed;
    if (hit.entity) return Probe::dynamicObject;
    const Point p = hit.pos;
    if (!(p.z >= at.z + minZ && p.z <= at.z + maxZ &&
          p.x >= at.x - 0.05f && p.x <= at.x + 0.05f &&
          p.y >= at.y - 0.05f && p.y <= at.y + 0.05f)) return Probe::badPosition;
    const Point n = hit.normal;
    const float len2 = n.x*n.x + n.y*n.y + n.z*n.z;
    if (!(n.z <= -0.65f && len2 > 0.8f && len2 < 1.2f)) return Probe::badNormal;
    return Probe::ceiling;
}

class Roof {
    unsigned step = 0;
    std::uint64_t last = 0;
    Point previous{};
public:
    void clear() { step = 0; }
    template<class Cast>
    Probe sample(std::uint64_t now, Point camera, Cast cast, float minZ=.25f, float maxZ=8.f) {
        if (!validPoint(camera)) { clear(); return Probe::invalidPosition; }
        // Resample the centre after a warp or stale frame. Alternate the
        // centre with a rotating neighbour only while the roof persists.
        const float dx=camera.x-previous.x, dy=camera.y-previous.y, dz=camera.z-previous.z;
        if (now-last >= 1000 || dx*dx+dy*dy+dz*dz > 16.0f) clear();
        last = now;
        previous = camera;
        Point at = camera;
        switch (step) {
            case 1: at.x += 1.5f; break;
            case 3: at.x -= 1.5f; break;
            case 5: at.y += 1.5f; break;
            case 7: at.y -= 1.5f; break;
        }
        if (!validPoint(at)) { clear(); return Probe::invalidPosition; }
        const auto answer = classify(at, cast(at, Point{at.x,at.y,at.z+maxZ}),minZ,maxZ);
        step = answer == Probe::ceiling ? ((step+1) & 7u) : 0;
        return answer;
    }
};

// Normally look from 25 cm below the camera up to 7.75 m above it.
// If a previously confirmed roof disappears on a grade, the next query
// checks from 1.25 m below to 12 m above the camera. Only an actual
// static, downward-facing hit can keep that recovery going. Bound it
// by both time and displacement since the last normal roof contact.
class RampRoof {
    Roof pattern;
    std::uint64_t lastGood=0, lastNormal=0;
    Point lastPoint{}, anchor{};
    bool established=false, recovery=false, graded=false;
    unsigned consecutive=0, stable=0;
    static float distance2(Point p,Point q) {
        const float dx=p.x-q.x, dy=p.y-q.y, dz=p.z-q.z;
        return dx*dx+dy*dy+dz*dz;
    }
public:
    void clear() {
        pattern.clear();
        consecutive=stable=0;
        established=recovery=graded=false;
    }
    template<class Cast>
    Probe sample(std::uint64_t now, Point lens, Cast cast) {
        if (!validPoint(lens)) { clear(); return Probe::invalidPosition; }
        if (now-lastGood>600 || distance2(lens,lastPoint)>64.f) clear();
        // The ordinary probe period is 250 ms. Retain a roof across *one*
        // blocked probe only if three actual overhead samples have agreed
        // and the camera is still within 35 cm of its previous position.
        const bool still=now-lastGood<=350 && distance2(lens,lastPoint)<=.35f*.35f;
        const bool fresh=consecutive>=2 && now-lastNormal<=3250 && distance2(lens,anchor)<=40.f*40.f;
        const float dz=lens.z-lastPoint.z;
        const bool slope=dz>.035f || dz<-.035f;
        const bool extend=recovery && fresh;
        Point origin=lens;
        origin.z-=extend ? 1.25f : .25f;
        // Behind-camera contact is accepted only on a recent grade. A flat
        // exposed deck cannot establish itself as a ceiling from below.
        const bool allowClip=extend && (graded||slope);
        bool standard=false;
        const auto result=pattern.sample(now,origin,[&](Point a,Point b){
            const Hit h=cast(a,b);
            standard=h.pos.z>=lens.z && h.pos.z<=lens.z+7.75f;
            return h;
        },extend ? (allowClip?.90f:1.25f) : .25f,extend?13.25f:8.f);
        if (result==Probe::ceiling) {
            if (consecutive<2) ++consecutive;
            established=consecutive>=2;
            if (!standard || !still || recovery) stable=0;
            if (standard) {
                if (stable<3) ++stable;
                lastNormal=now;
                anchor=lens;
                recovery=false;
                graded=false;
            } else {
                graded=graded||slope;
            }
            lastPoint=lens;
            lastGood=now;
            return result;
        }
        // A vehicle or ped is never evidence of a roof. Holding a prior
        // confirmation spends all of the saved evidence immediately.
        // The next poll must obtain a new static hit on the normal centre
        // ray. No second gap, extended ray, timeout renewal or extra cast.
        const bool hold=result==Probe::dynamicObject && stable==3 && still &&
                        established && !recovery && fresh;
        stable=0;
        if (hold) {
            clear();
            return Probe::held;
        }
        const bool gap=result==Probe::miss || result==Probe::badPosition || result==Probe::badNormal;
        if (fresh && established && gap) {
            // One missed probe. Do not extend the clock. The next poll is
            // always the centre and a second consecutive miss releases.
            established=false;
            recovery=true;
            graded=graded||slope;
            return Probe::ceiling;
        }
        clear();
        return result;
    }
};

// Only changes are logged. Short-lived rejections during streaming and
// edge crossings cannot flood the host's log.
class Change {
    int reported = -1;
    std::uint64_t next = 0;
public:
    bool due(std::uint64_t now, int value) {
        if (value == reported || now < next) return false;
        reported = value;
        next = now + 5000;
        return true;
    }
};

// This does not replace the primary interior ID or the daylight signal.
class Shelter {
    Blend cover;
    std::uint64_t next = 0;
public:
    bool moving() const { return cover.moving(); }
    bool confirmed() const { return cover.inside(); }
    template<class ReadCover>
    float weight(std::uint64_t now, float roomWeight, int camera, float sun, ReadCover read) {
        cover.advance(now);
        if (!(sun > 0 && sun <= 1) || camera < 0) {
            cover = Blend{};
            return roomWeight;
        }
        if (camera > 0) {
            // Keep the handoff smooth while the primary camera confirms an
            // interior. Its own signal always takes precedence at full blend.
            if (roomWeight >= 1) cover = Blend{};
            else if (!cover.inside()) cover.release();
        } else if (now >= next) {
            next = now + 250;
            if (read()) cover.observe(1);
            else cover.release();  // start fading out on the first open reading
        }
        return roomWeight + (1.0f-roomWeight) * (0.8f * sun * cover.weight());
    }
};
}  // namespace room
