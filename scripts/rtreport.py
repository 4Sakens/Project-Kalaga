"""What a run of the title's own ray tracing did: the report for one log.

    python scripts/rtreport.py logs/victory-20261202-....log [more.log ...]

Prints, for each log: whether AMD's `IntersectBvhNode` extension came up on
this card (and which support code answered), whether the structure builder
ran and when it was let go, the frame line's figures over the lines with a
world in them (1000+ draws/frame), the card's memory as the residency line
counts it, the title memory by address (pages, arenas, packed structures),
the frame's dropped builder stages, and any device removal or title crash.

The frame figure is the median of those lines, with the first and last for
the spread; it is the line's own last second, and at 2-3 s a frame the lines
are seconds apart, so the median is a mean over whole frames only when the
run holds its rate.  Every figure says which lines it came from.
"""

from __future__ import annotations

import re
import statistics
import sys
from pathlib import Path

FRAME = re.compile(
    r"(?P<fps>\d+(?:\.\d+)?) fps, (?P<ms>\d+(?:\.\d+)?) ms/frame .*?"
    r"(?P<draws>\d+) draws/frame"
)
RESIDENCY = re.compile(
    r"budget (?P<budget>\d+) MB, in use (?P<used>\d+) MB \(over by (?P<over>\d+) MB"
    r".*?BVH arenas (?P<bvh>\d+) MB"
)
MEMORY = re.compile(
    r"title memory by address: (?P<pages>\d+) pages \((?P<mb>\d+) MB\) in "
    r"(?P<arenas>\d+) arenas, (?P<copies>\d+) copies in all; per frame "
    r"(?P<reads>[\d.]+) dispatches that read, (?P<builds>[\d.]+) that build, "
    r"(?P<nocopy>[\d.]+) pages that had no copy, (?P<down>[\d.]+) pages turned down, "
    r"(?P<back>[\d.]+) results brought back;.*?(?P<packed>\d+(?:\.\d+)?) packed structures "
    r"\((?P<there>\d+) there\)"
)
DROPPED_BUILDER = re.compile(
    r"dropped (?P<n>[\d.]+)/frame without a host pipeline: a stage of the "
    r"ray-tracing structure builder, which is off"
)


def lines(path: Path):
    with path.open("rb") as f:
        for raw in f:
            yield raw.decode("utf-8", "replace")


def report(path: Path) -> dict:
    out: dict = {"log": str(path), "frames": [], "notes": []}
    for line in lines(path):
        if (m := FRAME.search(line)) and int(m["draws"]) >= 1000:
            out["frames"].append((float(m["fps"]), float(m["ms"]), int(m["draws"])))
        if "AMD hardware BVH ray-node intersection enabled" in line:
            out["hw"] = line.split("victory_gpu::host:")[-1].strip()
        if "AMD IntersectBvhNode extension is unavailable" in line:
            out["hw"] = "unavailable on this adapter (software fallback)"
        if "the ray-tracing structure builder runs" in line:
            out["builder"] = True
        if "the ray-tracing structure builder stays off" in line:
            out["builder"] = False
            out["notes"].append("builder stays off: a program has no host pipeline")
        if "the structure builder's delay is over" in line:
            out["delay"] = line.split("victory_gpu::pipeline:")[-1].strip()
        if (m := RESIDENCY.search(line)):
            out["residency"] = {k: int(m[k]) for k in ("budget", "used", "over", "bvh")}
        if (m := MEMORY.search(line)):
            out["memory"] = {
                "pages": int(m["pages"]),
                "mb": int(m["mb"]),
                "arenas": int(m["arenas"]),
                "copies": int(m["copies"]),
                "reads": float(m["reads"]),
                "builds": float(m["builds"]),
                "no_copy": float(m["nocopy"]),
                "turned_down": float(m["down"]),
                "back": float(m["back"]),
                "packed": float(m["packed"]),
                "packed_there": int(m["there"]),
            }
        if (m := DROPPED_BUILDER.search(line)):
            out["dropped_builder"] = float(m["n"])
        if "device removal" in line.lower() or "removed the device" in line.lower():
            out["notes"].append("DEVICE REMOVAL: " + line.strip()[:160])
        if "access violation" in line.lower():
            out["notes"].append("TITLE CRASH: " + line.strip()[:160])
    return out


def show(r: dict) -> None:
    print(f"== {Path(r['log']).name}")
    print(f"   hardware node test : {r.get('hw', 'not tried (VICTORY_HW_BVH unset)')}")
    print(f"   builder            : {'runs' if r.get('builder') else 'off / not reached'}")
    if r.get("delay"):
        print(f"   delayed start      : {r['delay']}")
    frames = r["frames"]
    if frames:
        fps = [f for f, _, _ in frames]
        ms = [m for _, m, _ in frames]
        print(
            f"   world frame lines  : {len(frames)}  median {statistics.median(fps):.2f} fps "
            f"({statistics.median(ms):.0f} ms)  first {fps[0]:.2f}  last {fps[-1]:.2f}  "
            f"min {min(fps):.2f}  max {max(fps):.2f}  draws {frames[-1][2]}"
        )
        tail = frames[-25:]
        tf = [f for f, _, _ in tail]
        print(f"   last-25 median     : {statistics.median(tf):.2f} fps over {len(tail)} lines")
    else:
        print("   world frame lines  : none (the run never reached the world)")
    if (res := r.get("residency")):
        print(
            f"   card memory        : {res['used']} MB of {res['budget']} "
            f"(over by {res['over']}), BVH arenas {res['bvh']} MB"
        )
    if (mem := r.get("memory")):
        print(
            f"   title memory by addr: {mem['pages']} pages ({mem['mb']} MB) in {mem['arenas']} "
            f"arenas, {mem['copies']} copies; per frame {mem['reads']:.0f} read "
            f"{mem['builds']:.0f} build, {mem['no_copy']:.0f} no copy, "
            f"{mem['turned_down']:.0f} turned down, {mem['back']:.0f} back; "
            f"{mem['packed']:.0f} packed structures ({mem['packed_there']} there)"
        )
    if "dropped_builder" in r:
        print(f"   builder stages off : {r['dropped_builder']:.0f} dropped draws/frame")
    for note in r["notes"]:
        print(f"   ! {note}")


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    for name in argv:
        show(report(Path(name)))
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
