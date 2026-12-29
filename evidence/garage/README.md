# WRAITH NR1 garage frame timings

The updated shader averaged **70.33 rendered FPS** in the close noon view and **66.84 FPS** in the wide noon view. Returning to noon gave 69.80 and 66.44 FPS respectively. These short stationary samples cannot establish a sustained 70 FPS or a PortWatch route score.

The launcher selected the **Series S preset**. The RTX 4070 Ti ran FSR 3.1.6 Quality, rendering at 2288 x 960 and upscaling to 3440 x 1440. All sampled batches reported zero generated frames. A trainer placed one parked car in the garage. The camera stayed fixed within each view. Both shaders ran in one process with sunny weather held constant.

PortWatch Lab asks for normal play with ray tracing on, 2560 x 1440 input, 3840 x 2160 output and no frame generation. FSR Quality is allowed. This stationary ultrawide run used different resolutions and a trainer. Its CSV is for local verification only.

| Sample | View | Shader | Time | Frames | Seconds | FPS | p95 ms |
|---|---|---|---|---:|---:|---:|---:|
| previous | Wide | Previous | Noon | 659 | 9.851706 | 66.89 | 19.165 |
| current | Wide | Updated | Noon | 659 | 9.859836 | 66.84 | 19.211 |
| night | Wide | Updated | Midnight | 704 | 9.853826 | 71.44 | 18.307 |
| restored | Wide | Updated | Noon again | 655 | 9.858069 | 66.44 | 19.013 |
| previous-close | Close | Previous | Noon | 478 | 6.869962 | 69.58 | 18.652 |
| current-close | Close | Updated | Noon | 482 | 6.853271 | 70.33 | 18.163 |
| night-close | Close | Updated | Midnight | 513 | 6.866797 | 74.71 | 17.263 |
| restored-close | Close | Updated | Noon again | 549 | 7.865838 | 69.80 | 18.564 |

## Verify the arithmetic

Run `python check.py` with Python 3.8 or newer. The [checker](check.py) uses only the standard library. It verifies the [timing data](frames.csv), checks frame continuity within each sample and recomputes FPS, median, p95, p99 and the count above 50 ms. FPS equals the number of intervals times 1,000,000 divided by their sum in microseconds.

The runtime logs each batch of intervals newest first. For complete batches, the analysis reconstructed frame times backwards from the log entry, kept frames ending more than two seconds after the last clock or shader change and stopped 150 ms before the screenshot request. The CSV lists the selected intervals in chronological order. Each row repeats its batch's cumulative rendered, generated and total counters. The 4,699 included intervals had no frames over 50 ms. Transitions and image capture are outside those windows.

These are local renderer measurements. The CSV supports independent calculation of the reported numbers. It cannot authenticate the capture or predict performance when driving.

Tested runtime module SHA-256
`3112f412ee578f845ab4c4945aed1f66ea272944cc7b618adbb2be0172fe40fc`

CSV SHA-256 with LF line endings
`790d4e13e7622f3f65c0996fc0e2e3d2ff07557d4e8a791049a30f8dfd7bfdaa`


## Daylight repeat

The wide view sampled the same hood rectangle each time. Its median red, green and blue levels were 24, 41, 19 on the earlier response and 14, 40, 11 after switching at noon. The hood was already green in the earlier view. At midnight the updated sample read 14, 66, 19. On returning to noon it read 14, 39, 11. The close view repeated at 5, 23, 5.

The first noon and return-to-noon samples at each angle agreed within one 8-bit level per channel on the measured hood, front fender, wall and floor patches. These observations came from the original local screenshots. Those images and game files are excluded. The CSV verifies timing only.

The recorded module and the clean rebuild have different file hashes. The rebuild regenerated all 18 helpers from source. All three FSR shaders and both corrected pack files match the test build byte for byte. One of the other helpers, the default Ray Reconstruction guide, differs. Ray Reconstruction was off in both recorded runs. These measurements describe the recorded module.
