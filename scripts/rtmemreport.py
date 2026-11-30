"""Render-target memory of one victory log: the inventory, the card's budget, the frame.

Reads the runtime's own lines, so the two halves of an A/B read the same way:

  victory_gpu::resource: targets: N host copies the host renders to or writes,
    M MB; their first level alone would take ...; the console's own layout asks
    ...; a live target already lay in the memory of ... (one every twelfth
    memory line, ~1 minute)
  victory_gpu::copystat: residency, the card as the system counts it: budget
    B MB, in use U MB (... by ... / ... free)
  victory_gpu::host: X fps, Y ms/frame (... preparing ...), D draws/frame

Usage: python scripts/rtmemreport.py logs/rtmem-base.log [more.log ...]
"""

from __future__ import annotations

import re
import statistics
import sys
from pathlib import Path

RESIDENCY = re.compile(
    r"residency, the card as the system counts it: budget (?P<budget>\d+) MB, in use "
    r"(?P<use>\d+) MB \((?P<over>[^)]*)\)"
)
TARGETS = re.compile(r"targets: (?P<count>\d+) host copies .*?, (?P<mb>\d+) MB; their first level alone")
TARGETS_ROW = re.compile(r"targets: (?P<row>\d+x\d+ .*?); console format (?P<format>\d+) as host")
CONSOLE = re.compile(r"the console's own layout asks (?P<console>\d+) MB")
TWINS = re.compile(r"twins of depth textures: (?P<mb>\d+) MB")
FRAME = re.compile(
    r"(?P<fps>\d+(?:\.\d+)?) fps, (?P<ms>\d+(?:\.\d+)?) ms/frame "
    r"\((?P<prep>[^)]*)\), (?P<draws>\d+) draws/frame"
)


def report(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"\x1b\[[0-9;]*m", "", raw)
    lines = raw.splitlines()
    residencies = [m.groupdict() for m in (RESIDENCY.search(line) for line in lines) if m]
    inventories = [m.groupdict() for m in (TARGETS.search(line) for line in lines) if m]
    rows: list[str] = []
    console = None
    for line in lines:
        if m := CONSOLE.search(line):
            console = m.groupdict()
        elif TARGETS_ROW.search(line):
            rows.append(line.split("targets: ", 1)[1])
    twins = [m.groupdict() for m in (TWINS.search(line) for line in lines) if m]
    world: list[tuple[float, float, int, int]] = []
    for line in lines:
        m = FRAME.search(line)
        if not m or int(m["draws"]) < 1000:
            continue
        # The parens open with the preparing time: `85.0 preparing: copies ...`.
        prep = re.search(r"(\d+(?:\.\d+)?) preparing", m["prep"])
        if prep:
            world.append((float(m["fps"]), float(m["ms"]), float(prep.group(1)), int(m["draws"])))
    # The frame: the last 25 world frame lines of the boat.
    last = world[-25:]
    out = {
        "log": path.name,
        "residency": residencies[-1] if residencies else None,
        "inventory": inventories[-1] if inventories else None,
        "console": console,
        "rows": rows[-16:],
        "twins_mb": twins[-1]["mb"] if twins else None,
        "frames": len(last),
        "fps": statistics.median(f[0] for f in last) if last else None,
        "ms": statistics.median(f[1] for f in last) if last else None,
        "prep": statistics.median(f[2] for f in last) if last else None,
        "draws": statistics.median(f[3] for f in last) if last else None,
    }
    return out


def show(r: dict) -> None:
    print(f"== {r['log']}")
    if r["residency"]:
        x = r["residency"]
        print(f"   the card: budget {x['budget']} MB, in use {x['use']} MB ({x['over']})")
    else:
        print("   the card: no residency line (a release build does not print it)")
    if r["inventory"]:
        x = r["inventory"]
        print(f"   targets: {x['count']} copies, {x['mb']} MB", end="")
        if r["console"]:
            print(f"; the console's layout asks {r['console']['console']} MB", end="")
        print()
        for row in r["rows"]:
            print(f"     {row}")
    else:
        print("   targets: no inventory line (nothing ran a twelfth memory line yet)")
    if r["twins_mb"]:
        print(f"   twins of depth textures: {r['twins_mb']} MB")
    if r["fps"]:
        print(
            f"   frame: {r['fps']:.2f} fps ({r['ms']:.0f} ms), preparing {r['prep']:.0f} ms, "
            f"{r['draws']:.0f} draws, {r['frames']} world frame lines"
        )
    else:
        print("   frame: no world frame line with 1000+ draws")


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    for name in argv[1:]:
        show(report(Path(name)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
