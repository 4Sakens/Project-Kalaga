"""The per-pass table reader: the window's frames, the shares, the columns."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.gpupasses import main, parse, rank, short, table

HEADER = "# VICTORY_GPU_PASS_TIMES: one line per title command list, frame 400-frame window\n# frame\tindex\tms\tdraws\tdispatches\tcopies\ttargets\tshaders\tfirst pipeline\n"


def row(frame: int, index: int, ms: float, first: str, pipelines: str = "", targets: str = "-", draws: int = 0, copies: int = 0) -> str:
    pipelines = pipelines or first
    return f"{frame}\t{index}\t{ms:.3f}\t{draws}\t0\t{copies}\t{targets}\t{pipelines}\t{first}\n"


class GpuPassesTests(unittest.TestCase):
    def written(self, body: str) -> Path:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "passes.tsv"
        path.write_text(HEADER + body, encoding="utf-8")
        return path

    def test_a_pass_is_averaged_over_the_windows_frames_not_its_own(self) -> None:
        # Eight ms in one frame of four is two ms a frame, and its share is of
        # the window's twelve, not of the eight it took when it ran.
        path = self.written(
            row(1, 0, 8.0, "[compute aaaa]") + row(2, 0, 4.0, "[compute bbbb]") + row(3, 0, 4.0, "[compute bbbb]") + row(4, 0, 4.0, "[compute bbbb]")
        )
        rows, done = parse(path)
        self.assertEqual(len(rows), 4)
        self.assertFalse(done)
        ranked = rank(rows, "first")
        top, second = ranked
        # bbbb: 12 ms over the window's 4 frames is 3 a frame, 60 % of its 20.
        self.assertEqual(top["first"], "[compute bbbb]")
        self.assertAlmostEqual(top["ms"], 3.0)
        self.assertAlmostEqual(top["share"], 12.0 / 20.0)
        self.assertEqual(top["frames"], 3)
        # aaaa: 8 ms in 1 frame is 2 a frame, not the 8 it took when it ran.
        self.assertEqual(second["first"], "[compute aaaa]")
        self.assertAlmostEqual(second["ms"], 2.0)
        self.assertAlmostEqual(second["share"], 8.0 / 20.0)
        self.assertEqual(second["frames"], 1)

    def test_the_table_prints_the_frames_and_the_time_when_it_runs(self) -> None:
        path = self.written(row(1, 0, 8.0, "[compute aaaa]") + row(2, 0, 4.0, "[compute bbbb]") + row(3, 0, 4.0, "[compute bbbb]"))
        rows, _ = parse(path)
        text = table(rank(rows, "first"), 2, 3)
        self.assertIn("| frames |", text)
        self.assertIn("| 1 | 2.67 |", text)  # aaaa: 8 ms in 1 of 3 frames
        self.assertIn("| 2 | 2.67 |", text)  # bbbb: 8 ms over 2 of 3
        self.assertIn("| 8.00 |", text)  # aaaa's own average when it runs
        self.assertIn("| 4.00 |", text)  # bbbb's, over its two

    def test_a_set_groups_by_every_stage_not_the_first(self) -> None:
        body = row(1, 0, 4.0, "[mesh aaaa, pixel 1111]", pipelines="[mesh aaaa, pixel 1111];[compute cccc]") + row(
            2, 0, 4.0, "[mesh aaaa, pixel 1111]", pipelines="[mesh aaaa, pixel 1111];[compute dddd]"
        )
        rows, _ = parse(self.written(body))
        self.assertEqual(len(rank(rows, "first")), 1)
        self.assertEqual(len(rank(rows, "set")), 2)

    def test_the_done_trailer_is_read_and_a_short_shader_list_is_trimmed(self) -> None:
        path = self.written(row(1, 0, 1.0, "[vertex aaaa, pixel bbbb]", pipelines="[vertex aaaa, pixel bbbb];[compute cccc];[compute dddd]") + "# done: 1 frames of the world\n")
        rows, done = parse(path)
        self.assertTrue(done)
        self.assertEqual(short(rows[0][7], 2), "[vertex aaaa, pixel bbbb];[compute cccc];+1 more")
        self.assertEqual(short(rows[0][7], 0), rows[0][7])
        self.assertEqual(short("-", 2), "-")

    def test_a_missing_file_is_an_error(self) -> None:
        with TemporaryDirectory() as directory:
            missing = str(Path(directory) / "none.tsv")
            self.assertEqual(main(["read", missing]), 2)

    def test_the_json_has_the_frames_and_the_share(self) -> None:
        path = self.written(row(1, 0, 2.0, "[compute aaaa]", targets="1920x1080 f10"))
        rows, _ = parse(path)
        ranked = rank(rows, "first")
        self.assertEqual(ranked[0]["targets"], "1920x1080 f10")
        self.assertAlmostEqual(ranked[0]["share"], 1.0)


if __name__ == "__main__":
    unittest.main()
