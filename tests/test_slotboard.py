"""Tests for the slot board (no game, no network beyond 127.0.0.1).

The frame-line parser, the queue's start estimate, the handoff table and the
``/api/status`` endpoint are checked against temporary folders: the queue state
is written through :mod:`kalaga.gameslot` itself, never by hand.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from kalaga import gameslot

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import slotboard  # noqa: E402  (scripts/ is not a package)


def frame_line(fps: float, draws: int, ms: float = 150.0) -> str:
    """One runtime frame line, with the colour codes the log really carries."""

    return (
        "\x1b[2m2026-11-29T20:00:16.394130Z\x1b[0m \x1b[32m INFO\x1b[0m "
        "\x1b[2mvictory_gpu::host\x1b[0m\x1b[2m:\x1b[0m "
        f"{fps} fps, {ms} ms/frame (131.0 preparing: copies 26.3 ms 16.2 MB; "
        f"0.0 on the GPU; 75.6 copying back 15.8 MB), {draws} draws/frame, "
        "dropped 67 without a host pipeline (0 being made) and 0 indirect"
    )


class FrameLineTests(unittest.TestCase):
    def test_ansi_codes_are_stripped_and_every_frame_is_read(self) -> None:
        text = "\n".join([
            "\x1b[2m2026-11-29T20:00:00Z\x1b[0m some other log line",
            frame_line(6.7, 3676),
            frame_line(7.2, 3871, ms=138.2),
        ])
        frames = slotboard.parse_frame_lines(text)
        self.assertEqual(frames, [(6.7, 3676), (7.2, 3871)])

    def test_only_frames_with_1000_or_more_draws_reach_the_world(self) -> None:
        frames = [(30.0, 21), (30.0, 999), (6.5, 1000), (6.8, 4000)]
        self.assertEqual(slotboard.world_frames(frames), [(6.5, 1000), (6.8, 4000)])
        self.assertIsNone(slotboard.median_world_fps([(30.0, 21), (30.0, 999)]))

    def test_the_median_is_of_the_last_25_world_frames(self) -> None:
        # 30 world frames with fps 1..30 and three title-screen frames mixed
        # in: the last 25 world frames are 6..30, whose median is 18.
        frames = [(float(fps), 3000) for fps in range(1, 31)]
        frames[3:3] = [(30.0, 21), (30.0, 13), (30.0, 21)]
        self.assertEqual(len(slotboard.parse_frame_lines("\n".join(
            frame_line(fps, draws) for fps, draws in frames
        ))), 33)
        self.assertEqual(slotboard.median_world_fps(frames), 18.0)

    def test_fewer_than_25_world_frames_uses_all_of_them(self) -> None:
        self.assertEqual(slotboard.median_world_fps([(6.0, 2000), (8.0, 2500)]), 7.0)


class BuildFolderTests(unittest.TestCase):
    def test_the_worktree_is_the_folder_above_target(self) -> None:
        argv = (
            'D:\\VIctory-RDNA-texmem\\target\\x86_64-pc-windows-gnu\\diag\\'
            'victory.exe run "D:\\GTA 6\\game_scarlett_master.exe" --execute'
        )
        self.assertEqual(slotboard.build_folder(argv), "D:\\VIctory-RDNA-texmem")
        self.assertEqual(slotboard.build_folder(""), "")


class LogSummaryTests(unittest.TestCase):
    def test_head_and_tail_give_time_worktree_duration_and_fps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "victory-20261129-195112.log"
            lines = [
                "# 2026-11-29 19:51:12 victory",
                "# argv: D:\\VIctory-RDNA-rtmem\\target\\x86_64-pc-windows-gnu\\"
                "diag\\victory.exe run game.exe --execute",
                "build          Xbox Series master (b99f876b)",
            ]
            lines += [frame_line(6.8, 4100)] * 30
            log.write_text("\n".join(lines) + "\n", encoding="utf-8")
            started = time.mktime(time.strptime("2026-11-29 19:51:12", "%Y-%m-%d %H:%M:%S"))
            os.utime(log, (started + 600, started + 600))

            summary = slotboard.summarise_log(log)
            self.assertEqual(summary["started"], started)
            self.assertAlmostEqual(summary["duration_seconds"], 600.0, places=3)
            self.assertEqual(summary["worktree"], "VIctory-RDNA-rtmem")
            self.assertEqual(summary["fps"], 6.8)
            self.assertTrue(summary["reached_world"])
            self.assertEqual(summary["draws"], 4100)

    def test_a_run_that_never_reached_the_world_has_no_fps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "victory-20261129-200135.log"
            log.write_text(
                "# 2026-11-29 20:01:35 victory\n"
                "# argv: D:\\VIctory-RDNA-residency\\target\\diag\\victory.exe run game.exe\n"
                + "\n".join(frame_line(30.0, 21) for _ in range(10)) + "\n",
                encoding="utf-8",
            )
            summary = slotboard.summarise_log(log)
            self.assertFalse(summary["reached_world"])
            self.assertIsNone(summary["fps"])


class OutsideTheQueueTests(unittest.TestCase):
    """A game is the holder's own only when the parent chain says so."""

    def test_no_holder_means_every_game_is_outside(self) -> None:
        self.assertTrue(slotboard.outside_the_queue(500, None, {500: 400, 400: 0}))

    def test_a_descendant_of_the_holder_is_the_holders_run(self) -> None:
        parents = {500: 400, 400: 300, 300: 0}
        self.assertFalse(slotboard.outside_the_queue(500, 300, parents))

    def test_another_live_chain_is_running_outside_the_queue(self) -> None:
        parents = {500: 400, 400: 0, 300: 0}
        self.assertTrue(slotboard.outside_the_queue(500, 300, parents))

    def test_a_dead_wrapper_is_not_accused(self) -> None:
        parents = {500: 400, 300: 0}  # 400 has exited; nothing can be proven
        self.assertFalse(slotboard.outside_the_queue(500, 300, parents))

    def test_without_a_snapshot_the_holder_is_trusted(self) -> None:
        self.assertFalse(slotboard.outside_the_queue(500, 300, {}))


class QueueEstimateTests(unittest.TestCase):
    class Entry:
        def __init__(self, minutes: float) -> None:
            self.minutes = minutes

    def test_each_start_is_the_expected_minutes_ahead_summed(self) -> None:
        queue = [self.Entry(10), self.Entry(20), self.Entry(5)]
        starts = slotboard.estimate_starts(1000.0, 300.0, queue)
        self.assertEqual(starts, [1300.0, 1900.0, 3100.0])

    def test_a_free_slot_starts_the_first_entry_now(self) -> None:
        starts = slotboard.estimate_starts(1000.0, 0.0, [self.Entry(15)])
        self.assertEqual(starts, [1000.0])

    def test_an_overdue_holder_does_not_push_the_line_backwards(self) -> None:
        starts = slotboard.estimate_starts(1000.0, -120.0, [self.Entry(10)])
        self.assertEqual(starts, [1000.0])

    def test_an_empty_queue_has_no_starts(self) -> None:
        self.assertEqual(slotboard.estimate_starts(1000.0, 300.0, []), [])


class AgentTableTests(unittest.TestCase):
    TEXT = (
        "# Agent handoff\n\n"
        "## Who is doing what\n\n"
        "| Agent | Topic | Status | Started | Last update | Notes / where the results are |\n"
        "|---|---|---|---|---|---|\n"
        "| Claude (desktop) | Coordination, prompts | ongoing | 2026-11-28 | 2026-11-29 | This file |\n"
        "| Freebuff (memory) | Out-of-memory during loading: the memory account | "
        "started: ported, building, and the three-load A/B is still owed behind "
        "every other agent in the line so this row has to be shortened for the "
        "table to stay readable at a glance | 2026-11-28 19:44 | 2026-11-28 20:20 | "
        "worktree `D:\ndna-mem` |\n"
        "\n"
        "## Upstream news\n\n"
        "- not a table row\n"
    )

    def test_rows_are_read_and_wrapped_rows_are_joined(self) -> None:
        rows = slotboard.parse_agents(self.TEXT)
        self.assertEqual([row["agent"] for row in rows],
                         ["Claude (desktop)", "Freebuff (memory)"])
        self.assertEqual(rows[0]["topic"], "Coordination, prompts")
        self.assertEqual(rows[0]["updated"], "2026-11-29")
        self.assertEqual(rows[0]["notes"], "This file")
        self.assertIn("dna-mem", rows[1]["notes"])
        self.assertIn("Out-of-memory", rows[1]["topic"])

    def test_the_header_and_separator_are_not_rows(self) -> None:
        rows = slotboard.parse_agents(self.TEXT)
        self.assertNotIn("Agent", [row["agent"] for row in rows])

    def test_long_text_is_shortened_but_the_full_text_is_kept(self) -> None:
        rows = slotboard.parse_agents(self.TEXT)
        self.assertLessEqual(len(rows[1]["status_short"]), 170)
        self.assertTrue(rows[1]["status_short"].endswith("\u2026"))
        self.assertIn("started: ported", rows[1]["status"])


class PortTests(unittest.TestCase):
    def test_a_second_board_on_the_same_port_is_refused(self) -> None:
        board = slotboard.Board()
        first, _thread = slotboard.serve(0, board)
        self.addCleanup(first.server_close)
        self.addCleanup(first.shutdown)
        with self.assertRaises(OSError):
            slotboard.make_server(first.server_port, board)


class ApiStatusTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.state_dir = self.root / "gameslot"
        self.log_dir = self.root / "logs"
        self.log_dir.mkdir()
        self.handoff = self.root / "agent-handoff.md"
        self.handoff.write_text(
            "| Agent | Topic | Status | Started | Last update | Notes |\n"
            "|---|---|---|---|---|---|\n"
            "| Slot dashboard | The board | testing | 2026-11-29 | 2026-11-29 | here |\n",
            encoding="utf-8",
        )
        (self.log_dir / "victory-20261129-195112.log").write_text(
            "# 2026-11-29 19:51:12 victory\n"
            "# argv: D:\\VIctory-RDNA-rtmem\\target\\x86_64-pc-windows-gnu\\"
            "diag\\victory.exe run game.exe\n"
            + "\n".join(frame_line(6.8, 4100) for _ in range(30)) + "\n",
            encoding="utf-8",
        )

        # The queue is written by the queue itself, with this live pid so the
        # board's own probe does not prune it.
        queue = gameslot.Queue(
            self.state_dir,
            alive=lambda _pid: True,
            victory_pids=lambda: [],
            clock=time.time,
            pid=os.getpid(),
        )
        queue.join("board-test", 10)
        self.assertTrue(queue.try_acquire())

    def test_api_status_is_valid_json_and_shows_the_queue(self) -> None:
        with mock.patch.dict(os.environ, {"KALAGA_GAMESLOT_DIR": str(self.state_dir)}):
            board = slotboard.Board(log_dir=self.log_dir, handoff=self.handoff)
            self.assertEqual(board.state_dir, self.state_dir)
            server, _thread = slotboard.serve(0, board)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            url = f"http://127.0.0.1:{server.server_port}/api/status"
            with urllib.request.urlopen(url, timeout=30) as response:
                self.assertEqual(response.status, 200)
                self.assertTrue(response.headers["Content-Type"].startswith("application/json"))
                data = json.loads(response.read().decode("utf-8"))

        self.assertIn("holder", data)
        self.assertEqual(data["holder"]["name"], "board-test")
        self.assertEqual(data["holder"]["pid"], os.getpid())
        self.assertFalse(data["holder"]["overdue"])
        self.assertEqual(data["queue"], [])
        self.assertIsInstance(data["processes"], list)
        self.assertEqual(len(data["runs"]), 1)
        self.assertEqual(data["runs"][0]["fps"], 6.8)
        self.assertEqual(data["agents"][0]["agent"], "Slot dashboard")
        self.assertEqual(data["errors"], [])

    def test_the_page_is_served_and_mentions_the_status_endpoint(self) -> None:
        board = slotboard.Board(
            state_dir=self.state_dir, log_dir=self.log_dir, handoff=self.handoff
        )
        server, _thread = slotboard.serve(0, board)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with urllib.request.urlopen(
            f"http://127.0.0.1:{server.server_port}/", timeout=30
        ) as response:
            page = response.read().decode("utf-8")
        self.assertIn("/api/status", page)
        self.assertIn("Kalaga slot board", page)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()


class NoArtInTheRepositoryTests(unittest.TestCase):
    """The page carries no embedded picture: a logo is a local file in logs/."""

    def test_the_page_embeds_no_image(self) -> None:
        import importlib.util
        path = Path(__file__).resolve().parent.parent / "scripts" / "slotboard.py"
        spec = importlib.util.spec_from_file_location("slotboard_art_check", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertNotIn("data:image", module.PAGE)
        self.assertIn('src="/logo"', module.PAGE)
