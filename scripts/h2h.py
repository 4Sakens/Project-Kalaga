"""A launch under a time limit, and one reader for both runtimes' frame lines.

The Leonida head-to-head puts two runtimes side by side that come from the
same code family, so both write the same report every few seconds:

    <n> fps, <ms> ms/frame (<ms> preparing: ...; <ms> on the GPU; ...), <n> draws/frame, ...

plus ``the card about <n>% busy by this count`` and ``the card's own: budget
<n> MB, in use <n> MB``.  This module reads those three lines the same way for
both, so the numbers in ``docs/leonida-h2h.md`` come from one method.

    python scripts/h2h.py run --name lp-def-1 --after-world 360 -- <command...>
    python scripts/h2h.py read --window-after 60 --window 240 logs/h2h-lp-def-1.log

``run`` starts the command, tees its output to ``logs/h2h-<name>.log``, and
ends it ``--after-world`` seconds after the first report with 1000 or more
draws a frame (that is the world: menus and loading screens draw 3-13), with
``--timeout`` as the hard cap.  The whole process tree is killed, so a title
that hangs cannot overrun a game-slot booking.

The measured window is then the same for every run: from 60 s after that
first world report to 240 s later.  Frames a second are the runtime's own;
``ms`` percentiles are taken over the reports in the window (each is a few
seconds of frames), so p99 is "the worst 1 % of the window's reports", not
one frame in a hundred -- ``read`` says how many reports it used.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
LOGS = REPO_ROOT / "logs"

ANSI = re.compile(r"\x1b\[[0-9;]*m")
STAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z)")
# "<fps> fps, <ms> ms/frame (<preparing> preparing: ...; <gpu> on the GPU...), <n> draws/frame"
FPS = re.compile(r"(\d+(?:\.\d+)?) fps, (\d+(?:\.\d+)?) ms/frame \(([\d.]+) preparing")
GPU = re.compile(r"; (\d+(?:\.\d+)?) on the GPU")
DRAWS = re.compile(r"(\d+) draws/frame")
BUSY = re.compile(r"the card about (\d+)% busy by this count")
# "the card's own: budget 7365 MB, in use 2143 MB"
VRAM = re.compile(r"the card's own: budget (\d+) MB, in use (\d+) MB")
# "budget 6318 MB, in use 7223 MB (over by 905 MB / 0 MB free)"
RESIDENCY = re.compile(r"budget (\d+) MB, in use (\d+) MB \((over|under) by")
# The preparing line: where the submitting thread's time went, in the same
# words in both trees ("<ms> snapshots" is the snapshot copy ahead of a
# submission; "copies in the card's memory" is the card's own compare).
SPLIT = re.compile(
    r"preparing per frame, the submitting thread: ([\d.]+) ms asking the write watch "
    r"\(([\d.]+) of them finding what to ask\), ([\d.]+) putting the title.s bytes under "
    r"flights. writes, ([\d.]+) in the lists. steps \(refreshes ([\d.]+) in ([\d.]+) flushes "
    r"of ([\d.]+), ([\d.]+) of them known to copy nothing, ([\d.]+) on several threads, "
    r"([\d.]+) one at a time in ([\d.]+) before shader writes; copies and fills ([\d.]+), "
    r"the refreshes before copies among them\), ([\d.]+) snapshots, ([\d.]+) for copies in "
    r"the card.s memory, ([\d.]+) sending the lists.*?ahead of these ([\d.]+) waiting for "
    r"the submission lock, ([\d.]+) planning steps done on the card, ([\d.]+) waiting for "
    r"flights, ([\d.]+) the heaps. records and what is swept; at the end ([\d.]+) waiting "
    r"for the heaps. records")
SPLIT_FIELDS = ("ask", "ask_hit", "put", "lists", "refreshes", "flushes", "refreshes_n",
                "flush_none", "flush_wide", "one_at_a_time", "before_writes", "copies_fills",
                "snapshots", "card_copies", "send", "lock", "plan", "flights", "heaps", "end")
# "frame saved path=D:\ZZ-box\logs\h2h\caps-v-quality-1\frame-1950.png"
CAPTURE = re.compile(r"frame saved path=(.+?frame-(\d+)\.png)")
REMOVED = re.compile(r"device removed|device lost|DEVICE_REMOVED|0x887A0005", re.I)
CRASH = re.compile(r"panicked at|abort\(|the title stopped|unhandled exception", re.I)
WORLD_DRAWS = 1000


def _stamp(stamp: str) -> float:
    """Seconds for an ISO-8601 UTC stamp with the Z the logs write."""

    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S.%fZ").replace(
        tzinfo=timezone.utc).timestamp()


def captures(path: str | os.PathLike) -> list[tuple[float, int, str]]:
    """(when it was written, frame number, PNG path) for every capture a run saved.

    Both runtimes write the same line when their own capture stores a frame, so
    the pictures are read the same way for both as the reports are.
    """

    out: list[tuple[float, int, str]] = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        line = ANSI.sub("", line)
        saved, stamp = CAPTURE.search(line), STAMP.match(line)
        if saved and stamp:
            out.append((_stamp(stamp.group(1)), int(saved.group(2)), saved.group(1)))
    return out


def parse(path: str | os.PathLike) -> dict:
    """The reports, the card's busy line and the memory line, in order."""

    text = Path(path).read_text(encoding="utf-8", errors="replace")
    reports: list[dict] = []
    busy: list[dict] = []
    vram: list[dict] = []
    phases: list[dict] = []
    for raw in text.splitlines():
        line = ANSI.sub("", raw)
        match = SPLIT.search(line)
        if match:
            stamp = STAMP.match(line)
            phases.append({"t": _stamp(stamp.group(1)) if stamp else None,
                           **{name: float(value) for name, value in zip(SPLIT_FIELDS, match.groups())}})
            continue
        match = FPS.search(line)
        if match and DRAWS.search(line):
            stamp = STAMP.match(line)
            gpu = GPU.search(line)
            reports.append(
                {
                    "t": _stamp(stamp.group(1)) if stamp else None,
                    "fps": float(match.group(1)),
                    "ms": float(match.group(2)),
                    "preparing": float(match.group(3)),
                    "gpu": float(gpu.group(1)) if gpu else None,
                    "draws": int(DRAWS.search(line).group(1)),
                }
            )
            continue
        match = BUSY.search(line)
        if match:
            stamp = STAMP.match(line)
            busy.append({"t": _stamp(stamp.group(1)) if stamp else None, "busy": int(match.group(1))})
            continue
        match = VRAM.search(line)
        if match:
            stamp = STAMP.match(line)
            vram.append(
                {
                    "t": _stamp(stamp.group(1)) if stamp else None,
                    "budget": int(match.group(1)),
                    "used": int(match.group(2)),
                }
            )
    world = next((r for r in reports if r["draws"] >= WORLD_DRAWS), None)
    removed = [line for line in ANSI.sub("", text).splitlines() if REMOVED.search(line)]
    crashed = [line for line in ANSI.sub("", text).splitlines() if CRASH.search(line)]
    return {
        "path": str(path),
        "reports": reports,
        "busy": busy,
        "vram": vram,
        "phases": phases,
        "world": world,
        "world_reports": sum(1 for r in reports if r["draws"] >= WORLD_DRAWS),
        "device_removed": removed[:4],
        "crash_lines": crashed[:4],
        "residency": [m.groups() for m in RESIDENCY.finditer(ANSI.sub("", text))][:60],
    }


def percentile(values: list[float], fraction: float) -> float:
    """Nearest-rank percentile: no interpolation to invent a sample."""

    if not values:
        raise ValueError("no samples")
    ordered = sorted(values)
    rank = max(1, math.ceil(fraction * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


def median(values: list[float]) -> float:
    return percentile(values, 0.5)


def window(parsed: dict, after: float = 60.0, length: float = 240.0) -> dict:
    """The fixed window, from `after` seconds of world to `length` later.

    Returns the metrics a run is reported by, plus how many reports were in
    it, so a run that never reached the window cannot pass for a slow one.
    """

    world = parsed["world"]
    if world is None or world["t"] is None:
        return {"reached_world": False, "samples": 0,
                "device_removed": bool(parsed["device_removed"]),
                "crash_lines": parsed["crash_lines"]}
    start = world["t"] + after
    end = start + length
    inside = [r for r in parsed["reports"] if r["t"] is not None and start <= r["t"] < end]
    if not inside:
        return {"reached_world": True, "samples": 0, "window_s": 0.0,
                "device_removed": bool(parsed["device_removed"]),
                "crash_lines": parsed["crash_lines"]}
    ms = [r["ms"] for r in inside]
    busy = [b["busy"] for b in parsed["busy"] if b["t"] is not None and start <= b["t"] < end]
    vram = [v for v in parsed["vram"] if v["t"] is not None and start <= v["t"] < end]
    if not vram:
        vram = [v for v in parsed["vram"] if v["t"] is not None and v["t"] <= end][-4:]
    draws = [r["draws"] for r in inside]
    preparing = [r["preparing"] for r in inside]
    # The submit thread's wait for the card: the line's "<ms> on the GPU".
    # 0 means the card had already finished when the frame was handed over.
    gpu = [r["gpu"] for r in inside if r.get("gpu") is not None]
    # The span the logs actually cover, not the length that was asked for: a
    # short run must not read as a full 240 s window.
    span = round(max(r["t"] for r in inside) - start, 1)
    return {
        "reached_world": True,
        "window_s": span,
        "samples": len(inside),
        "world_t": world["t"],
        "fps_median": round(median([r["fps"] for r in inside]), 2),
        "ms_median": round(median(ms), 2),
        "ms_p99": round(percentile(ms, 0.99), 2),
        "ms_max": round(max(ms), 2),
        "ms_spread": round(max(ms) - min(ms), 2),
        "draws_median": int(median(draws)),
        "preparing_median": round(median(preparing), 2),
        "gpu_median": round(median(gpu), 2) if gpu else None,
        "busy_median": int(median(busy)) if busy else None,
        "busy_samples": len(busy),
        "vram_budget_mb": vram[-1]["budget"] if vram else None,
        "vram_used_mb": max(v["used"] for v in vram) if vram else None,
        "vram_over_mb": max((v["used"] - v["budget"]) for v in vram) if vram else None,
        "vram_samples": len(vram),
        "device_removed": bool(parsed["device_removed"]),
        "crash_lines": parsed["crash_lines"],
    }


def phase_window(parsed: dict, after: float = 60.0, length: float = 240.0) -> dict:
    """The medians of the preparing line's parts, over the same window.

    A part is a wall-clock stretch of the submitting thread's prepare, except
    where the line says otherwise (the refreshes and the copies are counted
    inside the lists' steps). The window is the frame reader's: `after`
    seconds of world for `length` seconds.
    """

    world = parsed["world"]
    if world is None or world["t"] is None:
        return {"reached_world": False, "samples": 0}
    start = world["t"] + after
    end = start + length
    inside = [p for p in parsed.get("phases", [])
              if p["t"] is not None and start <= p["t"] < end]
    if not inside:
        return {"reached_world": True, "samples": 0}
    return {"reached_world": True, "samples": len(inside),
            **{name: round(median([p[name] for p in inside]), 2) for name in SPLIT_FIELDS}}


def phases_table(rows: list[tuple[str, dict]]) -> str:
    """The preparing line's parts as markdown rows, one run each."""

    head = ("| run | ask | put | lists' steps | of them refreshes | snapshots | card copies | "
            "sending | flights | heaps | share of the named phases |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|")
    out = [head]
    for name, metrics in rows:
        if not metrics.get("samples"):
            out.append(f"| {name} | - | - | - | - | - | - | - | - | - | - |")
            continue
        total = sum(metrics[k] for k in ("ask", "put", "lists", "snapshots", "card_copies", "send"))
        share = f"{100 * metrics['snapshots'] / total:.0f} %" if total else "-"
        out.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            name, metrics["ask"], metrics["put"], metrics["lists"], metrics["refreshes"],
            metrics["snapshots"], metrics["card_copies"], metrics["send"], metrics["flights"],
            metrics["heaps"], share))
    return "\n".join(out)


def read(path: str, after: float, length: float) -> dict:
    parsed = parse(path)
    metrics = window(parsed, after, length)
    metrics["path"] = path
    metrics["reports_all"] = len(parsed["reports"])
    metrics["world_reports"] = parsed["world_reports"]
    return metrics


# ---------------------------------------------------------------- launching


def _kill_tree(pid: int) -> None:
    """Kill a process and the title it started (taskkill ends the tree)."""

    try:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)],
                       capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        try:
            os.kill(pid, 9)
        except OSError:
            pass


def run(argv: list[str], name: str, timeout: float, after_world: float,
        poll: float = 2.0) -> int:
    """Start `argv`, tee it to logs/h2h-<name>.log, end it after the window."""

    LOGS.mkdir(parents=True, exist_ok=True)
    path = LOGS / f"h2h-{name}.log"
    started = time.time()
    spawned = time.time()
    world_at: float | None = None
    ended = "exited"
    with open(path, "w", encoding="utf-8", errors="replace") as log:
        log.write(f"# {time.strftime('%Y-%m-%d %H:%M:%S')} {name}: {' '.join(argv)}\n")
        log.flush()
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace", bufsize=1,
                                creationflags=flags)
        assert proc.stdout is not None

        def watch() -> None:
            nonlocal ended
            while proc.poll() is None:
                time.sleep(poll)
                elapsed = time.time() - spawned
                if world_at is not None and time.time() - world_at >= after_world:
                    ended = f"stopped {after_world:.0f} s after the world"
                    _kill_tree(proc.pid)
                    return
                if elapsed >= timeout:
                    ended = f"stopped at the {timeout:.0f} s cap"
                    _kill_tree(proc.pid)
                    return

        thread = threading.Thread(target=watch, daemon=True)
        thread.start()
        for line in proc.stdout:
            log.write(line)
            log.flush()
            plain = ANSI.sub("", line)
            if world_at is None and FPS.search(plain) and DRAWS.search(plain) \
                    and int(DRAWS.search(plain).group(1)) >= WORLD_DRAWS:
                world_at = time.time()
        code = proc.wait()
    total = time.time() - started
    metrics = read(str(path), 60.0, 240.0)
    print(json.dumps({"name": name, "log": str(path), "seconds": round(total, 1),
                      "end": ended, "exit": code, **metrics}, indent=2))
    out = LOGS / "h2h-results"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.json").write_text(
        json.dumps({"name": name, "log": str(path), "seconds": round(total, 1),
                    "end": ended, "exit": code, **metrics}, indent=2) + "\n",
        encoding="utf-8")
    return 0 if metrics.get("samples") else 3


LABELS = {
    "lp-def-1": "Leonida, default (1440p out, dynamic)",
    "lp-def-2": "Leonida, default (1440p out, dynamic)",
    "lp-match-1": "Leonida, matched (4K out at 0.667)",
    "lp-match-2": "Leonida, matched (4K out at 0.667)",
    "l1440-1": "Leonida, 1440p in and out",
    "l1440-2": "Leonida, 1440p in and out",
    "vp-quality-1": "VIctory-RDNA, rx7600-rdna-quality (4K at 0.67)",
    "vp-quality-2": "VIctory-RDNA, rx7600-rdna-quality (4K at 0.67)",
    "v1440-1": "VIctory-RDNA, 1440p in and out",
    "v1440-2": "VIctory-RDNA, 1440p in and out",
    "lp-warm": "Leonida, warm-up (not measured)",
    "vp-warm": "VIctory-RDNA, warm-up (not measured)",
    "cb-base-1": "VIctory-RDNA + 0148, 4K at 0.67, 512 MB cap (today)",
    "cb-base-2": "VIctory-RDNA + 0148, 4K at 0.67, 512 MB cap (today)",
    "cb-live-1": "VIctory-RDNA + 0148, 4K at 0.67, live-budget cap",
    "cb-live-2": "VIctory-RDNA + 0148, 4K at 0.67, live-budget cap",
    "cb-live-3": "VIctory-RDNA + 0148, 4K at 0.67, live-budget cap (180 s)",
    "cb-live-4": "VIctory-RDNA + 0148, 4K at 0.67, live-budget cap (play tree)",
}


def table(results: list[dict], measured: bool = True) -> str:
    """The rows of the report's table, from the JSON `run` wrote."""

    head = ("| run | config | fps | ms/frame | p99 of the reports | draws | "
            "card busy | preparing | card wait | VRAM in use / budget | reports | device removed |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|")
    rows = [head]
    for m in results:
        name = m.get("name", "?")
        if measured and name.endswith("warm"):
            continue
        vram = "-"
        if m.get("vram_used_mb") is not None:
            over = (m.get("vram_over_mb") or 0)
            vram = f"{m['vram_used_mb']} / {m['vram_budget_mb']} MB"
            if over > 0:
                vram += f" (**{over} MB over**)"
        rows.append("| {name} | {label} | {fps} | {ms} | {p99} | {draws} | {busy} | "
                    "{prep} | {wait} | {vram} | {n} | {removed} |".format(
                        name=name, label=LABELS.get(name, ""),
                        fps=m.get("fps_median") if m.get("fps_median") is not None else "-",
                        ms=m.get("ms_median") if m.get("ms_median") is not None else "-",
                        p99=m.get("ms_p99") if m.get("ms_p99") is not None else "-",
                        draws=m.get("draws_median") if m.get("draws_median") is not None else "-",
                        busy=f"{m['busy_median']} %" if m.get("busy_median") is not None else "-",
                        prep=f"{m['preparing_median']} ms" if m.get("preparing_median") is not None else "-",
                        wait=f"{m['gpu_median']} ms" if m.get("gpu_median") is not None else "-",
                        vram=vram, n=m.get("samples", 0),
                        removed="**yes**" if m.get("device_removed") else "no",
                    ))
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    runner = sub.add_parser("run", help="start a command and end it after the window")
    runner.add_argument("--name", required=True)
    runner.add_argument("--timeout", type=float, default=900.0,
                        help="hard cap for the whole launch (seconds)")
    runner.add_argument("--after-world", type=float, default=360.0,
                        help="seconds of world before the launch is ended (60 + 240 by default)")
    runner.add_argument("rest", nargs=argparse.REMAINDER)
    reader = sub.add_parser("read", help="the window's metrics for one log")
    reader.add_argument("paths", nargs="+")
    reader.add_argument("--window-after", type=float, default=60.0)
    reader.add_argument("--window", type=float, default=240.0)
    tab = sub.add_parser("table", help="the markdown rows of the runs `run` wrote")
    tab.add_argument("--results", default=str(LOGS / "h2h-results"))
    tab.add_argument("--with-warm-ups", action="store_true")
    phase = sub.add_parser("phases", help="the preparing line's parts, medians over the window")
    phase.add_argument("paths", nargs="+")
    phase.add_argument("--window-after", type=float, default=60.0)
    phase.add_argument("--window", type=float, default=240.0)
    args = parser.parse_args(argv)

    if args.command == "run":
        rest = list(args.rest)
        if rest and rest[0] == "--":
            rest = rest[1:]
        if not rest:
            print("h2h: nothing to run (put the command after --)", file=sys.stderr)
            return 2
        return run(rest, args.name, args.timeout, args.after_world)
    if args.command == "table":
        folder = Path(args.results)
        order = ["lp-warm", "vp-warm", "lp-def-1", "lp-match-1", "lp-1440-1", "vp-quality-1",
                 "lp-match-2", "lp-1440-2", "lp-def-2", "vp-quality-2"]
        found = {p.stem: json.loads(p.read_text(encoding="utf-8"))
                 for p in sorted(folder.glob("*.json"))}
        ranked = [found.pop(name) for name in order if name in found]
        print(table(ranked + list(found.values()), measured=not args.with_warm_ups))
        return 0
    if args.command == "phases":
        rows = []
        for path in args.paths:
            name = Path(path).stem.removeprefix("h2h-")
            rows.append((name, phase_window(parse(path), args.window_after, args.window)))
        print(phases_table(rows))
        return 0
    for path in args.paths:
        print(json.dumps(read(path, args.window_after, args.window), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
