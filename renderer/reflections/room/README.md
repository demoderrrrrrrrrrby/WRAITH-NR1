# WRAITH NR1 room signal

This optional Windows x64 plugin tells the renderer when the camera is indoors. A compatible `hustler_game.dll` must export `extern "C" void WraithRoomWeight(float weight)`. Without that export the plugin registers no script. It neither changes game settings nor handles input.

## Build and test

Open an **x64 Native Tools Command Prompt** with MSVC, C++20 and the Windows SDK. From this directory, run the offline tests alone or build against a local ViceHook SDK.

```bat
Build-Room.cmd --test
Build-Room.cmd "..\..\ViceHook\SDK"
```

The first argument accepts a path relative to the current directory or an absolute path. Omit it to use `VICEHOOK_SDK`, then the `sdk` directory beside the script. Use ViceHook SDK 0.34 headers for this version. Supply `inc\natives.h` with its companion headers and one of `lib\ViceHook.lib`, `ViceHook.lib` or `ViceHook.def`. Both commands accept an optional second argument for the output directory. A full build runs the tests and writes `build\WraithRoom.asi` by default. It does not install or launch anything.

## Camera and timing

The script checks the primary view at most eight times per second. Zero means outdoors, including when the player is inside. An unavailable or invalid view falls back to the player. Two consecutive readings confirm a change. The signal eases between 0 and 1 over 400 ms, updating on script frames during the fade and once per poll at rest. Four invalid samples start a fade to zero. A gap of one second resets the signal.

The tests cover priority, fallback, debounce, fade timing, reversal, lost readings and stale state. To check native support and visual results in Oink City, compare a doorway from both sides with the camera and player on opposite sides.

## Optional daylight signal

With a renderer that exports `extern "C" void WraithDaylightWeight(float weight)`, the script reads the clock immediately and then at most once every 250 ms, indoors and outdoors. The same interval holds during doorway transitions. The script reuses the latest value between polls and skips missed intervals when it resumes. Without this optional export it skips clock queries.

The signal is zero from 20:00 through 05:00. It rises smoothly to full strength at 08:00 and fades after 17:00. Missing or invalid clock readings yield zero. These are fixed in-game hours. Weather, the solar angle and exposure can vary independently. The plugin never sets the clock or the weather.

Pair this plugin with a renderer that handles the two signals independently. The daylight value alone carries no information about whether the camera is indoors. Indoor daylight corrections must multiply it by the room weight. Exterior corrections need a fresh camera sample and a separate exterior weight. The renderer should discard samples older than one second.

The offline tests check all 1,440 minutes, invalid times, the 250 ms polling interval in both views, entry, exit and delayed resume. For a visual check, compare noon and midnight with the camera fixed outdoors, then repeat inside.

## Optional covered exterior detection

Set `WRAITH_SHELTER=1` for the game process before starting it. The default is off. The plugin reads this option once when its script starts. It needs both renderer callbacks. The option does not change the time, the camera, collision flags or the engine's interior classification.

When the primary view explicitly reports outdoors and daylight is positive, the script samples the rendered camera position up to four times per second. It rejects nonfinite values, the loading origin and coordinates outside the supported bounds. It checks whether the collision data marks the camera point as outside. The marker test requires an outside mark 24 metres above the camera and no outside mark at the camera or the four points 2.25 metres away along the horizontal axes. Constant responses and ambiguous samples fail this marker test.

If the markers do not establish cover, the plugin can ask ViceHook for one short upward ray per poll, with no catch-up work. It resolves `raycast` and `getHookFeature` at runtime and requires a positive feature check. A hook lacking either function retains the marker test. Each ray runs synchronously on the script tick. Failure or temporary unavailability pauses queries for five seconds. A trapped access violation disables only the affected query path until the plugin reloads.

The normal ray starts 25 cm below the rendered camera and goes eight metres straight up. After a hit, subsequent checks alternate the centre with a point 1.5 metres away, rotating among four directions. An open or rejected sample resets the pattern to the centre. A passing hit must be static map geometry, at camera height or up to 7.75 metres above the camera, with a plausible downward-facing normal. The query uses ViceHook’s through-glass option. Objects, vehicles, characters, bad positions, invalid normals and unsupported results fail the ray test.

Two consecutive successful samples start a 400 ms fade. Once two roof hits have established cover, a single missing or invalid geometry result can retain cover for one poll if the camera is within 8 metres and the last hit is no older than 600 ms. The next poll checks the centre from 1.25 m below the lens to 12 m above it. A real static downward-facing hit is still required. Camera height changes over 3.5 cm between probes enable a temporary 35 cm clipping allowance below the lens. Without a recent height change, the hit must remain at or above the lens. After a normal ceiling is found, the next poll resumes the regular range. The expanded range expires after 3.25 seconds or 40 m of displacement from the latest normal contact. A second consecutive miss starts the fade out. Dynamic objects, failed queries and invalid camera positions never qualify for this hold. The covered contribution reaches 0.8 times the daylight weight and applies only to the portion of the room signal left over after the real interior blend. The daylight callback remains independent. A true interior at full weight stays at 1.0. Loss of camera data, night or an expired heartbeat clears cover. The existing player fallback for real interiors remains separate.

Coverage is an estimate. Solid bridges can count as roofs. A ceiling without usable map collision or a downward-facing normal may go undetected. Look for `WRAITH shelter: confirmed by static roof`, `WRAITH shelter: confirmed by markers` and `WRAITH shelter: released` in `ViceHook.log`. Marker and probe diagnostics log changes at most once per five seconds per category. They include no coordinates. For a visual check, drive under a parking deck in daylight and return to open sky. Repeat at night. Confirm that a normal shop still gets the full interior treatment. Offline tests cover timing, state changes, simulated marker and ray results, bounds and diagnostic throttling. Actual garage geometry needs a live check.

## Credits

Originally built against the [ViceHook 0.28.1 SDK](https://github.com/0x000NULL/vicehook/releases/tag/v0.28.1) under MIT. This version was tested offline with the [ViceHook 0.34 SDK](https://github.com/0x000NULL/vicehook). Native IDs and signatures come from modpapi's NativeDB under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) through ViceHook's generated wrappers. This component selects nine read-only queries and adds the timing and renderer interface. Keep the SDK license and notices with local distributions. No SDK files are included.
