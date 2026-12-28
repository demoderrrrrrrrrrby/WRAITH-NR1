<p align="center"><img src="brand/WRAITH.png" width="164" height="164" alt="Blood-red W on black"></p>
<h1 align="center">WRAITH NR1</h1>
<p align="center"><strong>Oink City &nbsp; / &nbsp; Direct3D 12 &nbsp; / &nbsp; Windows x64</strong></p>
<p align="center"><a href="renderer/DAYLIGHT.md">Build and run</a> &nbsp; · &nbsp; <a href="renderer/HUSTLER.md">Renderer</a> &nbsp; · &nbsp; <a href="bridge/UPLIFT.md">Neural pass</a> &nbsp; · &nbsp; <a href="overlay/PANEL.md">Overlay</a> &nbsp; · &nbsp; <a href="BENCHMARKS.md">Frame times</a> &nbsp; · &nbsp; <a href="CONTRIBUTING.md">Contribute</a></p>

**We run higher graphics settings than our early VIctory profile.** Our local setup moved from DLSS Performance to **DLSS Quality**. We run **125% draw scale**, **High lighting and shadows**, and **Ultra hair, water and reflections** at 3440 × 1440 HDR10. The [full settings table](#what-changed-on-the-road) lists the values to use when testing. The source patch leaves your own settings intact.

**WRAITH NR1 is built for fast drives through Oink City.** At 135 mph, a car covers nearly ten feet in 50 milliseconds. That’s why we track how long the slowest frames take. Across eight city drives on an RTX 4070 Ti, WRAITH averaged **30.44 real FPS** and kept **all 2,114 measured driving frames under 50 ms**. The slowest took 46.03 ms.

WRAITH builds on **[HUSTLER Native 18](https://git.gtahub.st/coin_tossing/CoinTosser) by CoinTosser** and **[GITC Uplift 2.1.0](https://github.com/ghostinthecamera/GITC-Uplift/tree/82db9512097c50057676f134e1bbc45a002764ca) by Hussain Abdullah**. This independent project publishes the changes as source patches.

## Daylight reflection update

[**Build, check and launch the update**](renderer/DAYLIGHT.md) with an existing Native 18 installation. The player who reported the indoor glare confirmed the fix on their system. Five lighting shaders now limit excessive sky reflections indoors during the day. The clock and camera signals leave that extra correction off at midnight and outdoors. The floor and glass shaders remain available independently.

## Reflection and FPS update

The compact and expanded overlays now count frames presented by the game **including generated frames**. The millisecond readouts still track engine work. The [reflection test build](renderer/reflections/README.md) adds a longer sampling sequence for floors, more stable glass history, and selective corrections for indoor highlights and polished metal before Ray Reconstruction. Each change can be tested separately.

The driving numbers on this page predate this update. [PortWatch test profile and nomination details](PORTWATCH.md).

## What changed on the road

Our early **VIctory** setup targeted 30 FPS with DLSS Performance. In one 98-second stretch, 124 of 2,771 presentation intervals took longer than 50 ms. **Foxhound** exposed another problem in our setup when parts of character faces failed to render. The early runs used different routes and counters, so we use the later matched drives to compare speed.

With **LARP Neo and LMB**, we moved from DLSS Performance to Quality, raised hair and water quality to Ultra and increased the draw scale. We kept those settings for WRAITH’s city test at **3440 × 1440 HDR10** with Ray Reconstruction and 2× frame generation.

| Detail | Local road-test settings |
| --- | --- |
| Distant scenery | 125% draw scale |
| Lighting and shadows | High lighting, directional shadows and local shadows |
| Hair | Ultra simulation and GPU memory budget |
| Water and reflections | Ultra reflections, water lighting, simulation, surface waves and tessellation |

## How the renderer cuts work per frame

**HUSTLER with Uplift v5.1** ran the optional neural pass through a ReShade add-on. **Direct NR1** hands the reconstructed HDR image and motion vectors to the pass on the same Direct3D 12 command list. That removes the add-on handoff and the work of restoring its tracked state.

As new streets come into view, the renderer batches resource transitions and reuses eligible ray tracing geometry. On a texture cache miss, it prepares one record for the disk writer. Reading the cache size no longer waits for that writer.

**WRAITH NR1** refines that direct path. Neighboring pixels share HDR samples in 8 × 8 tiles, keeping the same nine filter taps with fewer repeated reads. It retains v5.1’s in-place write on compatible textures, saving a full-image copy.

Across five drives per build, the switch from v5.1 to Direct NR1 raised the measured average from **29.18 to 30.22 real FPS**. On a short stretch of the same ramp above 100 mph, the 99th-percentile frame time fell from **35.73 to 33.88 ms**. [See the matched runs and the separate eight-drive WRAITH test](BENCHMARKS.md).

**Source only.** The public bridge needs a compatible inference provider. It skips the pass without one. The game, shader packs, models, SDKs, saves, executable releases and private configuration are excluded. Start with neural rendering off.

## Build or review one component

| Component | Starting point | What to check |
| --- | --- | --- |
| [Rust renderer and HLSL](renderer/HUSTLER.md) | Native 18 at [`01e4982`](https://git.gtahub.st/coin_tossing/CoinTosser/commit/01e4982f73dd791422cb117ccd7dd293b8d83fc0) | Apply the [patch](renderer/hustler.patch) to a clean checkout and regenerate 14 helper shaders before the Rust build. Access to the mirror may vary. |
| [C++20 bridge and HLSL](bridge/UPLIFT.md) | Uplift at [`82db951`](https://github.com/ghostinthecamera/GITC-Uplift/commit/82db9512097c50057676f134e1bbc45a002764ca) | Apply the [patch](bridge/uplift.patch), build the adapter and check its seven exports. Integration requires a host. |
| [Hardware overlay](overlay/PANEL.md) | Windows SDK and MSVC | Build the standalone companion. Run `--preview` to check the layout without launching the game. |
| [Frame-time tool](tools/TIMING.md) | Python 3 standard library | Test with `python -B -m unittest discover -s tools -v` at the repository root. |

## In the game

<img src="brand/panel.png" width="325" alt="WRAITH NR1 hardware overlay with example GPU, CPU, VRAM and RAM readings">

The preview uses **simulated readings**. The click-through panel shows utilization, temperature, power and memory alongside the game's own frame counters. **Ctrl+Alt+U** toggles the panel while the game has focus. [Windows icon](brand/WRAITH.ico) · [Full-resolution mark](brand/WRAITH.png)

## Testing

Our test car reached **135.5 mph**. Above 100 mph, WRAITH averaged **30.89 real FPS** across 221 frames. Separate counters recorded **60.8 FPS including generated frames** during driving. The graphics settings and external inference provider belong to our local test setup. [Test conditions](BENCHMARKS.md) · [PortWatch nomination notes](PORTWATCH.md)

## Credits and licenses

CoinTosser created HUSTLER. The linked repository is a mirror maintained by coin_tossing. HUSTLER builds on [VODKA](https://github.com/skuza-oss/vodka) by skuza and contributors, and on larp. Additional credits go to [FiveNine](https://github.com/FiveNine/truekeys) for TrueKeys, Scarlett and sov87 for HDR work, and [Carlos Lopez Jr.](https://github.com/clshortfuse/renodx) for RenoDX. Hussain Abdullah (ghostinthecamera) created GITC Uplift. WRAITH is an independent project.

The [GNU GPL v3](LICENSE) covers WRAITH's renderer changes, panel and timing tools. HUSTLER uses GPL-3.0-or-later. The combined build with TrueKeys is GPL-3.0-only. The Uplift changes and adapter in `bridge/` use the [MIT license](LICENSES/Uplift-MIT.txt). Retain the [upstream notices](LICENSES/Uplift-notices.md) and the licenses in each base checkout.
