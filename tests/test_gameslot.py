"""Tests for the shared game-slot queue (no game, no real victory.exe).

The queue's process probes are injected, so every pid here is a fake number in
a set.  Only the lock race starts real child processes, and those only count
integers in a temporary folder.
"""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from kalaga import gameslot

REPO_ROOT = Path(__file__).resolve().parents[1]


class SlotTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.now = 1_000_000.0
        self.alive_pids: set[int] = set()
        self.victory: list[int] = []

    def queue(self, pid: int) -> gameslot.Queue:
        return gameslot.Queue(
            self.root,
            alive=lambda candidate: candidate in self.alive_pids,
            victory_pids=lambda: list(self.victory),
            clock=lambda: self.now,
            sleep=lambda _seconds: None,
            poll=0.0,
            pid=pid,
        )

    def state(self) -> dict:
        import json
        return json.loads((self.root / "state.json").read_text(encoding="utf-8"))


class FifoTests(SlotTestCase):
    def test_queue_is_first_in_first_out(self) -> None:
        self.alive_pids.update({101, 102, 103})
        first, second, third = self.queue(101), self.queue(102), self.queue(103)
        first.join("narrow", 40)
        second.join("memory", 30)
        third.join("geometry", 20)

        status = first.status()
        self.assertEqual([entry.name for entry in status.queue], ["narrow", "memory", "geometry"])
        self.assertIsNone(status.holder)

        # Only the head may take the slot; the others stay waiting.
        self.assertFalse(second.try_acquire())
        self.assertFalse(third.try_acquire())
        self.assertTrue(first.try_acquire())
        status = first.status()
        self.assertEqual(status.holder.name, "narrow")
        self.assertEqual([entry.name for entry in status.queue], ["memory", "geometry"])

        first.release()
        self.assertFalse(third.try_acquire())  # memory is ahead of geometry
        self.assertTrue(second.try_acquire())
        second.release()
        self.assertTrue(third.try_acquire())
        third.release()

        status = third.status()
        self.assertIsNone(status.holder)
        self.assertEqual(status.queue, [])
        self.assertFalse((self.root / "lock").exists())

    def test_a_retry_does_not_double_the_entry(self) -> None:
        self.alive_pids.add(101)
        one = self.queue(101)
        one.join("narrow", 40)
        one.join("narrow", 40)
        self.assertEqual([entry.name for entry in one.status().queue], ["narrow"])

    def test_status_reports_the_holder_and_the_line(self) -> None:
        self.alive_pids.update({101, 102})
        one, two = self.queue(101), self.queue(102)
        one.join("narrow", 40)
        two.join("memory", 30)
        one.try_acquire()
        text = gameslot.format_status(one.status())
        self.assertIn("holder : narrow (pid 101)", text)
        self.assertIn("expected end", text)
        self.assertIn("1. memory (pid 102)", text)


class StaleTests(SlotTestCase):
    def test_a_dead_holder_is_removed(self) -> None:
        self.alive_pids.add(101)
        one = self.queue(101)
        one.join("crashed-agent", 40)
        self.assertTrue(one.try_acquire())
        self.alive_pids.discard(101)  # the process died without releasing

        status = self.queue(102).status()
        self.assertIsNone(status.holder)
        self.assertEqual(status.queue, [])
        self.assertIsNone(self.state()["holder"])

    def test_a_dead_waiting_entry_is_removed_and_does_not_block(self) -> None:
        self.alive_pids.update({101, 102})
        dead = self.queue(102)
        dead.join("gone", 20)
        self.alive_pids.discard(102)

        self.alive_pids.add(101)
        alive = self.queue(101)
        alive.join("here", 40)
        self.assertTrue(alive.try_acquire())
        self.assertEqual(alive.status().holder.name, "here")
        self.assertEqual([entry.name for entry in alive.status().queue], [])

    def test_a_holder_past_twice_its_time_is_reported_not_killed(self) -> None:
        self.alive_pids.add(101)
        one = self.queue(101)
        one.join("slow", 10)
        self.assertTrue(one.try_acquire())

        self.now += 21 * 60  # 21 minutes for a 10-minute expectation
        status = one.status()
        self.assertTrue(status.overdue)
        self.assertEqual(status.holder.pid, 101)  # still the holder
        text = gameslot.format_status(status)
        self.assertIn("OVERDUE", text)
        self.assertIn("reported, not killed", text)


class ReleaseTests(SlotTestCase):
    def test_an_exception_releases_the_slot(self) -> None:
        self.alive_pids.add(101)
        one = self.queue(101)
        with self.assertRaises(RuntimeError):
            with one.hold("narrow", 40):
                raise RuntimeError("the measurement script failed")
        status = one.status()
        self.assertIsNone(status.holder)
        self.assertEqual(status.queue, [])

    def test_ctrl_c_while_waiting_leaves_the_queue(self) -> None:
        self.alive_pids.update({101, 102})
        holder, waiting = self.queue(101), self.queue(102)
        holder.join("holder", 40)
        self.assertTrue(holder.try_acquire())

        def interrupt(_position, _status):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            with waiting.hold("waiting", 20, on_wait=interrupt):
                raise AssertionError("never reached: the slot is held")
        self.assertEqual([entry.name for entry in waiting.status().queue], [])

    def test_an_unknown_victory_exe_blocks_the_next_start(self) -> None:
        self.alive_pids.add(101)
        one = self.queue(101)
        one.join("narrow", 40)
        self.victory = [4321]
        self.assertFalse(one.try_acquire())
        self.assertEqual(one.status().unknown, [4321])
        self.assertIn("outside the queue", gameslot.format_status(one.status()))
        self.victory = []
        self.assertTrue(one.try_acquire())


class AtomicWriteTests(SlotTestCase):
    def test_state_is_replaced_without_leaving_temp_files(self) -> None:
        self.alive_pids.add(101)
        one = self.queue(101)
        one.join("narrow", 40)
        leftovers = [path.name for path in self.root.iterdir() if path.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])
        self.assertEqual(self.state()["queue"][0]["name"], "narrow")

    def test_a_lock_whose_owner_died_is_taken_over(self) -> None:
        import json

        self.alive_pids.add(101)
        (self.root / "lock").write_text(
            json.dumps({"pid": 999_999, "token": "dead", "time": self.now}),
            encoding="utf-8",
        )
        one = self.queue(101)
        one.join("narrow", 40)
        self.assertTrue(one.try_acquire())
        self.assertEqual(one.status().holder.name, "narrow")
        self.assertFalse((self.root / "lock").exists())


class LockRaceTests(SlotTestCase):
    def test_two_processes_racing_for_the_lock_do_not_lose_updates(self) -> None:
        counter = self.root / "counter.txt"
        code = (
            "import sys, time\n"
            "from pathlib import Path\n"
            "from kalaga.gameslot import Queue\n"
            "root = Path(sys.argv[1]); counter = root / 'counter.txt'\n"
            "queue = Queue(root)\n"
            "for _ in range(25):\n"
            "    with queue.locked():\n"
            "        n = int(counter.read_text()) if counter.exists() else 0\n"
            "        time.sleep(0.002)\n"
            "        counter.write_text(str(n + 1))\n"
        )
        workers = [
            subprocess.Popen(
                [sys.executable, "-c", code, str(self.root)],
                cwd=str(REPO_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for n in range(2)
        ]
        try:
            for worker in workers:
                out, err = worker.communicate(timeout=120)
                self.assertEqual(worker.returncode, 0, out + err)
        finally:
            for worker in workers:
                if worker.poll() is None:
                    worker.kill()
                worker.communicate()
        self.assertEqual(int(counter.read_text(encoding="utf-8")), 2 * 25)
        self.assertFalse((self.root / "lock").exists())


class CommandLineTests(SlotTestCase):
    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = gameslot.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_run_passes_the_exit_code_through_and_releases(self) -> None:
        with mock.patch.object(gameslot, "running_victory_pids", lambda: []):
            code, _out, err = self._run([
                "run", "--name", "test", "--minutes", "1", "--dir", str(self.root),
                "--poll", "0.01", "--",
                sys.executable, "-c", "raise SystemExit(7)",
            ])
        self.assertEqual(code, 7, err)
        self.assertIn("slot held by test", err)
        self.assertFalse((self.root / "state.json").is_file()
                         and self.state()["holder"] is not None)

    def test_status_on_an_empty_folder(self) -> None:
        with mock.patch.object(gameslot, "running_victory_pids", lambda: []):
            code, out, _err = self._run(["status", "--dir", str(self.root)])
        self.assertEqual(code, 0)
        self.assertIn("holder : free", out)
        self.assertIn("queue  : empty", out)

    def test_run_without_a_command_is_a_usage_error(self) -> None:
        code, _out, err = self._run(["run", "--name", "x", "--minutes", "1",
                                     "--dir", str(self.root)])
        self.assertEqual(code, 2)
        self.assertIn("after --", err)


class LaunchSlotOptionTests(unittest.TestCase):
    def test_launch_accepts_the_slot_options_and_defaults_to_none(self) -> None:
        from kalaga import cli

        parser = cli.build_parser()
        plain = parser.parse_args(["launch"])
        self.assertIsNone(plain.slot)
        queued = parser.parse_args(["launch", "--slot", "narrow", "--slot-minutes", "25"])
        self.assertEqual(queued.slot, "narrow")
        self.assertEqual(queued.slot_minutes, 25.0)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()


class MainCheckoutTests(unittest.TestCase):
    """Every worktree of the repo shares the main checkout's queue."""

    def test_a_worktree_resolves_to_its_main_checkout(self):
        import tempfile
        from pathlib import Path
        from kalaga.gameslot import main_checkout

        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / "main"
            (main / ".git" / "worktrees" / "topic").mkdir(parents=True)
            wt = Path(tmp) / "topic"
            wt.mkdir()
            (wt / ".git").write_text(f"gitdir: {main / '.git' / 'worktrees' / 'topic'}\n", encoding="utf-8")
            self.assertEqual(main_checkout(wt).resolve(), main.resolve())
            self.assertEqual(main_checkout(main).resolve(), main.resolve())
