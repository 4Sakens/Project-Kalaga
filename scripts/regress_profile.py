#!/usr/bin/env python3
"""Profile one victory log over the bisect's own window.

`regress_read.py` gives the frame number (median fps of the LAST 25 frame lines
with 1000+ draws).  This reads the runtime's own per-frame profile lines that
fall inside that same window, so the table's "of it: ..." rows are the same 25
frames and not another slice of the log (the window is shared through
regress_common).

Usage: python scripts/regress_profile.py LOG [LOG...]
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from regress_common import median, window  # noqa: E402

PREP = re.compile(r"preparing per frame, the submitting thread: (?P<body>.*)$")
CARD = re.compile(r"the card's clock per frame: (?P<body>.*)$")
SUM = re.compile(r"submitting phases per frame:.*?\(sum (?P<sum>[0-9.]+) ms\)")

# (label, regex on the preparing line's body)
FIELDS = [
    ("watch", r"([0-9.]+) ms asking the write watch"),
    ("lists", r"([0-9.]+) in the lists' steps"),
    ("refreshes", r"refreshes ([0-9.]+) in"),
    ("snapshots", r"([0-9.]+) snapshots"),
    ("send", r"([0-9.]+) sending the lists"),
    ("heaps_swept", r"([0-9.]+) the heaps' records and what is swept"),
    ("heaps_end", r"at the end ([0-9.]+) waiting for the heaps' records"),
]

CARD_FIELDS = [
    ("nothing_queued", r"nothing of ours queued ([0-9.]+) ms"),
    ("stood_waiting", r"stood waiting for the card ([0-9.]+) ms"),
    ("card_busy_pct", r"the card about ([0-9]+)% busy by this count"),
]

KEYS = ["fps", "ms", "gpu"] + [k for k, _ in FIELDS] + ["phase_sum"] + [
    k for k, _ in CARD_FIELDS
]


def profile(path):
    win = window(path)
    if not win:
        return {"log": Path(path).name, "n": 0}
    lo, hi = win[0]["t"], win[-1]["t"]
    got = {label: [] for label, _ in FIELDS}
    card = {label: [] for label, _ in CARD_FIELDS}
    sums = []
    for raw in Path(path).read_bytes().decode("utf-8", "replace").splitlines():
        ts = raw[:27]
        if not (lo <= ts <= hi):
            continue
        m = SUM.search(raw)
        if m:
            sums.append(float(m.group("sum")))
            continue
        m = PREP.search(raw)
        if m:
            for label, pat in FIELDS:
                hit = re.search(pat, m.group("body"))
                if hit:
                    got[label].append(float(hit.group(1)))
            continue
        m = CARD.search(raw)
        if m:
            for label, pat in CARD_FIELDS:
                hit = re.search(pat, m.group("body"))
                if hit:
                    card[label].append(float(hit.group(1)))
    out = {
        "log": Path(path).name,
        "n": len(sums),
        "fps": median([r["fps"] for r in win]),
        "ms": median([r["ms"] for r in win]),
        "gpu": median([r["gpu"] for r in win]),
    }
    for label, _ in FIELDS:
        out[label] = median(got[label])
    out["phase_sum"] = median(sums)
    for label, _ in CARD_FIELDS:
        out[label] = median(card[label])
    return out


def main(argv):
    print(f"{'log':<34}{'n':>4}" + "".join(f" {k:>13}" for k in KEYS))
    for path in argv:
        p = profile(path)
        if not p.get("n"):
            print(f"{p['log']:<34}    never reached the world")
            continue
        print(f"{p['log']:<34}{p['n']:>4}" + "".join(f" {str(p.get(k)):>13}" for k in KEYS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
