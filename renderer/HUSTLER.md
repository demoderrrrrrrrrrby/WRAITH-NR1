# WRAITH NR1 · HUSTLER changes

These source changes are dated 27 December 2026. They apply to **HUSTLER Native 18** by CoinTosser, mirrored as `coin_tossing/CoinTosser`. Use commit `01e4982f73dd791422cb117ccd7dd293b8d83fc0`. The upstream commit says its README was carried forward from an earlier version. The d137 reference in that file describes skodar’s earlier copy.

## What changes

- The Direct3D 12 renderer can hand the linear output of Ray Reconstruction and the motion and depth resources to a separate optional neural rendering module. The renderer tracks queue submission and keeps the reconstructed image if the optional pass declines. The settings menu exposes this pass and its work resolution, including 58%. This is a community integration. It does not establish official DLSS 5 support.
- The renderer batches resource transitions, narrows access descriptions, reuses eligible ray tracing geometry, and records separate GPU timing intervals. The helper shaders share neighboring depth samples, group triangle index reads, reuse the center pixel during sharpening and avoid HDR color work for transparent UI pixels.
- The texture cache checks record headers in place, prepares a single disk record on a miss and reports committed size without waiting for the disk writer. Existing record layouts are retained.
- The patch includes the associated Rust test changes. Some tests require optional fixtures or a separate GPU test setup. No binaries, model weights, game content, benchmark profiles or generated shader packs are included.

### December 27 update

- Ray distance reconstruction now checks the depth of the actual ray sample where available. The fallback rejects discontinuities instead of borrowing a ray across a silhouette.
- [Optional reflection inputs](reflections/README.md) use one additional FP16 target for the guide dispatch when active. Both shader variants must be compiled. The original dispatch stays available as a fallback.
- The FPS headline samples successful presentations over time, including generated pictures. The adjacent frame times still measure the engine.
- Developers can opt into local capture with the WRAITH_TRACE_DIR environment variable. Use a private directory and create an empty file named request inside it for one capture. This writes large FP16 scene, reconstruction input, reconstructed, neural, normal and specular buffers. Keep diagnostic data out of submissions.

### Optional asset workers

The file reader normally starts one worker per four available logical processors, with a minimum of two and a maximum of six. Set WRAITH_READ_WORKERS to 7 on systems with at least 21 logical processors, or 8 with at least 24, to test more parallel unpacking. Every other value preserves the default. Remove the override to go back. The startup log reports the selected count.

The workers sleep on the existing Windows completion port when there is no work. Read count, byte limits, priority lanes, renderer threads and simulation settings are unchanged. More workers can retain extra temporary buffers. Compare urgent read times and frame-time outliers on the same route before keeping an override. No FPS gain is assumed.

## Apply to an unmodified checkout

Use Windows x64, Git, the Rust MSVC toolchain, Visual C++ build tools and the Windows SDK with DXC. Rust 1.98.1 and SDK 10.0.26100.0 were used locally. Start in a clean checkout of the commit above and keep the patch in the parent directory. Preserve the patch bytes because upstream source files use different line endings. Use a fresh checkout with Git line-ending conversion disabled.

```powershell
$base = '01e4982f73dd791422cb117ccd7dd293b8d83fc0'
if ((git rev-parse HEAD) -ne $base) { throw 'Unexpected source revision' }
if (git status --porcelain) { throw 'Use a clean checkout' }
git -c core.autocrlf=false -c core.whitespace=cr-at-eol apply --index --check --whitespace=error ../hustler.patch
if ($LASTEXITCODE) { throw 'Patch check failed' }
git -c core.autocrlf=false -c core.whitespace=cr-at-eol apply --index --whitespace=error ../hustler.patch
if ($LASTEXITCODE) { throw 'Patch application failed' }
```

## Rebuild the helper shaders

The Rust renderer embeds the compiled helper shaders. Rebuild the 14 changed outputs before compiling Rust. From the repository root in PowerShell, put the SDK’s x64 `dxc.exe` on PATH and run the following commands. The HDR variants use the existing `grade.hlsl` and RenoDX includes from the base checkout.

```powershell
function Build-HelperShader {
    & dxc.exe @args
    if ($LASTEXITCODE) { throw "DXC failed for $args" }
}
Push-Location crates/hustler-pc/shaders
try {
    Build-HelperShader -T cs_6_0 -E guides -Fo guides.dxil guides.hlsl
    Build-HelperShader -T cs_6_0 -E guides -D WRAITH_ROOM=1 -Fo guides_room.dxil guides.hlsl
    Build-HelperShader -T cs_6_6 -E positions -Fo rays_positions.dxil rays.hlsl
    Build-HelperShader -T ps_6_6 -E texel -Qstrip_reflect -Fo screen_texel.dxil screen.hlsl
    Build-HelperShader -T ps_6_6 -E scaled -Qstrip_reflect -Fo screen_scaled.dxil screen.hlsl
    Build-HelperShader -T ps_6_6 -E pane -Qstrip_reflect -Fo screen_pane.dxil screen.hlsl
    Build-HelperShader -T ps_6_6 -E part -Qstrip_reflect -validator-version 1.8 -Fo screen_part.dxil screen.hlsl
    Build-HelperShader -T ps_6_6 -E texel -D MAPPER=0 -Qstrip_reflect -validator-version 1.8 -Fo screen_texel_graded.dxil screen.hlsl
    Build-HelperShader -T ps_6_6 -E texel -D MAPPER=1 -Qstrip_reflect -validator-version 1.8 -Fo screen_texel_renodrt.dxil screen.hlsl
    Build-HelperShader -T ps_6_6 -E texel -D MAPPER=2 -Qstrip_reflect -validator-version 1.8 -Fo screen_texel_psychov.dxil screen.hlsl
    Build-HelperShader -T ps_6_6 -E scaled -D MAPPER=0 -Qstrip_reflect -validator-version 1.8 -Fo screen_scaled_graded.dxil screen.hlsl
    Build-HelperShader -T ps_6_6 -E scaled -D MAPPER=1 -Qstrip_reflect -validator-version 1.8 -Fo screen_scaled_renodrt.dxil screen.hlsl
    Build-HelperShader -T ps_6_6 -E scaled -D MAPPER=2 -Qstrip_reflect -validator-version 1.8 -Fo screen_scaled_psychov.dxil screen.hlsl
    Build-HelperShader -T cs_6_0 -E sharpen -Fo sharpen.dxil sharpen.hlsl
} finally {
    Pop-Location
}
cargo build --locked --release -p hustler-game --lib
if ($LASTEXITCODE) { throw 'Renderer build failed' }
```

The library build produces the renderer DLL. Use the [daylight setup guide](DAYLIGHT.md) to package it with the plugin and the three reflection files for your existing host.

The optional C++ bridge is built separately. Without a compatible local bridge and model, leave neural rendering disabled. The quality mode of the upscaler and the resolution of the neural pass are separate settings. This source patch does not supply a playable installation.

## Checks

A clean Git index at the pinned revision accepted the patch with whitespace checks enabled. All 53 resulting source files matched the development tree after line-ending normalization except for two synthetic path strings in a cache unit test, which use relative names here. The 14 rebuilt helper shaders matched the development outputs byte for byte. These checks cover the patch and shader builds. Performance depends on the workload, driver and device.

## Credit and licensing

The HUSTLER base is GPL-3.0-or-later. It builds on [VODKA 0.7.0](https://github.com/skuza-oss/vodka) by skuza and contributors, and on larp. Preserve the upstream source notices and license. The integrated [TrueKeys](https://github.com/FiveNine/truekeys) 0.6.2 by FiveNine is GPL-3.0-only. Its integration notice specifies GPL-3.0-only for the combined program. See `third-party/truekeys/HUSTLER.md` and the notices beside it.

The HDR path credits Scarlett, sov87’s hdr-larp and [RenoDX](https://github.com/clshortfuse/renodx) by Carlos Lopez Jr. Retain the existing RenoDX MIT notice. The separate C++ work builds on [GITC Uplift 2.1.0](https://github.com/ghostinthecamera/GITC-Uplift/releases/tag/v2.1.0) by Hussain Abdullah. Its MIT license and third-party notices remain applicable.
