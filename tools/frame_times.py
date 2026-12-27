"""Summarize measured real-frame intervals from a portable CSV."""

import argparse
import csv
import math


def number(value):
    try:
        result = float(value)
    except (ValueError, TypeError):
        return None
    return result if math.isfinite(result) else None


def summarize(intervals):
    if not intervals:
        return None
    ordered = sorted(intervals)
    count = len(ordered)
    duration = math.fsum(ordered)
    return {
        "frames": count,
        "duration_ms": duration,
        "fps": 1000 * count / duration,
        "p99_ms": ordered[(99 * count + 99) // 100 - 1],
        "max_ms": ordered[-1],
        "over_50_ms": sum(ms > 50 for ms in ordered),
        "over_100_ms": sum(ms > 100 for ms in ordered),
    }


def analyze(stream):
    rows = csv.DictReader(stream, strict=True)
    fields = set(rows.fieldnames or [])
    if fields not in ({"frame_ms", "measured_real"}, {"frame_ms", "measured_real", "mph"}):
        raise ValueError("Expected frame_ms,measured_real and optionally mph")
    if len(fields) != len(rows.fieldnames):
        raise ValueError("Duplicate CSV header")

    intervals = []
    fast = []
    skipped = 0
    for row in rows:
        ms = number(row["frame_ms"])
        if None in row or row["measured_real"] != "1" or ms is None or ms <= 0:
            skipped += 1
            continue
        intervals.append(ms)
        mph = number(row.get("mph"))
        if mph is not None and mph > 100:
            fast.append(ms)

    groups = {"All measured": summarize(intervals)}
    if "mph" in fields:
        groups[">100 mph"] = summarize(fast)
    return groups, skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", help="CSV with frame_ms,measured_real and optional mph")
    args = parser.parse_args()
    try:
        with open(args.csv_file, encoding="utf-8-sig", newline="") as stream:
            groups, skipped = analyze(stream)
    except (OSError, ValueError, csv.Error, OverflowError) as error:
        parser.error(str(error))

    print("Skipped rows", skipped)
    for label, stats in groups.items():
        if stats is None:
            print(label, "| no qualifying frames")
            continue
        print(label, "| {frames} frames | {duration_ms:.2f} ms | {fps:.2f} FPS | "
              "p99 {p99_ms:.2f} ms | max {max_ms:.2f} ms | "
              ">50 ms {over_50_ms} | >100 ms {over_100_ms}".format(**stats))
    return 0 if groups["All measured"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
