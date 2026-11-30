#!/usr/bin/env python3
"""Read the allocation-churn campaign's logs.

    python scripts/churnreport.py logs/victory-2026*.log

For each log: the `churn counts:` line per report period (counts a frame,
milliseconds a frame), the world frame lines' fps and preparing ms, and the
`A/B phase` lines of the switches that changed in the run (VICTORY_AB), which
are the paired samples of one scene: median and p99 frame time, fps from the
median, and the draws a frame.

Everything here is read from what the build logged; nothing is estimated.
"""

from __future__ import annotations

import argparse
import re
import statistics
from collections import defaultdict
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;]*m")
COUNTS = re.compile(r"churn counts: (?P<fields>.+)$")
FIELD = re.compile(r"(?P<key>[a-z_]+)=(?P<value>-?[0-9.]+)")
FRAME = re.compile(
    r"(?P<fps>\d+(?:\.\d+)?) fps, (?P<ms>\d+(?:\.\d+)?) ms/frame "
    r"\((?P<preparing>\d+(?:\.\d+)?) preparing"
)
STAMP = re.compile(r"^(?P<stamp>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+Z)")
DRAWS = re.compile(r"(?P<draws>\d+) draws/frame")
PHASE = re.compile(
    r"A/B phase (?P<number>\d+) bits (?P<bits>\d+) on \[(?P<on>[^\]]*)\]: "
    r"(?P<frames>\d+) frames, mean (?P<mean>[0-9.]+) ms, median (?P<median>[0-9.]+), "
    r"p90 (?P<p90>[0-9.]+), p99 (?P<p99>[0-9.]+), (?P<draws>[0-9]+) draws a frame"
)

# What the counts line holds, in the order the table wants it.
WANTED = [
    "committed",
    "upload",
    "readback",
    "shared",
    "card",
    "uav",
    "heaps",
    "placed",
    "maps",
    "unmaps",
    "pool_taken",
    "pool_given",
    "pool_freed",
    "released",
    "xmem_calls",
    "xmem_noops",
    "xmem_pages",
    "scatter_calls",
    "scatter_skipped",
    "scatter_pages",
]


def read(path: Path) -> dict:
    text = ANSI.sub("", path.read_text(encoding="utf-8", errors="replace"))
    periods = []
    frames = []
    phases = []
    at = None
    for line in text.splitlines():
        if stamp := STAMP.match(line):
            at = stamp["stamp"]
        if match := COUNTS.search(line):
            fields = {m["key"]: float(m["value"]) for m in FIELD.finditer(match["fields"])}
            if fields.get("frames"):
                if at:
                    fields["at"] = at
                periods.append(fields)
            continue
        if match := PHASE.search(line):
            phases.append(
                {
                    "at": at,
                    "number": int(match["number"]),
                    "bits": int(match["bits"]),
                    "on": [s for s in match["on"].split() if s],
                    "frames": int(match["frames"]),
                    "mean": float(match["mean"]),
                    "median": float(match["median"]),
                    "p90": float(match["p90"]),
                    "p99": float(match["p99"]),
                    "draws": int(match["draws"]),
                }
            )
            continue
        match = FRAME.search(line)
        if match and int(DRAWS.search(line)["draws"]) >= 1000 if DRAWS.search(line) else False:
            frames.append(
                {
                    "at": at,
                    "fps": float(match["fps"]),
                    "ms": float(match["ms"]),
                    "preparing": float(match["preparing"]),
                    "draws": int(DRAWS.search(line)["draws"]),
                }
            )
    return {"path": path, "periods": periods, "frames": frames, "phases": phases}


def per_frame(periods: list[dict], key: str) -> float | None:
    values = [p[key] / p["frames"] for p in periods if key in p and p["frames"]]
    return statistics.median(values) if values else None


def show_counts(report: dict) -> None:
    periods = report["periods"]
    print(f"\n{report['path'].name}: {len(periods)} report periods")
    if not periods:
        print("  no `churn counts:` line (was VICTORY_CHURN=1 set, and the run in the world?)")
        return
    # The measured window, as the prepare campaign reads it: the last 25
    # frame lines with 1,000+ draws a frame (the picker and the load are not
    # the boat).
    window = [f for f in report["frames"] if f["at"]][-25:]
    if window:
        first = window[0]["at"]
        in_window = [p for p in periods if p.get("at") and p["at"] >= first]
        if in_window:
            print(f"  in the window: {len(in_window)} of them ({first} on)")
            periods = in_window
    print("  per frame (median of the periods):")
    for key in WANTED:
        value = per_frame(periods, key)
        if value is None:
            continue
        print(f"    {key:<16} {value:10.2f}")
    for key in ("xmem_ms", "scatter_ms", "created_ms"):
        value = per_frame(periods, key)
        if value is not None:
            print(f"    {key:<16} {value:10.3f}")
    calls = per_frame(periods, "xmem_calls") or 0.0
    noops = per_frame(periods, "xmem_noops") or 0.0
    if calls:
        print(f"    no-op remaps      {100.0 * noops / calls:9.1f} % of XMemMapPhysicalPages calls")
    scalls = per_frame(periods, "scatter_calls") or 0.0
    sskip = per_frame(periods, "scatter_skipped") or 0.0
    spages = per_frame(periods, "scatter_pages") or 0.0
    if spages:
        print(f"    scatter no-ops    {100.0 * sskip / spages:9.1f} % of scattered pages")


def show_frames(report: dict) -> None:
    frames = report["frames"]
    if not frames:
        print("  no world frame lines (fewer than 1000 draws a frame?)")
        return
    window = frames[-25:]
    fps = statistics.median(f["fps"] for f in window)
    preparing = statistics.median(f["preparing"] for f in window)
    draws = statistics.median(f["draws"] for f in window)
    print(
        f"  world frame lines: {len(frames)}, the last {len(window)}: fps {fps:.2f} (median), "
        f"preparing {preparing:.1f} ms (median), {draws:.0f} draws/frame"
    )


def show_phases(report: dict) -> None:
    phases = report["phases"]
    frames = report["frames"]
    if not phases:
        return
    print("  A/B phases (one scene, the switches changing):")
    by_on: dict[str, list[dict]] = defaultdict(list)
    for phase in phases:
        by_on[" ".join(phase["on"]) or "none"].append(phase)
    print(f"    {'switches on':<44} {'n':>3} {'draws':>6} {'median':>8} {'p99':>8} {'fps':>6}")
    for name, group in sorted(by_on.items()):
        median = statistics.median(p["median"] for p in group)
        p99 = statistics.median(p["p99"] for p in group)
        draws = statistics.median(p["draws"] for p in group)
        print(
            f"    {name:<44} {len(group):>3} {draws:>6.0f} {median:>8.2f} {p99:>8.2f} "
            f"{1000.0 / median:>6.2f}"
        )
    # The frame lines of each phase (between the phase line before it and
    # its own), which is where a switch's preparing time shows.
    # The counts line of each phase: a period belongs to the phase whose line
    # comes first after it (the line is printed when its phase ends, and
    # names the switches that phase ran with).
    if all(p["at"] for p in phases) and all(p.get("at") for p in report["periods"]):
        intervals = []
        earlier = None
        for phase in phases:
            intervals.append((earlier, phase["at"], f"{phase['number']}: " + (" ".join(phase["on"]) or "none")))
            earlier = phase["at"]
        by_phase: dict[str, list[dict]] = defaultdict(list)
        order = []
        for period in report["periods"]:
            for lo, hi, name in intervals:
                if (lo is None or period["at"] > lo) and period["at"] <= hi:
                    by_phase[name].append(period)
                    if name not in order:
                        order.append(name)
                    break
        keys = ["committed", "upload", "readback", "maps", "unmaps", "pool_taken", "created_ms"]
        print("    counts a frame, by phase: " + " ".join(f"{k:>10}" for k in keys))
        for name in order:
            periods = by_phase[name]
            row = " ".join(f"{per_frame(periods, k) or 0.0:>10.2f}" for k in keys)
            print(f"    {name:<26}{len(periods):>4} {row}")
    if all(p["at"] for p in phases):
        print(f"    {'switches on':<44} {'n':>3} {'draws':>6} {'preparing':>9} {'fps':>6}")
        earlier = None
        for phase in phases:
            own = [
                f
                for f in frames
                if f["at"]
                and (earlier is None or f["at"] > earlier)
                and f["at"] <= phase["at"]
            ]
            earlier = phase["at"]
            if not own:
                continue
            name = " ".join(phase["on"]) or "none"
            preparing = statistics.median(f["preparing"] for f in own)
            draws = statistics.median(f["draws"] for f in own)
            fps = statistics.median(f["fps"] for f in own)
            print(f"    {name:<44} {len(own):>3} {draws:>6.0f} {preparing:>9.1f} {fps:>6.2f}")
    # Paired differences against the phase with nothing on, when both are there.
    base = by_on.get("none")
    if base:
        base_median = statistics.median(p["median"] for p in base)
        base_p99 = statistics.median(p["p99"] for p in base)
        for name, group in sorted(by_on.items()):
            if name == "none":
                continue
            median = statistics.median(p["median"] for p in group)
            p99 = statistics.median(p["p99"] for p in group)
            print(
                f"    {name}: median {100.0 * (median - base_median) / base_median:+.1f} %, "
                f"p99 {100.0 * (p99 - base_p99) / base_p99:+.1f} % against nothing on"
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("logs", nargs="+", type=Path)
    args = parser.parse_args(argv)
    for path in args.logs:
        if not path.is_file():
            print(f"no such log: {path}")
            continue
        report = read(path)
        show_counts(report)
        show_frames(report)
        show_phases(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
