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

// Only the script fiber reads the clock. Hold its last sample while the room
// fades out, since the renderer applies the camera weight separately.
class Daylight {
    std::uint64_t next = 0;
    float value = 0.0f;
public:
    template<class ReadClock>
    float sample(std::uint64_t now, const Blend& view, ReadClock read) {
        if (!view.inside()) {
            if (!view.moving()) value = 0.0f;
        } else if (now >= next) {
            value = read();
            next = now + 250;
        }
        return value;
    }
};
}  // namespace room
