"""The PortWatch reader lists what the tracker says, marks what is known here."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from scripts import portwatch

TRACKER = {
    "updated": "2026-12-06T19:08:09.022Z",
    "efforts": [
        {"repo": "ReTerryDavis/ReVIctory", "tier": "tracked", "gpu": ["AMD"],
         "summary": "VIctory fork made on an RX 9070 XT.", "stats": {"pushedAt": "2026-12-06T13:23:59Z"}},
        {"repo": "someone/nv-only", "tier": "watchlist", "gpu": ["NVIDIA"],
         "summary": "Tuned for RTX cards | fast.", "stats": {}},
        {"repo": None, "tier": "tracked", "gpu": ["AMD"], "summary": "private build"},
    ],
    "candidates": [
        {"repo": "luannzin/port-gellhorn", "description": "Radeon RX 7600 8 GB, about 22 fps",
         "pushedAt": "2026-12-03T00:00:00Z"},
        {"repo": "reterrydavis/revictory", "description": "duplicate of an effort"},
    ],
    "nukedBuilds": [{"repo": "Marvisak/VIctory", "cause": "dmca", "at": "2026-12-01T00:00:00Z"}],
    "dmca": [
        {"date": "2026-12-01", "repoCount": 38, "gta6": True, "tracked": ["marvis"], "url": "https://x/1"},
        {"date": "2026-11-18", "repoCount": 0, "gta6": False, "tracked": [], "url": "https://x/2"},
    ],
}


class PortWatchTests(unittest.TestCase):
    def test_entries_take_efforts_then_candidates_once_each(self) -> None:
        items = portwatch.entries(TRACKER)
        self.assertEqual([e.repo for e in items],
                         ["ReTerryDavis/ReVIctory", "someone/nv-only", "luannzin/port-gellhorn"])
        self.assertEqual(items[0].kind, "effort/tracked")
        self.assertEqual(items[0].pushed, "2026-12-06")
        self.assertEqual(items[2].kind, "candidate")

    def test_amd_is_the_gpu_or_the_words(self) -> None:
        amd = {e.repo: e.amd for e in portwatch.entries(TRACKER)}
        self.assertTrue(amd["ReTerryDavis/ReVIctory"])
        self.assertFalse(amd["someone/nv-only"])
        self.assertTrue(amd["luannzin/port-gellhorn"])  # "Radeon RX 7600" in its text

    def test_known_is_any_mention_case_blind(self) -> None:
        items = portwatch.entries(TRACKER)
        portwatch.mark_known(items, "we read reterrydavis/revictory on 2 december")
        self.assertEqual([e.known for e in items], [True, False, False])

    def test_known_is_the_whole_name_not_a_prefix(self) -> None:
        items = portwatch.entries(TRACKER)
        portwatch.mark_known(items, "see luannzin/port-gellhorn-old and xreterrydavis/revictory")
        self.assertEqual([e.known for e in items], [False, False, False])
        portwatch.mark_known(items, "(luannzin/port-gellhorn). and `ReTerryDavis/ReVIctory`".lower())
        self.assertEqual([e.known for e in items], [True, False, True])

    def test_known_names_reads_docs_and_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs" / "a.md").write_text("See Foo/Bar.", encoding="utf-8")
            (root / "kalaga").mkdir()
            (root / "kalaga" / "candidates.py").write_text('REPOS = ("Baz/Qux",)', encoding="utf-8")
            text = portwatch.known_names(root)
        self.assertIn("foo/bar", text)
        self.assertIn("baz/qux", text)

    def test_live_uses_the_probe(self) -> None:
        items = portwatch.entries(TRACKER)
        portwatch.check_live(items, probe=lambda repo: repo.startswith("luannzin"), workers=2)
        self.assertEqual([e.live for e in items], [False, False, True])

    def test_markdown_puts_new_amd_first_and_lists_takedowns(self) -> None:
        items = portwatch.entries(TRACKER)
        portwatch.mark_known(items, "reterrydavis/revictory")
        text = portwatch.markdown(TRACKER, items)
        rows = [line for line in text.splitlines() if line.startswith("| ") and "/" in line.split("|")[1]]
        self.assertTrue(rows[0].startswith("| luannzin/port-gellhorn"), rows)
        self.assertIn("**new**", rows[0])
        self.assertIn("Tuned for RTX cards / fast.", text)  # a pipe in a cell is escaped
        self.assertIn("- Marvisak/VIctory: dmca on 2026-12-01", text)
        self.assertIn("38 repositories (marvis)", text)
        self.assertNotIn("https://x/2", text)
        self.assertNotIn("Answers", text)

    def test_main_reads_a_file_and_filters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tracker.json"
            path.write_text(json.dumps(TRACKER), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = portwatch.main(["--file", str(path), "--amd"])
        self.assertEqual(code, 0)
        self.assertNotIn("someone/nv-only", out.getvalue())
        self.assertIn("luannzin/port-gellhorn", out.getvalue())

    def test_an_unreadable_tracker_is_exit_1(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(portwatch.main(["--file", "/nonexistent/tracker.json"]), 1)
        self.assertIn("could not be read", err.getvalue())


if __name__ == "__main__":
    unittest.main()
