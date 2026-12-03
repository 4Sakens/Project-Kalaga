#!/usr/bin/env python
"""The recomp layer's hot list: which title functions make the runtime work.

Reads the attribution file `VICTORY_RECOMP_SITES` writes (victory-gpu's
`sites` module, diagnostics builds) and prints the title functions ranked by
the cost they cause, then the D3D12.X methods ranked by the title code that
calls them.  RVAs only; nothing of the title's code is read or written.

    python scripts/recompsites.py logs/recomp-sites.txt
    python scripts/recompsites.py logs/recomp-sites.txt --frames 400 --json

What the file holds, one line each:

    f <function start> <function end> <rip rva> <faults> <own open ns> <blocks opened> <module> <offset>
    c <api> <function start> <function end> <caller rva> <samples>

The write-watch handler sees the faulting instruction's address; the loader
installed the title image's function bounds from its exception directory
(`.pdata`), so every fault is already grouped by function.  A title
instruction outside every function (`.pdata` does not cover it) is grouped by
its own RVA and named as outside a function, never merged into a function
starting there.  A fault from another module (the title's own DLLs, the
runtime itself) has no function in the title's `.pdata`: it is grouped by its
module and offset, never merged into one bucket.  The totals say which of the
three the faults are: the title's functions, title instructions outside a
function, and other modules.  `--frames` turns the own-open nanoseconds into
milliseconds a frame (the benchmark window's frame count), which is the figure
that compares with the frame line's "preparing".
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path


def parse(path: Path):
    """(faults by function, faults by instruction, calls, header)."""
    functions: dict[tuple, dict] = defaultdict(
        lambda: {"faults": 0, "ns": 0, "opened": 0, "sites": set()}
    )
    sites: dict[tuple, dict] = {}
    calls: dict[tuple[str, str, int], int] = defaultdict(int)
    header = ""
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("#"):
            header += line + "\n"
            continue
        if not line:
            continue
        kind, *rest = line.split()
        if kind == "f":
            begin, end, _rip, faults, ns, opened = (int(v, 0) for v in rest[:6])
            module, offset = (rest[6], int(rest[7], 0)) if len(rest) >= 8 else (".", 0)
            label = (".", begin, end) if begin else (module, offset, 0)
            row = functions[label]
            row["faults"] += faults
            row["ns"] += ns
            row["opened"] += opened
            row["sites"].add((module, offset))
            site = sites.setdefault((module, offset), {"faults": 0, "ns": 0, "opened": 0,
                                                       "function": label})
            site["faults"] += faults
            site["ns"] += ns
            site["opened"] += opened
        elif kind == "c":
            api = rest[0]
            begin, _end, _rip, samples = (int(v, 0) for v in rest[1:5])
            calls[(api, ".", begin)] += samples
    return functions, sites, calls, header


def label(key: tuple) -> str:
    module, a, b = key
    if module == "." and a:
        return f"-+{a:#x}" + (" (outside a function)" if not b else "")
    return f"{module}+{a:#x}" if a else f"{module}+?{b:#x}"


def describe(key: tuple) -> dict:
    module, a, b = key
    bounded = module == "." and b != 0
    return {"module": module, "start": a if bounded else None,
            "end": b if bounded else None, "bounded": bounded,
            "label": label(key)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path, help="the VICTORY_RECOMP_SITES file")
    parser.add_argument("--frames", type=float, default=None,
                        help="frames the run measured: own-open ns become ms a frame")
    parser.add_argument("--top", type=int, default=20)
    parser.add_argument("--json", action="store_true", help="the ranked tables as JSON")
    parser.add_argument("--chain", action="store_true",
                        help="after the table, the D3D12.X calls each of the top functions makes")
    args = parser.parse_args(argv)

    if not args.file.is_file():
        print(f"no attribution file at {args.file}", file=sys.stderr)
        return 1
    functions, sites, calls, header = parse(args.file)
    if not functions and not calls:
        print("the file holds no faults and no calls", file=sys.stderr)
        return 1

    ranked = sorted(functions.items(), key=lambda kv: kv[1]["ns"], reverse=True)
    per_frame = (lambda ns: ns / 1e6 / args.frames) if args.frames else None

    def chain_of(key: tuple) -> list[tuple[str, int]]:
        """The D3D12.X methods the sampled call sites attribute to this function.

        The meter samples the stack at the method, not at the title's entry, so
        this is what the function calls, not who calls the function: the hot
        list has no caller attribution.
        """
        module, begin, _end = key
        if module != "." or not begin:
            return []
        return sorted(
            ((api, n) for (api, m, b), n in calls.items() if m == "." and b == begin),
            key=lambda pair: pair[1], reverse=True,
        )
    if args.json:
        out = {
            "functions": [
                {**describe(key), "faults": row["faults"], "open_ms": row["ns"] / 1e6,
                 "opened": row["opened"], "sites": sorted(row["sites"]),
                 "open_ms_per_frame": per_frame(row["ns"]) if per_frame else None,
                 "chain": [{"api": api, "samples": n} for api, n in chain_of(key)]}
                for key, row in ranked
            ],
            "instructions": [
                {"module": m, "offset": o, "function": label(row["function"]),
                 "faults": row["faults"], "opened": row["opened"], "open_ms": row["ns"] / 1e6}
                for (m, o), row in sorted(sites.items(), key=lambda kv: kv[1]["ns"], reverse=True)
            ],
            "calls": [
                {"api": api, "module": m, "start": b, "samples": n}
                for (api, m, b), n in sorted(calls.items(), key=lambda kv: kv[1], reverse=True)
            ],
        }
        print(json.dumps(out, indent=1))
        return 0

    total_ns = sum(row["ns"] for row in functions.values())
    total_faults = sum(row["faults"] for row in functions.values())
    total_opened = sum(row["opened"] for row in functions.values())
    bounded = [(k, r) for k, r in functions.items() if k[0] == "." and k[2]]
    outside = [(k, r) for k, r in functions.items() if k[0] == "." and not k[2]]
    modules = [(k, r) for k, r in functions.items() if k[0] != "."]
    print(f"attribution file {args.file}")
    for line in header.splitlines():
        print(f"  {line.lstrip('# ').rstrip()}")
    print(f"\nthe window's write-watch faults: {total_faults:,} in {len(sites):,} instructions, "
          f"{total_opened:,} blocks opened, {total_ns / 1e6:,.1f} ms opening (this thread's own work)"
          + (f" ({per_frame(total_ns):.2f} ms a frame over {args.frames:g} frames)" if per_frame else ""))
    print(f"  of it: the title's functions {sum(r['faults'] for _, r in bounded):,} "
          f"({sum(r['ns'] for _, r in bounded) / 1e6:,.1f} ms); title instructions outside a function "
          f"{sum(r['faults'] for _, r in outside):,} ({sum(r['ns'] for _, r in outside) / 1e6:,.1f} ms); "
          f"other modules {sum(r['faults'] for _, r in modules):,} "
          f"({sum(r['ns'] for _, r in modules) / 1e6:,.1f} ms)")
    print("\nby function (its own open time; the blocks its faults opened; its instructions):")
    print(f"  {'function':>26} {'faults':>9} {'opened':>9} {'ms':>9} {'sites':>5}"
          + (f" {'ms/frame':>9}" if per_frame else ""))
    for key, row in ranked[: args.top]:
        line = (f"  {label(key):>26} {row['faults']:9,} {row['opened']:9,} "
                f"{row['ns'] / 1e6:9.1f} {len(row['sites']):5}")
        if per_frame:
            line += f" {per_frame(row['ns']):9.2f}"
        print(line)
    if len(ranked) > args.top:
        rest = ranked[args.top:]
        print(f"  ... {len(rest)} more: {sum(r['faults'] for _, r in rest):,} faults, "
              f"{sum(r['ns'] for _, r in rest) / 1e6:,.1f} ms")

    if args.chain:
        print("\nthe D3D12.X calls each of the top functions makes (sampled 1 in 16;\n"
              "a method with no row here may still be called, just not sampled):")
        for key, row in ranked[: args.top]:
            calls_made = chain_of(key)
            if not calls_made:
                continue
            made = "; ".join(f"{api} {n:,}" for api, n in calls_made)
            print(f"  {label(key):>26} {row['faults']:9,} faults  {made}")

    print("\nthe busiest instructions:")
    print(f"  {'instruction':>30} {'in function':>26} {'faults':>9} {'ms':>9}")
    for (m, o), row in sorted(sites.items(), key=lambda kv: kv[1]["ns"], reverse=True)[: args.top]:
        where = f"{'-' if m == '.' else m}+{o:#x}"
        print(f"  {where:>30} {label(row['function']):>26} {row['faults']:9,} {row['ns'] / 1e6:9.2f}")

    if calls:
        print("\nD3D12.X calls by the title code that made them (sampled):")
        print(f"  {'api':>24} {'called from':>26} {'samples':>8}")
        for (api, m, b), n in sorted(calls.items(), key=lambda kv: kv[1], reverse=True)[: args.top]:
            print(f"  {api:>24} {label((m, b, 0)):>26} {n:8,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
