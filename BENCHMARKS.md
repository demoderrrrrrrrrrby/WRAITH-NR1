# WRAITH NR1 road test

The question was whether HDR decode work could be reduced while keeping the graphics settings fixed. We retained the shared-tile decoder. The whole-run difference was small enough that another set of drives could change the ordering.

## Oink City · eight drives per build

An RTX 4070 Ti rendered at 2288 × 960 with DLSS Quality and Ray Reconstruction, outputting 3440 × 1440 HDR. The local FP16 neural pass ran at 1996 × 836. Both configurations used 2× frame generation. Each recorded frame interval covers a real rendered frame. The public bridge requires a separate provider to run the optional pass.

| Unprofiled sample | Real FPS driving | Intervals >50 ms / >100 ms | Time above 100 mph | Real FPS above 100 mph | p99 above 100 mph |
| --- | ---: | ---: | ---: | ---: | ---: |
| Previous NR1 | 30.08 | 2 / 0 | 10.03 s | 30.40 | 36.21 ms |
| WRAITH NR1 | 30.44 | 0 / 0 | 7.16 s | 30.89 | 35.97 ms |

The WRAITH sample covered 2,114 real frames in 69.46 seconds. The slowest frame took 46.03 ms. Speed peaked at 135.5 mph. Only 221 frames qualified above 100 mph, with a maximum of 36.53 ms. Traffic, collisions and GPU clocks varied between sessions. The short high-speed windows limit the comparison.

Separate complete counter windows covered 35.13 seconds. The renderer submitted 1,068 real frames plus 1,068 generated frames, about 60.8 combined frames per second. This measures submission rate. It does not measure display delivery or input latency.

## GPU timings

An instrumented trial across 1,200 frames averaged a 32.97 ms graphics queue span. Ray Reconstruction accounted for 4.79 ms, the neural pass 5.19 ms, guide and frame-generation inputs 0.22 ms, other graphics work 21.94 ms and queue gaps 0.82 ms. The components are rounded independently. CPU recording averaged 8.83 ms and could overlap with GPU execution.

That trial included experimental shader changes excluded from the selected build. These timings locate expensive passes. They cannot isolate the decoder's savings. A 60 real FPS target allows 16.67 ms per frame.

## Repeat the test

1. Record the source revisions, driver, hardware, HDR state, resolution at each stage, provider status, frame generation and graphics settings.
2. Warm the route once. Alternate reference and candidate runs on the same route. Separate cold-cache runs and instrumented runs.
3. Measure consecutive rendered-frame intervals before presentation interpolation. Use a synchronized speed sample for each interval. Report all driving intervals and the subset above 100 mph separately.
4. Use the [frame-time tool](tools/TIMING.md) to calculate duration-weighted FPS, p99 and stall counts. Record skipped or missing samples and the capture length. Distinguish generated frames from real frames in any separate presentation counters.

These are local measurements. A [PortWatch](PORTWATCH.md) run requires different settings.
