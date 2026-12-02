"""Read a `VICTORY_FRAMEGEN_TRACE=1` log and say what it proves.

The tracer (rdna 0156, `kalaga launch --framegen-trace`) writes four kinds of
line into the game log: `proxy call in`, `proxy call out`, `present path`
(our own path around the proxy) and, when a call has not returned for 1.5 s,
`proxy call has not returned` with the presenting thread's position. Reading
those by eye at one in the morning is how a decision table gets misread, so
this maps them to the rows of `docs/performance.md` -> "Frame generation" ->
"The instrument".

    python scripts/framegen_trace.py [LOG] [--json]

With no LOG it reads the newest `logs/victory-*.log` that carries a trace.
Exit 0 when it read a trace, 1 when the log has none, 2 when it is missing.
"""

from __future__ import annotations

import argparse
import datetime
import glob
import json
import re
import sys

ANSI = re.compile(r"\x1b\[[0-9;]*m")
MARK = "FidelityFX frame generation: "
FIELD = re.compile(r'(\w+)=("(?:[^"\\]|\\.)*"|\[[^\]]*\]|\S+)')
STAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z")

# What each verdict means, and the fix the decision table gives it.
ROWS = {
    "proxy": (
        "row 1: the proxy's call does not return, blocked inside AMD's code",
        "the present protocol: what the proxy is asked for at Present (sync "
        "interval, the UI/hudless resources, the configure it was never given)",
    ),
    "dxgi": (
        "row 2: the call is waiting in DXGI under the proxy (a real swap chain "
        "waiting for a buffer)",
        "ours: the swap chain description we hand it (buffer count, flags, "
        "scaling)",
    ),
    "ours": (
        'row 3: our own present path is stuck (`call = "our present path"`)',
        "the address named: the copy wait, the HUD-less capture or prepare",
    ),
    "no-forward": (
        "row 3: `present begins` was logged and the proxy was never entered "
        "for that frame, and nothing named where it stopped",
        "the copy list, the HUD-less capture or prepare",
    ),
    "error": ("row 5: a proxy call returned an error", "the call's arguments, from the same line"),
    "stopped": (
        "row 6: the last proxy call returned and the title never presented "
        "again -- it stopped presenting by itself",
        "the title's frame loop between presents (its pipeline creation eats "
        "the 30 s startup budget): give startup less to do",
    ),
    "ended": (
        "the log ends inside a proxy call, before the 1.5 s report: the run "
        "stopped there",
        "run again with a longer window; the call in flight at the end is the one",
    ),
    "clean": ("every proxy call returned and presents continue: nothing in this window is stuck", ""),
    "nothing": ("no trace lines: this log was not made with VICTORY_FRAMEGEN_TRACE=1", ""),
}


def fields(line: str) -> dict[str, str]:
    """The `key=value` pairs of a tracing line, quotes and brackets stripped."""
    found = {}
    for match in FIELD.finditer(line):
        value = match.group(2)
        if value.startswith('"') and value.endswith('"'):
            value = value[1:-1]
        found[match.group(1)] = value
    return found


def number(value: str, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def hresult(value: str) -> int | None:
    """`0x80004005` as an int; None when the field is not one."""
    try:
        return int(str(value), 0)
    except (TypeError, ValueError):
        return None


def stamp(line: str) -> float | None:
    """The line's time, as seconds, from the log's own stamp."""
    match = STAMP.match(ANSI.sub("", line))
    if not match:
        return None
    try:
        return datetime.datetime.fromisoformat(match.group(1)).timestamp()
    except ValueError:
        return None


def events(lines) -> list[dict]:
    """The trace's lines, in order, as events."""
    out = []
    for index, line in enumerate(lines):
        line = ANSI.sub("", line)
        at = line.find(MARK)
        if at < 0:
            continue
        what = line[at + len(MARK):].strip()
        if what.startswith("proxy call in"):
            kind = "in"
        elif what.startswith("proxy call out"):
            kind = "out"
        elif what.startswith("present path"):
            kind = "note"
        elif what.startswith("proxy call has not returned"):
            kind = "stall"
        else:
            continue
        event = fields(line)
        event["kind"] = kind
        event["line"] = index
        if kind != "out":
            event["frame"] = int(number(event.get("frame"), 0))
        out.append(event)
    return out


def module(address: str) -> str:
    """The file in `file+0xoffset`, lowercased."""
    return address.split("+")[0].strip().lower()


def analyze(lines) -> dict:
    """Pair calls, and say which row of the table the trace lands on."""
    events_ = events(lines)
    calls = []
    pending = None
    stalls = []
    notes = []
    for event in events_:
        if event["kind"] == "in":
            pending = event
        elif event["kind"] == "out":
            if pending is not None:
                calls.append({"in": pending, "out": event})
                pending = None
        elif event["kind"] == "stall":
            stalls.append(event)
        elif event["kind"] == "note":
            notes.append(event)
    presents = [c for c in calls if c["in"].get("call") == "Present"]
    counted = [c for c in calls if c["in"].get("call") != "Present"]
    failed = [c for c in calls if hresult(c["out"].get("hr")) not in (0, None)]

    verdict = "nothing" if not events_ else "clean"
    if stalls:
        first = stalls[0]
        where = module(first.get("rip", ""))
        if first.get("call") == "our present path":
            verdict = "ours"
        elif "amd_fidelityfx" in where:
            verdict = "proxy"
        elif "dxgi" in where:
            verdict = "dxgi"
        else:
            verdict = "ours" if "victory-image" in where else "proxy"
    elif failed:
        verdict = "error"
    elif pending is not None:
        verdict = "ended"
    elif any(n.get("what") == "present begins" and not any(
            c["in"].get("frame", 0) >= n.get("frame", 0) and c["in"].get("call") == "Present" for c in calls)
            for n in notes):
        verdict = "no-forward"
    elif presents and quiet_for(lines, events_) >= 5.0:
        # Every present returned, and then the log ran on for seconds with no
        # proxy call at all: the title stopped presenting by itself.
        verdict = "stopped"
    return {
        "verdict": verdict,
        "row": ROWS[verdict][0],
        "fix": ROWS[verdict][1],
        "presents": [
            {
                "frame": c["in"].get("frame"),
                "call": c["in"].get("call"),
                "ms": number(c["out"].get("ms")),
                "hr": c["out"].get("hr"),
                "wait_ms": number(c["in"].get("since_last_present_ms")),
                "generated": c["in"].get("generated_so_far"),
            }
            for c in presents
        ],
        "counts": len(counted),
        "failed_hr": [{"frame": c["in"].get("frame"), "hr": c["out"].get("hr")} for c in failed],
        "notes": [{"what": n.get("what"), "frame": n.get("frame")} for n in notes],
        "stalls": [
            {
                "frame": s.get("frame"),
                "call": s.get("call"),
                "ms": number(s.get("ms")),
                "rip": s.get("rip"),
                "stack": s.get("stack"),
            }
            for s in stalls
        ],
        "pending": None if pending is None else {"frame": pending.get("frame"), "call": pending.get("call")},
    }


def quiet_for(lines, events_: list[dict]) -> float:
    """Seconds between the last trace line and the end of the log."""
    if not events_:
        return 0.0
    end = next((t for t in (stamp(l) for l in reversed(lines)) if t is not None), None)
    last = next((t for t in (stamp(lines[i]) for i in range(events_[-1]["line"], -1, -1)) if t is not None), None)
    if end is None or last is None:
        # No stamps: many lines after the trace is the same signal, coarser.
        return 99.0 if len(lines) - 1 - events_[-1]["line"] >= 100 else 0.0
    return max(0.0, end - last)


def newest() -> str | None:
    """The newest game log that carries a trace."""
    for path in sorted(glob.glob("logs/victory-*.log"), key=lambda p: -__import__("os").path.getmtime(p)):
        try:
            with open(path, encoding="utf-8", errors="replace") as log:
                if MARK in log.read(4 << 20):
                    return path
        except OSError:
            continue
    return None


def report(path: str, result: dict, lines: int) -> str:
    out = [f"trace: {path}  ({lines} lines)"]
    out.append(f"presents through the proxy: {len(result['presents'])}")
    for p in result["presents"]:
        out.append(
            "  frame {:<5} {:<10} {:7.2f} ms  hr={}  wait {:9.2f} ms  generated {}".format(
                p["frame"] if p["frame"] is not None else "?",
                p["call"] or "?",
                p["ms"],
                p["hr"],
                p["wait_ms"],
                p["generated"],
            )
        )
    if result["counts"]:
        out.append(f"  + {result['counts']} GetLastPresentCount calls")
    if result["notes"]:
        out.append("our path: " + ", ".join(f"{n['what']} frame {n['frame']}" for n in result["notes"][-6:]))
    for s in result["stalls"]:
        out.append(
            f"stall: frame {s['frame']} call={s['call']} {s['ms']:.0f} ms  rip={s['rip']}"
        )
        if s["stack"]:
            out.append(f"  stack: {s['stack']}")
    if result["failed_hr"]:
        out.append("errors: " + ", ".join(f"frame {f['frame']} hr={f['hr']}" for f in result["failed_hr"]))
    if result["pending"]:
        out.append(f"in flight when the log ends: frame {result['pending']['frame']} {result['pending']['call']}")
    out.append(f"verdict: {result['row']}")
    if result["fix"]:
        out.append(f"the fix: {result['fix']}")
    return "\n".join(out)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("log", nargs="?", help="a logs/victory-*.log made with VICTORY_FRAMEGEN_TRACE=1")
    parser.add_argument("--json", action="store_true", help="print the reading as JSON")
    args = parser.parse_args(argv)
    path = args.log or newest()
    if not path:
        print("no log with a frame generation trace found", file=sys.stderr)
        return 2
    try:
        with open(path, encoding="utf-8", errors="replace") as log:
            lines = log.read().splitlines()
    except OSError as error:
        print(f"{path}: {error}", file=sys.stderr)
        return 2
    result = analyze(lines)
    if args.json:
        print(json.dumps(result, indent=1))
    else:
        print(report(path, result, len(lines)))
    return 0 if result["verdict"] != "nothing" else 1


if __name__ == "__main__":
    raise SystemExit(main())
