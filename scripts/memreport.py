"""Memory account of one victory log: peaks, the commit floor, and the frame.

Reads the runtime's own once-a-second lines, so before and after numbers come
from the same place:

  victory_gpu::copystat: memory: N MB private (... the PC has F MB free and C
    MB left to commit); host copies of title memory: A alive B MB, of them W
    windows outside buffers V MB; ... host textures: H alive T MB, ...
  victory_gpu::host: X fps, Y ms/frame (...), D draws/frame
  victory_gpu::residency: host memory pressure: reclaiming idle upload storage

Usage: python logs/memreport.py logs/victory-*.log [more.log ...]
"""

from __future__ import annotations

import re
import statistics
import sys
from pathlib import Path

MEMORY = re.compile(
    r"memory: (?P<private>\d+) MB private \((?P<working>\d+) MB of it in memory; "
    r"the PC has (?P<free>\d+) MB free and (?P<commit>\d+) MB left to commit\); "
    r"host copies of title memory: (?P<copies>\d+) alive (?P<copies_mb>\d+) MB, "
    r"of them (?P<windows>\d+) windows outside buffers (?P<windows_mb>\d+) MB; "
    r"snapshot buffers kept: (?P<snap>\d+) reserving (?P<snap_mb>\d+) MB; "
    r"staging of textures: (?P<stage>\d+) alive (?P<stage_mb>\d+) MB, "
    r"\d+ kept by their texture; host textures: (?P<tex>\d+) alive (?P<tex_mb>\d+) MB"
)
FRAME = re.compile(
    r"(?P<fps>\d+(?:\.\d+)?) fps, (?P<ms>\d+(?:\.\d+)?) ms/frame .*?, "
    r"(?P<draws>\d+) draws/frame"
)
PRESSURE = re.compile(r"host memory pressure: reclaiming idle upload storage.*available_commit_mib=(?P<commit>\d+)")
WINDOW_USE = re.compile(
    r"windows outside buffers \(grid (?P<grid>\d+) KiB\): (?P<copied>\d+) MB of their pages ever copied, "
    r"(?P<slots>\d+) shown by descriptor slots (?P<slots_mb>\d+) MB, "
    r"(?P<held>\d+) held by lists or the pass over the heap (?P<held_mb>\d+) MB, "
    r"(?P<unsized>\d+) asked for without a length (?P<unsized_mb>\d+) MB"
)


def report(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8", errors="replace")
    # The runtime colours its fields (tracing's ANSI): `field\x1b[0m\x1b[2m=`.
    raw = re.sub(r"\x1b\[[0-9;]*m", "", raw)
    text = raw.splitlines()
    mem: list[dict] = []
    frames: list[dict] = []
    pressures: list[int] = []
    uses: list[dict] = []
    for line in text:
        if m := MEMORY.search(line):
            mem.append({k: int(v) for k, v in m.groupdict().items()})
        elif m := FRAME.search(line):
            frames.append({"fps": float(m["fps"]), "ms": float(m["ms"]), "draws": int(m["draws"])})
        elif m := PRESSURE.search(line):
            pressures.append(int(m["commit"]))
        elif m := WINDOW_USE.search(line):
            uses.append({k: int(v) for k, v in m.groupdict().items()})
    world = [f for f in frames if f["draws"] >= 1000]
    tail = world[-25:]
    return {
        "log": path.name,
        "samples": len(mem),
        "peak_private_mb": max((m["private"] for m in mem), default=0),
        "peak_working_mb": max((m["working"] for m in mem), default=0),
        "min_commit_mb": min((m["commit"] for m in mem), default=0),
        "peak_windows_mb": max((m["windows_mb"] for m in mem), default=0),
        "peak_windows": max((m["windows"] for m in mem), default=0),
        "peak_copies_mb": max((m["copies_mb"] for m in mem), default=0),
        "peak_textures_mb": max((m["tex_mb"] for m in mem), default=0),
        "peak_textures": max((m["tex"] for m in mem), default=0),
        "peak_snapshot_mb": max((m["snap_mb"] for m in mem), default=0),
        "peak_staging_mb": max((m["stage_mb"] for m in mem), default=0),
        "pressure_first_commit_mb": pressures[0] if pressures else None,
        "pressure_events": len(pressures),
        "window_use_last": uses[-1] if uses else None,
        "world_seconds": len(world),
        "fps_median_last25": round(statistics.median([f["fps"] for f in tail]), 2) if tail else None,
        "ms_median_last25": round(statistics.median([f["ms"] for f in tail]), 1) if tail else None,
        "draws_median_last25": int(statistics.median([f["draws"] for f in tail])) if tail else None,
    }


def main(argv: list[str]) -> int:
    rows = [report(Path(a)) for a in argv]
    keys = [
        ("log", "log", "%s"),
        ("peak_private_mb", "private peak MB", "%d"),
        ("peak_working_mb", "working peak MB", "%d"),
        ("min_commit_mb", "commit floor MB", "%d"),
        ("peak_copies_mb", "host copies peak MB", "%d"),
        ("peak_windows_mb", "windows peak MB", "%d"),
        ("peak_windows", "windows peak count", "%d"),
        ("peak_textures_mb", "host textures peak MB", "%d"),
        ("peak_textures", "host textures peak count", "%d"),
        ("peak_snapshot_mb", "snapshots peak MB", "%d"),
        ("peak_staging_mb", "staging peak MB", "%d"),
        ("pressure_events", "pressure events", "%d"),
        ("world_seconds", "world seconds", "%d"),
        ("fps_median_last25", "fps median (last 25)", "%s"),
        ("ms_median_last25", "ms median (last 25)", "%s"),
        ("draws_median_last25", "draws median", "%s"),
    ]
    width = max(len(label) for _, label, _ in keys)
    for row in rows:
        print(f"== {row['log']}")
        for key, label, fmt in keys:
            value = row[key]
            print(f"   {label:<{width}} : {fmt % value if value is not None else '-'}")
        use = row["window_use_last"]
        if use:
            print(f"   {'window use':<{width}} : grid {use['grid']} KiB, pages ever copied "
                  f"{use['copied']} MB; {use['slots']} slot-held {use['slots_mb']} MB; "
                  f"{use['held']} list-held {use['held_mb']} MB; "
                  f"{use['unsized']} unsized {use['unsized_mb']} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
