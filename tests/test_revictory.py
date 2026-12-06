"""ReVIctory 0.5.0 + Port Gellhorn's RX 7600 patch as a Kalaga runtime."""

import os
import tempfile
import unittest
from pathlib import Path

from kalaga import config, launch, presets, upstream

TEXT = """\
# A header line.
#
# --- Threads ---

# Threads that translate the game's command lists.
VICTORY_THIN_THREADS=20
# Threads for work the submitting thread waits for.
VICTORY_WIDE_THREADS=10
# Threads that load game data from disk.
VICTORY_DSTORAGE_WORKERS=12

# This card only: up to 2.5 GB of the game's memory on the card.
VICTORY_CARD_WINDOWS_MB=2560
# This card only: textures keep room for those 2.5 GB.
VICTORY_CARD_ROOM_FOR_WINDOWS=1
# FSR draws 1280x720 and shows 1920x1080.
VICTORY_FSR_4K=quality
"""


class GellhornEnvTests(unittest.TestCase):
    def test_lines_keep_the_comment_above_them(self) -> None:
        lines = presets.gellhorn_lines(TEXT)
        self.assertEqual(lines[0][:2], ("VICTORY_THIN_THREADS", "20"))
        self.assertTrue(lines[0][2].startswith("Threads"))
        self.assertTrue(lines[3][2].startswith("This card only"))
        # A blank line ends a comment: the header is no line's reason.
        self.assertNotIn("header", " ".join(why for _, _, why in lines))

    def test_threads_scale_to_this_pc_as_its_launcher_does(self) -> None:
        env = presets.gellhorn_env(TEXT, threads=12)
        self.assertEqual(env["VICTORY_THIN_THREADS"], "8")  # 20 * 12 // 28
        self.assertEqual(env["VICTORY_WIDE_THREADS"], "4")  # 10 * 12 // 28
        self.assertEqual(env["VICTORY_DSTORAGE_WORKERS"], "5")
        tiny = presets.gellhorn_env(TEXT, threads=2)
        self.assertEqual(tiny["VICTORY_WIDE_THREADS"], "2")  # never under 2
        self.assertEqual(tiny["VICTORY_THIN_THREADS"], "2")
        big = presets.gellhorn_env(TEXT, threads=64)
        self.assertEqual((big["VICTORY_THIN_THREADS"], big["VICTORY_WIDE_THREADS"]), ("20", "10"))

    def test_series_s_pins_the_output_and_series_x_drops_the_windows(self) -> None:
        s = presets.gellhorn_env(TEXT, threads=12)
        self.assertEqual(s["VICTORY_OUTPUT"], "1920x1080")
        self.assertEqual(s["VICTORY_CARD_WINDOWS_MB"], "2560")
        self.assertEqual(s["VICTORY_KBM_GTA"], "1")
        x = presets.gellhorn_env(TEXT, threads=12, console="series-x")
        self.assertNotIn("VICTORY_OUTPUT", x)
        self.assertNotIn("VICTORY_CARD_WINDOWS_MB", x)
        self.assertEqual(x["VICTORY_CARD_ROOM_FOR_WINDOWS"], "1")  # as its launcher leaves it

    def test_the_presets_read_the_vendored_file(self) -> None:
        main = presets.get("rx7600-revictory")
        self.assertEqual((main.checkout, main.console), ("revictory", "series-s"))
        for name in ("VICTORY_VIEW_HEAP", "VICTORY_CARD_KEEP_MB", "VICTORY_INPLACE", "VICTORY_FSR_FRAMEGEN"):
            self.assertIn(name, main.env)
        self.assertEqual(main.env["VICTORY_FSR_FRAMEGEN"], "1")
        self.assertEqual(presets.get("rx7600-revictory-nofg").env["VICTORY_FSR_FRAMEGEN"], "0")
        self.assertEqual(presets.get("rx7600-revictory-x").console, "series-x")
        extreme = presets.get("rx7600-revictory-extreme").env
        self.assertEqual((extreme["VICTORY_THIN_THREADS"], extreme["VICTORY_THIN_SPLIT"]), ("6", "1"))
        self.assertEqual(extreme["VICTORY_CARD_WINDOWS_MB"], "2048")
        self.assertEqual(extreme["VICTORY_VIEW_HEAP"], main.env["VICTORY_VIEW_HEAP"])  # the rest is Port Gellhorn's


class SeriesTests(unittest.TestCase):
    def test_the_series_is_pinned_to_revictory_0_5_0(self) -> None:
        series = upstream.load("revictory")
        self.assertEqual(series.commit, "44406e7aafc7b2185bd691c17f81d053223223b9")
        self.assertIn("ReTerryDavis/ReVIctory", series.repo)
        self.assertGreaterEqual(len(series.patches), 1)
        head = series.patches[0].read_text(encoding="utf-8", errors="replace")[:400]
        self.assertTrue(head.startswith("From "), "git am needs a mailbox patch")
        self.assertIn("From: luannzin", head)
        self.assertIn("revictory", upstream.runtimes())


class SavesTests(unittest.TestCase):
    def _cfg(self) -> config.Config:
        return config.Config()

    def test_revictory_gets_its_own_saves_folder(self) -> None:
        saved = dict(os.environ)
        os.environ.pop("VICTORY_DATA_DIR", None)
        try:
            env, notes = launch.victory_env(self._cfg(), presets.get("rx7600-revictory"))
        finally:
            os.environ.clear()
            os.environ.update(saved)
        self.assertEqual(env["VICTORY_DATA_DIR"], launch.revictory_saves_dir())
        self.assertNotEqual(env["VICTORY_DATA_DIR"], launch.shared_saves_dir())
        self.assertFalse(any(n.startswith("warning") for n in notes))

    def test_a_play_saves_folder_is_warned_about(self) -> None:
        cfg = self._cfg()
        with tempfile.TemporaryDirectory() as tmp:
            cfg.launch.extra_env = {"VICTORY_DATA_DIR": str(Path(tmp) / "logs" / "pc-data")}
            _, notes = launch.victory_env(cfg, presets.get("rx7600-revictory"))
        self.assertTrue(any(n.startswith("warning") and "migrates" in n for n in notes), notes)
        # Not for the RDNA presets, which share that folder on purpose.
        _, rdna_notes = launch.victory_env(cfg, presets.get("rx7600-rdna-retail"))
        self.assertFalse(any("migrates" in n for n in rdna_notes))


if __name__ == "__main__":
    unittest.main()
