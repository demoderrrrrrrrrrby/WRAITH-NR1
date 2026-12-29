# WRAITH NR1 renderer for HUSTLER Native 18

This source patch targets CoinTosser's HUSTLER Native 18 at commit `01e4982f73dd791422cb117ccd7dd293b8d83fc0`. It includes the earlier renderer changes. Apply it once to a new checkout. Keep the original host, saves and shader inputs separate. The patch uses mixed line endings from upstream, so preserve the file bytes.

## Build from source

Use a Windows x64 developer shell with Git, Visual C++ build tools, the Rust MSVC toolchain and the Windows SDK x64 DXC compiler. The development reference used Rust 1.98.1 and SDK 10.0.26100.0. Keep the upstream third-party headers and the RenoDX includes. The examples assume the WRAITH repository and an unmodified checkout named `Native18` sit alongside one another. Start at the root of the WRAITH repository in PowerShell.

```powershell
$renderer = (Resolve-Path -LiteralPath '.\renderer').ProviderPath
$base = '01e4982f73dd791422cb117ccd7dd293b8d83fc0'
$patch = Join-Path $renderer 'hustler.patch'
$build = Join-Path $renderer 'Build-HelperShaders.ps1'
Push-Location -LiteralPath '..\Native18' -ErrorAction Stop
try {
    $revision = git rev-parse HEAD
    if ($LASTEXITCODE -or $revision -ne $base) { throw 'Unexpected source revision' }
    $changes = git status --porcelain
    if ($LASTEXITCODE -or $changes) { throw 'Use a clean checkout with automatic line-ending conversion off' }
    git -c core.autocrlf=false -c core.whitespace=cr-at-eol apply --index --check --whitespace=error $patch
    if ($LASTEXITCODE) { throw 'Patch check failed' }
    git -c core.autocrlf=false -c core.whitespace=cr-at-eol apply --index --whitespace=error $patch
    if ($LASTEXITCODE) { throw 'Patch application failed' }
    & $build -SourceRoot .
    cargo build --locked --release -p hustler-game --lib
    if ($LASTEXITCODE) { throw 'Renderer build failed' }
} finally {
    Pop-Location
}
```

The helper script rebuilds all 18 outputs in a fresh scratch directory under `target` before copying them into the checkout. It checks the DXIL container headers and verifies the copied files. Supply `-Dxc` with the path to an x64 SDK compiler if needed. Add `-CheckReference` to require exact SHA-256 matches to the development shader files. Different compiler versions can produce different bytes. If the script stops, inspect the failed helper in the scratch directory and address the error before continuing.

The Rust build embeds the helpers in `target\release\hustler_game.dll`. Rebuild the helpers and the library after editing any shader or include. The guide shader compiles three ways.

| Output | Defines | Purpose |
| --- | --- | --- |
| guides.dxil | none | Standard reconstruction inputs |
| guides_room.dxil | WRAITH_ROOM=1 | General material correction for sheltered and outdoor views |
| guides_exterior.dxil | WRAITH_ROOM=1 and WRAITH_FULL_EXTERIOR=1 | Specialized dispatch for an exact full-rate exterior configuration |

The compiler must be able to find `spark.hlsli`, `pane.hlsli`, `undercover.hlsli` and `iris.hlsli` next to `guides.hlsl`. The general shader also handles half-rate reflections. The optional exterior specialization needs its own file at compile time even when the selected runtime profile never uses it.

## FSR material path

The three additional compute shaders are `fsr_material.dxil` for the previous response, `fsr_sun.dxil` for normal playback and `fsr_sun_trace.dxil` for diagnostics. Only one response runs on a frame. The same direct command list carries the corrected scene into FSR. The lighting pass checks the room and daylight signals before changing color. Missing or stale signals can leave it inactive.

In a controlled local camera script, `material previous` and `material current` switch between the compiled programs. A comparison that requests weather now retains it across autosave cleanup. Completion, cancellation or camera handoff releases that protection. Normal play keeps dynamic weather. The launcher sets `WRAITH_FSR_MATERIAL=1` only in its FSR profile.

## What the renderer changes

The CPU recorder batches independent resource transitions, tracks read ranges and associates surface guides with the active view. The frame path uses a shared depth neighborhood for half-resolution rays and can preserve long full-resolution hits. Covered daylight corrections adjust the scene before DLSS Ray Reconstruction. This step uses the active camera's shelter and daylight signals, a material estimate and the visible depth buffer. Occluded objects and transparent surfaces remain ambiguous. A roof above the camera can also affect a sunlit vehicle visible through the exit.

The room plugin supplies lighting weights. The corrected and steady reflection packs are separate files, each with a matching index. Build them from the matching inputs before testing the complete lighting changes. Retain the host's normal working directory. Loading a different plugin version, missing daylight data or stale samples can disable the shelter correction. The optional neural pass runs later and can stay disabled.

For a local reduced-overhead profile, keep DLSS and Ray Reconstruction enabled for the guide shader. Use `WRAITH_SHADING=127`, `WRAITH_CHROME=2`, `WRAITH_TILE=1`, `WRAITH_SHELTER=1`, `LARP_PC_RENDER_CORRECTED=1` and `LARP_STEADY_REFLECTIONS=1` at launch. Set `WRAITH_PARALLAX=0` for this profile. Leave `LARP_CLEAN_REFLECTIONS=off` and `WRAITH_ROAD_TRAFFIC=0` to avoid extra rays and traffic. Keep the title's default graphics quality values for comparisons. This configuration includes a plugin and custom shaders. Benchmark rules may require a separate unmodified profile.

The general guide pass reads the shading mode once per process. The previous opt-in diagnostic API is unchanged. Leave `WRAITH_TRACE_DIR` unset outside controlled local diagnostics. Never submit personal captures, user configuration or save data. The optional C++ bridge and model files are separate dependencies for the neural pass. This patch provides no model, host, shader pack or game content.

## Validation

The source patch was checked in a fresh Git index against the pinned commit, including whitespace and a second readback. Verify helper compilation, the Rust library, the reflection pack pair and the plugin in a separate test installation. Compare the same garage entry and exit at noon and midnight, paying attention to paint, rough pavement, eyes and chrome. Capture real frames and generated presentations separately. No score or performance gain is implied by a successful patch check.

## Credit and licensing

The HUSTLER base is GPL-3.0-or-later. It builds on [VODKA 0.7.0](https://github.com/skuza-oss/vodka) by skuza and contributors, and on larp. Preserve the upstream source notices and license. The integrated [TrueKeys](https://github.com/FiveNine/truekeys) 0.6.2 by FiveNine is GPL-3.0-only. Its integration notice specifies GPL-3.0-only for the combined program. See `third-party/truekeys/HUSTLER.md` and the notices beside it.

The HDR path credits Scarlett, sov87’s hdr-larp and [RenoDX](https://github.com/clshortfuse/renodx) by Carlos Lopez Jr. Retain the existing RenoDX MIT notice. The separate C++ work builds on [GITC Uplift 2.1.0](https://github.com/ghostinthecamera/GITC-Uplift/releases/tag/v2.1.0) by Hussain Abdullah. Its MIT license and third-party notices remain applicable.

The resource transition scan credits the [bounded scan idea from Ibn_razzi](https://codefloe.com/ClemEsBot1/vodka-continued/commit/41e4719de645dbff47fc7fcc3152a6e5f784276b). Keep the notices in the source patch when redistributing it.
