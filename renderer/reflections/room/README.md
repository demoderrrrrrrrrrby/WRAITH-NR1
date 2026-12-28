# WRAITH NR1 room signal

This optional Windows x64 plugin tells the renderer when the camera is indoors. A compatible `hustler_game.dll` must export `extern "C" void WraithRoomWeight(float weight)`. Without that export the plugin registers no script. It neither changes game settings nor handles input.

## Build and test

Open an **x64 Native Tools Command Prompt** with MSVC, C++20 and the Windows SDK. From this directory, run the offline tests alone or build against a local ViceHook SDK.

```bat
Build-Room.cmd --test
Build-Room.cmd "..\..\ViceHook\SDK"
```

The first argument accepts a path relative to the current directory or an absolute path. Omit it to use `VICEHOOK_SDK`, then the `sdk` directory beside the script. Supply `inc\natives.h` with its companion headers and one of `lib\ViceHook.lib`, `ViceHook.lib` or `ViceHook.def`. Both commands accept an optional second argument for the output directory. A full build runs the tests and writes `build\WraithRoom.asi` by default. It does not install or launch anything.

## Camera and timing

The script checks the primary view at most eight times per second. Zero means outdoors, including when the player is inside. An unavailable or invalid view falls back to the player. Two consecutive readings confirm a change. The signal eases between 0 and 1 over 400 ms, updating on script frames during the fade and once per poll at rest. Four invalid samples start a fade to zero. A gap of one second resets the signal.

The tests cover priority, fallback, debounce, fade timing, reversal, lost readings and stale state. To check native support and visual results in Oink City, compare a doorway from both sides with the camera and player on opposite sides.

## Credits

Built against the [ViceHook 0.28.1 SDK](https://github.com/0x000NULL/vicehook/releases/tag/v0.28.1) under MIT. Native IDs and signatures come from modpapi's NativeDB under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) through ViceHook's generated wrappers. This component selects five read-only queries and adds the timing and renderer interface. Keep the SDK license and notices with local distributions. No SDK files are included.
