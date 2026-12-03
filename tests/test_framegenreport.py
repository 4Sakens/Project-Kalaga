"""The frame generation A/B reader, on synthetic logs (scripts/framegenreport.py)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("framegenreport", ROOT / "scripts" / "framegenreport.py")
report = importlib.util.module_from_spec(SPEC)
sys.modules["framegenreport"] = report
SPEC.loader.exec_module(report)

FRAME = "2026-12-03T02:00:{second:02d}.000000Z  INFO victory_gpu::host: {fps} fps, {ms} ms/frame (1.0 preparing: copies 0.1 ms 0.1 MB), {draws} draws/frame, dropped 0"
INTERVALS = "2026-12-03T02:00:{second:02d}.000000Z  INFO victory_gpu::host: present intervals (us), {draws} draws/frame: [{values}]"
SHOWN = "2026-12-03T02:00:{second:02d}.000000Z  INFO victory_gpu::framegen: FidelityFX frame generation: {frames} frames shown in 3.0 s ({fps} fps displayed; 900 shown this run)"
GENERATED = "2026-12-03T02:00:{second:02d}.000000Z  INFO victory_gpu::framegen: FidelityFX frame generation: presents since the last report frame=300 generated_for={n} without_upscale=0 resets=0"


class FramegenReportTest(unittest.TestCase):
    def write(self, lines: list[str]) -> Path:
        path = Path(self.id().replace(".", "_") + ".log")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def test_the_world_window_and_the_displayed_rate(self):
        lines = []
        for second in range(4):
            lines.append(FRAME.format(second=second, fps=30.0, ms=33.3, draws=13))
        for second in range(4, 8):
            lines.append(FRAME.format(second=second, fps=5.0, ms=200.0, draws=3900))
            lines.append(INTERVALS.format(second=second, draws=3900, values="200000, 210000, 190000, 900000"))
            lines.append(SHOWN.format(second=second, frames=10, fps=10.0))
            lines.append(GENERATED.format(second=second, n=10))
        result = report.read(self.write(lines))
        self.assertTrue(result["world"])
        self.assertEqual(result["draws"], 3900)
        self.assertAlmostEqual(result["native_fps"], 5.0)
        # Nearest rank over 190/200/210/900 ms: the 8th of 16 is 200 ms,
        # the 16th is 900 ms.
        self.assertAlmostEqual(result["interval_p50_ms"], 200.0, places=1)
        self.assertAlmostEqual(result["interval_p99_ms"], 900.0, places=1)
        self.assertAlmostEqual(result["displayed_fps"], 10.0)
        self.assertEqual(result["generated_for"], 40)

    def test_a_log_without_a_world_is_said_so(self):
        result = report.read(self.write([FRAME.format(second=0, fps=30.0, ms=33.3, draws=13)]))
        self.assertFalse(result["world"])

    def test_the_displayed_rate_is_absent_without_the_proxy(self):
        lines = [FRAME.format(second=s, fps=6.0, ms=166.0, draws=3900) for s in range(3)]
        lines.append(INTERVALS.format(second=2, draws=3900, values="166000, 170000"))
        result = report.read(self.write(lines))
        self.assertTrue(result["world"])
        self.assertIsNone(result["displayed_fps"])
        self.assertAlmostEqual(result["native_fps"], 6.0)

    def test_the_seconds_window_stops_at_the_worlds_start_plus_n(self):
        lines = []
        for second in range(10):
            lines.append(FRAME.format(second=second, fps=2.0 if second else 30.0, ms=500.0, draws=3900 if second else 13))
        result = report.read(self.write(lines), seconds=2)
        self.assertEqual(result["draws"], 3900)
        self.assertAlmostEqual(result["native_fps"], 2.0)


if __name__ == "__main__":
    unittest.main()
