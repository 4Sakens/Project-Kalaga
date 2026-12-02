"""The hardware-RT report reads a run log the way the runs write it."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.rtreport import report, steady

FRAME = (
    "2026-12-02T01:51:20Z  INFO victory_gpu::host: 8.1 fps, 122.8 ms/frame "
    "(35.4 preparing: copies 10.9 ms 15.3 MB; 0.0 on the GPU), 3873 draws/frame, "
    "dropped 77 without a host pipeline and 0 indirect"
)
RESIDENCY = (
    "2026-12-02T01:51:42Z  INFO victory_gpu::copystat: residency, the card as the "
    "system counts it: budget 6408 MB, in use 8176 MB (over by 1767 MB / 0 MB free); "
    "our blocks of textures 3008 MB, windows on the card 80 MB, BVH arenas 96 MB, "
    "the rest 1250 MB"
)
MEMORY = (
    "2026-12-02T01:51:36Z  INFO victory_gpu::memory: title memory by address: "
    "3000 pages (187 MB) in 4 arenas, 12 copies in all; per frame 40 dispatches "
    "that read, 6 that build, 2.0 pages that had no copy, 1.0 pages turned down, "
    "3.0 results brought back; 4 pages looked at, 7.2 KB changed, 210.0 packed "
    "structures (210 there), 0.79 ms; 2 windows"
)


def write(text: str) -> Path:
    handle = tempfile.NamedTemporaryFile(
        "w", suffix=".log", delete=False, encoding="utf-8", newline="\n"
    )
    handle.write(text)
    handle.close()
    return Path(handle.name)


class RtReportTests(unittest.TestCase):
    def test_frame_lines_only_count_a_world(self) -> None:
        loading = FRAME.replace("3873", "3")
        got = report(write("\n".join([FRAME, loading, FRAME]) + "\n"))
        self.assertEqual(len(got["frames"]), 2)
        self.assertEqual(got["frames"][0], (8.1, 122.8, 3873))

    def test_the_switches_and_the_costs_are_read(self) -> None:
        got = report(
            write(
                "\n".join(
                    [
                        "INFO victory_gpu::host: AMD hardware BVH ray-node "
                        "intersection enabled (VICTORY_HW_BVH=1)",
                        "INFO victory_gpu::pipeline: the structure builder's delay "
                        "is over: its stages run from here on",
                        FRAME,
                        RESIDENCY,
                        MEMORY,
                    ]
                )
                + "\n"
            )
        )
        self.assertIn("enabled", got["hw"])
        self.assertIn("delay is over", got["delay"])
        self.assertEqual(got["residency"]["bvh"], 96)
        self.assertEqual(got["residency"]["over"], 1767)
        self.assertEqual(got["memory"]["pages"], 3000)
        self.assertEqual(got["memory"]["packed"], 210.0)
        self.assertFalse(got.get("builder", False))

    def test_steady_lines_the_arms_up_by_the_runs_own_clock(self) -> None:
        def at(sec: int) -> str:
            return f"2026-12-02T01:{sec // 60:02d}:{sec % 60:02d}Z"

        lines = [at(0) + " INFO victory_gpu::host: 2.0 fps, 500.0 ms/frame, 20 draws/frame"]
        for sec, fps in ((210, 9.0), (240, 8.0), (270, 8.0), (300, 11.0)):
            lines.append(
                at(sec)
                + " INFO victory_gpu::host: "
                + f"{fps:.1f} fps, 100.0 ms/frame (0.0 preparing), 3800 draws/frame"
            )
        got = report(write("\n".join(lines) + "\n"))
        self.assertEqual([round(t) for t, _, _ in got["timed"]], [210, 240, 270, 300])
        st = steady(got, 30, 240)
        self.assertEqual(st["buckets"], 3)
        self.assertEqual(st["fps"], 8.0)
        self.assertEqual((st["first"], st["last"]), (8.0, 11.0))
        self.assertIsNone(steady(got, 30, 900))

    def test_a_run_without_a_world_says_so(self) -> None:
        got = report(write(FRAME.replace("3873", "3") + "\n"))
        self.assertEqual(got["frames"], [])
        self.assertNotIn("residency", got)


if __name__ == "__main__":
    unittest.main()
