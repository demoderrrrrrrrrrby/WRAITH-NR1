# WRAITH NR1 reflection tests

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

## Input to Ray Reconstruction

The [room plugin](room/README.md) sends a filtered camera signal to WraithRoomWeight. Build it separately and put WraithRoom.asi in the test profile’s existing ViceHook mods directory. No SDK is included. Without a fresh signal the indoor correction is off.

The indoor path bounds isolated highlights using directional support from neighboring samples. A second check looks for repeated dark coverage gaps surrounded by a level horizontal surface. It requires matching depth, agreement between the four nearest pixels and valid samples across the wider neighborhood. Thin or patterned detail can resemble a gap. Inspect lettering, grout lines, glass edges and moving characters.

On glossy horizontal surfaces the indoor path now samples both pixel parities in a 3 × 3 neighborhood. The previous dark-gap repair targeted rougher surfaces and missed the grain on shiny tiles. The new path estimates local variation after accounting for a linear brightness gradient. It checks depth, normal, base color and roughness, and protects lines with support on opposite sides. A separate limit keeps isolated HDR points from bleeding into adjacent pixels. The correction runs in linear color before Ray Reconstruction and the output tone mapper.

In two shop regions a software replay reduced the mean absolute difference between each pixel and its four immediate neighbors by about 77–78%. Mean luminance changed by less than 0.5%. The test used captured scene colors and roughness with uniform proxy depth, base color, specular response and floor orientation. It measures spatial variation, which includes real detail. It cannot establish how the image looks in motion. Check grout, reflections, fine lettering and edges during a camera pan.

For smooth reflective metal, set WRAITH_CHROME to 1 in the launch environment. This works outdoors too. It blends local color only when at least four neighbors agree on the material, orientation, depth and relative brightness. The center retains its luminance before FP16 rounding. Check small colored reflections and wheel edges during motion.

The active shader reuses the guide dispatch and writes a separate RGBA16F scene for reconstruction. It costs about 16.8 MiB at 2288 × 960 plus shader work. With neither correction active the renderer selects the original guide shader. The extra texture may stay allocated for reuse. No graphics preset is changed by these features.

## Validation and rollback

The two steady programs passed SDK validation and compute pipeline creation on an RTX 4070 Ti. The production guide shader passed software D3D12 tests of depth edges, dark coverage, highlight support, odd sizes and chrome. These checks do not establish an FPS gain or guarantee correct reflections in every scene. Compare a fixed camera and a moving camera at the same exposure. For performance, run without captures and compare real frame times separately from displayed FPS.

To revert, exit the game, remove the test plugin and the two generated sidecars from the test installation, clear the two environment overrides and restore the previous renderer. Keep the original pack and index intact. Do not publish generated shaders, local captures, save data or SDK files.

