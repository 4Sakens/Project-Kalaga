"""The patch series' numbering.

Two chats exported a patch as 0161 nine hours apart because "next free" is
prose in two documents; a duplicate number makes `git am`'s order ambiguous
and hides one change behind another's name. The series is applied by glob
order, so the numbers must be unique and the filenames must say a number.
"""

import pathlib
import re
import unittest

SERIES = pathlib.Path(__file__).resolve().parent.parent / "patches" / "rdna"
NAME = re.compile(r"^(\d{4})-.*\.patch$")


class Numbering(unittest.TestCase):
    def test_one_patch_per_number(self):
        seen = {}
        patches = sorted(SERIES.glob("*.patch"))
        self.assertGreater(len(patches), 100, "the series is not where this test thinks")
        for p in patches:
            m = NAME.match(p.name)
            self.assertIsNotNone(
                m, f"{p.name} does not start with a four-digit number"
            )
            n = int(m.group(1))
            self.assertNotIn(
                n,
                seen,
                f"{n:04d} is used by both {seen.get(n)} and {p.name}",
            )
            seen[n] = p.name

    def test_every_patch_is_a_patch(self):
        for p in sorted(SERIES.glob("*.patch")):
            text = p.read_text(encoding="utf-8", errors="replace")
            self.assertIn("\ndiff --git ", text, f"{p.name} has no diff")
            self.assertIn("\nSubject: ", text, f"{p.name} has no subject")


if __name__ == "__main__":
    unittest.main()
