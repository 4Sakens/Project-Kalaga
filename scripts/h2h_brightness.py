"""How bright each captured frame is over the window the reports are read from:
how long a runtime spends white-washed or black.

    python scripts/h2h_brightness.py               # every logs/h2h-*.log with a world
    python scripts/h2h_brightness.py vp-quality-1  # one run, by name

Both runtimes write the same capture line, so `h2h.captures` reads them and
`h2h.parse` gives the world anchor; this reads **every** capture in the same
window the table uses (60 s to 300 s after the world), at full resolution, and
prints the runs of frames whose mean is above 0.80 (white-washed) or below 0.04
(black). A run of frames is reported by its first and last capture, how many
captures it holds, the span they cover in seconds and the brightest of them --
a count of captures, not a count of seconds, because the captures are not evenly
spaced.

This is the measurement behind docs/leonida-h2h.md's white-out numbers: ours
stays above 0.80 for 24 s of the window in vp-quality-1, 4 s in vp-quality-2,
12 s in each 1440p run; Leonida has at most one such frame in a run.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageStat

try:  # imported as scripts.h2h_brightness (the tests), or run as a script below
    from . import h2h
except ImportError:
    import h2h

WHITE = 0.80
BLACK = 0.04
AFTER, LENGTH = 60.0, 240.0


def brightness(path: str) -> float:
    """The mean of the frame, 0 to 1, over every pixel of it."""

    return ImageStat.Stat(Image.open(path).convert("L")).mean[0] / 255


def runs(flags: list[bool]) -> list[tuple[int, int]]:
    """(first, last) index of each run of True, in capture order."""

    out, start = [], None
    for index, flag in enumerate(flags):
        if flag and start is None:
            start = index
        elif not flag and start is not None:
            out.append((start, index - 1))
            start = None
    if start is not None:
        out.append((start, len(flags) - 1))
    return out


def describe(frame: list[tuple[float, float]], first: int, last: int) -> str:
    """One run of frames, as the report quotes it."""

    peak = max(value for _, value in frame[first:last + 1])
    if first == last:
        return f"1 capture at +{frame[first][0]:.0f} s, {peak:.2f}"
    span = frame[last][0] - frame[first][0]
    return (f"{last - first + 1} captures, +{frame[first][0]:.0f} to "
            f"+{frame[last][0]:.0f} s ({span:.0f} s), peak {peak:.2f}")


def report(name: str) -> bool:
    """Print one run's window; False when there is no such log."""

    log = Path("logs") / f"h2h-{name}.log"
    if not log.is_file():
        print(f"{name}: no log (looked for {log})")
        return False
    parsed = h2h.parse(log)
    world = parsed["world"]["t"] if parsed.get("world") else None
    if world is None:
        print(f"{name}: never reached the world")
        return True
    frame = [(t - world, path) for t, _, path in h2h.captures(log)
             if AFTER <= t - world <= AFTER + LENGTH]
    if not frame:
        print(f"{name}: no captures in the window")
        return True
    frame.sort()
    values = [(t, brightness(path)) for t, path in frame]
    print(f"{name}: {len(values)} captures, +{AFTER:.0f} to +{AFTER + LENGTH:.0f} s, "
          f"mean {min(v for _, v in values):.2f}-{max(v for _, v in values):.2f}")
    for label, bound, test in (("white", WHITE, lambda v: v > WHITE),
                               ("black", BLACK, lambda v: v < BLACK)):
        found = runs([test(v) for _, v in values])
        text = "; ".join(describe(values, first, last) for first, last in found) or "none"
        print(f"    {label} ({'>' if label == 'white' else '<'}{bound:.2f}): {text}")
    return True


def main(argv: list[str] | None = None) -> int:
    names = list(argv if argv is not None else sys.argv[1:])
    if not names:
        names = sorted(p.stem[len("h2h-"):] for p in Path("logs").glob("h2h-*.log"))
    missing = [name for name in names if not report(name)]
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
