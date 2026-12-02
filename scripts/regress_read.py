#!/usr/bin/env python3
"""Read a victory log the way this bisect's FACTS define the number.

The world starts at the first report line with 1000+ draws/frame; the number
is the median fps of the LAST 25 such lines, plus draws/busy/preparing over the
same window (shared with regress_profile.py through regress_common).  Usage:
python scripts/regress_read.py LOG [LOG...]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from regress_common import median, read_frames  # noqa: E402


def summary(path):
    rows = read_frames(path)
    if not rows:
        return {"log": Path(path).name, "world": 0}
    win = rows[-25:]
    return {
        "log": Path(path).name,
        "world": len(rows),
        "first": rows[0]["t"][11:19],
        "last": rows[-1]["t"][11:19],
        "fps": median([r["fps"] for r in win], 2),
        "ms": median([r["ms"] for r in win], 1),
        "draws": int(median([r["draws"] for r in win], 0)),
        "prep": median([r["prep"] for r in win], 1),
        "gpu": median([r["gpu"] for r in win], 1),
        "busy": (
            int(median([r["busy"] for r in win if r["busy"] is not None], 0))
            if any(r["busy"] is not None for r in win)
            else None
        ),
        "span": f"{min(r['fps'] for r in win):.1f}-{max(r['fps'] for r in win):.1f}",
    }


def main(argv):
    print(
        f"{'log':<34}{'world':>6}{'fps':>7}{'ms':>8}{'draws':>7}"
        f"{'prep':>7}{'gpu':>7}{'busy':>6}  span        window"
    )
    for path in argv:
        s = summary(path)
        if not s["world"]:
            print(f"{s['log']:<34}{0:>6}   never reached the world (no 1000+ draw line)")
            continue
        print(
            f"{s['log']:<34}{s['world']:>6}{s['fps']:>7.2f}{s['ms']:>8.1f}"
            f"{s['draws']:>7}{s['prep']:>7.1f}{s['gpu']:>7.1f}"
            f"{(str(s['busy']) + ' %') if s['busy'] is not None else '-':>6}"
            f"  {s['span']:<11} {s['first']}-{s['last']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
