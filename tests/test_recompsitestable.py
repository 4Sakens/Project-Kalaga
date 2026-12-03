"""Tests for the M3 table's producer (`scripts/recompsitestable.py`).

No game, no image: the attribution file, the census and the bounds are strings
shaped like the tools' own output.
"""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location(
    "recompsitestable", REPO_ROOT / "scripts" / "recompsitestable.py"
)
recompsitestable = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
sys.modules["recompsitestable"] = recompsitestable
_spec.loader.exec_module(recompsitestable)

SITES = """\
# victory recomp sites: faulting instructions of the title's, by function
f 0x188430 0x1884a8 0x18849c 100 1000000 100 . 0x18849c
f 0x188430 0x1884a8 0x188470 20 200000 20 . 0x188470
f 0 0 0x4e9d821 50 500000 50 . 0x4e9d821
f 0 0 0 7 70000 7 VCRUNTIME140.dll 0x1c26f
"""

CENSUS = {
    "leaves": [{"rva": 0x188430}],
    "rejected": [{"rva": 0x2A0000, "why": "calls out"}],
}

SIZES = "0x188430..0x1884a8\n0x2a0000..0x2a0100\n"


class Table(unittest.TestCase):
    def run_it(self, sites: str = SITES, *args: str):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            sites_path = folder / "sites.txt"
            census_path = folder / "census.json"
            sizes_path = folder / "sizes.txt"
            sites_path.write_text(sites, encoding="utf-8")
            census_path.write_text(json.dumps(CENSUS), encoding="utf-8")
            sizes_path.write_text(SIZES, encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                code = recompsitestable.main(
                    [str(sites_path), "--census", str(census_path),
                     "--sizes", str(sizes_path), "--frames", "100", *args]
                )
        return code, out.getvalue()

    def test_one_function_is_one_row_and_the_gate_is_its_census(self):
        code, out = self.run_it()
        self.assertEqual(code, 0)
        # The two instructions of 0x188430 are one row: 120 faults, 1.2 ms.
        self.assertIn("| `+0x188430` | 120 | 120 | 1.2 | 1.2 | 0.01 | 120 | leaf |", out)
        self.assertEqual(out.count("| `+0x188430`"), 1)

    def test_the_unbounded_and_other_rows_are_counted_but_not_in_the_table(self):
        code, out = self.run_it()
        self.assertEqual(code, 0)
        self.assertIn("outside any .pdata function: 50 faults, 0.5 ms", out)
        self.assertIn("other modules: 7 faults, 0.1 ms", out)
        self.assertNotIn("+0x4e9d821", out)
        self.assertNotIn("VCRUNTIME140", out)

    def test_the_top_limit_keeps_the_largest_own_open(self):
        sites = SITES + "f 0x2a0000 0x2a0100 0x2a0010 10 9000000 10 . 0x2a0010\n"
        code, out = self.run_it(sites, "--top", "1")
        self.assertEqual(code, 0)
        self.assertIn("| `+0x2a0000` | 256 | 10 | 0.1 | 9.0 | 0.09 | 10 | calls out |", out)
        self.assertNotIn("| `+0x188430` |", out)

    def test_the_title_totals_are_the_functions_not_the_file(self):
        code, out = self.run_it()
        self.assertEqual(code, 0)
        self.assertIn("the title's write-watch functions: 1 function, 120 faults, 1.2 ms", out)
        self.assertIn("top 1: 120 faults, 1.2 ms", out)


if __name__ == "__main__":
    unittest.main()
