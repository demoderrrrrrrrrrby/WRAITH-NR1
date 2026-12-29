# Frame times

For the 1.0 beta, see the [stationary garage samples](evidence/garage/README.md) and [4K walking rehearsal](evidence/downtown/README.md). They include the recorded intervals, checksums and Python verification tools.

## Earlier WRAITH NR1 road test

These driving measurements predate the stock release. The higher settings shown here belong to that earlier profile.

The question was whether HDR decode work could be reduced while keeping the graphics settings fixed. We retained the shared-tile decoder. The whole-run difference was small enough that another set of drives could change the ordering.

## What we learned from earlier builds

One early VIctory opening-route sample lasted 98 seconds at DLSS Performance with frame generation off. It averaged 28.28 FPS, but 124 of 2,771 intervals between presentations exceeded 50 ms. Two exceeded 100 ms. Foxhound’s periodic averages could not tell us how long individual frames took. Later LMB testing paired the raised graphics profile with frame-by-frame checks after we saw pauses that lasted several seconds.

These builds ran different routes and used different counters. The VIctory numbers describe the original problem. Only the later tests below compare builds on the same route using the renderer’s own frame timings.

## From the Uplift add-on to Direct NR1

We drove five times per build with the same save, graphics settings, initial pipeline cache and community FP16 model. Both builds used 3440 × 1440 HDR output, DLSS Quality, Ray Reconstruction and 2× frame generation. The ramp comparison covers the same stretch above 100 mph. We applied the same throttle input in a test car with an engine multiplier and damage protection. Traffic and collisions varied.

| Segment | Build | Real frames | Seconds | Real FPS | p99 | Worst | Over 50 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| All driving | Uplift v5.1 | 1,284 | 44.00 | 29.18 | 37.69 ms | 49.625 ms | 0 |
| All driving | First Direct NR1 | 1,654 | 54.74 | 30.22 | 37.31 ms | 56.594 ms | 2 |
| Shared ramp above 100 mph | Uplift v5.1 | 118 | 3.98 | 29.67 | 35.73 ms | 36.36 ms | 0 |
| Shared ramp above 100 mph | First Direct NR1 | 91 | 2.94 | 31.00 | 33.88 ms | 33.88 ms | 0 |

Across the five drives, Direct NR1 averaged **3.6% more rendered frames per second**. It also had two frames over 50 ms at lower speeds. The ramp result is encouraging but covers only a few seconds per build. Three additional Direct NR1 drives brought that build’s average down to 30.08 FPS. We used that larger sample for the next comparison.

## Oink City · eight drives per build

An RTX 4070 Ti rendered at 2288 × 960 with DLSS Quality and Ray Reconstruction, outputting 3440 × 1440 HDR. The local FP16 neural pass ran at 1996 × 836. Both configurations used 2× frame generation. Each recorded frame interval covers a real rendered frame. The public bridge requires a separate provider to run the optional pass.

| Unprofiled sample | Real FPS driving | Intervals >50 ms / >100 ms | Time above 100 mph | Real FPS above 100 mph | p99 above 100 mph |
| --- | ---: | ---: | ---: | ---: | ---: |
| Previous NR1 | 30.08 | 2 / 0 | 10.03 s | 30.40 | 36.21 ms |
| WRAITH NR1 | 30.44 | 0 / 0 | 7.16 s | 30.89 | 35.97 ms |

The WRAITH sample covered 2,114 real frames in 69.46 seconds. Median frame time was 32.82 ms, p95 was 35.43 ms and p99 was 36.48 ms. The slowest frame took 46.03 ms. Speed peaked at 135.5 mph. Only 221 frames qualified above 100 mph, with a maximum of 36.53 ms. Traffic, collisions and GPU clocks varied between sessions. The short high-speed windows limit the comparison.

Separate complete counter windows covered 35.13 seconds. The renderer submitted 1,068 real frames plus 1,068 generated frames, about 60.8 combined frames per second. This measures submission rate. It does not measure display delivery or input latency.

## Image quality and GPU timings

The local profile used RenoDRT HDR10, 125% draw scale, High lighting and shadows, Ultra hair simulation and hair GPU budget, Ultra water and Ultra reflections. Global illumination and volumetric lighting stayed at Medium. The optional neural pass ran at 58% of output dimensions, independently of DLSS Quality.

The final HDR decoder shares samples within an 8 × 8 tile. It preserves the existing nine filter taps and their order. Two runs of 23 image comparisons passed, including checks for alpha and partial tiles. The isolated decoder saved 0.015–0.016 ms at the median at 3440 × 1440. That small saving alone cannot explain the difference between the two driving averages.

An instrumented trial across 1,200 frames averaged a 32.97 ms graphics queue span. Ray Reconstruction accounted for 4.79 ms, the neural pass 5.19 ms, guide and frame-generation inputs 0.22 ms, other graphics work 21.94 ms and queue gaps 0.82 ms. The components are rounded independently. CPU recording averaged 8.83 ms and could overlap with GPU execution.

That trial included experimental shader changes excluded from the selected build. These timings locate expensive passes. They cannot isolate the decoder's savings. A 60 real FPS target allows 16.67 ms per frame.

## Repeat the test

1. Record the source revisions, driver, hardware, HDR state, resolution at each stage, provider status, frame generation and graphics settings.
2. Warm the route once. Alternate reference and candidate runs on the same route. Separate cold-cache runs and instrumented runs.
3. Measure consecutive rendered-frame intervals before presentation interpolation. Use a synchronized speed sample for each interval. Report all driving intervals and the subset above 100 mph separately.
4. Use the [frame-time tool](tools/TIMING.md) to calculate duration-weighted FPS, p99 and stall counts. Record skipped or missing samples and the capture length. Distinguish generated frames from real frames in any separate presentation counters.

These are local measurements. A [PortWatch](PORTWATCH.md) run requires different settings.
