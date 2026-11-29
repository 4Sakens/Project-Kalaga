"""The card's time per program and per frame, from victory logs.

Reads the runtime's own lines, so two runs read the same way:

  victory_gpu::host: X fps, Y ms/frame (...), D draws/frame
  victory_gpu::host: the card's clock per frame: nothing of ours queued N ms
    (the card about P% busy by this count), ...
  victory_gpu::copystat: the card's time by command (timing run), all 5 kinds
    together: T ms a frame; by first word: ...
  victory_gpu::copystat: the card's time by command (timing run): A ms a frame
    in B commands a frame, the longest C ms: <key>

A timing run prints one block a second: the sums by kind, then the 40 heaviest
commands. The keys already name the programs (`[mesh <hash>, pixel <hash>]`),
so summing the blocks that reached the world ranks programs by the card's
time. The frame lines give the fps (median of the last 25 with 1000+ draws)
and the card's idle time.

Usage: python scripts/gpucost.py logs/victory-*.log [--top 25] [--blocks]
"""

from __future__ import annotations

import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

FRAME = re.compile(
    r"(?P<fps>\d+(?:\.\d+)?) fps, (?P<ms>\d+(?:\.\d+)?) ms/frame .*?, "
    r"(?P<draws>\d+) draws/frame"
)
IDLE = re.compile(
    r"nothing of ours queued (?P<idle>\d+(?:\.\d+)?) ms \(the card about (?P<busy>\d+)% busy"
)
ALL = re.compile(r"all \d+ kinds together: (?P<ms>\d+(?:\.\d+)?) ms a frame")
COMMAND = re.compile(
    r"the card's time by command \(timing run\): (?P<ms>\d+(?:\.\d+)?) ms a frame in "
    r"(?P<count>\d+(?:\.\d+)?) commands a frame, the longest (?P<longest>\d+(?:\.\d+)?) ms: (?P<key>.+)$"
)


def clean(text: str) -> list[str]:
    return re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines()


def blocks(lines: list[str]) -> list[tuple[float, list[tuple[float, float, float, str]]]]:
    """The timing run's blocks: (the frame's commanded ms, its heaviest rows)."""
    out, total, rows = [], None, []
    for line in lines:
        if m := COMMAND.search(line):
            if total is None:
                total = 0.0
            rows.append((float(m["ms"]), float(m["count"]), float(m["longest"]), m["key"].strip()))
        elif (a := ALL.search(line)) and total is not None:
            out.append((float(a["ms"]), rows))
            total, rows = None, []
    return out


def report(path: Path, top: int, show_blocks: bool) -> None:
    lines = clean(path.read_text(encoding="utf-8", errors="replace"))
    frames, idle = [], []
    for line in lines:
        if m := FRAME.search(line):
            frames.append((float(m["fps"]), float(m["ms"]), int(m["draws"])))
        elif m := IDLE.search(line):
            idle.append((float(m["idle"]), int(m["busy"])))
    world = [f for f in frames if f[2] >= 1000]
    tail = world[-25:]
    print(f"== {path.name}")
    if tail:
        print(f"   world seconds (1000+ draws)   : {len(world)}")
        print(f"   fps median (last 25)          : {statistics.median([f[0] for f in tail]):.2f}")
        print(f"   ms median (last 25)           : {statistics.median([f[1] for f in tail]):.1f}")
        print(f"   draws median                  : {int(statistics.median([f[2] for f in tail]))}")
    if idle:
        busy = idle[-25:]
        print(f"   nothing queued median         : {statistics.median([i[0] for i in busy]):.1f} ms")
        print(f"   card busy median              : {int(statistics.median([i[1] for i in busy]))}%")
    run = blocks(lines)
    if show_blocks:
        print("   timing blocks (ms commanded a frame): " + ", ".join(f"{t:.0f}" for t, _ in run))
    # The blocks that reached the world: the frame's own work, not the load.
    world_blocks = [b for b in run if b[0] >= 100.0]
    if not world_blocks:
        return
    agg: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    for _, rows in world_blocks:
        for ms, count, longest, key in rows:
            e = agg[key]
            e[0] += ms
            e[1] += count
            e[2] = max(e[2], longest)
    n = len(world_blocks)
    commanded = sum(t for t, _ in world_blocks) / n
    listed = sum(v[0] for v in agg.values()) / n
    print(f"   timing world blocks           : {n}, {commanded:.1f} ms commanded a frame, "
          f"{listed:.1f} of it in the {len(agg)} named keys")
    print(f"   {'ms/frame':>9}  {'count':>6}  {'longest':>7}  program")
    for key, (ms, count, longest) in sorted(agg.items(), key=lambda kv: -kv[1][0])[:top]:
        print(f"   {ms / n:9.2f}  {count / n:6.1f}  {longest:7.2f}  {key[:110]}")


def main(argv: list[str]) -> int:
    top, show = 25, False
    if "--top" in argv:
        i = argv.index("--top")
        top = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2 :]
    if "--blocks" in argv:
        argv.remove("--blocks")
        show = True
    for arg in argv:
        report(Path(arg), top, show)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
