"""Tests for the PC key and mouse prompt movie (`kalaga.promptmovie`).

Run from the repository root:

    python -m unittest discover -s tests -v

No game file is needed: a stand-in for the title's movie is built by the same writer (it exports the
same 38 sprites), and the archive is a few bytes of junk around its zlib stream.
"""

from __future__ import annotations

import os
import re
import tempfile
import unittest
import zlib
from pathlib import Path

from kalaga import promptgfx, promptmovie, promptpics

# What each Xbox glyph shows on this project's key map (`victory-gpu/src/keymap.rs`, default_map).
EXPECTED = {
    4: ("key", "^"), 5: ("key", "v"), 6: ("key", "<"), 7: ("key", ">"),
    8: ("cluster", "^", ("<", "v", ">")), 9: ("cluster", "^", ("<", "v", ">")),
    10: ("pair", "^", "v", "v"), 11: ("pair", "<", ">", "h"),
    12: ("key", "W"), 13: ("key", "S"), 14: ("key", "A"), 15: ("key", "D"), 16: ("wide", "CTRL"),
    17: ("cluster", "W", ("A", "S", "D")), 18: ("pair", "W", "S", "v"), 19: ("pair", "A", "D", "h"),
    20: ("cluster", "W", ("A", "S", "D")),
    21: ("mouse", "move"), 22: ("mouse", "move"), 23: ("mouse", "move"), 24: ("mouse", "move"),
    25: ("key", "C"), 26: ("mouse", "move"), 27: ("mouse", "updown"), 28: ("mouse", "leftright"),
    29: ("mouse", "move"),
    30: ("wide", "ENTER"), 31: ("key", "R"), 32: ("wide", "SPACE"), 33: ("key", "F"),
    34: ("wide", "TAB"), 35: ("mouse", "right"), 36: ("key", "Q"), 37: ("mouse", "left"),
    38: ("key", "ESC"), 39: ("key", "V"),
    58: ("cluster", "W", ("A", "S", "D")), 59: ("mouse", "move"),
}

# A map file for the tests: a letter, a wide name, an F key, a stick to a key, an arrow, and a line
# the movie cannot draw (the middle mouse button has no drawing), plus a pad it does not know.
KEYMAP = """\
# a rebind
A = Tab
B = F5
X = Space, Enter
LeftStickUp = I
Up = F1
RT = MouseMiddle
Trigger = Enter
"""


class Built(unittest.TestCase):
    """One movie, built once: the stand-in archive, the replacement, and their lengths."""

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="kalaga_promptmovie_"))
        cls.table = promptmovie.table_for(promptmovie.DEFAULT_KEYS)
        cls.pictures = promptpics.builtin(cls.table)
        glyphs = promptpics.trace(cls.pictures)
        cls.movie = promptpics.build(glyphs, 28148)
        assert len(cls.movie) == 28148, len(cls.movie)
        # A stand-in for the title's archive: the movie as one zlib stream, off any alignment, with
        # other bytes around it (the scan must not care where the stream is).
        cls.offset = 12345
        cls.archive = cls.dir / "data.rpf"
        cls.archive.write_bytes(b"9FPR" + b"\x00" * (cls.offset - 4) + zlib.compress(cls.movie, 9) + b"\x00" * 777)
        # The scan, the build and the drawn-back check run once for the whole class.
        cls.built = promptmovie.build(cls.archive)

    @classmethod
    def tearDownClass(cls):
        import shutil

        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_the_built_in_set_covers_every_slot_the_title_has(self):
        self.assertEqual(sorted(self.pictures), sorted(promptgfx.GLYPHS))
        self.assertEqual(len(self.pictures), 38)

    def test_the_key_map_is_this_project_s_not_the_upstream_one(self):
        self.assertEqual(self.table, EXPECTED)
        # The labels of the pad's buttons are the first keys of victory-gpu's table: Enter confirms
        # as A, R reloads as B, Space jumps as X, F enters vehicles as Y, Tab is the weapon wheel,
        # Q is cover, Ctrl crouches, C looks behind, Esc pauses and V changes the camera.
        self.assertEqual(promptmovie.DEFAULT_KEYS["A"], ("wide", "ENTER"))
        self.assertEqual(promptmovie.DEFAULT_KEYS["B"], ("key", "R"))
        self.assertEqual(promptmovie.DEFAULT_KEYS["X"], ("wide", "SPACE"))
        self.assertEqual(promptmovie.DEFAULT_KEYS["Y"], ("key", "F"))
        self.assertEqual(promptmovie.DEFAULT_KEYS["L3"], ("wide", "CTRL"))
        self.assertEqual(promptmovie.DEFAULT_KEYS["LT"], ("mouse", "right"))  # LT is the right button
        self.assertEqual(promptmovie.DEFAULT_KEYS["RT"], ("mouse", "left"))  # RT is the left

    def test_a_map_file_s_first_keys_take_the_places_of_the_defaults(self):
        table, notes = promptmovie.builtin_table(KEYMAP)
        self.assertEqual(table[30], ("wide", "TAB"), "A = Tab")
        self.assertEqual(table[31], ("key", "F5"), "B = F5")
        self.assertEqual(table[32], ("wide", "SPACE"), "X = Space, Enter: the first key")
        self.assertEqual(table[12], ("key", "I"), "LeftStickUp = I")
        self.assertEqual(table[17][1], "I", "the stick's cluster shows it too")
        self.assertEqual(table[18][1], "I", "and its pair")
        self.assertEqual(table[4], ("key", "F1"), "Up = F1")
        self.assertEqual(table[8][1], "F1", "the d-pad's cluster follows the arrow")
        self.assertEqual(table[37], ("mouse", "left"), "an undrawable key keeps RT's default")
        self.assertEqual(len(notes), 2, notes)  # MouseMiddle, and the unknown pad
        self.assertTrue(any("MouseMiddle" in n for n in notes))
        self.assertTrue(any("Trigger" in n for n in notes))
        # Everything else is untouched.
        for n, cap in EXPECTED.items():
            if n not in (4, 8, 9, 10, 12, 17, 18, 20, 30, 31, 32, 58):
                self.assertEqual(table[n], cap, "N %d" % n)

    def test_a_cap_is_drawn_only_for_a_key_the_font_has(self):
        self.assertEqual(promptmovie.cap_for("Enter"), ("wide", "ENTER"))
        self.assertEqual(promptmovie.cap_for("esc"), ("wide", "ESC"))
        self.assertEqual(promptmovie.cap_for("r"), ("key", "R"))
        self.assertEqual(promptmovie.cap_for("F12"), ("wide", "F12"))
        self.assertEqual(promptmovie.cap_for("1"), ("key", "1"))
        self.assertEqual(promptmovie.cap_for("Backspace"), ("wide", "BKSP"))
        self.assertEqual(promptmovie.cap_for("MouseLeft"), ("mouse", "left"))
        self.assertIsNone(promptmovie.cap_for("MouseMiddle"))
        self.assertIsNone(promptmovie.cap_for("Numpad5"))

    def test_every_glyph_is_drawn_inside_the_xbox_glyph_it_replaces(self):
        for n, (w, h, rgba) in sorted(self.pictures.items()):
            inside, covered, xbox = promptpics.footprint(n, w, h, rgba)
            self.assertTrue(inside, "N %d draws outside its Xbox glyph" % n)
            self.assertLessEqual(covered, xbox, "N %d covers more than its Xbox glyph" % n)

    def test_the_movie_keeps_the_title_s_exports_and_length(self):
        tags, _ = promptgfx.read_tags(self.movie)
        names = promptgfx.exports_of(tags)
        self.assertEqual(sorted(names.values()), sorted(promptgfx.GLYPHS))
        self.assertEqual(self.movie[:3], b"GFX")
        self.assertEqual(int.from_bytes(self.movie[4:8], "little"), len(self.movie))

    def test_the_archive_s_stream_is_found_by_what_it_exports(self):
        at, movie = promptmovie.find_movie(self.archive)
        self.assertEqual(at, self.offset)
        self.assertEqual(movie, self.movie)
        # And read by the offset it was found at.
        self.assertEqual(promptmovie.read_stream(self.archive, at, 28148), self.movie)

    def test_the_replacement_is_built_over_the_title_s_movie(self):
        place, base, data, pictures, notes = self.built
        self.assertEqual(place, ("data.rpf", self.offset, 28148))
        self.assertEqual(len(data), len(base))
        self.assertEqual(notes, [])
        tags, _ = promptgfx.read_tags(data)
        self.assertEqual(sorted(promptgfx.exports_of(tags).values()), sorted(promptgfx.GLYPHS))
        # The title's non-drawing tags are kept as they are (its ActionScript, export and class
        # tables), which is what makes the replacement run in its player.
        kept = lambda d: [(code, body) for code, body in promptgfx.read_tags(d)[0] if code not in (32, 39)]
        self.assertEqual(kept(data), kept(base))
        self.assertEqual(sorted(pictures), sorted(promptgfx.GLYPHS))

    def test_the_drawn_back_glyphs_match_their_pictures(self):
        _, _, data, pictures, _ = self.built
        shares = promptmovie.differs(data, pictures)
        self.assertEqual(sorted(shares), sorted(pictures))
        self.assertLess(max(shares.values()), 0.01, "a glyph differs from its picture by over 1 %")

    def test_the_meta_round_trips_and_is_what_the_runtime_reads(self):
        place = ("data.rpf", 0x117D7000, 28148)
        text = promptmovie.meta_text(place)
        self.assertEqual(promptmovie.parse_meta(text), place)
        self.assertIn("offset = 0x117d7000", text)
        self.assertIn("inflated = 28148", text)
        self.assertEqual(promptmovie.parse_meta("archive = common.rpf\noffset = 4096\ninflated = 7\n"),
                         ("common.rpf", 4096, 7))
        with self.assertRaises(promptmovie.PromptMovieError):
            promptmovie.parse_meta("archive = data.rpf\noffset = 1\n")
        with self.assertRaises(promptmovie.PromptMovieError):
            promptmovie.parse_meta("archive = data.rpf\noffset = 1\ninflated = 2\nwhat = 3\n")

    def test_prepare_writes_the_movie_beside_its_meta(self):
        out = self.dir / "beside"
        said = []
        note = promptmovie.prepare(self.archive, out, log=said.append)
        self.assertIn("28148 bytes", note)
        self.assertIn("worst glyph", note)
        self.assertEqual(said, [], "the default map asks for nothing the movie cannot draw")
        _, _, replacement, _, _ = self.built
        movie = (out / promptmovie.MOVIE_NAME).read_bytes()
        self.assertEqual(movie, replacement, "what prepare writes is the movie built over the title's")
        self.assertEqual(len(movie), len(self.movie))
        meta = (out / promptmovie.META_NAME).read_text(encoding="utf-8")
        self.assertEqual(promptmovie.parse_meta(meta), ("data.rpf", self.offset, 28148))
        self.assertNotIn("9FPR", meta, "the meta names the stream, not the archive's bytes")

    def test_prepare_bakes_a_map_file_in_and_reports_what_it_cannot_draw(self):
        out = self.dir / "rebound"
        said = []
        note = promptmovie.prepare(self.archive, out, keymap=KEYMAP, log=said.append)
        self.assertIn("28148 bytes", note)
        self.assertEqual(len(said), 2, said)
        _, _, data, _, _ = promptmovie.build(self.archive, keymap=KEYMAP)
        placed = promptpics.read_movie(data)
        # The tab cap is wider than the square one the default draws for R: the override reached
        # the movie's sprites, not just the table.
        self.assertNotEqual(placed[31], placed[30])
        self.assertEqual((out / promptmovie.MOVIE_NAME).read_bytes(), data)

    def test_a_file_without_the_movie_is_reported_not_guessed(self):
        other = self.dir / "other.rpf"
        other.write_bytes(b"9FPR" + b"\x00" * 4096)
        with self.assertRaises(promptmovie.PromptMovieError):
            promptmovie.find_movie(other)
        with self.assertRaises(promptmovie.PromptMovieError):
            promptmovie.read_stream(self.archive, self.offset, 28149)
        with self.assertRaises(promptmovie.PromptMovieError):
            promptmovie.prepare(self.dir / "missing.rpf", self.dir / "out")

    def test_the_pictures_are_pngs_this_tool_writes_and_reads(self):
        for n in (30, 35, 16):
            png = promptpics.write_png(*self.pictures[n])
            self.assertEqual(promptpics.read_png(png), self.pictures[n])


class KeyMap(unittest.TestCase):
    """The movie's keys are the ones `keymap.rs` presses: a default-map change must not leave them
    showing a key that does nothing. Skipped where the runtime is not checked out beside this repo."""

    PADS = {"Lb": "LB", "Rb": "RB", "Lt": "LT", "Rt": "RT", "L3": "L3", "R3": "R3",
            "Up": "Up", "Down": "Down", "Left": "Left", "Right": "Right", "View": "View", "Menu": "Menu",
            "LeftStickUp": "LeftStickUp", "LeftStickDown": "LeftStickDown",
            "LeftStickLeft": "LeftStickLeft", "LeftStickRight": "LeftStickRight",
            "RightStick": "RightStick"}
    CODES = {0x0D: "Enter", 0x20: "Space", 0x09: "Tab", 0x1B: "Esc", 0x08: "Backspace",
             0x26: "Up", 0x28: "Down", 0x25: "Left", 0x27: "Right",
             0xA0: "LShift", 0xA1: "RShift", 0xA2: "LCtrl", 0xA3: "RCtrl"}

    @staticmethod
    def keymap_rs():
        for folder in (os.environ.get("VICTORY_RDNA"), str(Path(__file__).resolve().parents[2] / "VIctory-RDNA"),
                       "D:/VIctory-RDNA"):
            if folder and (Path(folder) / "crates/victory-gpu/src/keymap.rs").is_file():
                return Path(folder) / "crates/victory-gpu/src/keymap.rs"
        return None

    def first_key(self, expression):
        """The name of the first key of a `vec![Key::Vk(...), ...]` row."""
        expression = expression.strip()
        if expression.startswith("Key::Vk("):
            inner = expression[len("Key::Vk("):expression.index(")")]
            if inner.startswith("b'"):  # Vk(b'R') is a letter's virtual-key code
                return inner[2]
            return self.CODES[int(inner, 0)]
        return expression[len("Key::"):]  # MouseRight, MouseLeft, MouseMove

    def test_the_movie_s_keys_are_keymap_rs_default_map(self):
        source = self.keymap_rs()
        if source is None:
            self.skipTest("no VIctory-RDNA checkout to read keymap.rs from")
        text = source.read_text(encoding="utf-8")
        body = text[text.index("pub fn default_map()"):text.index("pub fn ", text.index("pub fn default_map()") + 10)]
        rows = re.findall(r"\(Pad::(\w+), vec!\[(.*?)\]\)", body)
        self.assertGreaterEqual(len(rows), 20, "default_map's rows were not found")
        checked = 0
        for pad, expression in rows:
            name = self.PADS.get(pad, pad)
            key = self.first_key(expression)
            cap = promptmovie.cap_for(key)
            self.assertIsNotNone(cap, "the movie cannot draw %s = %s" % (name, key))
            self.assertEqual(cap[1], promptmovie.DEFAULT_KEYS[name][1],
                             "%s shows %r in the movie, %r is keymap.rs's first key" % (name, promptmovie.DEFAULT_KEYS[name][1], key))
            self.assertEqual(cap[0] == "mouse", promptmovie.DEFAULT_KEYS[name][0] == "mouse",
                             "%s is a mouse in one table and a key in the other" % name)
            checked += 1
        self.assertEqual(checked, len(promptmovie.DEFAULT_KEYS), "every pad input of the default map is checked")


if __name__ == "__main__":
    unittest.main()
