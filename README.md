<p align="center"><img src="brand/WRAITH.png" width="164" height="164" alt="Blood-red W on black"></p>
<h1 align="center">WRAITH NR1</h1>
<p align="center"><strong>Oink City &nbsp; / &nbsp; Direct3D 12 &nbsp; / &nbsp; Windows x64</strong></p>
<p align="center"><a href="renderer/HUSTLER.md">Renderer</a> &nbsp; · &nbsp; <a href="bridge/UPLIFT.md">Neural pass</a> &nbsp; · &nbsp; <a href="overlay/PANEL.md">Overlay</a> &nbsp; · &nbsp; <a href="BENCHMARKS.md">Frame times</a> &nbsp; · &nbsp; <a href="CONTRIBUTING.md">Contribute</a></p>

WRAITH NR1 is a set of source patches for **[HUSTLER Native 18](https://git.gtahub.st/coin_tossing/CoinTosser) by CoinTosser**. The optional neural pass builds on **[GITC Uplift 2.1.0](https://github.com/ghostinthecamera/GITC-Uplift/tree/82db9512097c50057676f134e1bbc45a002764ca) by Hussain Abdullah**. This repository tracks the changes independently so reviewers can compare them against each upstream revision.

The renderer batches resource barriers and reuses ray tracing geometry. After reconstruction, it can pass a linear HDR image and motion vectors directly to a D3D12 module. On supported surfaces the decoder writes the result back in place, saving a full image copy. The original copy path remains available for other formats.

**Source only.** The public bridge needs a compatible inference provider. It skips the pass without one. The game, shader packs, models, SDKs, saves, executable releases and private configuration are excluded. Start with neural rendering off.

## Build or review one component

| Component | Starting point | What to check |
| --- | --- | --- |
| [Rust renderer and HLSL](renderer/HUSTLER.md) | Native 18 at [`01e4982`](https://git.gtahub.st/coin_tossing/CoinTosser/commit/01e4982f73dd791422cb117ccd7dd293b8d83fc0) | Apply the [patch](renderer/hustler.patch) to a clean checkout and regenerate 13 helper shaders before the Rust build. Access to the mirror may vary. |
| [C++20 bridge and HLSL](bridge/UPLIFT.md) | Uplift at [`82db951`](https://github.com/ghostinthecamera/GITC-Uplift/commit/82db9512097c50057676f134e1bbc45a002764ca) | Apply the [patch](bridge/uplift.patch), build the adapter and check its seven exports. Integration requires a host. |
| [Hardware overlay](overlay/PANEL.md) | Windows SDK and MSVC | Build the standalone companion. Run `--preview` to check the layout without launching the game. |
| [Frame-time tool](tools/TIMING.md) | Python 3 standard library | Test with `python -B -m unittest discover -s tools -v` at the repository root. |

## In the game

<img src="brand/panel.png" width="325" alt="WRAITH NR1 hardware overlay with example GPU, CPU, VRAM and RAM readings">

The preview uses **simulated readings**. The click-through panel shows utilization, temperature, power and memory alongside the game's own frame counters. **Ctrl+Alt+U** toggles the panel while the game has focus. [Windows icon](brand/WRAITH.ico) · [Full-resolution mark](brand/WRAITH.png)

## Testing

A local eight-drive sample recorded **30.44 rendered FPS** with no intervals over 50 ms in 2,114 measured frames. This used an RTX 4070 Ti, ultrawide HDR and an external inference provider. Generated frames are counted separately. See [test conditions and limitations](BENCHMARKS.md) before comparing results. [PortWatch nomination notes](PORTWATCH.md) cover the separate community test.

## Credits and licenses

CoinTosser created HUSTLER. The linked repository is a mirror maintained by coin_tossing. HUSTLER builds on [VODKA](https://github.com/skuza-oss/vodka) by skuza and contributors, and on larp. Additional credits go to [FiveNine](https://github.com/FiveNine/truekeys) for TrueKeys, Scarlett and sov87 for HDR work, and [Carlos Lopez Jr.](https://github.com/clshortfuse/renodx) for RenoDX. Hussain Abdullah (ghostinthecamera) created GITC Uplift. WRAITH is an independent project.

The [GNU GPL v3](LICENSE) covers WRAITH's renderer changes, panel and timing tools. HUSTLER uses GPL-3.0-or-later. The combined build with TrueKeys is GPL-3.0-only. The Uplift changes and adapter in `bridge/` use the [MIT license](LICENSES/Uplift-MIT.txt). Retain the [upstream notices](LICENSES/Uplift-notices.md) and the licenses in each base checkout.
