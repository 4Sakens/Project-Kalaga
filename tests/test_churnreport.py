"""The churn report reads what the build logged, and nothing else."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from scripts import churnreport

COUNTS = (
    "2026-11-30T21:40:30.487107Z  INFO victory_gpu::churn: churn counts: "
    "frames=60 committed=12 upload=8 readback=3 shared=0 card=1 uav=0 heaps=0 "
    "placed=0 maps=8 unmaps=5 pool_taken=6 pool_given=7 pool_freed=1 "
    "pool_freed_bytes=4096 xmem_calls=10 xmem_pages=40 xmem_noops=6 "
    "xmem_noop_pages=24 xmem_ms=1.500 scatter_calls=4 scatter_pages=16 "
    "scatter_skipped=9 scatter_ms=0.500 created_ms=2.400"
)
PHASE_NONE = (
    'A/B phase 0 bits 0 on []: 120 frames, mean 122.0 ms, median 120.0, p90 140.0, '
    "p99 180.0, 3900 draws a frame"
)
PHASE_ON = (
    'A/B phase 1 bits 1 on [VICTORY_UPLOAD_POOL]: 118 frames, mean 100.0 ms, median 96.0, '
    "p90 110.0, p99 130.0, 3900 draws a frame"
)
FRAME = (
    "7.40 fps, 135.1 ms/frame (105.2 preparing: 60.0 in the lists; 102.0 on the GPU; 0.0 waiting), "
    "3940 draws/frame"
)
MENU = "7.40 fps, 135.1 ms/frame (105.2 preparing: 60.0; 0.0 on the GPU), 12 draws/frame"


def log_with(*lines: str) -> Path:
    handle = tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8")
    handle.write("\n".join(lines) + "\n")
    handle.close()
    return Path(handle.name)


class ChurnReportTests(unittest.TestCase):
    def test_counts_are_periods_and_divided_by_their_frames(self):
        report = churnreport.read(log_with(COUNTS, COUNTS))
        self.assertEqual(len(report["periods"]), 2)
        self.assertEqual(churnreport.per_frame(report["periods"], "committed"), 0.2)
        self.assertAlmostEqual(churnreport.per_frame(report["periods"], "xmem_calls"), 10 / 60)
        self.assertAlmostEqual(churnreport.per_frame(report["periods"], "xmem_ms"), 0.025)

    def test_a_phase_line_is_read_with_its_switches(self):
        report = churnreport.read(log_with(PHASE_NONE, PHASE_ON))
        self.assertEqual(len(report["phases"]), 2)
        self.assertEqual(report["phases"][0]["on"], [])
        self.assertEqual(report["phases"][1]["on"], ["VICTORY_UPLOAD_POOL"])
        self.assertEqual(report["phases"][1]["p99"], 130.0)
        self.assertEqual(report["phases"][1]["median"], 96.0)

    def test_only_world_frame_lines_count(self):
        report = churnreport.read(log_with(FRAME, MENU))
        self.assertEqual(len(report["frames"]), 1)
        self.assertEqual(report["frames"][0]["preparing"], 105.2)
        self.assertEqual(report["frames"][0]["draws"], 3940)

    def test_a_phase_row_carries_the_periods_before_its_own_line(self):
        # The runtime prints a phase's line when the phase ends, naming the
        # switches that phase ran with: the counts before the line are its.
        phases = [
            dict(at="2026-11-30T21:40:00.000000Z", number=0, bits=0, on=[], frames=120,
                 mean=120.0, median=120.0, p90=140.0, p99=180.0, draws=3900),
            dict(at="2026-11-30T21:41:30.000000Z", number=1, bits=1, on=["VICTORY_UPLOAD_POOL"],
                 frames=118, mean=100.0, median=96.0, p90=110.0, p99=130.0, draws=3900),
        ]
        periods = [
            {"at": "2026-11-30T21:39:30.000000Z", "frames": 2, "committed": 10.0},
            {"at": "2026-11-30T21:41:00.000000Z", "frames": 2, "committed": 40.0},
        ]
        report = {"path": Path("x.log"), "periods": periods, "frames": [], "phases": phases}
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            churnreport.show_phases(report)
        rows = {
            line.split()[0]: line
            for line in printed.getvalue().splitlines()
            if line.strip().startswith(("0:", "1:"))
        }
        self.assertIn("5.00", rows["0:"], "10 committed over 2 frames, in phase 0")
        self.assertIn("20.00", rows["1:"], "40 committed over 2 frames, in phase 1")

    def test_the_frame_window_is_the_last_twenty_five_world_lines(self):
        frames = [
            {
                "at": f"2026-11-30T21:40:{second:02d}.000000Z",
                "fps": float(second + 1),
                "ms": 1000.0 / (second + 1),
                "preparing": 100.0,
                "draws": 3900,
            }
            for second in range(30)
        ]
        report = {"path": Path("x.log"), "periods": [], "frames": frames, "phases": []}
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            churnreport.show_frames(report)
        # 6.0 to 30.0, not 1.0 to 30.0 (median 18, not 15.5).
        self.assertIn("fps 18.00", printed.getvalue())

    def test_a_log_without_the_switch_reads_as_empty(self):
        report = churnreport.read(log_with("nothing of ours here"))
        self.assertEqual(report["periods"], [])
        self.assertEqual(report["phases"], [])
        self.assertEqual(report["frames"], [])


if __name__ == "__main__":
    unittest.main()
