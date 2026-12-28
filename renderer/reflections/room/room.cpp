#include <bit>
#include <natives.h>
#include "room.h"

extern "C" typedef void RoomWrite(float);

namespace {
RoomWrite* publish = nullptr;
RoomWrite* publishDaylight = nullptr;

// ViceHook 0.28.1 SDK, inc/natives.h. No game calls in DllMain.
constexpr uint64_t cameraId = 0x0EDA39AA4375D7E0ull;
constexpr uint64_t playerId = 0x6471F11FF69D8A77ull;
constexpr uint64_t existsId = 0xD1F0E9882BD42914ull;
constexpr uint64_t entityId = 0xA89B909E4BE89767ull;
constexpr uint64_t validId  = 0xA6086093FE83E4CEull;
constexpr uint64_t hoursId = 0x3D4E6E6637D30DF7ull;
constexpr uint64_t minutesId = 0x47DC2440B1E9DDCEull;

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
    ULONGLONG next = 0;
    for (;;) {
        const auto now = GetTickCount64();
        blend.advance(now);
        if (now >= next) {
            blend.observe(room::select(readCamera(), readPlayer));
            next = now + room::period;
        }
        if (publishDaylight) publishDaylight(daylight.sample(now, blend, readClock));
        publish(blend.weight());
        // Only the scalar fade runs per script frame. At rest this fiber sleeps.
        scriptWait(blend.moving() ? 0 : static_cast<DWORD>(next - now));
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
