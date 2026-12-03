#!/usr/bin/env python
"""The in-game differential verifier's report: what was compared, and what differed.

`VICTORY_RECOMP_VERIFY=<n>` (diagnostics builds) makes the loader run the
title's original and the recompiled C on the same state for the first `n`
calls of every recompiled function, inside the running game.  It writes one
report, rewritten once a second, so a run that is killed still leaves the last
state behind:

    recomp verify: limit=1000
    rva end calls checked mismatches disabled contended skipped ns ranges dynamic note
    0x4e95290 0x4e95340 428123 1000 0 0 0 0 8123456 3 2 dynamic-reads

The header names the columns: `rva`/`end` are the function, `calls` what the
game made, `checked` how many of them verify mode compared, `mismatches` how
many pairs differed, `disabled` whether the function was left native after a
difference, `contended` calls a second thread made while the pair ran (they
took the ordinary path), `skipped` range entries the call could not snapshot,
`ns` the time verify mode spent on this function, and `ranges`/`dynamic` the
DLL's read/write table with its reason for declining, if any.  Then:

    totals functions=19 calls=... checked=... mismatches=... ...
    mismatch rva=0x... call=7 reg=rbx expected=0x... got=0x...
    inputs rva=0x... call=7 rax=0x... rcx=0x... ...

A function with a `note` other than `dynamic-reads` was not verified at all:
its range table has a write at an address that cannot be formed from the entry
registers (`dynamic-write`), or it ends in `ret imm16` (`ret-imm16`). A
function that only reads dynamically (`dynamic-reads`) is verified, with its
read ranges left unsnapshotted.

    python scripts/recompverify.py logs/recomp-verify.txt
    python scripts/recompverify.py logs/recomp-verify.txt --json

Exit status: 0 when every function verify mode admits reached the limit (or
every call there was), 1 when one did not or when the report compared no calls
at all (pass --allow-empty when that is expected), 2 when the file cannot be
read.  Mismatches are printed with the report; they are a finding, not a
format error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

COLUMNS = (
    "rva",
    "end",
    "calls",
    "checked",
    "mismatches",
    "disabled",
    "contended",
    "skipped",
    "ns",
    "ranges",
    "dynamic",
    "note",
)


def parse(path: Path) -> dict:
    """The report as a dict: limit, rows, totals and the detail lines."""
    limit = 0
    rows: list[dict] = []
    totals: dict = {}
    details: list[str] = []
    header_seen = False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("recomp verify:"):
            for part in line.split(":", 1)[1].split():
                key, _, value = part.partition("=")
                if key == "limit" and value.isdigit():
                    limit = int(value)
            continue
        if line.startswith("totals "):
            for part in line.split()[1:]:
                key, _, value = part.partition("=")
                if value.isdigit():
                    totals[key] = int(value)
            continue
        if line.startswith(("mismatch ", "inputs ")):
            details.append(line)
            continue
        if line.split() == list(COLUMNS):
            header_seen = True
            continue
        if not header_seen:
            continue
        fields = line.split()
        if len(fields) != len(COLUMNS):
            continue
        row = {}
        for name, value in zip(COLUMNS, fields):
            if name == "note":
                row[name] = "" if value == "-" else value
            else:
                try:
                    row[name] = int(value, 0)
                except ValueError:
                    row[name] = 0
        rows.append(row)
    return {"limit": limit, "rows": rows, "totals": totals, "details": details}


def summarise(report: dict) -> dict:
    """What the run has to say: per-function status, cost, and completeness."""
    limit = report["limit"]
    functions = []
    for row in report["rows"]:
        expected = min(limit, row["calls"])
        if row["note"] and row["note"] != "dynamic-reads":
            state = f"declined ({row['note']})"
        elif row["disabled"]:
            state = "disabled after a mismatch"
        elif row["calls"] == 0:
            # Admitted, but this run never entered it: nothing was compared,
            # so it is not evidence either way.  Say so rather than calling
            # zero calls "every call".
            state = "not called in this run"
        elif row["checked"] >= expected:
            state = "verified every call" if row["calls"] <= limit else "verified to the limit"
            if row["note"] == "dynamic-reads":
                # Verified, but its dynamic reads are not part of the snapshot.
                state += " (dynamic reads)"
        else:
            state = "incomplete"
        verified = not row["note"] or row["note"] == "dynamic-reads"
        functions.append(
            {
                "rva": row["rva"],
                "end": row["end"],
                "calls": row["calls"],
                "checked": row["checked"],
                "expected": expected,
                "mismatches": row["mismatches"],
                "disabled": bool(row["disabled"]),
                "contended": row["contended"],
                "skipped": row["skipped"],
                "ns": row["ns"],
                "ranges": row["ranges"],
                "dynamic": row["dynamic"],
                "note": row["note"],
                "verified": verified,
                "complete": verified and row["checked"] >= expected,
                "status": state,
            }
        )
    checked = sum(f["checked"] for f in functions)
    mismatches = sum(f["mismatches"] for f in functions)
    verified = [f for f in functions if f["verified"]]
    exercised = [f for f in verified if f["calls"] > 0]
    incomplete = [f for f in verified if not f["complete"]]
    return {
        "limit": limit,
        "functions": functions,
        "totals": report["totals"],
        "details": report["details"],
        "admitted_functions": len(verified),
        "exercised_functions": len(exercised),
        "not_called_functions": len(verified) - len(exercised),
        "declined_functions": len(functions) - len(verified),
        "checked": checked,
        "empty": checked == 0,
        "mismatches": mismatches,
        "disabled": sum(1 for f in functions if f["disabled"]),
        "incomplete": [f["rva"] for f in incomplete],
        "complete": not incomplete and checked > 0,
        "ns": sum(f["ns"] for f in functions),
        "ns_per_check": (sum(f["ns"] for f in functions) / checked) if checked else 0.0,
    }


def describe(function: dict) -> str:
    return f"image+{function['rva']:#x}..{function['end']:#x}"


def report(summary: dict, out=None) -> None:
    out = out or sys.stdout
    print(f"recomp verify: limit={summary['limit']}", file=out)
    for f in summary["functions"]:
        print(
            f"  {describe(f):39} {f['status']:26} calls={f['calls']:10} "
            f"checked={f['checked']:6} mismatches={f['mismatches']} "
            f"ranges={f['ranges']:3} dynamic={f['dynamic']} "
            f"{f['ns'] / 1e6:9.1f} ms",
            file=out,
        )
    print(
        f"  functions {summary['exercised_functions']} called of "
        f"{summary['admitted_functions']} admitted, "
        f"{summary['declined_functions']} declined; "
        f"{summary['checked']} calls compared, "
        f"{summary['mismatches']} "
        f"{'mismatch' if summary['mismatches'] == 1 else 'mismatches'}, "
        f"{summary['disabled']} disabled",
        file=out,
    )
    if summary["checked"]:
        print(
            f"  verify cost: {summary['ns'] / 1e6:.1f} ms for "
            f"{summary['checked']} pairs, {summary['ns_per_check'] / 1000:.1f} us a pair",
            file=out,
        )
    if summary["details"]:
        print("  differences:", file=out)
        for line in summary["details"]:
            print(f"    {line}", file=out)
    if summary["incomplete"]:
        reasons = []
        for f in summary["functions"]:
            if f["rva"] not in summary["incomplete"]:
                continue
            why = f"checked {f['checked']} of {f['expected']}"
            if f["contended"]:
                why += f"; {f['contended']} contended"
            reasons.append(f"image+{f['rva']:#x} ({why})")
        print("  incomplete: " + ", ".join(reasons), file=out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("report", type=Path, help="the file VICTORY_RECOMP_VERIFY_OUT names")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON")
    parser.add_argument(
        "--allow-empty",
        action="store_true",
        help="exit 0 when the report compared no calls",
    )
    args = parser.parse_args(argv)
    try:
        parsed = parse(args.report)
    except OSError as error:
        print(f"recomp verify: cannot read {args.report}: {error}", file=sys.stderr)
        return 2
    summary = summarise(parsed)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        report(summary)
    if summary["checked"] == 0:
        if args.allow_empty:
            return 0
        print(
            "recomp verify: no calls compared in this run; pass --allow-empty "
            "if that is expected",
            file=sys.stderr,
        )
        return 1
    return 0 if summary["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
