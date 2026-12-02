#!/usr/bin/env python
"""The repeatable benchmark: one booking, a fixed window, A and B interleaved.

Why not "median of the last 25 frame-log lines": each of those lines is the
frame line's own last second (about seven frames at the boat), and the boat
moves, so one build spans 5.6-8.5 fps between runs.  This script measures the
same frames of the same scene instead (the runtime's `VICTORY_BENCH` and
`VICTORY_INPUT_REPLAY`, docs/performance.md "A repeatable benchmark"):

    python scripts/bench.py record --config logs/rdna-config.bench.toml \\
        --out logs/bench-input.txt
    python scripts/bench.py same --config logs/rdna-config.bench.toml \\
        --input logs/bench-input.txt --runs 5
    python scripts/bench.py ab --a logs/rdna-config.base.toml \\
        --b logs/rdna-config.patch.toml --input logs/bench-input.txt --runs 4

`same` answers "how repeatable is one build"; `ab` answers "is the difference
outside the spread".  Both hold the game slot once (`scripts/gameslot.py`) for
the whole booking, run one throwaway warm-up launch (the first launch after a
build retranslates shaders), and refuse to start while another
victory.exe/cargo/rustc runs: another process on the CPU or the card is what
voids a run, not a slow frame.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kalaga.gameslot import Queue, running_victory_pids  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
LOGS = REPO_ROOT / "logs"

# The frame line's five-second report.  The figures are the line's own last
# second; `since` (from the report period's own mean, when the build logs it)
# is what a whole period held.
FRAME_LINE = re.compile(
    r"(?P<fps>\d+(?:\.\d+)?) fps, (?P<ms>\d+(?:\.\d+)?) ms/frame "
    r"\((?P<preparing>\d+(?:\.\d+)?) preparing: .*?; (?P<gpu>\d+(?:\.\d+)?) on the GPU; "
    r".*?\), (?P<draws>\d+) draws/frame"
)
SINCE_REPORT = re.compile(
    r"(?P<secs>\d+(?:\.\d+)?) s since the last report: "
    r"(?P<fps>\d+(?:\.\d+)?) fps, (?P<ms>\d+(?:\.\d+)?) ms/frame"
)
BUSY_LINE = re.compile(r"the card about (?P<busy>\d+)% busy by this count")
BENCH_LINE = re.compile(
    r"bench: (?P<frames>\d+) frames in (?P<secs>\d+(?:\.\d+)?) s, "
    r"(?P<fps>\d+(?:\.\d+)?) fps, (?P<ms>\d+(?:\.\d+)?) ms/frame, "
    r"(?P<draws>\d+) draws/frame, (?P<preparing>\d+(?:\.\d+)?) ms preparing, "
    r"(?P<busy>\d+)% card busy, (?P<warm>\d+) frames of warm-up"
)
ANSI = re.compile(r"\x1b\[[0-9;]*m")

# Other things that use this PC's CPU or card while a run is measured.
BUSY_NAMES = ("victory.exe", "cargo.exe", "rustc.exe")


# ---------------------------------------------------------------------------
# Reading a run


def parse_bench(text: str) -> dict | None:
    """The run's `bench:` line, or None when the window never completed."""
    match = BENCH_LINE.search(ANSI.sub("", text))
    if not match:
        return None
    return {
        "frames": int(match["frames"]),
        "seconds": float(match["secs"]),
        "fps": float(match["fps"]),
        "ms": float(match["ms"]),
        "draws": int(match["draws"]),
        "preparing_ms": float(match["preparing"]),
        "busy": int(match["busy"]),
        "warm": int(match["warm"]),
    }


def parse_reports(text: str) -> list[dict]:
    """The frame line's reports, with the whole period's mean where logged."""
    reports = []
    for line in ANSI.sub("", text).splitlines():
        match = FRAME_LINE.search(line)
        if not match:
            continue
        report = {
            "fps": float(match["fps"]),
            "ms": float(match["ms"]),
            "preparing_ms": float(match["preparing"]),
            "draws": int(match["draws"]),
        }
        if period := SINCE_REPORT.search(line):
            report["period_fps"] = float(period["fps"])
            report["period_ms"] = float(period["ms"])
            report["period_s"] = float(period["secs"])
        reports.append(report)
    return reports


def old_metric(text: str, tail: int = 25, world_draws: int = 1000) -> dict | None:
    """Today's figure, for comparison: the median of the last 25 world lines."""
    world = [r for r in parse_reports(text) if r["draws"] >= world_draws]
    if not world:
        return None
    last = world[-tail:]
    return {
        "lines": len(last),
        "fps": round(statistics.median(r["fps"] for r in last), 2),
        "draws": int(statistics.median(r["draws"] for r in last)),
        "preparing_ms": round(statistics.median(r["preparing_ms"] for r in last), 1),
    }


# ---------------------------------------------------------------------------
# Statistics


def spread(values: list[float]) -> dict:
    """How far apart a build's own runs are: the range, and the mean's error."""
    if not values:
        return {"n": 0}
    low, high = min(values), max(values)
    mean = statistics.fmean(values)
    sd = statistics.stdev(values) if len(values) > 1 else 0.0
    return {
        "n": len(values),
        "min": low,
        "max": high,
        "range": high - low,
        "mean": mean,
        "sd": sd,
        "cv": (sd / mean * 100.0) if mean else 0.0,
        "sem": sd / math.sqrt(len(values)) if len(values) > 1 else 0.0,
    }


def welch(a: list[float], b: list[float]) -> float:
    """Welch's t: how many standard errors apart the two means are."""
    if len(a) < 2 or len(b) < 2:
        return 0.0
    va, vb = statistics.variance(a), statistics.variance(b)
    denominator = math.sqrt(va / len(a) + vb / len(b))
    if denominator == 0:
        return math.inf if statistics.fmean(a) != statistics.fmean(b) else 0.0
    return abs(statistics.fmean(a) - statistics.fmean(b)) / denominator


def outside(a: list[float], b: list[float]) -> dict:
    """Whether A and B differ by more than either build's own spread.

    The rule the docs use: the gap between the means must be larger than half
    of each arm's own range added together (that is, the two ranges' halves
    do not reach each other).  Welch's t is reported beside it, because a
    difference can look outside a small spread and still be noise.
    """
    if not a or not b:
        return {"outside": False, "reason": "one arm has no run"}
    sa, sb = spread(a), spread(b)
    gap = abs(sa["mean"] - sb["mean"])
    allowance = (sa["range"] + sb["range"]) / 2.0
    t = welch(a, b)
    return {
        "outside": gap > allowance and t >= 2.0,
        "gap": gap,
        "allowance": allowance,
        "t": t,
        "percent": (gap / sb["mean"] * 100.0) if sb["mean"] else 0.0,
    }


# ---------------------------------------------------------------------------
# Configs


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        # JSON's string escaping is TOML's basic-string escaping for the
        # characters these configs hold (paths, switches, numbers).
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    raise TypeError(f"no TOML for {type(value).__name__}")


def toml_dump(data: dict) -> str:
    """The config as TOML (the pieces kalaga's config uses: tables, scalars)."""
    lines: list[str] = []

    def emit(table: dict, prefix: str) -> None:
        scalars = {k: v for k, v in table.items() if not isinstance(v, dict)}
        tables = {k: v for k, v in table.items() if isinstance(v, dict)}
        if prefix:
            lines.append(f"[{prefix}]")
        for key, value in scalars.items():
            lines.append(f"{key} = {_toml_value(value)}")
        if prefix or scalars:
            lines.append("")
        for key, value in tables.items():
            emit(value, f"{prefix}.{key}" if prefix else key)

    emit(data, "")
    return "\n".join(lines).rstrip() + "\n"


def generated_config(base: Path, out: Path, extra: dict[str, str]) -> Path:
    """A copy of *base* whose `[launch.extra_env]` carries *extra*.

    A preset drops inherited `VICTORY_*` variables (`kalaga.launch`), so the
    only way to add switches to a preset launch is the config's own
    `[launch.extra_env]`.  The copy is written in `logs/`; the base config is
    never touched.
    """
    data = tomllib.loads(base.read_text(encoding="utf-8"))
    launch = data.setdefault("launch", {})
    env = dict(launch.get("extra_env") or {})
    env.update(extra)
    launch["extra_env"] = env
    out.write_text(toml_dump(data), encoding="utf-8")
    return out


# ---------------------------------------------------------------------------
# The booking


@dataclass
class Run:
    """One launch: what arm it was, and what it measured."""

    arm: str
    config: Path
    log: Path | None = None
    bench: dict | None = None
    old: dict | None = None
    busy: int | None = None
    void: str | None = None
    seconds: float = 0.0

    @property
    def fps(self) -> float | None:
        return self.bench["fps"] if self.bench else None


@dataclass
class Booking:
    """What one queue booking produced, for the summary and the tests."""

    runs: list[Run] = field(default_factory=list)
    refused: str | None = None


def other_processes(ours: set[int] | None = None, lister=None) -> dict[str, list[int]]:
    """Other victory.exe / cargo.exe / rustc.exe running, by name."""
    lister = lister or running_victory_pids
    ours = ours or set()
    busy = {}
    for name in BUSY_NAMES:
        pids = [pid for pid in lister(name) if pid not in ours]
        if pids:
            busy[name] = pids
    return busy


def abba(runs: int, arms: str = "ab") -> list[str]:
    """The order A and B run in: A B B A, so a slow drift hits both equally."""
    if arms == "a":
        return ["a"] * runs
    order = []
    while len(order) < runs:
        order.extend(["a", "b", "b", "a"])
    return order[:runs]


def newest_log(after: float) -> Path | None:
    """The newest victory log written after *after* (a timestamp)."""
    logs = [p for p in LOGS.glob("victory-*.log") if p.stat().st_mtime >= after]
    return max(logs, key=lambda p: p.stat().st_mtime) if logs else None


class Bench:
    """Runs the launches inside one held game slot."""

    def __init__(
        self,
        preset: str,
        warm: int,
        window: int,
        timeout: int,
        echo: bool = True,
        log=None,
        lister=None,
        launcher=None,
        clock=time.time,
        check_busy: bool = True,
    ) -> None:
        self.preset = preset
        self.check_busy = check_busy
        self.warm = warm
        self.window = window
        self.timeout = timeout
        self.echo = echo
        self.log = log or sys.stdout
        self.lister = lister
        self.launcher = launcher
        self.clock = clock

    def say(self, text: str) -> None:
        if self.echo:
            print(text, file=self.log, flush=True)

    def wait_quiet(self, minutes: float = 2.0) -> str | None:
        """No other victory.exe/cargo/rustc, or why not."""
        if not self.check_busy:
            return None
        deadline = self.clock() + minutes * 60.0
        while True:
            busy = other_processes(lister=self.lister)
            if not busy:
                return None
            if self.clock() >= deadline:
                listed = ", ".join(f"{name} {pids}" for name, pids in busy.items())
                return f"another process used the PC for {minutes:g} min ({listed})"
            self.say("  waiting for the PC to be quiet: " + ", ".join(busy))
            time.sleep(5)

    def launch(self, arm: str, config: Path, extra: dict[str, str], tag: str) -> Run:
        """One launcher run, with its own copy of *config*."""
        stamp = time.strftime("%Y%m%d-%H%M%S")
        copy = LOGS / f"rdna-config.{tag}-{stamp}.gen.toml"
        generated_config(config, copy, extra)
        run = Run(arm=arm, config=copy)
        started = self.clock()
        command = [
            sys.executable,
            "-m",
            "kalaga",
            "launch",
            "--preset",
            self.preset,
            "--config",
            str(copy),
            "--timeout",
            str(self.timeout),
        ]
        self.say(f"  {tag}: {' '.join(command[-1:])} {copy.name}")
        if self.launcher is not None:
            self.launcher(command)
        else:
            with subprocess.Popen(
                command, cwd=str(REPO_ROOT), stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ) as process:
                process.wait()
        run.seconds = self.clock() - started
        run.log = newest_log(started)
        if run.log is None:
            run.void = "no victory log was written"
            return run
        text = run.log.read_text(encoding="utf-8", errors="replace")
        run.bench = parse_bench(text)
        run.old = old_metric(text)
        if run.bench is None:
            run.void = "the bench window never completed"
            busy = [int(n) for n in BUSY_LINE.findall(text)]
            run.busy = round(statistics.median(busy)) if busy else None
            return run
        run.busy = run.bench["busy"]
        busy = other_processes(lister=self.lister) if self.check_busy else {}
        if busy:
            listed = ", ".join(f"{name} {pids}" for name, pids in busy.items())
            run.void = f"another process ran during the run ({listed})"
        if run.bench["draws"] < 1000:
            run.void = f"the window was not in the world ({run.bench['draws']} draws/frame)"
        return run

    def booking(
        self, arms: dict[str, Path], runs: int, input_tape: Path | None,
        warmup_runs: int = 1, record: bool = False, name: str = "bench",
        minutes: float | None = None,
    ) -> Booking:
        """The whole booking: the tape (if asked), a warm-up, then the runs."""
        booking = Booking()
        order = abba(runs, "ab" if len(arms) > 1 else "a")
        launches = runs + warmup_runs + (1 if record else 0)
        with Queue().hold(
            name=name,
            minutes=minutes or max(10, launches * (self.window + self.warm) / 7.0 / 60.0 + 12),
            command="bench.py",
        ):
            if record and (input_tape is None or not input_tape.is_file()):
                reason = self.wait_quiet()
                if reason:
                    booking.refused = reason
                    return booking
                input_tape = LOGS / "bench-input.txt"
                input_tape.parent.mkdir(parents=True, exist_ok=True)
                if input_tape.exists():
                    input_tape.unlink()
                self.say(f"record run: the input tape is written to {input_tape}")
                recorded = self.launch(
                    "record", arms["a"],
                    {"VICTORY_BENCH": f"{self.warm},{self.window}",
                     "VICTORY_INPUT_RECORD": str(input_tape)},
                    "record",
                )
                booking.runs.append(recorded)
                if recorded.void or not input_tape.is_file():
                    booking.refused = f"the record run failed: {recorded.void or 'no tape'}"
                    return booking
            for warm in range(warmup_runs):
                reason = self.wait_quiet()
                if reason:
                    booking.refused = reason
                    return booking
                self.say(f"warm-up run {warm + 1} (not measured: the first launch "
                         "after a build translates shaders)")
                extra = self.env_for("a", arms["a"], input_tape)
                warmup = self.launch("warm-up", arms["a"], extra, "warmup")
                if warmup.void:
                    self.say(f"  warm-up void: {warmup.void}")
                    booking.runs.append(warmup)
                    booking.refused = f"the warm-up run failed: {warmup.void}"
                    return booking
            for index, arm in enumerate(order, 1):
                reason = self.wait_quiet()
                if reason:
                    booking.refused = reason
                    return booking
                extra = self.env_for(arm, arms[arm], input_tape)
                run = self.launch(arm, arms[arm], extra, f"{arm}{index}")
                booking.runs.append(run)
                self.describe(index, len(order), run)
        return booking

    def env_for(self, arm: str, config: Path, tape: Path | None) -> dict[str, str]:
        extra = {
            "VICTORY_BENCH": f"{self.warm},{self.window}",
            "VICTORY_BENCH_EXIT": "1",
        }
        if tape is not None:
            extra["VICTORY_INPUT_REPLAY"] = str(tape)
        return extra

    def describe(self, index: int, total: int, run: Run) -> None:
        if run.void:
            self.say(f"run {index}/{total} {run.arm}: VOID - {run.void}")
            return
        bench = run.bench
        self.say(
            f"run {index}/{total} {run.arm}: {bench['fps']:.2f} fps, "
            f"{bench['busy']}% card busy, {bench['preparing_ms']:.1f} ms preparing, "
            f"{bench['draws']} draws/frame, {bench['frames']} frames in "
            f"{bench['seconds']:.1f} s"
        )


def record(config: Path, out: Path, warm: int, window: int, preset: str,
           timeout: int) -> int:
    """One launch that writes the input tape (VICTORY_INPUT_RECORD)."""
    bench = Bench(preset=preset, warm=warm, window=window, timeout=timeout)
    with Queue().hold(name="bench-record", minutes=(warm + window) / 7.0 / 60.0 + 10,
                      command="bench.py record"):
        reason = bench.wait_quiet()
        if reason:
            print(f"bench: refused: {reason}", file=sys.stderr)
            return 3
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists():
            out.unlink()
        extra = {"VICTORY_BENCH": f"{warm},{window}", "VICTORY_INPUT_RECORD": str(out)}
        run = bench.launch("record", config, extra, "record")
        if run.void:
            print(f"bench: the recording run was void: {run.void}", file=sys.stderr)
            return 1
        if not out.is_file() or out.stat().st_size == 0:
            print("bench: no tape was written", file=sys.stderr)
            return 1
        world = [
            line for line in out.read_text(encoding="utf-8", errors="replace").splitlines()
            if line.startswith("# world ")
        ]
        print(f"bench: tape {out} ({out.stat().st_size / 1e6:.2f} MB), "
              f"{world[0] if world else 'no world line'}")
        return 0


def summarise(booking: Booking, label_a: str = "A", label_b: str = "B") -> int:
    """Per-run numbers, each arm's spread, and the verdict."""
    print()
    print("run     arm  fps    card busy  preparing ms  draws/frame  frames  verdict")
    for index, run in enumerate(booking.runs, 1):
        if run.bench is None:
            print(f"{index:<7} {run.arm:<4} {'-':<6} {'-':<10} {'-':<13} {'-':<12} {'-':<7} "
                  f"VOID: {run.void}")
            continue
        bench = run.bench
        verdict = "void: " + run.void if run.void else "ok"
        print(f"{index:<7} {run.arm:<4} {bench['fps']:<6.2f} {bench['busy']:<10} "
              f"{bench['preparing_ms']:<13.1f} {bench['draws']:<12} {bench['frames']:<7} {verdict}")
    arms = sorted({run.arm for run in booking.runs if run.bench and not run.void})
    if not arms:
        print("\nno measured run: " + (booking.refused or "every run was void"))
        return 1
    measured = {
        arm: [run.bench["fps"] for run in booking.runs
              if run.arm == arm and run.bench and not run.void]
        for arm in arms
    }
    old = {
        arm: [run.old["fps"] for run in booking.runs
              if run.arm == arm and run.old and not run.void]
        for arm in arms
    }
    print()
    names = {"a": label_a, "b": label_b}
    for arm in arms:
        values = measured[arm]
        stats = spread(values)
        if not stats["n"]:
            print(f"{names[arm]}: no measured run")
            continue
        runs = ", ".join(f"{value:.2f}" for value in values)
        print(f"{names[arm]}: {runs}")
        print(f"   fps        {stats['mean']:.2f} mean, {stats['min']:.2f}-{stats['max']:.2f} "
              f"(spread {stats['range']:.2f}, {stats['cv']:.1f} % cv)")
        if old[arm]:
            was = spread(old[arm])
            print(f"   old metric {was['mean']:.2f} mean, {was['min']:.2f}-{was['max']:.2f} "
                  f"(spread {was['range']:.2f}) - median of the last 25 lines")
    if len(arms) == 2:
        verdict = outside(measured["a"], measured["b"])
        print()
        print(f"{names['a']} -> {names['b']}: "
              f"{verdict.get('percent', 0):+.1f} %, gap {verdict.get('gap', 0):.2f} fps "
              f"against a {verdict.get('allowance', 0):.2f} fps allowance "
              f"(half of each spread, Welch t {verdict.get('t', 0):.1f})")
        print("   the difference IS outside the spread" if verdict["outside"]
              else "   the difference is NOT outside the spread: not proven")
        return 0 if verdict["outside"] else 1
    stats = spread(measured[arms[0]])
    print()
    print(f"repeatability: {stats['range']:.2f} fps spread over {stats['n']} runs "
          f"({stats['cv']:.1f} % cv)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="bench.py",
        description="A repeatable benchmark: one booking, a frame window, A/B interleaved.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("--preset", default="rx7600-rdna-quality")
        p.add_argument("--warm", type=int, default=600, help="warm-up frames (default 600)")
        p.add_argument("--window", type=int, default=900, help="measured frames (default 900)")
        p.add_argument("--timeout", type=int, default=900, help="seconds per launch")
        p.add_argument("--warmup-runs", type=int, default=1,
                       help="throwaway launches first (default 1: shader translation)")
        p.add_argument("--allow-busy", action="store_true",
                       help="do not refuse a run while another cargo/rustc/victory runs")
        return p

    rec = common(sub.add_parser("record", help="write the input tape once"))
    rec.add_argument("--config", required=True, type=Path)
    rec.add_argument("--out", required=True, type=Path)
    rec.set_defaults(func=cmd_record)

    same = common(sub.add_parser("same", help="run one build N times"))
    same.add_argument("--config", required=True, type=Path)
    same.add_argument("--input", type=Path,
                      help="the input tape to replay; without one the window is "
                           "measured from the save's own view")
    same.add_argument("--runs", type=int, default=5)
    same.add_argument("--record", action="store_true",
                      help="write the tape first, inside the same booking")
    same.add_argument("--name", default="bench")
    same.add_argument("--minutes", type=float, default=None)
    same.set_defaults(func=cmd_same)

    ab = common(sub.add_parser("ab", help="run build A and build B interleaved"))
    ab.add_argument("--a", required=True, type=Path)
    ab.add_argument("--b", required=True, type=Path)
    ab.add_argument("--input", type=Path,
                    help="the input tape to replay; without one the window is "
                         "measured from the save's own view")
    ab.add_argument("--runs", type=int, default=4)
    ab.add_argument("--label-a", default="A")
    ab.add_argument("--label-b", default="B")
    ab.add_argument("--name", default="bench")
    ab.add_argument("--minutes", type=float, default=None)
    ab.set_defaults(func=cmd_ab)

    args = parser.parse_args(argv)
    return args.func(args)


def _tape(args) -> int:
    # A tape is optional for `same` and `ab`: replaying one is how a run keeps
    # its camera path fixed, but a window measured from the save's own view is
    # comparable too, and is the only thing available when the tape was
    # recorded against a different launch state.
    if args.input is None:
        return 0
    if not args.input.is_file():
        print(f"bench: no input tape at {args.input}; run `bench.py record` first",
              file=sys.stderr)
        return 2
    return 0


def cmd_record(args) -> int:
    return record(args.config, args.out, args.warm, args.window, args.preset, args.timeout)


def cmd_same(args) -> int:
    if not args.record and (code := _tape(args)) != 0:
        return code
    bench = Bench(args.preset, args.warm, args.window, args.timeout,
                  check_busy=not args.allow_busy)
    booking = bench.booking({"a": args.config}, args.runs, args.input, args.warmup_runs,
                            record=args.record, name=args.name, minutes=args.minutes)
    return summarise(booking, args.config.name)


def cmd_ab(args) -> int:
    if (code := _tape(args)) != 0:
        return code
    bench = Bench(args.preset, args.warm, args.window, args.timeout,
                  check_busy=not args.allow_busy)
    booking = bench.booking({"a": args.a, "b": args.b}, args.runs, args.input,
                            args.warmup_runs, name=args.name, minutes=args.minutes)
    return summarise(booking, args.label_a, args.label_b)


if __name__ == "__main__":
    raise SystemExit(main())
