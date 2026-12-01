"""The head-to-head reader: one method for both runtimes' own frame lines."""

import tempfile
import unittest
from pathlib import Path

from scripts import h2h

ANSI = "\x1b[2m{}\x1b[0m \x1b[32m INFO\x1b[0m \x1b[2m{}\x1b[0m"


def stamp(second: float) -> str:
    minutes, rest = divmod(second, 60)
    return f"2026-12-01T00:{int(minutes):02d}:{rest:06.3f}Z"


def report(second: float, ms: float, draws: int, target: str = "victory_gpu::host") -> str:
    return ANSI.format(stamp(second), target) + (
        f" {1000 / ms:.1f} fps, {ms:.1f} ms/frame (105.2 preparing: copies 10.0 ms 1.0 MB, "
        f"textures 2.0 ms 1.7 MB; 102.0 on the GPU; 0.0 copying back 0.0 MB), "
        f"{draws} draws/frame, dropped 0 without a host pipeline"
    )


def busy(second: float, percent: int) -> str:
    return ANSI.format(stamp(second), "victory_gpu::host") + (
        f" the card's clock per frame: nothing of ours queued 32.0 ms "
        f"(the card about {percent}% busy by this count), 1.4 ms of that ..."
    )


def vram(second: float, budget: int, used: int) -> str:
    return ANSI.format(stamp(second), "victory_gpu::host") + (
        " video memory as the system counts it, with the memory line: the card's own: "
        f"budget {budget} MB, in use {used} MB, 3810 MB could still be reserved, 0 MB reserved"
    )


def split(second: float, snapshots: float = 48.9, ask: float = 13.0) -> str:
    return ANSI.format(stamp(second), "victory_gpu::host") + (
        f" preparing per frame, the submitting thread: {ask} ms asking the write watch "
        f"(1.4 of them finding what to ask), 2.2 putting the title's bytes under flights' writes, "
        f"34.6 in the lists' steps (refreshes 22.9 in 22 flushes of 4563, 4256 of them known to "
        f"copy nothing, 4559 on several threads, 0.2 one at a time in 64 before shader writes; "
        f"copies and fills 1.1, the refreshes before copies among them), {snapshots} snapshots, "
        f"1.8 for copies in the card's memory, 1.7 sending the lists (VICTORY_LIGHT_REFRESH is on); "
        f"ahead of these 0.0 waiting for the submission lock, 0.2 planning steps done on the card, "
        f"2.3 waiting for flights, 4.2 the heaps' records and what is swept; at the end 1.9 waiting "
        f"for the heaps' records; asked early by a thread of its own 0 pieces of 2 MiB, 0.0 ms"
    )


def log_with(*lines: str) -> Path:
    handle = tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8")
    handle.write("\n".join(lines) + "\n")
    handle.close()
    return Path(handle.name)


class PercentileTests(unittest.TestCase):
    def test_p99_is_the_nearest_rank_sample_not_an_interpolation(self):
        self.assertEqual(h2h.percentile([float(n) for n in range(1, 101)], 0.99), 99.0)
        self.assertEqual(h2h.median([3.0, 1.0, 2.0]), 2.0)
        self.assertEqual(h2h.percentile([7.0], 1.0), 7.0)


class ParseTests(unittest.TestCase):
    def test_both_runtimes_lines_are_read_alike(self):
        path = log_with(report(1, 120.0, 3900, "leonida_gpu::host"), report(6, 140.0, 3900))
        parsed = h2h.parse(path)
        self.assertEqual([r["draws"] for r in parsed["reports"]], [3900, 3900])
        self.assertEqual(parsed["reports"][0]["ms"], 120.0)
        self.assertEqual(parsed["reports"][0]["preparing"], 105.2)
        self.assertEqual(parsed["reports"][0]["gpu"], 102.0)

    def test_the_world_is_the_first_report_with_a_thousand_draws(self):
        path = log_with(report(1, 16.0, 12), report(20, 120.0, 3900), report(40, 118.0, 3900))
        parsed = h2h.parse(path)
        self.assertEqual(parsed["world"]["draws"], 3900)
        self.assertEqual(parsed["world_reports"], 2)

    def test_a_log_that_never_reaches_the_world_has_no_window(self):
        path = log_with(report(1, 16.0, 12), report(6, 16.0, 13))
        metrics = h2h.window(h2h.parse(path))
        self.assertFalse(metrics["reached_world"])
        self.assertEqual(metrics["samples"], 0)

    def test_the_card_and_its_memory_come_from_their_own_lines(self):
        path = log_with(report(1, 120.0, 3900), busy(1, 95), vram(1, 6300, 7700))
        parsed = h2h.parse(path)
        self.assertEqual(parsed["busy"][0]["busy"], 95)
        self.assertEqual(parsed["vram"][0]["budget"], 6300)
        self.assertEqual(parsed["vram"][0]["used"], 7700)

    def test_a_device_removal_is_carried_through_to_the_window(self):
        path = log_with(report(1, 120.0, 3900), report(70, 120.0, 3900),
                        "2026-12-01T00:00:02.000000Z ERROR victory_gpu::host: device removed")
        metrics = h2h.window(h2h.parse(path))
        self.assertTrue(metrics["device_removed"])

    def test_a_run_that_ends_before_the_window_still_says_why(self):
        path = log_with(report(1, 120.0, 3900),
                        "2026-12-01T00:00:02.000000Z ERROR victory_gpu::host: device removed")
        metrics = h2h.window(h2h.parse(path))
        self.assertEqual(metrics["samples"], 0)
        self.assertTrue(metrics["device_removed"])


class PhaseTests(unittest.TestCase):
    def test_the_preparing_line_is_read_into_its_parts(self):
        parsed = h2h.parse(log_with(report(1, 120.0, 3900), split(1)))
        self.assertEqual(len(parsed["phases"]), 1)
        phase = parsed["phases"][0]
        self.assertEqual(phase["snapshots"], 48.9)
        self.assertEqual(phase["ask"], 13.0)
        self.assertEqual(phase["lists"], 34.6)
        self.assertEqual(phase["refreshes"], 22.9)
        self.assertEqual(phase["flushes"], 22.0)
        self.assertEqual(phase["flights"], 2.3)

    def test_the_parts_use_the_same_window_as_the_frame_line(self):
        lines = [report(100, 120.0, 3900), split(100, 99.0), split(165, 40.0), split(300, 30.0),
                 split(400, 50.0)]
        metrics = h2h.phase_window(h2h.parse(log_with(*lines)))
        # [160, 400): two lines, 40 and 30; the world's own line and 400 are out.
        self.assertEqual(metrics["samples"], 2)
        self.assertEqual(metrics["snapshots"], 30.0)

    def test_the_phase_table_names_the_snapshot_share(self):
        text = h2h.phases_table([("vp-quality-1", {"samples": 2, "ask": 13.0, "put": 2.2,
                                                    "lists": 34.6, "refreshes": 22.9,
                                                    "snapshots": 48.9, "card_copies": 1.8,
                                                    "send": 1.7, "lock": 0.0, "plan": 0.2,
                                                    "flights": 2.3, "heaps": 4.2, "end": 1.9})])
        self.assertIn("| vp-quality-1 | 13.0 | 2.2 | 34.6 | 22.9 | 48.9 |", text)
        self.assertIn("| 48 % |", text)

    def test_a_log_without_the_preparing_line_says_zero_samples(self):
        metrics = h2h.phase_window(h2h.parse(log_with(report(1, 120.0, 3900))))
        self.assertTrue(metrics["reached_world"])
        self.assertEqual(metrics["samples"], 0)


class WindowTests(unittest.TestCase):
    def test_the_window_starts_sixty_seconds_after_the_world_and_lasts_240(self):
        # Reports every 5 s from 100 s to 500 s; the world starts at 100 s.
        lines = [report(100, 120.0, 3900)]
        for step in range(1, 80):
            lines.append(report(100 + 5 * step, 100.0 + step, 3900))
        metrics = h2h.window(h2h.parse(log_with(*lines)))
        # [160, 400): steps 12..59, forty-eight reports (60 s in, 240 s long).
        self.assertEqual(metrics["samples"], 48)
        self.assertEqual(metrics["ms_median"], 100.0 + 35)
        self.assertEqual(metrics["ms_p99"], 100.0 + 59)

    def test_a_window_that_ends_early_reports_the_span_it_has(self):
        lines = [report(100, 120.0, 3900), report(165, 120.0, 3900),
                 report(175, 120.0, 3900), report(178, 120.0, 3900)]
        metrics = h2h.window(h2h.parse(log_with(*lines)))
        self.assertEqual(metrics["samples"], 3)
        self.assertEqual(metrics["window_s"], 18.0)

    def test_the_frames_a_second_are_the_runtimes_own(self):
        lines = [report(0, 200.0, 3900), report(60, 200.0, 3900), report(65, 200.0, 3900)]
        metrics = h2h.window(h2h.parse(log_with(*lines)))
        self.assertEqual(metrics["fps_median"], 5.0)
        self.assertEqual(metrics["ms_median"], 200.0)

    def test_memory_over_the_budget_is_reported_as_the_overrun(self):
        lines = [report(0, 120.0, 3900), report(65, 120.0, 3900),
                 vram(65, 6300, 7700), vram(70, 6300, 6500)]
        metrics = h2h.window(h2h.parse(log_with(*lines)))
        self.assertEqual(metrics["vram_samples"], 2)
        self.assertEqual(metrics["vram_budget_mb"], 6300)
        self.assertEqual(metrics["vram_used_mb"], 7700)
        self.assertEqual(metrics["vram_over_mb"], 1400)


class CaptureTests(unittest.TestCase):
    def test_a_capture_line_gives_its_time_and_frame(self):
        line = ("2026-12-01T00:00:03.000000Z  INFO victory_gpu::capture: frame saved "
                "path=D:/ZZ-box/logs/h2h/caps-v-quality-1\\frame-1950.png")
        got = h2h.captures(log_with(line, report(4, 120.0, 3900)))
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0][1], 1950)
        self.assertTrue(got[0][2].endswith("frame-1950.png"))


class TableTests(unittest.TestCase):
    def test_a_row_carries_every_column_the_report_shows(self):
        metrics = {"name": "v1440-1", "fps_median": 5.8, "ms_median": 169.1, "ms_p99": 1251.5,
                   "draws_median": 3421, "busy_median": 54, "preparing_median": 105.1,
                   "gpu_median": 5.5, "vram_used_mb": 7782, "vram_budget_mb": 6323,
                   "vram_over_mb": 1604, "samples": 42, "device_removed": False}
        head, _, row = h2h.table([metrics]).splitlines()
        self.assertIn("card wait", head)
        self.assertEqual(head.count("|"), 13)  # twelve columns
        self.assertEqual(row.count("|"), 13)
        self.assertIn("VIctory-RDNA, 1440p in and out", row)
        self.assertIn("5.5 ms", row)
        self.assertIn("1604 MB over", row)

    def test_a_run_without_a_card_wait_says_so_instead_of_zero(self):
        text = h2h.table([{"name": "x", "samples": 1}])
        self.assertIn("| x |  | - | - | - | - | - | - | - | - | 1 | no |", text)

    def test_the_warm_ups_stay_out_of_the_table(self):
        text = h2h.table([{"name": "lp-warm", "samples": 1}, {"name": "x", "samples": 1}])
        self.assertNotIn("lp-warm", text)


if __name__ == "__main__":
    unittest.main()
