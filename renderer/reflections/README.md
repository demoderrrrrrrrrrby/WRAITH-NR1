# WRAITH NR1 reflections

For the full setup, use the [daylight build and launch tool](../DAYLIGHT.md). The sections below cover the individual components.

Use the [renderer build](../HUSTLER.md) with its two guide shaders. Keep a copy of your current build and close the game before changing files. These optional components are independent. Start with one change at a time in a separate test installation.

## Floors and glass

The Steadier reflections setting needs two local files next to the stock pack. Generate them with 64-bit Python 3.10 or newer, blake3 and the x64 Windows SDK DXC tools on PATH. Use a fresh working directory. Keep the matching render-entries.bin next to your original render.pack.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install blake3==1.0.8
.\.venv\Scripts\python.exe steady.py --pack .\input\render.pack --out .\test
```

The builder checks the Native 18 input fingerprints, binding records and index. A mismatch stops the build. It never changes the source pack. Copy **render-steady.pack** and **render-steady-entries.bin** together to the test renderer directory beside render.pack. Use Steadier reflections in settings and restart the game. For a process-only test set LARP_STEADY_REFLECTIONS to 1 before launch. Disable that environment override before testing the menu switch.

The mask shader now uses 256 noise phases, reducing repetition against the camera jitter. The glass resolve keeps the previous reflection at pixels with no new ray and handles sparse tiles without an unsigned subtraction wrapping into the dense path. Credit goes to [Bionov’s temporal sampling work](https://github.com/larp-more-better/larp-more-better/pull/552), Pina Colada and ZakME for sparse glass through Scarlett’s prior-base branch, and YourDevil54 for the related [Darner notes](https://git.gtahub.st/TrustNo1/Darner/issues/1309). The builder implements these ideas for two specific Native 18 programs.

## Daylight inside buildings

An optional five-program experiment addresses rough, bright reflections reported in daylight that clear up around midnight. It changes the environment contribution when a ray misses or needs fallback lighting, before the floor filter and Ray Reconstruction. It does not change HDR exposure or force nighttime. It can also dim legitimate reflections of bright windows. The camera signal covers the view, so inspect exterior objects seen through open doors.

For each RGB sample, the threshold is the greater of 0.5 and three times the strongest local channel. Below that threshold, the original result passes through. Above it, the transmitted contribution is scaled by the threshold divided by the threshold plus half of the excess. All three channels share a gain. The [room plugin](room/README.md) supplies the indoor and clock weights. The renderer fades the correction to zero outdoors or at night. Ambient energy alone cannot grow without bound at full strength.

Build the updated renderer and room plugin first. Use the same Python environment and SDK described above. Run the [sky builder](sky.py) in a separate output directory.

```powershell
.\.venv\Scripts\python.exe sky.py --pack .\input\render.pack --out .\daylight
```

Copy the generated render-corrected.pack beside render.pack in an isolated renderer directory. Keep any existing custom pack backed up. This version needs no companion index. Leave the steady pack in place. To compare, set LARP_PC_RENDER_CORRECTED to 0 for a game-only restart. Return to the same room at the same hour with the same camera, weather and exposure. Check a daytime view first, then a midnight control.

All five programs passed pipeline creation on a local RTX 4070 Ti. A software test of the lighting equation exercised 419,900 cases, including inactive views, transitions and extreme brightness. These checks establish compatibility and numerical behavior. They cannot establish a visual fix across interiors or a performance gain.

## Input to Ray Reconstruction

The [room plugin](room/README.md) sends a filtered camera signal to WraithRoomWeight. Build it separately and put WraithRoom.asi in the test profile’s existing ViceHook mods directory. No SDK is included. Without a fresh signal the indoor correction is off.

The indoor path bounds isolated highlights using directional support from neighboring samples. A second check looks for repeated dark coverage gaps surrounded by a level horizontal surface. It requires matching depth, agreement between the four nearest pixels and valid samples across the wider neighborhood. Thin or patterned detail can resemble a gap. Inspect lettering, grout lines, glass edges and moving characters.

### Indoor floors

The old 0.35 roughness cutoff split individual wooden planks. Neighboring pixels could receive different treatment as the view changed. The new shader fades its influence across a roughness range and checks the surface angle and reflectance. It samples both pixel parities in a 3 × 3 neighborhood and rejects depth, orientation and material boundaries. It looks for isolated bright and dark centers separately from noise in the surrounding pixels. Opposing samples protect thin lines. High variance increases the contribution of an inverse-luminance average, limiting how much a bright outlier can light its neighbors.

The distance guide previously blended a measured hit directly toward 64 meters. Over roughness 0.36 to 0.46, a synthetic three-meter hit produced guide values from 3.4 to 53.2 meters. The indoor floor path now blends reciprocal distances, which better tracks parallax. On the same test, values ranged from 3.0 to 3.93 meters. This changes the guidance supplied to Ray Reconstruction. It leaves the geometry and actual ray lengths alone.

A software Direct3D 12 replay used captured wood-floor lighting, normals and roughness with uniform proxy depth, base color and reflectance. In the brightest test region, the mean absolute difference between each pixel and its four nearest neighbors fell from 0.0495 in the previous filter to 0.0189. Mean luminance there was 18.5% below the unfiltered input. The whole crop was 8.6% darker than the input. Check for lost detail and muted highlights. This spatial measurement includes texture detail and cannot measure motion stability or FPS.

For an independent test of the engine’s earlier reflection filter, set Cleaner reflections to Medium before starting the game. This increases its neighbor count on the half-resolution path while keeping the ray grid unchanged. The local test launcher uses that option. The source patch leaves your preset and the option’s default alone.

### Polished metal

For smooth reflective metal, set WRAITH_CHROME to 1 in the launch environment. This works outdoors too. It blends local color only when at least four neighbors agree on the material, orientation, depth and relative brightness. The center retains its luminance before FP16 rounding. Check small colored reflections and wheel edges during motion.

The active shader reuses the guide dispatch and writes a separate RGBA16F scene for reconstruction. It costs about 16.8 MiB at 2288 × 960 plus shader work. With neither correction active the renderer selects the original guide shader. The extra texture may stay allocated for reuse. No graphics preset is changed by these features.

## Validation and rollback

The two steady programs passed SDK validation and compute pipeline creation on an RTX 4070 Ti. The production guide shader passed software D3D12 tests of depth edges, dark coverage, highlight support, odd sizes and chrome. These checks do not establish an FPS gain or guarantee correct reflections in every scene. Compare a fixed camera and a moving camera at the same exposure. For performance, run without captures and compare real frame times separately from displayed FPS.

To revert, exit the game and restore the previous renderer, room plugin and three sidecar files. These are render-steady.pack, render-steady-entries.bin and render-corrected.pack. Remove only update files that had no predecessor. Return to your usual launcher and clear any of the four reflection overrides you added manually. Keep the original pack and index intact. Do not publish generated shaders, local captures, save data or SDK files.

