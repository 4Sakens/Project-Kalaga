"""The PCIe-window numbers of one victory log: the account, what went on the
card, and the frame.

Reads the runtime's own lines:

  victory_gpu::host: X fps, Y ms/frame (Z preparing: ...), D draws/frame
  victory_gpu::host: the card's clock per frame: nothing of ours queued N ms
    (the card about P% busy ...)
  victory_gpu::copystat: residency, the card as the system counts it: budget B
    MB, in use U MB (over by O MB / F MB free); ... windows on the card W MB ...
  victory_gpu::shadow: windows the card reads per frame: ... (rdna 0131)
  victory_gpu::shadow: windows on the card, hot: ... (rdna 0132)

The fps is the median of the last 25 frame lines with 1,000+ draws (the boat),
as every other measurement in docs/performance.md.

Usage: python scripts/pciereport.py logs/victory-*.log
"""

from __future__ import annotations

import re
import statistics
import sys
from pathlib import Path

FRAME = re.compile(
    r"(?P<fps>\d+(?:\.\d+)?) fps, (?P<ms>\d+(?:\.\d+)?) ms/frame "
    r"\((?P<cpu>\d+(?:\.\d+)?) preparing: .*?, (?P<draws>\d+) draws/frame"
)
IDLE = re.compile(r"nothing of ours queued (?P<idle>\d+(?:\.\d+)?) ms \(the card about (?P<busy>\d+)% busy")
RESIDENCY = re.compile(
    r"budget (?P<budget>\d+) MB, in use (?P<used>\d+) MB \((?P<side>over|under) by (?P<over>\d+) MB .*?"
    r"windows on the card (?P<win_card>\d+) MB"
)
HOT = re.compile(
    r"windows the card reads per frame: (?P<alive>\d+) alive \((?P<mb>\d+) MB, (?P<card_n>\d+) of them on the card "
    r"in (?P<card_mb>\d+) MB\); (?P<read_n>\d+) were read: (?P<read_mb>\d+) MB in (?P<draws>\d+) draws, "
    r"(?P<fill_mb>\d+) MB filled; the hottest[^:]*: (?P<top>.*)"
)
PROMO = re.compile(
    r"windows on the card, hot: (?P<promoted>\d+) promoted \((?P<promoted_mb>\d+) MB\), (?P<room>\d+) refused "
    r"for room, (?P<held>\d+) held .*?; (?P<on_card>\d+) MB of a cap of (?P<cap>\d+) MB"
)


def clean(text: str) -> list[str]:
    return re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines()


def median(values: list[float]) -> float:
    return statistics.median(values) if values else 0.0


def report(path: Path) -> None:
    lines = clean(path.read_text(encoding="utf-8", errors="replace"))
    frames, idle, residency, hot, promo = [], [], [], [], []
    for line in lines:
        if m := FRAME.search(line):
            frames.append(tuple(float(m[k]) for k in ("fps", "ms", "cpu", "draws")))
        elif m := IDLE.search(line):
            idle.append((float(m["idle"]), int(m["busy"])))
        elif m := RESIDENCY.search(line):
            residency.append({k: (m[k] if k == "side" else int(m[k])) for k in ("budget", "used", "side", "over", "win_card")})
        elif m := HOT.search(line):
            hot.append((m, {k: int(m[k]) for k in ("alive", "mb", "card_n", "card_mb", "read_n", "read_mb", "draws", "fill_mb")}))
        elif m := PROMO.search(line):
            promo.append({k: int(m[k]) for k in ("promoted", "promoted_mb", "room", "held", "on_card", "cap")})

    print(f"== {path.name}")
    world = [f for f in frames if f[3] >= 1000]
    tail = world[-25:]
    if not tail:
        print("   no world frame line (1,000+ draws)")
        return
    print(f"   world seconds (1000+ draws) : {len(world)}")
    print(f"   fps median (last 25)        : {median([f[0] for f in tail]):.2f}")
    print(f"   ms median (last 25)         : {median([f[1] for f in tail]):.1f}")
    print(f"   preparing median            : {median([f[2] for f in tail]):.1f} ms")
    print(f"   draws median                : {int(median([f[3] for f in tail]))}")
    if idle:
        last = idle[-25:]
        print(f"   nothing queued median       : {median([i[0] for i in last]):.1f} ms")
        print(f"   card busy median            : {int(median([float(i[1]) for i in last]))}%")
    if residency:
        r = residency[-1]
        print(
            f"   the card                    : {r['used']} MB in use of {r['budget']} MB "
            f"({r['side']} by {r['over']} MB), windows on the card {r['win_card']} MB"
        )
    if hot:
        m, h = hot[-1]
        print(
            f"   windows alive               : {h['alive']} ({h['mb']} MB), {h['card_n']} on the card in {h['card_mb']} MB"
        )
        print(f"   windows read a frame        : {h['read_mb']} MB in {h['draws']} draws, {h['fill_mb']} MB filled")
        print(f"   the hottest                 : {m['top'][:400]}")
    if promo:
        p = promo[-1]
        print(
            f"   on the card, hot            : {p['promoted']} promoted ({p['promoted_mb']} MB), "
            f"{p['room']} refused for room, {p['held']} held; {p['on_card']} MB of a cap of {p['cap']} MB"
        )


def main(argv: list[str]) -> int:
    for arg in argv:
        report(Path(arg))
    return 0


if __name__ == "__main__":
    sys.exit(main([a for a in sys.argv[1:] if not a.startswith("--")]))
