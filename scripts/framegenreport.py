"""Read a frame generation A/B out of the runtime's own log lines.

A run of the `rx7600-rdna-retail` and `rx7600-rdna-retail-fg` presets carries
three lines that matter:

- `N fps, X ms/frame (...), D draws/frame, ...` once a second, the title's
  own frame rate (the *native* rate);
- `present intervals (us), D draws/frame: [...]` with `VICTORY_FRAME_TIMES=1`,
  the last second's present-to-present times, which are the title's frame
  times (the presents are its frames);
- `FidelityFX frame generation: N frames shown in T s (X fps displayed; ...)`
  from the proxy's `GetLastPresentCount`, i.e. what the screen received with
  the generated frames in it.

    python scripts/framegenreport.py LOG [LOG ...] [--json]

Each log is read over its own world window: from the first second with 1,000+
draws a frame to the end (or `--seconds N` after it). The report prints the
native fps (median of the frame lines), the p50/p99 of the present intervals,
the displayed fps (median of the proxy's windows) and how many frames were
generated for. A log without the proxy's lines (frame generation off) still
reports native fps, intervals and p99; displayed fps is then the native one.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;]*m")
FRAME = re.compile(r"(\d+(?:\.\d+)?) fps, (\d+(?:\.\d+)?) ms/frame .*?([\d,]+) draws/frame")
INTERVALS = re.compile(r"present intervals \(us\), ([\d,]+) draws/frame: \[([\d,\s]*)\]")
SHOWN = re.compile(r"(\d+) frames shown in ([\d.]+) s \(([\d.]+) fps displayed")
GENERATED = re.compile(r"presents since the last report .*?generated_for=(\d+)")
WORLD_DRAWS = 1000


def percentile(values: list[float], fraction: float) -> float:
    """The value at `fraction` of the sorted `values` (nearest rank)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, min(len(ordered), int(round(fraction * len(ordered) + 0.5))))
    return ordered[rank - 1]


def read(path: Path, seconds: float | None = None) -> dict:
    """The world window's numbers from one log."""
    frames: list[dict] = []
    intervals: list[dict] = []
    shown: list[dict] = []
    generated = 0
    world_at: float | None = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = ANSI.sub("", line)
        stamp = line[:19]
        if "fps, " in line:
            match = FRAME.search(line)
            if not match:
                continue
            draws = int(match.group(3).replace(",", ""))
            record = {
                "at": stamp,
                "fps": float(match.group(1)),
                "ms": float(match.group(2)),
                "draws": draws,
            }
            frames.append(record)
            if world_at is None and draws >= WORLD_DRAWS:
                world_at = len(frames) - 1
        elif "present intervals (us)" in line:
            match = INTERVALS.search(line)
            if not match:
                continue
            draws = int(match.group(1).replace(",", ""))
            us = [int(v) for v in match.group(2).split(",") if v.strip().isdigit()]
            intervals.append({"at": stamp, "draws": draws, "us": us})
        elif "frames shown in" in line:
            match = SHOWN.search(line)
            if match:
                shown.append({"at": stamp, "frames": int(match.group(1)), "displayed": float(match.group(3))})
        elif "generated_for=" in line:
            match = GENERATED.search(line)
            if match:
                generated += int(match.group(1))
    if world_at is None:
        return {"log": str(path), "world": False}
    start = world_at
    # The frame lines are one a second: a window of N seconds is N of them.
    frames = frames[start : start + int(seconds) + 1] if seconds is not None else frames[start:]
    first, last = frames[0]["at"], frames[-1]["at"]
    intervals = [i for i in intervals if first <= i["at"] <= last]
    shown = [s for s in shown if first <= s["at"] <= last]
    world = [f for f in frames if f["draws"] >= WORLD_DRAWS]
    us = [v for i in intervals if i["draws"] >= WORLD_DRAWS for v in i["us"]]
    return {
        "log": str(path),
        "world": True,
        "native_fps": statistics.median([f["fps"] for f in world]) if world else 0.0,
        "native_ms": statistics.median([f["ms"] for f in world]) if world else 0.0,
        "draws": int(statistics.median([f["draws"] for f in world])) if world else 0,
        "interval_p50_ms": percentile([v / 1000 for v in us], 0.50),
        "interval_p99_ms": percentile([v / 1000 for v in us], 0.99),
        "intervals": len(us),
        "displayed_fps": statistics.median([s["displayed"] for s in shown]) if shown else None,
        "shown_windows": len(shown),
        "generated_for": generated,
    }


def report(results: list[dict]) -> str:
    out = []
    for r in results:
        if not r.get("world"):
            out.append(f"{r['log']}: no world window (no second with {WORLD_DRAWS}+ draws)")
            continue
        displayed = r["displayed_fps"]
        out.append(
            "{log}\n"
            "  world: {draws} draws/frame, {native_fps:.2f} native fps ({native_ms:.1f} ms/frame, median)\n"
            "  intervals: p50 {p50:.1f} ms, p99 {p99:.1f} ms over {n} samples\n"
            "  displayed: {disp} | generated for {gen} presents".format(
                log=r["log"],
                draws=r["draws"],
                native_fps=r["native_fps"],
                native_ms=r["native_ms"],
                p50=r["interval_p50_ms"],
                p99=r["interval_p99_ms"],
                n=r["intervals"],
                disp="-" if displayed is None else f"{displayed:.2f} fps ({r['shown_windows']} windows)",
                gen=r["generated_for"],
            )
        )
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("logs", nargs="+", help="victory-*.log files, one per launch")
    parser.add_argument("--seconds", type=float, default=None, help="only this many seconds of the world")
    parser.add_argument("--json", action="store_true", help="print the numbers as JSON")
    args = parser.parse_args(argv)
    results = [read(Path(p), args.seconds) for p in args.logs]
    if args.json:
        print(json.dumps(results, indent=1))
    else:
        print(report(results))
    return 0 if any(r.get("world") for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
