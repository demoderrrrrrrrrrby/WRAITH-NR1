"""Verify the local 4K sample with Python 3.9 or newer. No network access."""
import csv
import hashlib
import itertools
import json
import math
from pathlib import Path
import statistics


def require(ok):
    if not ok:
        raise ValueError("The timing data failed verification")


def main():
    path = Path(__file__).with_name("frames.csv")
    require(hashlib.sha256(path.read_bytes()).hexdigest() == "6ff3ee100264e40a016e2fa197468b989acad307d46b33d3d727bdf0d8b698a2")
    all_us, rates = [], []
    start_us, count, window = 0, 0, 0
    with path.open(encoding="ascii", newline="") as stream:
        rows = csv.reader(stream)
        require(next(rows) == ["frame", "interval_us", "window", "window_end_us",
                               "window_rendered", "window_generated"])
        for index, group in itertools.groupby(rows, lambda row: int(row[2])):
            batch = list(group)
            end_us, cumulative, generated = map(int, batch[0][3:])
            require(index == window + 1 and end_us > start_us and generated == 0)
            require(cumulative - count == len(batch))
            for row in batch:
                require(row[3:] == batch[0][3:] and int(row[0]) == len(all_us) + 1)
                require(int(row[1]) > 0)
                all_us.append(int(row[1]))
            rates.append(len(batch) * 1e6 / (end_us - start_us))
            start_us, count, window = end_us, cumulative, index
    require(count == len(all_us) and start_us >= 300_000_000)
    all_us.sort()
    worst = all_us[-max(1, count // 100):]
    result = dict(
        seconds=round(start_us / 1e6, 3),
        real_frames=count,
        generated_frames=0,
        counter_windows=window,
        average_rendered_fps=round(count * 1e6 / start_us, 2),
        one_percent_low=round(1e6 / statistics.mean(worst), 2),
        min_window_fps=round(min(rates), 2),
        max_window_fps=round(max(rates), 2),
        median_ms=round(statistics.median(all_us) / 1000, 3),
        p95_ms=all_us[math.ceil(.95 * count) - 1] / 1000,
        p99_ms=all_us[math.ceil(.99 * count) - 1] / 1000,
        worst_ms=all_us[-1] / 1000,
        over50_ms=sum(t > 50_000 for t in all_us),
        over100_ms=sum(t > 100_000 for t in all_us),
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
