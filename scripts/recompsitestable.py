#!/usr/bin/env python3
"""The M3 table: the title's top write-watch functions, with bytes and gate.

Reads the attribution file `VICTORY_RECOMP_SITES` writes, the recompiler's leaf
census (JSON: `leaves` with `rva`, `rejected` with `rva` and `why`) and the
function bounds it prints (`0xstart..0xend` lines), joins them by RVA, and
prints the markdown table `docs/recomp.md`'s milestone 3 carries:

    python scripts/recompsitestable.py logs/m3-boat-sites.txt \
        --census D:/tmp/m3-leaves.json --sizes D:/tmp/m3-functions.txt \
        --frames 400 --top 29

RVAs only; the census and the bounds are the private recompiler's and are not
in the repository, and nothing of the title's code is read or written. Title
rows outside every `.pdata` function are counted separately: the census has no
bounds to classify them, so they cannot be in the gate column.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path


def number(text: str) -> int:
    return int(text, 16) if text.startswith("0x") else int(text)


def read_sites(path: Path):
    """(bounded title rows by function start, unbounded totals, other totals)."""
    rows: dict[int, dict[str, int]] = defaultdict(
        lambda: {"faults": 0, "ns": 0, "opened": 0, "end": 0}
    )
    unbounded = {"faults": 0, "ns": 0, "opened": 0}
    other = {"faults": 0, "ns": 0, "opened": 0}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if not parts or parts[0] != "f":
            continue
        begin, end, _rip, faults, ns, opened = (number(value) for value in parts[1:7])
        module = parts[7] if len(parts) > 7 else "."
        if module != ".":
            for key, value in (("faults", faults), ("ns", ns), ("opened", opened)):
                other[key] += value
        elif begin:
            row = rows[begin]
            row["faults"] += faults
            row["ns"] += ns
            row["opened"] += opened
            row["end"] = max(row["end"], end)
        else:
            for key, value in (("faults", faults), ("ns", ns), ("opened", opened)):
                unbounded[key] += value
    return rows, unbounded, other


def read_census(path: Path) -> tuple[set[int], dict[int, str]]:
    census = json.loads(path.read_text(encoding="utf-8"))
    leaves = {int(row["rva"]) for row in census["leaves"]}
    refused = {int(row["rva"]): str(row["why"]) for row in census["rejected"]}
    return leaves, refused


def read_sizes(path: Path) -> dict[int, int]:
    sizes: dict[int, int] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if not parts or not parts[0].startswith("0x") or ".." not in parts[0]:
            continue
        start, end = parts[0].split("..")
        sizes[int(start, 16)] = int(end, 16) - int(start, 16)
    return sizes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sites", type=Path, help="the VICTORY_RECOMP_SITES file")
    parser.add_argument("--census", type=Path, required=True,
                        help="the recompiler's leaf census JSON")
    parser.add_argument("--sizes", type=Path, required=True,
                        help="the recompiler's function bounds (0xstart..0xend)")
    parser.add_argument("--frames", type=float, required=True,
                        help="frames the attribution window measured")
    parser.add_argument("--top", type=int, default=29)
    args = parser.parse_args(argv)

    rows, unbounded, other = read_sites(args.sites)
    leaves, refused = read_census(args.census)
    sizes = read_sizes(args.sizes)

    total_faults = sum(row["faults"] for row in rows.values())
    total_ns = sum(row["ns"] for row in rows.values())
    ordered = sorted(rows, key=lambda start: rows[start]["ns"], reverse=True)
    top = ordered[: args.top]
    print(f"the title's write-watch functions: {len(rows):,} rows, {total_faults:,} faults, "
          f"{total_ns / 1e6:,.1f} ms ({total_ns / 1e6 / args.frames:.2f} ms a frame over "
          f"{args.frames:g} frames)")
    print(f"  top {len(top)}: {sum(rows[s]['faults'] for s in top):,} faults, "
          f"{sum(rows[s]['ns'] for s in top) / 1e6:,.1f} ms")
    print(f"  outside any .pdata function: {unbounded['faults']:,} faults, "
          f"{unbounded['ns'] / 1e6:,.1f} ms (excluded: the census has no bounds)")
    print(f"  other modules: {other['faults']:,} faults, {other['ns'] / 1e6:,.1f} ms "
          f"(excluded: not the title's)")
    print()
    print("| function | bytes | faults | faults/frame | ms | ms/frame | blocks | gate |")
    print("|---|---|---|---|---|---|---|---|")
    for start in top:
        row = rows[start]
        gate = "leaf" if start in leaves else refused.get(start, "outside the census")
        print(f"| `+{start:#x}` | {sizes.get(start, 0)} | {row['faults']:,} | "
              f"{row['faults'] / args.frames:.1f} | {row['ns'] / 1e6:,.1f} | "
              f"{row['ns'] / 1e6 / args.frames:.2f} | {row['opened']:,} | {gate} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
