"""The indirect-execution numbers of one victory log, for the merge A/B.

Reads the runtime's own lines:

  victory_gpu::host: X fps, Y ms/frame (...), D draws/frame
  victory_gpu::host: the card's clock per frame: nothing of ours queued N ms
    (the card about P% busy ...
  victory_gpu::draw: renderer port 1: indirect executions with arguments or
    count in place per frame: A, of them B clamped ...
  victory_gpu::draw: indirect merge per frame: C executions for D records ...
  victory_gpu::texture: alias copies per frame: E recorded for F distinct ...
  victory_gpu::draw: indirect translation per frame (sampled): ... clamp routes
    per frame: batch hit ..., new batch ..., window hit ..., standalone ...

The fps is the median of the last 25 frame lines with 1,000+ draws (the boat),
as every other measurement in docs/performance.md.

Usage: python scripts/indirectreport.py logs/victory-*.log [--all]
"""

from __future__ import annotations

import re
import statistics
import sys
from pathlib import Path

FRAME = re.compile(
    r"(?P<fps>\d+(?:\.\d+)?) fps, (?P<ms>\d+(?:\.\d+)?) ms/frame .*?, "
    r"(?P<draws>\d+) draws/frame"
)
IDLE = re.compile(
    r"nothing of ours queued (?P<idle>\d+(?:\.\d+)?) ms \(the card about (?P<busy>\d+)% busy"
)
IN_PLACE = re.compile(
    r"indirect executions with arguments or count in place per frame: "
    r"(?P<all>\d+(?:\.\d+)?), of them (?P<ordered>\d+(?:\.\d+)?)"
)
MERGE = re.compile(
    r"indirect merge per frame: (?P<calls>\d+(?:\.\d+)?) executions for "
    r"(?P<records>\d+(?:\.\d+)?) records .*?runs by records: (?P<sizes>[^\n]*)"
)
ALIAS = re.compile(
    r"alias copies per frame: (?P<copied>\d+(?:\.\d+)?) recorded for "
    r"(?P<pairs>\d+) distinct views, (?P<skipped>\d+(?:\.\d+)?) binds needed none"
)
ROUTES = re.compile(
    r"clamp routes per frame: batch hit (?P<batch_hit>\d+(?:\.\d+)?), new batch "
    r"(?P<batch_open>\d+(?:\.\d+)?), window hit (?P<window_hit>\d+(?:\.\d+)?), "
    r"standalone (?P<single>\d+(?:\.\d+)?)"
)


def clean(text: str) -> list[str]:
    return re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines()


def median(values: list[float]) -> float:
    return statistics.median(values) if values else 0.0


def report(path: Path) -> None:
    lines = clean(path.read_text(encoding="utf-8", errors="replace"))
    frames, idle, in_place, merge, alias, routes = [], [], [], [], [], []
    for line in lines:
        if m := FRAME.search(line):
            frames.append((float(m["fps"]), float(m["ms"]), int(m["draws"])))
        elif m := IDLE.search(line):
            idle.append((float(m["idle"]), int(m["busy"])))
        elif m := IN_PLACE.search(line):
            in_place.append((float(m["all"]), float(m["ordered"])))
        elif m := MERGE.search(line):
            merge.append((float(m["calls"]), float(m["records"]), m["sizes"]))
        elif m := ALIAS.search(line):
            alias.append((float(m["copied"]), int(m["pairs"]), float(m["skipped"])))
        elif m := ROUTES.search(line):
            routes.append(tuple(float(m[k]) for k in ("batch_hit", "batch_open", "window_hit", "single")))

    print(f"== {path.name}")
    world = [f for f in frames if f[2] >= 1000]
    tail = world[-25:]
    if not tail:
        print("   no world frame line (1,000+ draws)")
        return
    print(f"   world seconds (1000+ draws) : {len(world)}")
    print(f"   fps median (last 25)        : {median([f[0] for f in tail]):.2f}")
    print(f"   ms median (last 25)         : {median([f[1] for f in tail]):.1f}")
    print(f"   draws median                : {int(median([float(f[2]) for f in tail]))}")
    if idle:
        last = idle[-25:]
        print(f"   nothing queued median       : {median([i[0] for i in last]):.1f} ms")
        print(f"   card busy median            : {int(median([float(i[1]) for i in last]))}%")
    if in_place:
        all_, ordered = in_place[-1]
        print(f"   indirect executions a frame : {all_:.0f} (of them {ordered:.0f} clamped in order)")
    if merge:
        last = merge[-25:]
        calls = median([m[0] for m in last])
        records = median([m[1] for m in last])
        print(f"   merged executions a frame   : {calls:.0f} for {records:.0f} records ({records / max(calls, 1):.1f} a call)")
        print(f"   runs by records             : {last[-1][2]}")
    if alias:
        last = alias[-25:]
        print(
            f"   alias copies a frame        : {median([a[0] for a in last]):.0f} recorded for "
            f"{int(median([float(a[1]) for a in last]))} distinct views, "
            f"{median([a[2] for a in last]):.0f} binds needed none"
        )
    if routes:
        last = routes[-25:]
        names = ("batch hit", "new batch", "window hit", "standalone")
        print("   clamps a frame              : " + ", ".join(
            f"{name} {median([r[i] for r in last]):.0f}" for i, name in enumerate(names)
        ))


def main(argv: list[str]) -> int:
    for arg in argv:
        report(Path(arg))
    return 0


if __name__ == "__main__":
    sys.exit(main([a for a in sys.argv[1:] if not a.startswith("--")]))
