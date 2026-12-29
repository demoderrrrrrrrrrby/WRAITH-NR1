# WRAITH NR1 gameplay launcher

This is a Windows x64 source update for an existing HUSTLER Native 18 installation with ViceHook and either the FSR libraries described below or a supported DLSS Ray Reconstruction setup. The stock gameplay preset keeps the title’s normal quality levels and enables the WRAITH lighting corrections. It uses a room plugin, so use a separate clean installation for any comparison that excludes mods.

## Build the update

Use a working local test installation, the matching original shader pack and index, the [ViceHook SDK](reflections/room/README.md), 64-bit Python 3.10 or newer and the x64 Windows SDK DXC compiler. The reference compiler comes from SDK 10.0.26100.0. Follow the [renderer build guide](HUSTLER.md) first. The host, SDKs, input assets, compiled files and personal profiles are supplied locally.

Run these commands at the repository root in a Visual Studio x64 Native Tools Command Prompt. The example uses sibling directories for the source, SDK and test installation.

~~~bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install blake3==1.0.8
.venv\Scripts\python.exe renderer\daylight.py build ^
  --dll "..\Native18\target\release\hustler_game.dll" ^
  --sdk "..\ViceHookSDK" ^
  --pack "..\TestHost\bin\render.pack" ^
  --out "..\WraithUpdate"
~~~

The original render-entries.bin must be beside render.pack. If needed, use --dxc with the directory containing the matching x64 dxc.exe. Choose a new output folder. The builder runs the room tests, compiles the plugin, generates both shader pairs, stages the supplied DLL and checks the staged files. The installation stays untouched during this step.

## Install and check

Exit the host and back up any files that will be replaced. Copy only the six staged files into the corresponding directories of the test installation.

| Update file | Destination |
| --- | --- |
| bin\hustler_game.dll | Beside larp.exe |
| bin\render-corrected.pack and bin\render-corrected-entries.bin | Beside the original render.pack |
| bin\render-steady.pack and bin\render-steady-entries.bin | Beside the original render.pack |
| mods\WraithRoom.asi | Active mods directory beside ViceHook.dll |

Keep the original pack, base index and all other mods. Always install the pack and index of each pair together. Use a trusted installation. The launcher verifies shader hashes, checks for required files and looks for compatibility markers in the renderer and plugin. These checks cannot establish that a binary is safe or that the shader inputs are correctly bound in a live scene.

~~~bat
python renderer\daylight.py check --bin "..\TestHost\bin" --mods "..\TestHost\mods" --data "..\TestHost\data"
python renderer\daylight.py run --bin "..\TestHost\bin" --mods "..\TestHost\mods" --data "..\TestHost\data"
~~~

The data root is the directory containing the title folder. Use the same root as your existing profile to keep progression and key bindings. The check command without --data verifies files only. Run always checks a profile. It uses --data first, then LARP_DATA_DIR, the host's portable data directory or the per-user default. To point at a different local content directory, add --game to run. Use absolute paths for existing environment settings when a custom launcher starts in another directory.

The launcher never rewrites settings, saves or bindings. The running host can still write progress and preferences normally. Explicit keyboard settings and bindings take priority. In the absence of a bindings override, the launcher selects the profile’s bindings.ini if present. It preserves the selected mods directory, display settings, HDR calibration and configured cache path. An explicit LARP_NO_MODS=1 stops the launch because shelter detection requires the room plugin.

## Stock gameplay settings

The launch environment applies DLSS Quality, ray tracing, Ray Reconstruction, the original HDR tone curve when HDR is active, and 100% draw, crowd and traffic scales. It disables frame generation, additional traffic, extra hair tile shadows and the full-rate reflection override. Display resolution and HDR output remain local choices. No driver or desktop changes are requested.

To compare the two supported upscalers, add `--fsr "..\FidelityFX"` to both the check and run commands. Supply a dedicated local directory containing the original signed AMD FidelityFX SDK 2.4.0 x64 loader and upscaler DLLs. The launcher verifies both file hashes against the versions pinned by Native 18. It selects FSR Quality, keeps ray tracing on and disables Ray Reconstruction. The FSR profile enables the separate pre-upscale material pass with `WRAITH_FSR_MATERIAL=1`. Verify the daylight signal, a rising active count and zero errors on the `FSR material pass before upscale` log line while under cover during daylight. Check the actual upscaler and dimensions in the log. Driver support and the selected FSR version can vary by GPU.

The built-in temporal upscaler produced black output on one Series X test setup, even though the overlay continued counting frames. Verify the scene is visible before collecting performance data. Avoid interpreting a working counter alone as a rendered scene.

Some settings cannot be reset through the launch environment. If check reports a conflict, back up the test profile and reset the flagged options in settings.ini. Check every section, including [untested]. Use default for title quality fields, texture LOD scales, grass_lod, lod_scale, small_cull_threshold and hair_gpu_memory_budget. Use the following values for the independent passes.

~~~ini
neural_rendering = off
frame_warp = off
~~~

The launcher checks settings.ini only. If another tool persisted graphics overrides elsewhere, verify the actual startup settings in the renderer log. The preset does not change physics, add animation scripts or request higher simulation settings. Changes made in the native menu may require another profile check before the next launch.

## Verify lighting and restore

Look for render-steady.pack with 2 programs, render-corrected.pack with 112 programs and 87 table records, and the matching indices. At midday check for the room plugin’s ramp fallback message, an active daylight signal and the reflection input pipeline with chrome=2 and tile=true when using Ray Reconstruction. Compare the same shaded car, eyes and rough floor at the garage entrance and farther inside. Confirm that highlights return outside. A stale camera signal or missing overhead collision data can limit the correction.

To restore the prior setup, close the host and reinstate the six backed-up files. Remove only newly added update files that had no previous version. Restore your test INI backup if you changed it. The original launcher can then use the existing profile again.

Run synthetic launcher checks from the repository root with the command below. They use temporary fixtures and mock the external tools and host.

~~~bat
python -I -B tools\test_daylight.py
~~~
