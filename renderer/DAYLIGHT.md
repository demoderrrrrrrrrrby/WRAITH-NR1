# WRAITH NR1 · Daylight update

The player who reported the bright, dirty indoor reflections confirmed the improvement in their installation. This is one playtest on an RTX 4070 Ti. Other rooms, weather and hardware still need testing.

## What you need

Start with a working Windows x64 HUSTLER Native 18 test installation, its `larp.exe` host, stock `render.pack` and matching `render-entries.bin`, a configured game directory, and a working ViceHook 0.28.1 mods directory. Keep a backup. This source package excludes the host, game, SDKs, model files, user configuration and saves. The optional [neural bridge](../bridge/UPLIFT.md) is separate. Leave neural rendering off unless you already have a compatible provider.

1. Follow the [renderer build](HUSTLER.md) at the pinned revision. Apply this checkout's patch, rebuild all 14 shader outputs and compile the renderer. The result is normally `target\release\hustler_game.dll`.
2. Use the Visual Studio **x64 Native Tools Command Prompt** with MSVC, the Windows SDK, x64 Python 3.10 or newer, and the [ViceHook SDK](reflections/room/README.md). Use SDK 10.0.26100.0 x64 DXC. The builders require the tested shader fingerprints.
3. Open the **WRAITH repository root** in that prompt. The examples use a sibling directory called `Native18` for the source checkout, `ViceHookSDK` for the SDK and `TestHost` for the test profile. Adjust these paths to your layout. If `dxc.exe` is outside PATH, add `--dxc "path to the x64 SDK bin directory"` to the build command.

## Build the update

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install blake3==1.0.8
.venv\Scripts\python.exe renderer\daylight.py build ^
  --dll "..\Native18\target\release\hustler_game.dll" ^
  --sdk "..\ViceHookSDK" ^
  --pack "..\TestHost\bin\render.pack" ^
  --out "..\DaylightUpdate"
```

Choose a **new** output folder. The tool builds the room plugin and both shader packs, runs the room tests and verifies the generated files. It copies the renderer DLL you supplied and leaves the installation alone.

## Install in the test profile

Exit the game. Back up any files with these names before copying the five files from the update folder. The host and mods directories can live in different places.

| From the update folder | Destination |
| --- | --- |
| `bin\hustler_game.dll` | Beside the existing `larp.exe` |
| `bin\render-steady.pack` and `bin\render-steady-entries.bin` | Beside the original `render.pack` |
| `bin\render-corrected.pack` | Beside the original `render.pack` |
| `mods\WraithRoom.asi` | In the active mods directory beside `ViceHook.dll` |

Keep the stock pack and index intact. The daylight pack has no companion index. An existing `render-corrected-entries.bin` is incompatible with this layout. Use a clean test profile in that case.

## Check and run

```bat
python renderer\daylight.py check --bin "..\TestHost\bin" --mods "..\TestHost\mods"
python renderer\daylight.py run --bin "..\TestHost\bin" --mods "..\TestHost\mods"
```

The check verifies x64 image markers, the three shader file hashes and the presence of the host, ViceHook and base inputs. It does not authenticate executables or load any DLL. Use trusted local builds. The run command repeats the checks and starts the local host. It inherits your current environment, including data and cache paths. If you normally use a custom launcher, keep its profile settings. You can pass `--game "your game directory"` to run or add the following four overrides to your launcher instead.

| Process variable | Value |
| --- | --- |
| LARP_PC_RENDER_CORRECTED | 1 |
| LARP_STEADY_REFLECTIONS | 1 |
| LARP_CLEAN_REFLECTIONS | medium |
| WRAITH_CHROME | 1 |

The tool sets the supplied mods directory and these four variables for the child process. Your HDR, DLSS, frame generation and resolution settings remain yours.

## Confirm and roll back

Check the renderer log for `render-steady.pack programs=2` and `render-corrected.pack programs=5`. Inside a building at noon, look for `WRAITH sky: daylight signal active`. It should become inactive outside or at midnight. With Ray Reconstruction enabled, check for `reflection input pipeline ready`. Compare the same patch of floor, lit window and shadow boundary from the same camera position. The [technical notes](reflections/README.md) cover the filter and tradeoffs.

For a full rollback, close the host and restore the five backed-up files. Remove only those update files that had no predecessor. Return to the original launcher and clear any overrides you added there. Leave the original pack, index and user profile intact.
