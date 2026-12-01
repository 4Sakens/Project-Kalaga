"""How bright each captured frame is over a run's window: how long a runtime
spends white-washed or black.

    python scripts/h2h_brightness.py                  # every logs/h2h-*.log with a world
    python scripts/h2h_brightness.py vp-quality-1     # one run, by name

Both runtimes' captures are the same code (`frame saved path=...` lines in the
runtime's log), so one reader works for both. Each stored frame is turned into
a 160x90 grey image and its mean brightness read from that; the stretches are
printed in seconds after the first report with 1000 or more draws a frame --
the same world anchor ``h2h.py`` uses, with the same window (world+60 to +300).

This is the measurement behind docs/leonida-h2h.md's "white-washed for 16-27 s"
claim: vp-quality-1 at world+124-150 and vp-quality-2 at +136-152 came out
above 0.80, Leonida's 4K runs never above 0.55.
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

import h2h

ANSI = re.compile(r"\x1b\[[0-9;]*m")
SAVED = re.compile(r"frame saved path=(.+?frame-\d+\.png)")
STAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z)")
WHITE = 0.80
BLACK = 0.04
# One frame in four: the captures come every power-of-two frame and a 160x90
# read is a millisecond, but a run can store thousands of frames.
STEP = 4


def frames(log: Path) -> list[tuple[float, str]]:
    """(epoch seconds, png path) for every capture the runtime logged."""

    out: list[tuple[float, str]] = []
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        line = ANSI.sub("", line)
        saved = SAVED.search(line)
        stamp = STAMP.match(line)
        if saved and stamp:
            t = datetime.strptime(stamp.group(1), "%Y-%m-%dT%H:%M:%S.%fZ")
            out.append((t.replace(tzinfo=timezone.utc).timestamp(), saved.group(1)))
    return out


def brightness(path: str) -> float:
    grey = Image.open(path).convert("L").resize((160, 90))
    # getdata() is deprecated in Pillow 14; tobytes() is the stable one.
    data = grey.tobytes()
    return sum(data) / len(data) / 255


def stretches(times: list[float], flags: list[bool]) -> list[tuple[float, float]]:
    """Runs of consecutive frames where `flags` is true, as (start, end)."""

    out, start = [], None
    for t, flag in zip(times, flags):
        if flag and start is None:
            start = t
        elif not flag and start is not None:
            out.append((start, t))
            start = None
    if start is not None:
        out.append((start, times[-1]))
    return out


def report(name: str) -> None:
    log = Path("logs") / f"h2h-{name}.log"
    world = h2h.parse(log)["world"]
    if not world or not world["t"]:
        print(f"{name}: never reached the world")
        return
    saved = frames(log)
    after = [(t, p) for t, p in saved if t >= world["t"]][::STEP]
    if not after:
        print(f"{name}: no captures after the world")
        return
    values = [brightness(p) for _, p in after]
    times = [t - world["t"] for t, _ in after]
    white = stretches(times, [v > WHITE for v in values])
    black = stretches(times, [v < BLACK for v in values])
    fmt = lambda xs: ", ".join(f"+{a:.0f}-{b:.0f}s ({b - a:.0f} s)" for a, b in xs) or "none"
    print(f"{name}: {len(values)} frames, mean brightness {min(values):.2f}-{max(values):.2f}")
    print(f"    white (>{WHITE:.2f}): {fmt(white)}")
    print(f"    black (<{BLACK:.2f}): {fmt(black)}")


def main(argv: list[str] | None = None) -> int:
    names = list(argv if argv is not None else sys.argv[1:])
    if not names:
        names = sorted(p.stem[len("h2h-"):] for p in Path("logs").glob("h2h-*.log"))
    for name in names:
        report(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
