"""Tests for the recomp verify report's reader (`scripts/recompverify.py`).

No game and no image: the report is a string shaped like the loader's own
lines, which is what the reader is for.
"""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import tempfile

REPO_ROOT = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location(
    "recompverify", REPO_ROOT / "scripts" / "recompverify.py"
)
recompverify = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
sys.modules["recompverify"] = recompverify
_spec.loader.exec_module(recompverify)

# Three functions: one compared to the limit, one with fewer calls than the
# limit (every call compared), one declined for a dynamic write but still
# called; one mismatch with its register and its inputs.
REPORT = """\
recomp verify: limit=1000
rva end calls checked mismatches disabled contended skipped ns ranges dynamic note
0x4e95290 0x4e95340 428123 1000 0 0 2 0 8123456 3 2 dynamic-reads
0x596110 0x5961a0 631 631 0 0 0 0 123456 4 0 -
0x7981d0 0x798260 12 0 1 1 0 0 98765 2 1 dynamic-write
totals functions=3 calls=428766 checked=1631 mismatches=1 disabled=1 contended=2 skipped=0 ns=8346677
mismatch rva=0x7981d0 call=3 reg=rbx expected=0x11 got=0x22
inputs rva=0x7981d0 call=3 rax=0x1 rcx=0x2 flags=0x202 mxcsr=0x1f80
"""


class ParseTests(unittest.TestCase):
    def parse(self, text: str) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recomp-verify.txt"
            path.write_text(text, encoding="utf-8")
            return recompverify.parse(path)

    def test_the_limit_the_rows_and_the_totals(self):
        parsed = self.parse(REPORT)
        self.assertEqual(parsed["limit"], 1000)
        self.assertEqual(len(parsed["rows"]), 3)
        first = parsed["rows"][0]
        self.assertEqual(first["rva"], 0x4E95290)
        self.assertEqual(first["calls"], 428123)
        self.assertEqual(first["checked"], 1000)
        self.assertEqual(first["note"], "dynamic-reads")
        self.assertEqual(parsed["rows"][1]["note"], "")
        self.assertEqual(parsed["totals"]["mismatches"], 1)
        self.assertEqual(len(parsed["details"]), 2)

    def test_the_header_is_not_a_row(self):
        parsed = self.parse(REPORT)
        self.assertTrue(all("rva" in row and isinstance(row["rva"], int) for row in parsed["rows"]))

    def test_an_empty_report_is_not_an_error(self):
        parsed = self.parse("")
        self.assertEqual(parsed["limit"], 0)
        self.assertEqual(parsed["rows"], [])


class SummaryTests(unittest.TestCase):
    def summary(self, text: str = REPORT) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recomp-verify.txt"
            path.write_text(text, encoding="utf-8")
            return recompverify.summarise(recompverify.parse(path))

    def test_a_function_at_the_limit_is_complete(self):
        summary = self.summary()
        first = summary["functions"][0]
        self.assertEqual(first["expected"], 1000)
        self.assertTrue(first["complete"])
        self.assertEqual(first["status"], "verified to the limit (dynamic reads)")

    def test_fewer_calls_than_the_limit_verifies_every_call(self):
        summary = self.summary()
        second = summary["functions"][1]
        self.assertEqual(second["expected"], 631)
        self.assertTrue(second["complete"])
        self.assertEqual(second["status"], "verified every call")

    def test_a_declined_function_is_counted_separately(self):
        summary = self.summary()
        third = summary["functions"][2]
        self.assertFalse(third["verified"])
        self.assertEqual(third["status"], "declined (dynamic-write)")
        self.assertEqual(summary["declined_functions"], 1)
        self.assertEqual(summary["admitted_functions"], 2)
        self.assertTrue(summary["complete"], "a declined function is not an incomplete one")

    def test_a_function_short_of_the_limit_is_incomplete(self):
        text = REPORT.replace("0x596110 0x5961a0 631 631", "0x596110 0x5961a0 631 17")
        summary = self.summary(text)
        self.assertFalse(summary["complete"])
        self.assertEqual(summary["incomplete"], [0x596110])

    def test_mismatches_and_disabled_functions_are_summed(self):
        summary = self.summary()
        self.assertEqual(summary["mismatches"], 1)
        self.assertEqual(summary["disabled"], 1)
        self.assertEqual(summary["checked"], 1631)
        self.assertAlmostEqual(summary["ns_per_check"], summary["ns"] / summary["checked"], places=3)

    def test_a_contended_call_is_reported_not_counted_as_checked(self):
        summary = self.summary()
        self.assertEqual(summary["functions"][0]["contended"], 2)
        self.assertEqual(summary["functions"][0]["checked"], 1000)

    def test_a_report_that_compared_nothing_is_not_complete(self):
        text = (
            "recomp verify: limit=1000\n"
            "rva end calls checked mismatches disabled contended skipped ns ranges dynamic note\n"
            "0x43d6eb0 0x43d6ee7 0 0 0 0 0 0 0 6 0 -\n"
            "totals functions=1 calls=0 checked=0 mismatches=0 disabled=0 "
            "contended=0 skipped=0 ns=0\n"
        )
        summary = self.summary(text)
        self.assertFalse(summary["complete"])
        self.assertTrue(summary["empty"])

    def test_a_function_never_called_is_not_called_verified(self):
        text = REPORT.replace(
            "totals ",
            "0x43d6eb0 0x43d6ee7 0 0 0 0 0 0 0 6 0 -\ntotals ",
        )
        summary = self.summary(text)
        never = summary["functions"][3]
        self.assertEqual(never["calls"], 0)
        self.assertEqual(never["status"], "not called in this run")
        self.assertTrue(never["complete"], "no calls to compare is not a shortfall")
        self.assertEqual(summary["admitted_functions"], 3)
        self.assertEqual(summary["exercised_functions"], 2)
        self.assertEqual(summary["not_called_functions"], 1)

    def test_the_incomplete_line_names_what_was_compared(self):
        text = REPORT.replace("0x596110 0x5961a0 631 631", "0x596110 0x5961a0 631 617")
        summary = self.summary(text)
        out = io.StringIO()
        recompverify.report(summary, out)
        self.assertIn("image+0x596110 (checked 617 of 631)", out.getvalue())


class CommandLineTests(unittest.TestCase):
    def run_main(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = recompverify.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_a_complete_report_exits_zero_and_names_the_functions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recomp-verify.txt"
            path.write_text(REPORT, encoding="utf-8")
            code, out, _err = self.run_main(str(path))
        self.assertEqual(code, 0)
        self.assertIn("image+0x4e95290", out)
        self.assertIn("1 mismatch", out)
        self.assertIn("verify cost", out)

    def test_a_report_that_compared_nothing_exits_one(self):
        text = (
            "recomp verify: limit=1000\n"
            "rva end calls checked mismatches disabled contended skipped ns ranges dynamic note\n"
            "0x43d6eb0 0x43d6ee7 0 0 0 0 0 0 0 6 0 -\n"
            "totals functions=1 calls=0 checked=0 mismatches=0 disabled=0 "
            "contended=0 skipped=0 ns=0\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recomp-verify.txt"
            path.write_text(text, encoding="utf-8")
            code, out, err = self.run_main(str(path))
        self.assertEqual(code, 1)
        self.assertIn("0 calls compared", out)
        self.assertIn("no calls compared", err)

    def test_allow_empty_lets_a_report_that_compared_nothing_exit_zero(self):
        text = (
            "recomp verify: limit=1000\n"
            "rva end calls checked mismatches disabled contended skipped ns ranges dynamic note\n"
            "0x43d6eb0 0x43d6ee7 0 0 0 0 0 0 0 6 0 -\n"
            "totals functions=1 calls=0 checked=0 mismatches=0 disabled=0 "
            "contended=0 skipped=0 ns=0\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recomp-verify.txt"
            path.write_text(text, encoding="utf-8")
            code, _out, _err = self.run_main(str(path), "--allow-empty")
        self.assertEqual(code, 0)

    def test_an_incomplete_report_exits_one(self):
        text = REPORT.replace("0x596110 0x5961a0 631 631", "0x596110 0x5961a0 631 17")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recomp-verify.txt"
            path.write_text(text, encoding="utf-8")
            code, out, _err = self.run_main(str(path))
        self.assertEqual(code, 1)
        self.assertIn("incomplete", out)
        self.assertIn("checked 17 of 631", out)

    def test_json_is_the_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recomp-verify.txt"
            path.write_text(REPORT, encoding="utf-8")
            code, out, _err = self.run_main(str(path), "--json")
        self.assertEqual(code, 0)
        summary = json.loads(out)
        self.assertEqual(summary["limit"], 1000)
        self.assertEqual(summary["mismatches"], 1)
        self.assertEqual(summary["functions"][0]["rva"], 0x4E95290)

    def test_a_missing_file_is_a_read_error(self):
        code, _out, err = self.run_main("no-such-report.txt")
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)


if __name__ == "__main__":
    unittest.main()
