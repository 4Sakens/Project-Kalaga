"""Read a helper-lane run's log: the host shader model, and whether the run
reached the world (frame lines with 1000+ draws).

No fps figure: the handoff's rule 6 measures speed with `scripts/bench.py`,
which this branch has no runtime support for, and the old median-of-25-lines
spanned 5.6-8.5 fps on one unchanged build. A picture run is valid when it
reached the world; it is not a measurement.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

FRAME = re.compile(r"([\d.]+) fps, ([\d.]+) ms/frame .*?(\d+) draws/frame")
MODEL = re.compile(r"host shader model.*")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: helperlanereport.py <log>", file=sys.stderr)
        return 2
    path = Path(argv[1])
    world = 0
    model = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = FRAME.search(line)
        if m and int(m.group(3)) >= 1000:
            world += 1
        elif MODEL.search(line) and model is None:
            model = line
    print(f"log {path.name}: {world} world frame lines (1000+ draws)")
    if model:
        print("model:", model.split("INFO", 1)[-1].strip())
    if world < 25:
        print("did not reach the world")
        return 1
    print("reached the world; pictures are the evidence, not this line")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
