"""The picture reader: which captures count as one white or black stretch."""

import importlib.util
import unittest

# The picture reader needs Pillow, which the standard-library-only toolkit
# (and CI) does not install: skip the module cleanly where it is missing.
if importlib.util.find_spec("PIL") is None:
    raise unittest.SkipTest("Pillow (PIL) is not installed")

from scripts import h2h_brightness  # noqa: E402


class RunTests(unittest.TestCase):
    def test_a_run_is_a_pair_of_indices(self):
        self.assertEqual(h2h_brightness.runs([False, True, True, False, True]), [(1, 2), (4, 4)])

    def test_no_white_at_all_is_no_runs(self):
        self.assertEqual(h2h_brightness.runs([False, False]), [])

    def test_a_run_to_the_end_is_closed_there(self):
        self.assertEqual(h2h_brightness.runs([True, True]), [(0, 1)])


class DescribeTests(unittest.TestCase):
    def test_one_capture_names_its_second(self):
        self.assertEqual(h2h_brightness.describe([(124.0, 0.83), (130.0, 0.2)], 0, 0),
                         "1 capture at +124 s, 0.83")

    def test_a_run_counts_captures_and_spans_seconds(self):
        frame = [(120.0, 0.87), (124.0, 0.87), (144.0, 0.88)]
        self.assertEqual(h2h_brightness.describe(frame, 0, 2),
                         "3 captures, +120 to +144 s (24 s), peak 0.88")

    def test_the_peak_is_the_brightest_of_the_run_not_the_last(self):
        frame = [(0.0, 0.81), (5.0, 0.95), (9.0, 0.82)]
        self.assertIn("peak 0.95", h2h_brightness.describe(frame, 0, 2))


if __name__ == "__main__":
    unittest.main()
