# Downtown at 4K output

The RTX 4070 Ti rendered **38.46 FPS** on a scripted walk with a **30.09 FPS 1% low**. This is a local rehearsal using the [PortWatch Lab display settings](https://portwatch-vi.xyz/lab/). It has no official score.

| Measure | Result |
|---|---:|
| Timed gameplay | 320.913 s |
| Real frames | 12,343 |
| Generated frames | 0 |
| Mean FPS | 38.46 |
| 1% low | 30.09 FPS |
| Median frame | 26.264 ms |
| 95th percentile | 29.897 ms |
| 99th percentile | 31.875 ms |
| Slowest frame | 45.291 ms |
| Frames over 50 ms | 0 |
| Frames over 100 ms | 0 |
| Lowest and highest five-second averages | 33.93 to 54.16 FPS |

## What ran

The Windows host used the Series X preset, 100% draw scale, crowd and traffic, ray tracing, FSR Quality from 2560 × 1440 to 3840 × 2160, and the 4K image scaled to fit an ultrawide display. The GPU driver was 621.47. The test used a warm cache and a separate save. Frame generation, neural rendering, Ray Reconstruction, mods and the trainer were off. With no room plugin, the garage material pass had no daylight signal. The test used the same renderer module and corrected shader pack as the garage run.

Controller playback began after loading. The timed request started about 186 seconds after launch and ran for 325 seconds. Only complete counter intervals within that window are included. All 64 intervals matched their frame counts. The route was scripted. Traffic and camera direction vary. Driver-level effects were not independently certified. Never submit these files as a Lab capture.

## Verify locally

Run `python check.py` in this directory with Python 3.9 or later. The [checker](check.py) verifies the digest of [frames.csv](frames.csv), frame sequence, cumulative counts and zero generated frames. Time is relative to the first in-window counter. The last window end time divided by one million is the duration in seconds. Average FPS uses the cumulative rendered count divided by that duration. The 1% low is the reciprocal of the mean interval among the slowest floor(N/100) frames. Timing data alone cannot authenticate the game or independently establish image quality.

Renderer module SHA-256
`3112f412ee578f845ab4c4945aed1f66ea272944cc7b618adbb2be0172fe40fc`

The recorded module and the clean rebuild have different file hashes. The rebuild regenerated all 18 helpers from source. All three FSR shaders and both corrected pack files match the test build byte for byte. One of the other helpers, the default Ray Reconstruction guide, differs. Ray Reconstruction was off in both recorded runs. These measurements describe the recorded module.
