# Real frame timing

Run from this directory with Python 3 and the standard library.

```sh
python -B frame_times.py intervals.csv
python -B -m unittest -v test_frame_times
```

Use a UTF-8 CSV with these columns. The example is synthetic.

```csv
frame_ms,measured_real,mph
30,1,95
35,1,105
15,0,105
110,1,109
```

Set `measured_real` to `1` only for a measured interval in milliseconds between
consecutive real frames. For generated, estimated or unverified samples use
`0`. The tool trusts this flag. When frame generation is active, derive the
intervals from real frame timestamps before export. Dropping generated rows
from a list of display intervals alone would inflate FPS.

The tool skips unflagged rows and nonpositive, missing or nonfinite intervals.
The optional `mph` column gives speed at the end of each interval. Missing or
invalid speeds count only toward the overall results. The fast subset requires
speed strictly above 100 mph.

Each group reports FPS as 1000 times frame count divided by summed interval
milliseconds, nearest-rank p99, maximum and counts over 50 and 100 ms. A frame
over 100 ms counts in both totals. An empty group has no FPS estimate. The
command returns status 1 when no real intervals qualify. Share the aggregate
results and keep raw capture files private.
