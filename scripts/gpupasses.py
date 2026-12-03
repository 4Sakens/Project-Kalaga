#!/usr/bin/env python
"""The per-pass table of a `VICTORY_GPU_PASS_TIMES` file.

The runtime writes one line per title command list (a pass) per frame:

    <frame> <index> <ms> <draws> <dispatches> <copies> <targets> <pipelines> <first>

tab-separated, with a `#` header and a `# done` trailer for the window (400
frames from the first frame that drew 1,000 or more times, the world). This
ranks the passes by their time on the card:

    python scripts/gpupasses.py read logs/gpu-passes.tsv
    python scripts/gpupasses.py read logs/gpu-passes.tsv --by first --top 30

Every figure is divided by the window's frames, not by the frames a pass
happens to run in: a pass that runs in 49 of 400 frames costs its time in
those 49 and nothing in the other 351, so its ms a frame is a seventh of its
ms a frame *when it runs* (`--by first` prints both). The shares add up to the
window's card time. `--by set` groups a pass by everything it binds (every
pipeline's shaders) and what it draws into; a pass whose pipelines are culled
differently from frame to frame is several rows then. `--by first` groups it
by the first pipeline it binds and its targets, which is steadier and is the
default. `--trim N` cuts the shaders column to N stages (the docs table's).
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

COLUMNS = ("frame", "index", "ms", "draws", "dispatches", "copies", "targets", "pipelines", "first")


def parse(path: str | Path) -> tuple[list[list[str]], bool]:
    """The rows and whether the window was complete (its trailer)."""

    rows: list[list[str]] = []
    done = False
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("#"):
            done = done or "done:" in line
            continue
        parts = line.split("\t")
        if len(parts) != len(COLUMNS):
            continue
        rows.append(parts)
    return rows, done


def group(rows: list[list[str]], by: str) -> dict[tuple[str, ...], list[dict]]:
    """The rows by what makes them the same pass."""

    out: dict[tuple[str, ...], list[dict]] = collections.defaultdict(list)
    for row in rows:
        value = dict(zip(COLUMNS, row))
        if by == "set":
            key = (value["targets"], value["pipelines"])
        else:
            key = (value["targets"], value["first"])
        for name in ("ms",):
            value[name] = float(value[name])
        for name in ("draws", "dispatches", "copies"):
            value[name] = int(value[name])
        out[key].append(value)
    return out


def rank(rows: list[list[str]], by: str) -> list[dict]:
    """One row per pass: ms a frame, its share, its lists and counts.

    Everything is divided by the window's frames, not by the frames the pass
    happens to appear in: a pass that runs in 49 of 400 frames costs its time
    in those 49 and nothing in the other 351, so its ms a frame is a seventh
    of what dividing by 49 would say. The shares then add up to 100 % of the
    window's card time.
    """

    passes = group(rows, by)
    total = sum(value["ms"] for values in passes.values() for value in values)
    window = len({row[0] for row in rows})
    out = []
    for key, values in passes.items():
        frames = len({value["frame"] for value in values})
        count = len(values)
        out.append(
            {
                "targets": key[0],
                "pipelines": key[1],
                "first": values[0]["first"],
                "frames": frames,
                "lists": count / window,
                "ms": sum(value["ms"] for value in values) / window,
                "share": (sum(value["ms"] for value in values) / total) if total else 0.0,
                "draws": sum(value["draws"] for value in values) / window,
                "dispatches": sum(value["dispatches"] for value in values) / window,
                "copies": sum(value["copies"] for value in values) / window,
            }
        )
    out.sort(key=lambda row: row["ms"], reverse=True)
    return out


def short(pipelines: str, trim: int) -> str:
    """The pipelines column, at most `trim` stages of it (0: all)."""

    if not trim or pipelines in ("-", "copies", "nothing"):
        return pipelines
    parts = pipelines.split(";")
    if len(parts) <= trim:
        return pipelines
    return ";".join(parts[:trim]) + f";+{len(parts) - trim} more"


def table(ranked: list[dict], top: int, window: int, trim: int = 0) -> str:
    lines = [
        "| # | ms/frame | share | frames | ms when it runs | lists | draws | dispatches | copies | targets | shaders |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for at, row in enumerate(ranked[:top], 1):
        when = row["ms"] * window / row["frames"] if row["frames"] else 0.0
        lines.append(
            f"| {at} | {row['ms']:.2f} | {row['share'] * 100:.1f} % | {row['frames']} "
            f"| {when:.2f} | {row['lists']:.2f} "
            f"| {row['draws']:.0f} | {row['dispatches']:.1f} | {row['copies']:.2f} "
            f"| {row['targets']} | {short(row['pipelines'], trim)} |"
        )
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["read"])
    parser.add_argument("path", help="the file VICTORY_GPU_PASS_TIMES named")
    parser.add_argument("--by", choices=["first", "set"], default="first")
    parser.add_argument("--top", type=int, default=25)
    parser.add_argument("--json", action="store_true", help="the ranked rows, not the table")
    parser.add_argument("--trim", type=int, default=0, help="at most this many stages in the shaders column")
    args = parser.parse_args(argv)
    if not Path(args.path).is_file():
        print(f"no pass times at {args.path}", file=sys.stderr)
        return 2
    rows, done = parse(args.path)
    if not rows:
        print(f"no complete rows at {args.path}", file=sys.stderr)
        return 2
    ranked = rank(rows, args.by)
    if args.json:
        print(json.dumps({"done": done, "frames": len({row[0] for row in rows}), "passes": ranked}, indent=2))
    else:
        frames = len({row[0] for row in rows})
        print(f"{frames} frames, window {'complete' if done else 'incomplete'}, grouped by {args.by}, {len(ranked)} passes")
        print(table(ranked, args.top, frames, args.trim))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
