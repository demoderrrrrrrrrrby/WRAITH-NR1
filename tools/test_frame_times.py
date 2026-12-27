"""Synthetic tests for the portable timing summary."""

import io
import unittest

from frame_times import analyze


class FrameTimesTests(unittest.TestCase):
    def test_duration_and_strict_thresholds(self):
        groups, skipped = analyze(io.StringIO(
            "frame_ms,measured_real\n10,1\n50,1\n100,1\n140,1\n"
        ))
        self.assertEqual(skipped, 0)
        self.assertEqual(set(groups), {"All measured"})
        stats = groups["All measured"]
        self.assertEqual(stats["frames"], 4)
        self.assertEqual(stats["duration_ms"], 300)
        self.assertAlmostEqual(stats["fps"], 4000 / 300)
        self.assertEqual(stats["max_ms"], 140)
        self.assertEqual(stats["over_50_ms"], 2)
        self.assertEqual(stats["over_100_ms"], 1)

    def test_nearest_rank_p99(self):
        rows = "".join("{},1\n".format(i) for i in range(100, 0, -1))
        groups, _ = analyze(io.StringIO("frame_ms,measured_real\n" + rows))
        self.assertEqual(groups["All measured"]["p99_ms"], 99)

    def test_high_speed_uses_only_matching_intervals(self):
        groups, _ = analyze(io.StringIO(
            "frame_ms,measured_real,mph\n20,1,100\n30,1,100.1\n40,1,\n"
            "50,1,inf\n60,1,unknown\n70,1,130\n10,0,110\n"
        ))
        self.assertEqual(groups["All measured"]["frames"], 6)
        self.assertEqual(groups[">100 mph"]["frames"], 2)
        self.assertEqual(groups[">100 mph"]["fps"], 20)

    def test_unmeasured_and_invalid_rows(self):
        groups, skipped = analyze(io.StringIO(
            "frame_ms,measured_real,mph\n8,0,120\n10,,101\n11,yes,120\n"
            "nan,1,120\ninf,1,110\n0,1,200\n-1,1,110\n,1,140\n12,1,120,4\n"
        ))
        self.assertEqual(skipped, 9)
        self.assertEqual(groups, {"All measured": None, ">100 mph": None})

    def test_missing_or_duplicate_columns(self):
        for header in ("frame_ms,mph", "frame_ms,measured_real,frame_ms", ""):
            with self.subTest(header=header), self.assertRaises(ValueError):
                analyze(io.StringIO(header))


if __name__ == "__main__":
    unittest.main()
