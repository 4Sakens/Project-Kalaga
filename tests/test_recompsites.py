"""Tests for the recomp hot list's reader (`scripts/recompsites.py`).

No game, no image: the attribution file is a string shaped like the runtime's
own lines, which is what the reader is for.
"""

from __future__ import annotations

import importlib.util
import io
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import tempfile

REPO_ROOT = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location("recompsites", REPO_ROOT / "scripts" / "recompsites.py")
recompsites = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
sys.modules["recompsites"] = recompsites
_spec.loader.exec_module(recompsites)

# One small function in the title's own image, two instructions; one fault
# from outside every title image (a module name and an offset); one D3D12.X
# call site.
SITES = """\
# victory recomp sites: faulting instructions of the title's, by function,
# and sampled D3D12.X call sites. f <function start> <function end> <rip rva> <faults> <own open ns> <blocks opened>
# c <api> <function start> <function end> <caller rva> <samples>
# counted: the measured benchmark window only when VICTORY_BENCH asks for one
# functions 299257; call samples 1 in 16; dropped 0
f 0x188430 0x1884a8 0x18849c 13033 1046900000 13033 . 0x18849c
f 0x188430 0x1884a8 0x188470 4 400000 4 . 0x188470
f 0 0 0 100233 1501750000 100233 victory-image-cb71456919aada87.dll 0x1c96b
f 0 0 0 7 70000 7 victory-image-cb71456919aada87.dll 0x1c365
c Map 0xba3770 0xba37a0 0xba3781 4948
c Map 0x188430 0x1884a8 0x18849c 64
c SetGraphicsRootDescriptorTable 0x4d9efd0 0x4d9f200 0x4d9f040 12
"""


class Reader(unittest.TestCase):
    def read(self, text: str = SITES, *args: str):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sites.txt"
            path.write_text(text, encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                code = recompsites.main([str(path), *args])
        return code, out.getvalue()

    def test_the_instructions_of_one_function_are_one_row(self):
        functions, sites, calls, _ = recompsites.parse(_write(SITES))
        # The title's two instructions are one function; each module+offset
        # outside it is its own function (there is no .pdata for those).
        self.assertEqual(len(functions), 3)
        (module, begin, end), row = next((k, v) for k, v in functions.items() if k[1] == 0x188430)
        self.assertEqual((module, begin, end), (".", 0x188430, 0x1884A8))
        self.assertEqual(row["faults"], 13_037)
        self.assertEqual(row["opened"], 13_037)
        self.assertEqual(len(row["sites"]), 2)

    def test_an_instruction_outside_every_image_keeps_its_module(self):
        functions, sites, _, _ = recompsites.parse(_write(SITES))
        row = functions[("victory-image-cb71456919aada87.dll", 0x1C96B, 0)]
        self.assertEqual(row["faults"], 100_233)
        self.assertIn(("victory-image-cb71456919aada87.dll", 0x1C96B), sites)

    def test_calls_are_ranked_by_samples(self):
        _, _, calls, _ = recompsites.parse(_write(SITES))
        self.assertEqual(calls[("Map", ".", 0xBA3770)], 4_948)
        self.assertEqual(calls[("SetGraphicsRootDescriptorTable", ".", 0x4D9EFD0)], 12)

    def test_the_table_names_the_module_and_the_milliseconds_a_frame(self):
        code, out = self.read(SITES, "--frames", "120")
        self.assertEqual(code, 0)
        self.assertIn("victory-image-cb71456919aada87.dll+0x1c96b", out)
        self.assertIn("the window's write-watch faults: 113,277", out)
        # 1,501.75 ms of it outside every title image over 120 frames.
        self.assertIn("12.51", out)

    def test_the_totals_say_which_faults_are_the_title_functions(self):
        code, out = self.read(SITES)
        self.assertEqual(code, 0)
        # 13,037 in the title's one function; 100,240 in the other module.
        self.assertIn("of it: the title's functions 13,037 (1,047.3 ms)", out)
        self.assertIn("title instructions outside a function 0 (0.0 ms)", out)
        self.assertIn("other modules 100,240", out)

    def test_a_title_instruction_outside_a_function_is_not_named_as_one(self):
        text = SITES + "f 0 0 0x4e9d821 5 5000 5 . 0x4e9d821\n"
        functions, _, _, _ = recompsites.parse(_write(text))
        key = next(k for k in functions if k[0] == "." and not k[2])
        self.assertEqual(recompsites.label(key), "-+0x4e9d821 (outside a function)")
        self.assertIsNone(recompsites.describe(key)["start"])
        self.assertFalse(recompsites.describe(key)["bounded"])
        code, out = self.read(text)
        self.assertEqual(code, 0)
        self.assertIn("-+0x4e9d821 (outside a function)", out)
        self.assertIn("title instructions outside a function 5 (0.0 ms)", out)

    def test_the_chain_names_the_calls_a_function_makes(self):
        functions, _, calls, _ = recompsites.parse(_write(SITES))
        row = functions[(".", 0x188430, 0x1884A8)]
        self.assertEqual(row["faults"], 13_037)
        # The call samples that name this function are its chain.
        self.assertEqual([(a, n) for (a, m, b), n in calls.items() if b == 0x188430], [("Map", 64)])
        code, out = self.read(SITES, "--chain")
        self.assertEqual(code, 0)
        self.assertIn("the D3D12.X calls each of the top functions makes", out)
        self.assertIn("Map 64", out)

    def test_json_holds_every_table(self):
        code, out = self.read(SITES, "--json")
        self.assertEqual(code, 0)
        import json

        data = json.loads(out)
        self.assertEqual(len(data["functions"]), 3)
        self.assertEqual(len(data["instructions"]), 4)
        self.assertEqual(data["calls"][0]["api"], "Map")
        self.assertEqual(data["functions"][0]["open_ms"], 1_501.75)
        # Every function carries the chain, empty where no sample landed.
        self.assertTrue(all("chain" in row for row in data["functions"]))
        by_label = {row["label"]: row for row in data["functions"]}
        self.assertEqual(by_label["-+0x188430"]["chain"], [{"api": "Map", "samples": 64}])
        self.assertTrue(by_label["-+0x188430"]["bounded"])

    def test_an_empty_file_is_an_error_not_an_empty_table(self):
        code, out = self.read("# nothing yet\n")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")

    def test_a_missing_file_says_so(self):
        with tempfile.TemporaryDirectory() as folder:
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                code = recompsites.main([str(Path(folder) / "absent.txt")])
        self.assertEqual(code, 1)


def _write(text: str) -> Path:
    path = Path(tempfile.mkdtemp()) / "sites.txt"
    path.write_text(text, encoding="utf-8")
    return path


if __name__ == "__main__":
    unittest.main()
