"""What is resident at a scene, how often each class is touched, and what
landed on the frames that waited.

    python scripts/resinventory.py logs/victory-....log [more.log ...]

Reads a diagnostics run's log for the lines rdna 0171/0172 writes:

- `residency inventory (...)`: every class of card memory with its MB, whether
  it is ours or the title's, the touches a frame and the share of frames that
  touched it (`crate::reslog`'s counters: a host copy made, a block cut or
  given back, a snapshot taken, a buffer copied, a pipeline made);
- `frames: ...`: the world's present intervals (1500+ draws a frame) p50/p99/p99.9,
  the longest, and the frames over `VICTORY_HITCH_MS` (a hitch);
- `hitch: frame N waited M ms; since the frame before: ...`: every hitch with
  the residency events inside it, by class and size.

It also keeps the residency line's budget/use/over per line, and the frame
line's own fps over the lines with a world in them (1000+ draws/frame), so one
arm of a booking can be read beside another. No figure is invented: what a log
does not carry is printed as "not logged".
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

FRAME = re.compile(
    r"(?P<fps>\d+(?:\.\d+)?) fps, (?P<ms>\d+(?:\.\d+)?) ms/frame .*?"
    r"(?P<draws>\d+) draws/frame"
)
RESIDENCY = re.compile(
    r"budget (?P<budget>\d+) MB, in use (?P<used>\d+) MB \((?P<side>over|under) by (?P<over>\d+) MB"
)
CLASS = re.compile(
    r"^(?P<name>[A-Za-z][A-Za-z ]*?) (?P<mb>\d+) MB \((?P<owner>.+?), (?P<touch>[\d.]+) a frame, "
    r"(?P<bytes>[\d.]+) MB a frame, in (?P<share>\d+) % of them\)"
    r"(?: \((?P<empty>\d+) MB of them in no texel\))?$"
)
REST = re.compile(
    r"swap chain, pipelines and the title's own placed memory (?P<rest>\d+) MB; "
    r"total (?P<total>\d+) MB of a (?P<budget>\d+) MB budget "
    r"\((?P<side>over|under) by (?P<over>\d+) MB\); "
    r"(?P<cold>\d+) cold host copies cut to their small levels \((?P<cold_mb>\d+) MB\)"
)
FRAMES = re.compile(
    r"frames: (?P<frames>\d+) in the world, the last (?P<kept>\d+) at p50 (?P<p50>[\d.]+) ms, "
    r"p99 (?P<p99>[\d.]+) ms, p99\.9 (?P<p999>[\d.]+) ms, the longest (?P<longest>[\d.]+) ms; "
    r"(?P<hitches>\d+) over (?P<threshold>\d+) ms \((?P<hitch_s>[\d.]+) s in them, "
    r"(?P<share>[\d.]+) % of those frames' time\); "
    r"(?P<with_event>\d+) of the hitches had a residency event in the frame"
    r"(?: \((?P<by_class>[^)]*)\))?"
)
HITCH = re.compile(
    r"hitch: frame (?P<frame>\d+) waited (?P<ms>\d+) ms; since the frame before: "
    r"(?P<events>\d+) residency events: (?P<list>.*)$"
)
# A class name can hold capitals (BVH arenas); a line's tracing fields
# (`frame=… ms=… events=…`) follow the message and are not events.
EVENT = re.compile(r"^(?P<name>[A-Za-z][A-Za-z ]*?) (?:\+(?P<mb>[\d.]+) MB )?\((?P<what>.*)\)$")
FIELDS = re.compile(r"^(?:\.\.\. )?frame=\d+ ms=\d+ events=\d+$")
FIELDS_TAIL = re.compile(r"\s*frame=\d+ ms=\d+ events=\d+$")
# A log written to a console carries the tracing fields' colour codes.
ANSI = re.compile(r"\[[0-9;]*m")


def lines(path: Path):
    with path.open("rb") as f:
        for raw in f:
            yield raw.decode("utf-8", "replace")


def parse_events(text: str) -> list[dict]:
    """The events named in a hitch line: class, MB (0 when none), and why."""
    text = text.strip()
    if text.endswith("; ..."):
        text = text[: -len("; ...")]
    if not text:
        return []
    events = []
    for piece in text.split("; "):
        piece = piece.strip()
        # The tracing fields can follow the last event with no separator.
        piece = ANSI.sub("", FIELDS_TAIL.sub("", piece))
        if not piece.strip(". ") or FIELDS.match(piece):
            continue
        match = EVENT.match(piece)
        if not match:
            events.append({"class": "?", "mb": 0.0, "what": piece.strip()})
            continue
        events.append(
            {
                "class": match["name"],
                "mb": float(match["mb"]) if match["mb"] else 0.0,
                "what": match["what"],
            }
        )
    return events


def parse_inventory(text: str) -> dict | None:
    """The classes of the last inventory line, and its total."""
    at = text.find("residency inventory")
    if at < 0:
        return None
    body = text[at:]
    body = body.split(": ", 1)[-1] if ": " in body else body
    rest = REST.search(body)
    if not rest:
        return None
    before = body[: rest.start()].rstrip("; ")
    classes = []
    for piece in before.split("; "):
        match = CLASS.match(piece.strip())
        if not match:
            continue
        classes.append(
            {
                "name": match["name"],
                "mb": int(match["mb"]),
                "owner": match["owner"],
                "touch": float(match["touch"]),
                "mb_a_frame": float(match["bytes"]),
                "share": int(match["share"]),
                "empty_mb": int(match["empty"]) if match["empty"] else None,
            }
        )
    return {
        "classes": classes,
        "rest_mb": int(rest["rest"]),
        "total_mb": int(rest["total"]),
        "budget_mb": int(rest["budget"]),
        "over_mb": int(rest["over"]) if rest["side"] == "over" else -int(rest["over"]),
        "cold": int(rest["cold"]),
        "cold_mb": int(rest["cold_mb"]),
    }


def report(path: Path) -> dict:
    """One run's inventory, frames, hitches, card residency and fps."""
    out: dict = {
        "log": str(path),
        "frames": [],
        "residency": [],
        "inventory": None,
        "frame_stats": None,
        "hitches": [],
    }
    for raw in lines(path):
        line = ANSI.sub("", raw)
        if (match := FRAME.search(line)) and int(match["draws"]) >= 1000:
            out["frames"].append((float(match["fps"]), float(match["ms"]), int(match["draws"])))
        if match := RESIDENCY.search(line):
            out["residency"].append(
                {
                    "budget": int(match["budget"]),
                    "used": int(match["used"]),
                    "over": int(match["over"]) if match["side"] == "over" else -int(match["over"]),
                }
            )
        if "residency inventory" in line:
            if inventory := parse_inventory(line):
                out["inventory"] = inventory
        if match := FRAMES.search(line):
            out["frame_stats"] = {
                "frames": int(match["frames"]),
                "kept": int(match["kept"]),
                "p50": float(match["p50"]),
                "p99": float(match["p99"]),
                "p999": float(match["p999"]),
                "longest": float(match["longest"]),
                "hitches": int(match["hitches"]),
                "threshold": int(match["threshold"]),
                "hitch_s": float(match["hitch_s"]),
                "share": float(match["share"]),
                "with_event": int(match["with_event"]),
            }
        if match := HITCH.search(line):
            stamp = re.search(r"^(\S+)Z", line.strip())
            out["hitches"].append(
                {
                    "frame": int(match["frame"]),
                    "ms": int(match["ms"]),
                    "n": int(match["events"]),
                    "at": stamp.group(1) if stamp else None,
                    "events": parse_events(match["list"]),
                }
            )
    return out


def correlation(r: dict) -> dict:
    """Which classes' events fell in the hitches, and how much of the hitch
    time had one: the line-up the section asks for, counted."""
    by_class: dict[str, int] = {}
    with_event = 0
    ms_with_event = 0
    ms_without = 0
    for hitch in r["hitches"]:
        classes = {event["class"] for event in hitch["events"]}
        for name in classes:
            by_class[name] = by_class.get(name, 0) + 1
        if classes:
            with_event += 1
            ms_with_event += hitch["ms"]
        else:
            ms_without += hitch["ms"]
    return {
        "hitches": len(r["hitches"]),
        "with_event": with_event,
        "ms_with_event": ms_with_event,
        "ms_without": ms_without,
        "by_class": dict(sorted(by_class.items(), key=lambda kv: -kv[1])),
    }


def worst(r: dict, count: int = 10) -> list[dict]:
    """The longest hitches, longest first."""
    return sorted(r["hitches"], key=lambda h: -h["ms"])[:count]


def show(r: dict) -> None:
    print(f"== {Path(r['log']).name}")
    frames = r["frames"]
    if frames:
        fps = [f for f, _, _ in frames]
        print(
            f"   world frame lines : {len(frames)}, median {statistics.median(fps):.2f} fps, "
            f"draws {frames[-1][2]}"
        )
    else:
        print("   world frame lines : none (the run never reached the world)")
    if stats := r["frame_stats"]:
        print(
            f"   frames            : {stats['frames']} presented, last {stats['kept']}: "
            f"p50 {stats['p50']:.1f} ms, p99 {stats['p99']:.1f} ms, "
            f"p99.9 {stats['p999']:.1f} ms, longest {stats['longest']:.1f} ms; "
            f"{stats['hitches']} over {stats['threshold']} ms ({stats['hitch_s']:.1f} s, "
            f"{stats['share']:.1f} % of their time)"
        )
    else:
        print("   frames            : not logged (no `frames:` line)")
    res = r["residency"]
    if res:
        worst_over = max(res, key=lambda e: e["over"])
        last = res[-1]
        print(
            f"   card memory       : last {last['used']} of {last['budget']} MB "
            f"({last['over']:+d} MB), worst {worst_over['over']:+d} MB over "
            f"of a {worst_over['budget']} MB budget, over {len(res)} lines"
        )
    else:
        print("   card memory       : not logged")
    if inv := r["inventory"]:
        print(
            f"   inventory         : total {inv['total_mb']} of {inv['budget_mb']} MB "
            f"({inv['over_mb']:+d}), the rest {inv['rest_mb']} MB; "
            f"{inv['cold']} cold host copies cut ({inv['cold_mb']} MB)"
        )
        print("      class                 MB   ours/the title's                 a frame   MB/frame  frames  note")
        for entry in inv["classes"]:
            note = f"{entry['empty_mb']} MB in no texel" if entry["empty_mb"] is not None else ""
            print(
                f"      {entry['name']:<20} {entry['mb']:>5}   {entry['owner']:<30} "
                f"{entry['touch']:>6.2f} {entry['mb_a_frame']:>9.1f} {entry['share']:>6} %  {note}"
            )
        print(f"      {'swap chain + pipelines + placed':<20} {inv['rest_mb']:>5}")
    else:
        print("   inventory         : not logged (VICTORY_RESIDENCY_LOG=0?)")
    corr = correlation(r)
    if corr["hitches"]:
        classes = ", ".join(f"{name} {n}" for name, n in corr["by_class"].items()) or "none"
        print(
            f"   hitches           : {corr['hitches']} logged, {corr['with_event']} with a "
            f"residency event in the frame ({corr['ms_with_event'] / 1000:.1f} s of them), "
            f"{corr['ms_without'] / 1000:.1f} s without; by class: {classes}"
        )
        for hitch in worst(r):
            named = "; ".join(
                f"{e['class']} +{e['mb']:.1f} MB ({e['what']})" if e["mb"] else f"{e['class']} ({e['what']})"
                for e in hitch["events"][:4]
            )
            print(f"      frame {hitch['frame']:>6} {hitch['ms']:>5} ms: {named or 'nothing logged'}")
    else:
        print("   hitches           : none over the threshold (or not logged)")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("logs", nargs="+")
    parser.add_argument("--json", action="store_true", help="the report as JSON")
    args = parser.parse_args(argv)
    if args.json:
        print(json.dumps([report(Path(name)) for name in args.logs], indent=2))
        return 0
    for name in args.logs:
        show(report(Path(name)))
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
