#!/usr/bin/env python
"""One booking, A/B interleaved, for the live-VRAM-fit campaign.

Why not `scripts/bench.py`'s booking on this PC today: it refuses to start a
launch while any cargo.exe or rustc.exe runs, and on this shared machine other
agents build all evening (three attempts at the tape recording were refused
that way).  This runner instead holds the game slot once, interleaves the arms
the way `bench.py` does (`--runs` 2 is A B, 4 is A B B A), measures the same
window with the same runtime switches (`VICTORY_BENCH`, `VICTORY_INPUT_REPLAY`,
one warm-up run first), hands the title absolute paths (its working directory
is the game's, not this tree's), gives every run its own capture folder (the
runtime names shots by frame number alone, so one folder keeps only the last
run's), and *reports* what else used the PC during each launch, so a contended
run is marked rather than silently trusted.

    python scripts/measure_vramfit.py --preset rx7600-rdna-quality \\
        --a logs/rdna-config.vramfit.toml --b logs/rdna-config.vramfit-live.toml \\
        --tape D:/ZZ-box/logs/bench-input.txt --runs 4 --capture logs/caps-quality

With `--record` instead of `--tape` it records one first (the game then takes
live input: someone must drive it).

Per run it prints: the bench line's fps / ms / preparing / card busy / draws,
the last residency line (budget, in use, over/under), the policy line (texture
share, targets kept, card buffers, tier, live budget), device removals and the
budget changes the system made during the run.
"""

from __future__ import annotations

import argparse
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import bench as B  # noqa: E402  (the shared parsers and the arm order)
from kalaga.gameslot import Queue, running_victory_pids  # noqa: E402

LOGS = ROOT / "logs"

RESIDENCY = re.compile(
    r"residency, the card as the system counts it: budget ([\d.]+) MB, in use ([\d.]+) MB "
    r"\((over|under) by ([\d.]+) MB / ([\d.]+) MB free\)"
)
POLICY = re.compile(
    r"textures at (\d+) % of it, (\d+) MB kept for render targets, card buffer copies "
    r"from (\d+) KB to (\d+) MB \(([^)]+) tier, live budget (\d+) MB\)"
)
BUDGET_CHANGE = "the system changed the budget of the card's memory"
REMOVAL = ("DEVICE_REMOVED", "device removed", "the device was removed", "0x887A0005", "0x887A0006")
FIXED_CAP = "textures are capped at a fixed size"


def newest_log(after: float) -> Path | None:
    logs = [p for p in LOGS.glob("victory-*.log") if p.stat().st_mtime >= after]
    return max(logs, key=lambda p: p.stat().st_mtime) if logs else None


def read_log(path: Path) -> dict:
    """The last of each line this campaign reads, and the counters."""
    out: dict = {"bench": None, "residency": None, "policy": None,
                 "removals": 0, "budget_changes": 0, "fixed_cap": 0}
    for line in open(path, "rb"):
        text = line.decode("utf-8", "replace")
        if "bench: " in text:
            found = B.parse_bench(text)
            if found:
                out["bench"] = found
        if match := RESIDENCY.search(text):
            out["residency"] = (float(match[1]), float(match[2]), match[3], float(match[4]), float(match[5]))
        if match := POLICY.search(text):
            out["policy"] = (int(match[1]), int(match[2]), int(match[3]), int(match[4]), match[5], int(match[6]))
        if BUDGET_CHANGE in text:
            out["budget_changes"] += 1
        if FIXED_CAP in text:
            out["fixed_cap"] += 1
        out["removals"] += sum(word in text for word in REMOVAL)
    return out


def games_running() -> int:
    """victory.exe processes whose command line runs the title (not `warm`)."""
    query = (
        "(Get-CimInstance Win32_Process -Filter \\\"Name='victory.exe'\\\" | "
        "Where-Object { $_.CommandLine -like '* run *' } | Measure-Object).Count"
    )
    try:
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", query],
            capture_output=True, text=True, timeout=30,
        )
        return int(done.stdout.strip() or 0)
    except (subprocess.SubprocessError, ValueError):
        return 0


def busy_builds() -> int:
    return len(running_victory_pids("cargo.exe")) + len(running_victory_pids("rustc.exe"))


def launch(arm: str, config: Path, preset: str, extra: dict[str, str], tag: str, timeout: int) -> dict:
    stamp = time.strftime("%H%M%S")
    # One folder per run: the runtime names its shots by frame number alone,
    # so a shared folder keeps only the last run's at each frame (measured:
    # caps-quality-live held a4's shots after b2/b3 had overwritten theirs).
    extra = dict(extra)
    if extra.get("VICTORY_CAPTURE"):
        folder = Path(extra["VICTORY_CAPTURE"]) / f"{tag}-{stamp}"
        folder.mkdir(parents=True, exist_ok=True)
        extra["VICTORY_CAPTURE"] = str(folder)
    copy = LOGS / f"rdna-config.vramfit-{tag}-{stamp}.gen.toml"
    B.generated_config(config, copy, extra)
    started = time.time()
    command = [sys.executable, "-m", "kalaga", "launch", "--preset", preset,
               "--config", str(copy), "--timeout", str(timeout)]
    print(f"  {tag}: {copy.name}", flush=True)
    proc = subprocess.Popen(command, cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    other_games = 0
    builds = 0
    while proc.poll() is None:
        time.sleep(5)
        builds = max(builds, busy_builds())
    proc.wait()
    seconds = time.time() - started
    log = newest_log(started)
    run = {"arm": arm, "tag": tag, "seconds": seconds, "log": str(log) if log else "",
           "bench": None, "residency": None, "policy": None, "removals": 0,
           "budget_changes": 0, "fixed_cap": 0, "other_games": other_games,
           "builds": builds, "void": None}
    if log is None:
        run["void"] = "no victory log"
        return run
    run.update(read_log(log))
    if run["bench"] is None:
        run["void"] = "the bench window never completed"
    elif run["bench"]["draws"] < 1000:
        run["void"] = f"not in the world ({run['bench']['draws']} draws/frame)"
    if run["builds"]:
        run["contended"] = f"{run['builds']} cargo/rustc processes ran during the launch"
    return run


def describe(index: int, total: int, run: dict) -> None:
    if run["void"]:
        print(f"run {index}/{total} {run['tag']}: VOID - {run['void']}", flush=True)
        return
    bench = run["bench"]
    note = " ok" if not run.get("contended") else f" CONTENDED ({run['contended']})"
    print(
        f"run {index}/{total} {run['tag']}: {bench['fps']:.2f} fps, {bench['ms']:.1f} ms, "
        f"{bench['preparing_ms']:.1f} ms preparing, {bench['busy']}% card busy, "
        f"{bench['draws']} draws, {bench['frames']} frames in {bench['seconds']:.1f} s{note}",
        flush=True,
    )
    if run["residency"]:
        budget, used, over, away, free = run["residency"]
        print(f"    residency: budget {budget:.0f} MB, in use {used:.0f} MB ({over} by {away:.0f} MB, {free:.0f} free)", flush=True)
    if run["policy"]:
        share, targets, least_kb, cap, tier, live = run["policy"]
        print(f"    policy: textures {share} %, targets {targets} MB kept, card buffers {least_kb} KB-{cap} MB ({tier}, live {live} MB)", flush=True)
    print(f"    removals {run['removals']}, budget changes {run['budget_changes']}, fixed cap lines {run['fixed_cap']}", flush=True)


def summarise(runs: list[dict], label_a: str, label_b: str) -> int:
    print()
    print("run     arm  fps    card busy  preparing ms  draws  residency (budget/in use/over)      policy")
    for index, run in enumerate(runs, 1):
        if run["bench"] is None:
            print(f"{index:<7} {run['tag']:<6} -      -          -              -      {run['void']}")
            continue
        bench = run["bench"]
        if run["residency"]:
            budget, used, over, away, _ = run["residency"]
            line = f"{budget:>5.0f}/{used:>5.0f} {over} {away:.0f}"
        else:
            line = "-"
        policy = "-"
        if run["policy"]:
            share, targets, _, cap, tier, live = run["policy"]
            policy = f"{share}%/T{targets}/B{cap} ({tier}, live {live})"
        print(
            f"{index:<7} {run['tag']:<6} {bench['fps']:<6.2f} {bench['busy']:<10} "
            f"{bench['preparing_ms']:<13.1f} {bench['draws']:<6} {line:<29} {policy}"
        )
    measured: dict[str, list[float]] = {}
    for run in runs:
        if run["bench"] and not run["void"]:
            measured.setdefault(run["arm"], []).append(run["bench"]["fps"])
    if not measured:
        print("\nno measured run")
        return 1
    print()
    names = {"a": label_a, "b": label_b}
    for arm in sorted(measured, reverse=True):
        values = measured[arm]
        stats = B.spread(values)
        print(f"{names.get(arm, arm)}: " + ", ".join(f"{v:.2f}" for v in values)
              + f"  mean {stats['mean']:.2f}, {stats['min']:.2f}-{stats['max']:.2f}"
              f" (spread {stats['range']:.2f})")
    if len(measured) == 2:
        verdict = B.outside(measured.get("a", []), measured.get("b", []))
        faster = B.spread(measured["b"])["mean"] > B.spread(measured["a"])["mean"]
        print()
        print(f"a -> b: b is {abs(verdict.get('percent', 0)):.1f} % {'faster' if faster else 'slower'}, "
              f"gap {verdict.get('gap', 0):.2f} fps against a {verdict.get('allowance', 0):.2f} fps "
              f"allowance (Welch t {verdict.get('t', 0):.1f})")
        print("   the difference IS outside the spread" if verdict["outside"]
              else "   the difference is NOT outside the spread: not proven")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preset", default="rx7600-rdna-quality")
    parser.add_argument("--a", required=True, type=Path, help="arm A's config (today's preset)")
    parser.add_argument("--b", required=True, type=Path, help="arm B's config (the fit arm)")
    parser.add_argument("--label-a", default="before")
    parser.add_argument("--label-b", default="fit")
    parser.add_argument("--tape", type=Path)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--warm", type=int, default=450)
    parser.add_argument("--window", type=int, default=600)
    parser.add_argument("--timeout", type=int, default=700)
    parser.add_argument("--record", action="store_true", help="record the tape first (one launch)")
    parser.add_argument("--warmup-runs", type=int, default=1)
    parser.add_argument("--capture", help="folder for VICTORY_CAPTURE (diagnostics build)")
    parser.add_argument("--capture-frames", default="450,1050",
                        help="VICTORY_CAPTURE_WORLD_ALSO: frames from the world (warm, warm+window)")
    parser.add_argument("--name", default="vramfit")
    parser.add_argument("--minutes", type=float, default=None)
    args = parser.parse_args()

    # The title runs with the game's directory as its own, so every path the
    # run is handed (the tape, the capture folder) must be absolute: a
    # relative `logs/bench-input.txt` is looked for in D:\GTA 6 and the run
    # refuses to start (measured: victory-20261130-180639.log).
    if args.tape:
        args.tape = Path(args.tape).resolve()
    if args.capture:
        args.capture = str(Path(args.capture).resolve())
        # The runtime writes a PNG per capture frame and does not make the
        # folder: without it every capture is a `frame not saved` warning.
        Path(args.capture).mkdir(parents=True, exist_ok=True)

    bench_env = {"VICTORY_BENCH": f"{args.warm},{args.window}", "VICTORY_BENCH_EXIT": "1"}
    if args.capture:
        bench_env["VICTORY_CAPTURE"] = args.capture
        bench_env["VICTORY_CAPTURE_WORLD"] = "1"
        bench_env["VICTORY_CAPTURE_WORLD_ALSO"] = args.capture_frames

    order = B.abba(args.runs, "ab")
    runs: list[dict] = []
    minutes = args.minutes or (10 + 6 * (args.runs + args.warmup_runs + int(args.record)))
    with Queue().hold(name=args.name, minutes=minutes, command="measure-vramfit.py"):
        if args.record:
            if games_running():
                print("another game is running: not recording", file=sys.stderr)
                return 3
            if args.tape and args.tape.exists():
                args.tape.unlink()
            tape = args.tape or (LOGS / "vramfit-input.txt")
            print(f"record run: the tape is written to {tape}")
            recorded = launch("record", args.a, args.preset,
                              {**bench_env, "VICTORY_INPUT_RECORD": str(tape)}, "record", args.timeout)
            runs.append(recorded)
            if recorded["void"] or not tape.is_file():
                print(f"the record run failed: {recorded['void'] or 'no tape'}", file=sys.stderr)
                return 1
            args.tape = tape
        if args.tape is None or not args.tape.is_file():
            print("no input tape; pass --tape or --record", file=sys.stderr)
            return 2
        for _ in range(args.warmup_runs):
            warmup = launch("warm-up", args.a, args.preset,
                            {**bench_env, "VICTORY_INPUT_REPLAY": str(args.tape)}, "warmup", args.timeout)
            runs.append(warmup)
            if warmup["void"]:
                print(f"the warm-up failed: {warmup['void']}", file=sys.stderr)
                return 1
        for index, arm in enumerate(order, 1):
            config = args.a if arm == "a" else args.b
            run = launch(arm, config, args.preset,
                         {**bench_env, "VICTORY_INPUT_REPLAY": str(args.tape)}, f"{arm}{index}", args.timeout)
            runs.append(run)
            describe(index, len(order), run)
    measured = [run for run in runs if run["arm"] in ("a", "b")]
    return summarise(measured, args.label_a, args.label_b)


if __name__ == "__main__":
    raise SystemExit(main())
