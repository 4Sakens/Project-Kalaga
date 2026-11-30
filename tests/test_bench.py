"""Tests for the repeatable benchmark driver (`scripts/bench.py`).

No game runs: the logs are strings shaped like the runtime's own lines, the
process probes are injected, and the configs are copied in a temporary
folder.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location("bench", REPO_ROOT / "scripts" / "bench.py")
bench = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
# Dataclasses look their module up while the class is made.
sys.modules["bench"] = bench
_spec.loader.exec_module(bench)

FRAME = (
    "2026-11-30T00:44:22.284554Z  INFO victory_gpu::host: {fps} fps, {ms} ms/frame "
    "({prep} preparing: copies 20.6 ms 17.3 MB, textures 3.4 ms 27.6 MB; 0.9 on the GPU; "
    "67.8 copying back 15.8 MB), {draws} draws/frame, dropped 85 without a host pipeline "
    "(0 being made) and 0 indirect; heap buffers 1.0 passes 23.4 ms;"
)
BENCH = (
    "2026-11-30T00:46:10.000000Z  INFO victory_gpu::bench: bench: {frames} frames in "
    "{secs} s, {fps} fps, {ms} ms/frame, {draws} draws/frame, {prep} ms preparing, "
    "{busy}% card busy, {warm} frames of warm-up"
)


def log(world: int = 30, menu: int = 3, fps: float = 7.0) -> str:
    lines = [FRAME.format(fps=30.0, ms=33.3, prep=0.1, draws=3) for _ in range(menu)]
    lines += [
        FRAME.format(fps=fps + (i % 5) / 10.0, ms=140.0, prep=110.0, draws=3900 + i)
        for i in range(world)
    ]
    return "\n".join(lines)


class ParsingTests(unittest.TestCase):
    def test_the_bench_line_is_read(self):
        text = log() + "\n" + BENCH.format(
            frames=900, secs="121.44", fps=7.41, ms=135.0, draws=3912,
            prep=108.2, busy=93, warm=600,
        )
        read = bench.parse_bench("\x1b[32m" + text + "\x1b[0m")
        self.assertEqual(read["frames"], 900)
        self.assertAlmostEqual(read["fps"], 7.41)
        self.assertEqual(read["busy"], 93)
        self.assertEqual(read["warm"], 600)
        self.assertEqual(read["draws"], 3912)

    def test_a_run_without_the_window_has_no_bench_line(self):
        self.assertIsNone(bench.parse_bench(log()))

    def test_the_old_metric_keeps_the_last_25_world_lines(self):
        text = log(world=40, menu=10)
        old = bench.old_metric(text)
        self.assertEqual(old["lines"], 25)
        self.assertGreaterEqual(old["draws"], 3900)
        # The last 25 of 40 are lines 15..39: fps 7.0 + (i % 5)/10.
        self.assertAlmostEqual(old["fps"], 7.2, places=1)

    def test_the_report_period_is_read_when_the_build_logs_it(self):
        line = FRAME.format(fps=7.2, ms=138.4, prep=107.9, draws=3712) + (
            "; 4.9 s since the last report: 7.30 fps, 137.0 ms/frame"
        )
        report = bench.parse_reports(line)[0]
        self.assertEqual(report["fps"], 7.2)
        self.assertAlmostEqual(report["period_fps"], 7.30)
        self.assertAlmostEqual(report["period_s"], 4.9)
        self.assertNotIn("period_fps", bench.parse_reports(FRAME.format(
            fps=7.0, ms=140.0, prep=110.0, draws=3900))[0])


class StatisticsTests(unittest.TestCase):
    def test_the_spread_is_the_range_and_the_mean_error(self):
        stats = bench.spread([7.0, 7.1, 6.9])
        self.assertEqual((stats["n"], round(stats["min"], 1), round(stats["max"], 1)),
                         (3, 6.9, 7.1))
        self.assertAlmostEqual(stats["range"], 0.2, places=6)
        self.assertLess(stats["sem"], 0.1)

    def test_a_difference_is_outside_the_spread_only_when_it_beats_both(self):
        clear = bench.outside([7.0, 7.1, 7.05], [6.0, 6.1, 6.05])
        self.assertTrue(clear["outside"], clear)
        self.assertGreater(clear["percent"], 15.0)
        overlapping = bench.outside([7.0, 8.5, 6.0], [6.2, 8.0, 7.1])
        self.assertFalse(overlapping["outside"], overlapping)
        self.assertEqual(bench.outside([], [6.0])["outside"], False)

    def test_welch_sees_two_steady_runs_apart(self):
        self.assertGreater(bench.welch([7.00, 7.02, 7.01], [6.60, 6.61, 6.59]), 30.0)
        self.assertEqual(bench.welch([7.0], [6.0]), 0.0)


class OrderTests(unittest.TestCase):
    def test_a_b_is_interleaved_so_drift_hits_both(self):
        self.assertEqual(bench.abba(4), ["a", "b", "b", "a"])
        self.assertEqual(bench.abba(6), ["a", "b", "b", "a", "a", "b"])
        self.assertEqual(bench.abba(5, "a"), ["a"] * 5)


class ProcessTests(unittest.TestCase):
    def test_our_own_game_does_not_refuse_the_run(self):
        running = {"victory.exe": [10, 11], "cargo.exe": [], "rustc.exe": [12]}
        busy = bench.other_processes(
            ours={10}, lister=lambda name: running.get(name, [])
        )
        self.assertEqual(busy, {"victory.exe": [11], "rustc.exe": [12]})
        quiet = bench.other_processes(ours={10, 11}, lister=lambda name: [])
        self.assertEqual(quiet, {})

    def test_a_quiet_pc_is_not_refused(self):
        run = bench.Bench("rx7600-rdna-quality", 600, 900, 900,
                          lister=lambda name: [])
        self.assertIsNone(run.wait_quiet(0.0))

    def test_another_agent_refuses_the_run(self):
        run = bench.Bench("rx7600-rdna-quality", 600, 900, 900,
                          echo=False, lister=lambda name: [7] if name == "cargo.exe" else [])
        self.assertIn("cargo.exe", run.wait_quiet(0.0))
        run.check_busy = False
        self.assertIsNone(run.wait_quiet(0.0))


class ConfigTests(unittest.TestCase):
    BASE = """# a copy
[game]
root = 'D:\\GTA 6'
min_free_gib = 8.0

[runtime]
profile = 'diag'
victory_dir = 'D:/VIctory-RDNA-bench'

[launch]
console = 'series-x'
timeout = 0

[launch.extra_env]
VICTORY_DATA_DIR = "D:/ZZ-box/logs/pc-data-bench"
VICTORY_KEYS = "25:Enter"
"""

    def test_a_copy_adds_the_bench_switches_and_leaves_the_base(self):
        import tomllib

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base.toml"
            base.write_text(self.BASE, encoding="utf-8")
            out = bench.generated_config(
                base, Path(tmp) / "copy.toml",
                {"VICTORY_BENCH": "600,900", "VICTORY_INPUT_REPLAY": "D:/x/tape.txt"},
            )
            data = tomllib.loads(out.read_text(encoding="utf-8"))
            env = data["launch"]["extra_env"]
            self.assertEqual(env["VICTORY_BENCH"], "600,900")
            self.assertEqual(env["VICTORY_INPUT_REPLAY"], "D:/x/tape.txt")
            self.assertEqual(env["VICTORY_DATA_DIR"], "D:/ZZ-box/logs/pc-data-bench")
            self.assertEqual(data["runtime"]["victory_dir"], "D:/VIctory-RDNA-bench")
            self.assertEqual(data["game"]["root"], "D:\\GTA 6")
            self.assertEqual(base.read_text(encoding="utf-8"), self.BASE)

    def test_dumping_a_config_and_reading_it_back_gives_the_same_tables(self):
        import tomllib

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base.toml"
            base.write_text(self.BASE, encoding="utf-8")
            data = tomllib.loads(base.read_text(encoding="utf-8"))
            self.assertEqual(tomllib.loads(bench.toml_dump(data)), data)


class SummaryTests(unittest.TestCase):
    def run_with(self, arm, fps, busy=93, prep=108.0):
        return bench.Run(
            arm=arm, config=Path("x.toml"), log=Path("v.log"),
            bench={"fps": fps, "busy": busy, "preparing_ms": prep, "draws": 3912,
                   "frames": 900, "seconds": 121.0, "ms": 135.0, "warm": 600},
            old={"fps": fps, "draws": 3912, "preparing_ms": prep, "lines": 25},
        )

    def summarise(self, booking):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = bench.summarise(booking)
        return code, out.getvalue()

    def test_one_build_five_times_prints_the_spread(self):
        booking = bench.Booking(runs=[self.run_with("a", f) for f in
                                      (7.02, 7.01, 7.03, 7.00, 7.02)])
        code, text = self.summarise(booking)
        self.assertEqual(code, 0)
        self.assertIn("spread 0.03", text)
        self.assertIn("repeatability", text)

    def test_a_b_prints_whether_the_gap_beats_the_spread(self):
        booking = bench.Booking(runs=[
            self.run_with("a", 7.00), self.run_with("b", 6.00),
            self.run_with("b", 6.02), self.run_with("a", 7.02),
        ])
        code, text = self.summarise(booking)
        self.assertEqual(code, 0)
        self.assertIn("outside the spread", text)
        self.assertIn("card busy", text)
        self.assertIn("preparing", text)

    def test_a_void_run_is_reported_and_not_counted(self):
        void = bench.Run(arm="b", config=Path("x.toml"), void="no victory log was written")
        booking = bench.Booking(runs=[self.run_with("a", 7.0), void])
        code, text = self.summarise(booking)
        self.assertEqual(code, 0)
        self.assertIn("VOID", text)
        self.assertIn("repeatability", text)


if __name__ == "__main__":
    unittest.main()
