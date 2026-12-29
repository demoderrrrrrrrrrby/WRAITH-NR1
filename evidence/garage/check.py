"""Recompute published garage rates using only the Python standard library."""
import csv
import hashlib
import io
from pathlib import Path

CSV_SHA256 = "790d4e13e7622f3f65c0996fc0e2e3d2ff07557d4e8a791049a30f8dfd7bfdaa"


def percentile(values, percent):
    """Linear interpolation between adjacent ordered frame intervals, in ms."""
    index, part = divmod((len(values) - 1) * percent, 100)
    first = values[index]
    last = values[min(index + 1, len(values) - 1)]
    return (first + (last - first) * part / 100) / 1000


def main():
    data = Path(__file__).with_name("frames.csv").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != CSV_SHA256:
        raise SystemExit("The normalized CSV differs from the published sample.")
    windows = {}
    last_index = 0
    sample = None
    reader = csv.reader(io.StringIO(data.decode("ascii")))
    next(reader)
    for row in reader:
        name = row[0]
        index, us, rendered, generated, total = map(int, row[1:])
        if generated != 0 or rendered != total or index > rendered:
            raise SystemExit("Inconsistent batch counters or nonzero generated count.")
        if us <= 0 or index <= last_index or (name == sample and index != last_index + 1):
            raise SystemExit("Invalid frame interval or nonconsecutive sample.")
        windows.setdefault(name, []).append(us)
        last_index, sample = index, name
    print("sample           frames    seconds    FPS   p50 ms   p95 ms   p99 ms  >50 ms")
    for name, values in windows.items():
        values.sort()
        seconds = sum(values) / 1_000_000
        fps = len(values) / seconds
        times = " ".join(f"{percentile(values, p):8.3f}" for p in (50, 95, 99))
        slow = sum(us > 50_000 for us in values)
        print(f"{name:16} {len(values):6} {seconds:10.6f} {fps:6.2f} {times} {slow:7}")
    print(f"Checked {sum(map(len, windows.values()))} intervals. All batches reported zero generated frames.")


if __name__ == "__main__":
    main()
