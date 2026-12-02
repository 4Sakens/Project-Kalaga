"""The metric the post-0130 regression readers share.

Both readers have to slice the same frames, or their rows stop being
comparable: this module owns the frame-line pattern, the 1000-draw cut and the
last-25 window.  `regress_read.py` reports the fps of that window;
`regress_profile.py` reports the runtime's per-frame profile lines inside it.
"""

import re
import statistics
from pathlib import Path

FRAME = re.compile(
    r"^(?P<ts>\S+).*? (?P<fps>[0-9.]+) fps, (?P<ms>[0-9.]+) ms/frame "
    r"\((?P<prep>[0-9.]+) preparing:.*? (?P<gpu>[0-9.]+) on the GPU;.*? "
    r"(?P<draws>[0-9]+) draws/frame"
)
CARD_BUSY = re.compile(r"card busy ([0-9]+) ?%")
WINDOW = 25


def read_frames(path):
    """Every frame line with 1000+ draws, in order."""
    rows = []
    for raw in Path(path).read_bytes().decode("utf-8", "replace").splitlines():
        if "draws/frame" not in raw or " fps, " not in raw:
            continue
        m = FRAME.search(raw)
        if not m:
            continue
        draws = int(m.group("draws"))
        if draws < 1000:
            continue
        busy = CARD_BUSY.search(raw)
        rows.append(
            {
                "t": m.group("ts"),
                "fps": float(m.group("fps")),
                "ms": float(m.group("ms")),
                "prep": float(m.group("prep")),
                "gpu": float(m.group("gpu")),
                "draws": draws,
                "busy": int(busy.group(1)) if busy else None,
            }
        )
    return rows


def window(path):
    """The last WINDOW frames with 1000+ draws (the number's own frames)."""
    rows = read_frames(path)
    return rows[-WINDOW:]


def median(values, digits=1):
    """The median rounded to `digits`, or None for an empty list."""
    return round(statistics.median(values), digits) if values else None
