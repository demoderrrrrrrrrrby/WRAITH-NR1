# WRAITH NR1 1.0 Beta 1

**Oink City · Windows x64 · Direct3D 12 · Source release**

The daylight update keeps colored paint from washing out under cover and makes noon-to-midnight lighting comparisons repeatable. In the garage test, the hood, fender, wall and floor all returned to within one 8-bit level per channel of their first noon reading. The shader limits excess reflected skylight on colored surfaces. Day and night retain different lighting.

[Build the renderer](renderer/HUSTLER.md) · [Install and run](renderer/DAYLIGHT.md) · [Reflection changes](renderer/reflections/README.md) · [PortWatch](PORTWATCH.md) · [Contribute](CONTRIBUTING.md)

## What reached 70 FPS

![Real FPS across the full 4K walk and the two ultrawide garage views](evidence/results.svg)

| RTX 4070 Ti test | Output | Rendered FPS | Repeat |
|---|---|---:|---:|
| [Garage, close noon view](evidence/garage/README.md) | 3440 × 1440 | 70.33 | 69.80 |
| [Garage, wide noon view](evidence/garage/README.md) | 3440 × 1440 | 66.84 | 66.44 |
| [Downtown walk, 320.9 seconds](evidence/downtown/README.md) | 3840 × 2160 | 38.46 | One run |

All three used FSR Quality with zero generated frames. The garage used the Series S preset and a stationary camera with a trainer. The 4K walk used the Series X preset, ray tracing and no mods. Its 1% low was **30.09 FPS**. The short garage sample reached 70 FPS. The 4K run did not sustain it. These are local measurements. PortWatch has not scored this run.

The [garage CSV](evidence/garage/frames.csv) covers all 4,699 measured frames across eight views and switches. The [downtown CSV](evidence/downtown/frames.csv) contains every timed render interval. Verify them offline from the repository root.

~~~sh
python evidence/garage/check.py
python evidence/downtown/check.py
python -B -m unittest discover -s tools -v
~~~

## Build scope

This is an independent source patch for [CoinTosser's HUSTLER Native 18](https://git.gtahub.st/coin_tossing/CoinTosser) at `01e4982f73dd791422cb117ccd7dd293b8d83fc0`. Use a clean checkout. The patch includes earlier WRAITH changes. Build all 18 helper shaders and the matching plugin and shader pairs using your own local inputs. The launcher uses stock draw, crowd and traffic scales. Choose `--fsr` for the tested FSR lighting path. Without it the launcher selects DLSS Quality and Ray Reconstruction on supported hardware.

The optional [Uplift bridge](bridge/UPLIFT.md) and [hardware overlay](overlay/PANEL.md) remain separate. This release omits the game, input shaders, executables, third-party SDKs, models, saves, trainers and personal profiles. The earlier [high-detail driving tests](BENCHMARKS.md) used different settings and software.

## Credits and licenses

CoinTosser created HUSTLER. The linked repository is a mirror maintained by coin_tossing. HUSTLER builds on [VODKA](https://github.com/skuza-oss/vodka) by skuza and contributors, and on larp. Additional credits go to [FiveNine](https://github.com/FiveNine/truekeys) for TrueKeys, Scarlett and sov87 for HDR work, and [Carlos Lopez Jr.](https://github.com/clshortfuse/renodx) for RenoDX. Hussain Abdullah (ghostinthecamera) created GITC Uplift. WRAITH is an independent project.

The [GNU GPL v3](LICENSE) covers WRAITH's renderer changes, panel and timing tools. HUSTLER uses GPL-3.0-or-later. The combined build with TrueKeys is GPL-3.0-only. The Uplift changes and adapter in `bridge/` use the [MIT license](LICENSES/Uplift-MIT.txt). Retain the [upstream notices](LICENSES/Uplift-notices.md) and the licenses in each base checkout.
