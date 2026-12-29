#include <cstdio>
#include <bit>
#include <natives.h>
#include "room.h"

extern "C" typedef void RoomWrite(float);

namespace {
RoomWrite* publish = nullptr;
RoomWrite* publishDaylight = nullptr;

// Verified against ViceHook 0.34 SDK, inc/natives.h. No game calls in DllMain.
constexpr uint64_t cameraId = 0x0EDA39AA4375D7E0ull;
constexpr uint64_t playerId = 0x6471F11FF69D8A77ull;
constexpr uint64_t existsId = 0xD1F0E9882BD42914ull;
constexpr uint64_t entityId = 0xA89B909E4BE89767ull;
constexpr uint64_t validId  = 0xA6086093FE83E4CEull;
constexpr uint64_t hoursId = 0x3D4E6E6637D30DF7ull;
constexpr uint64_t minutesId = 0x47DC2440B1E9DDCEull;
constexpr uint64_t positionId = 0x13D4BE90ACAD1FDAull;
constexpr uint64_t outsideId = 0xAE81DA4D0D6EC694ull;

bool shelterEnabled() {
    wchar_t value[2] = {};
    return GetEnvironmentVariableW(L"WRAITH_SHELTER", value, 2) == 1 && value[0] == L'1';
}

using LogLine = void (*)(const char*);
LogLine optionalLog() {
    const auto hook = GetModuleHandleW(L"ViceHook.dll");
    return hook ? std::bit_cast<LogLine>(GetProcAddress(hook, "logLine")) : nullptr;
}

using room::Probe;
using room::Point;
using room::Hit;

const char* describe(Probe probe) {
    switch (probe) {
        case Probe::indoor: return "WRAITH shelter: primary interior takes precedence";
        case Probe::night: return "WRAITH shelter: no daylight";
        case Probe::noView: return "WRAITH shelter: primary view unavailable";
        case Probe::noPosition: return "WRAITH shelter: camera position unavailable";
        case Probe::invalidPosition: return "WRAITH shelter: camera outside valid bounds";
        case Probe::marker: return "WRAITH shelter: collision marker match";
        case Probe::rayUnavailable: return "WRAITH shelter: roof query unsupported or paused";
        case Probe::rayFailed: return "WRAITH shelter: roof query failed";
        case Probe::miss: return "WRAITH shelter: no overhead hit";
        case Probe::held: return "WRAITH shelter: one occluded sample held, checking centre";
        case Probe::dynamicObject: return "WRAITH shelter: overhead entity ignored";
        case Probe::badPosition: return "WRAITH shelter: overhead point out of range";
        case Probe::badNormal: return "WRAITH shelter: overhead surface lacks a downward normal";
        case Probe::ceiling: return "WRAITH shelter: static ceiling hit";
        default: return "WRAITH shelter: awaiting first probe";
    }
}

struct CoverProbe {
    // Types come from the 0.34 SDK. Neither symbol is an import. Older
    // installed hooks can still run the original marker path.
    decltype(&::getHookFeature) feature = nullptr;
    decltype(&::raycast) ray = nullptr;
    bool cameraFault = false, markerFault = false, rayFault = false;
    ULONGLONG nextTry = 0;
    room::RampRoof roof;
    room::Change report, markerReport;
    Probe result = Probe::unknown;

    void init() {
        if (const auto hook = GetModuleHandleW(L"ViceHook.dll")) {
            feature = std::bit_cast<decltype(feature)>(GetProcAddress(hook,"getHookFeature"));
            ray = std::bit_cast<decltype(ray)>(GetProcAddress(hook,"raycast"));
        }
    }
    bool position(Point& p) {
        if (cameraFault) return false;
        __try {
            if (!nativeExists(positionId)) return false;
            const auto v = CAM::GET_FINAL_RENDERED_CAM_COORD();
            p = {v.x,v.y,v.z};
            return true;
        } __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION
                    ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) {
            cameraFault = true;
            return false;
        }
    }
    // 0 unavailable, 1 rejected at centre, 2 overhead, 3 sides, 4 matched.
    int markers(Point p) {
        if (markerFault) return 0;
        __try {
            if (!nativeExists(outsideId)) return 0;
            int count = 0;
            const bool match = room::covered(p,[&](Point q) {
                ++count;
                return INTERIOR::IS_COLLISION_MARKED_OUTSIDE(Vector3{q.x,q.y,q.z,0});
            });
            return match ? 4 : count > 2 ? 3 : count;
        } __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION
                    ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) {
            markerFault = true;
            return 0;
        }
    }
    bool ready(ULONGLONG now) {
        if (!feature || !ray || rayFault || now < nextTry) return false;
        __try {
            if (feature("raycast") == 1) return true;
            nextTry = now + 5000;
        } __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION
                    ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) {
            rayFault = true;
        }
        return false;
    }
    Hit cast(Point from, Point to) {
        __try {
            const Vector3 a{from.x,from.y,from.z,0}, b{to.x,to.y,to.z,0};
            VhRayHit hit{};
            const int status = ray(&a,&b,VH_RAY_ALL,Entity{},VH_RAY_THROUGH_GLASS,&hit);
            return {status,hit.entity.valid(),{hit.pos.x,hit.pos.y,hit.pos.z},
                    {hit.normal.x,hit.normal.y,hit.normal.z}};
        } __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION
                    ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) {
            rayFault = true;
            return {-1,false,{},{}};
        }
    }
    Probe sample(ULONGLONG now, LogLine log) {
        Point p{};
        if (!position(p)) return Probe::noPosition;
        if (!room::validPoint(p)) return Probe::invalidPosition;
        const int marker = markers(p);
        if (log && markerReport.due(now,marker)) {
            constexpr const char* reasons[] = {
                "WRAITH marker: unavailable",
                "WRAITH marker: camera marked outside or invalid",
                "WRAITH marker: overhead control rejected",
                "WRAITH marker: side control rejected",
                "WRAITH marker: covered"
            };
            log(reasons[marker]);
        }
        if (marker == 4) return Probe::marker;
        if (!ready(now)) return Probe::rayUnavailable;
        const auto answer = roof.sample(now,p,[&](Point a,Point b) { return cast(a,b); });
        if (answer == Probe::rayFailed) nextTry = now + 5000;
        return answer;
    }
    bool read(ULONGLONG now, LogLine log, bool confirmed) {
        result = sample(now,log);
        if (result != Probe::ceiling) roof.clear();
        return room::supportsCover(result,confirmed);
    }
    void reportState(ULONGLONG now, int camera, float sun, LogLine log) {
        if (!(sun > 0 && sun <= 1) || camera != 0) {
            roof.clear();
            result = camera < 0 ? Probe::noView : camera > 0 ? Probe::indoor : Probe::night;
        }
        if (log && report.due(now,static_cast<int>(result))) log(describe(result));
    }
};

float readClock() {
    __try {
        if (!nativeExists(hoursId) || !nativeExists(minutesId)) return 0.0f;
        const int hour = CLOCK::GET_CLOCK_HOURS();
        const int minute = CLOCK::GET_CLOCK_MINUTES();
        return room::daylightWeight(hour, minute);
    } __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION
                ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) {
        return 0.0f;
    }
}

int readCamera() {
    if (!nativeExists(cameraId)) return -1;
    __try {
        const int id = INTERIOR::GET_INTERIOR_FROM_PRIMARY_VIEW();
        if (id > 0 && nativeExists(validId) && !INTERIOR::IS_VALID_INTERIOR(id)) return -1;
        return id;
    } __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION
                ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) {
        return -1;
    }
}

int readPlayer() {
    if (!nativeExists(playerId) || !nativeExists(existsId) || !nativeExists(entityId)) return -1;
    __try {
        const Entity player = PLAYER::PLAYER_PED_ID();
        if (!player.valid() || !ENTITY::DOES_ENTITY_EXIST(player)) return -1;
        return INTERIOR::GET_INTERIOR_FROM_ENTITY(player);
    } __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION
                ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) {
        return -1;
    }
}


void run() {
    room::Blend blend;
    room::Daylight daylight;
    room::Shelter shelter;
    const bool enabled = publishDaylight && shelterEnabled();
    const auto log = enabled ? optionalLog() : nullptr;
    CoverProbe probe;
    if (enabled) probe.init();
    if (log) log("WRAITH shelter: daylight collision probes enabled with ramp fallback");

    int camera = -1;
    ULONGLONG next = 0;
    for (;;) {
        const auto now = GetTickCount64();
        blend.advance(now);
        if (now >= next) {
            camera = readCamera();
            blend.observe(room::select(camera, readPlayer));
            next = now + room::period;
        }
        const float sun = publishDaylight ? daylight.sample(now, blend, readClock) : 0.0f;
        if (publishDaylight) publishDaylight(sun);
        const float weight = blend.weight();
        const bool before = shelter.confirmed();
        publish(enabled ? shelter.weight(now,weight,camera,sun,[&]{ return probe.read(now,log,shelter.confirmed()); }) : weight);
        if (enabled) probe.reportState(now,camera,sun,log);
        if (log && before != shelter.confirmed()) {
            if (before) log("WRAITH shelter: released");
            else log(probe.result == Probe::ceiling ? "WRAITH shelter: confirmed by static roof"
                                                    : "WRAITH shelter: confirmed by markers");
        }
        scriptWait(blend.moving() || shelter.moving() ? 0 : static_cast<DWORD>(next - now));
    }
}
}  // namespace

BOOL APIENTRY DllMain(HMODULE self, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        // The executable imports this DLL for its lifetime. Never load a module.
        if (const auto host = GetModuleHandleW(L"hustler_game.dll")) {
            publish = std::bit_cast<RoomWrite*>(GetProcAddress(host, "WraithRoomWeight"));
            publishDaylight = std::bit_cast<RoomWrite*>(GetProcAddress(host, "WraithDaylightWeight"));
            if (publish) scriptRegister(self, run);
        }
    } else if (reason == DLL_PROCESS_DETACH && publish) {
        scriptUnregister(self);
    }
    return TRUE;
}
