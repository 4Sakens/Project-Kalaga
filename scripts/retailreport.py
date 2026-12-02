#!/usr/bin/env python
"""The retail preset's pictures: sharpness and HUD size, quality against retail.

Two arms of the same run set each save the presented frame at the same
world-frame offsets (`VICTORY_CAPTURE`, capture.rs). This reads the last
capture of each arm (the world's +260th frame), and reports, for each:

- `world` sharpness: the mean absolute Laplacian over the middle 60 % of the
  frame, in 8-bit grey levels. The world is the part whose render resolution
  changes between the arms; a lower number is a softer (fewer lines) picture.
- `hud` sharpness: the same measure over the bottom-left corner (the
  minimap's box), where the HUD is drawn. The HUD is laid out for the output
  size (3840x2160 in both arms), so this is the pair's own check that the
  output did not move: a HUD drawn for another size lands elsewhere and its
  edges blur.
- `hud_mae`: the mean absolute difference between the two arms' HUD crops.
  The two arms run the same save and the same scripted keys, but their
  captures are frame offsets, not world seconds, so the world can differ;
  the HUD's place and size should not.

The pictures themselves go to a side-by-side PNG for the eye (never into the
repository: the game's art is not ours to commit).

    python scripts/retailreport.py logs/retail/caps-q2 logs/retail/caps-r2 \\
        --out logs/retail/compare-q2-r2.png
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

# Boxes as fractions of the frame. The minimap sits in the bottom-left
# corner; the money and the prompt bar are the other corners, so the middle
# 60 % is world in every screenshot of this save.
WORLD = (0.20, 0.20, 0.80, 0.80)
HUD = (0.00, 0.70, 0.24, 1.00)


def box(frame: tuple[int, int], frac: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    """`frac` (left, top, right, bottom) in pixels of a `frame` (w, h)."""
    w, h = frame
    l, t, r, b = frac
    return int(l * w), int(t * h), int(r * w), int(b * h)


def grey(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("L"), dtype=np.float64)


def sharpness(g: np.ndarray, frac: tuple[float, float, float, float]) -> float:
    """Mean |4c - up - down - left - right| over the box, 8-bit levels."""
    l, t, r, b = box((g.shape[1], g.shape[0]), frac)
    c = g[t:b, l:r]
    if c.shape[0] < 3 or c.shape[1] < 3:
        return float("nan")
    lap = 4.0 * c[1:-1, 1:-1] - c[:-2, 1:-1] - c[2:, 1:-1] - c[1:-1, :-2] - c[1:-1, 2:]
    return float(np.mean(np.abs(lap)))


def mae(a: np.ndarray, b: np.ndarray, frac: tuple[float, float, float, float]) -> float:
    if a.shape != b.shape:
        return float("nan")
    l, t, r, b_ = box((a.shape[1], a.shape[0]), frac)
    return float(np.mean(np.abs(a[t:b_, l:r] - b[t:b_, l:r])))


def last_capture(folder: Path) -> Path | None:
    frames = sorted(folder.glob("frame-*.png"), key=lambda p: int(p.stem.split("-")[1]))
    return frames[-1] if frames else None


def compare(a: Path, b: Path) -> dict[str, float]:
    ga, gb = grey(a), grey(b)
    return {
        "world_a": sharpness(ga, WORLD),
        "world_b": sharpness(gb, WORLD),
        "hud_a": sharpness(ga, HUD),
        "hud_b": sharpness(gb, HUD),
        "hud_mae": mae(ga, gb, HUD),
        "world_mae": mae(ga, gb, WORLD),
    }


def side_by_side(a: Path, b: Path, out: Path, labels: tuple[str, str] = ("A", "B")) -> None:
    ia, ib = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    w, h = ia.size
    canvas = Image.new("RGB", (w * 2 + 8, h), (16, 16, 16))
    canvas.paste(ia, (0, 0))
    canvas.paste(ib, (w + 8, 0))
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    print(f"side by side ({labels[0]} | {labels[1]}): {out}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("a", type=Path, help="first arm's capture folder")
    ap.add_argument("b", type=Path, help="second arm's capture folder")
    ap.add_argument("--out", type=Path, help="side-by-side PNG to write")
    ap.add_argument("--labels", default="A,B", help="names for the two arms")
    args = ap.parse_args(argv)
    fa, fb = last_capture(args.a), last_capture(args.b)
    if fa is None or fb is None:
        print(f"no captures: {args.a}={fa} {args.b}={fb}", file=sys.stderr)
        return 1
    m = compare(fa, fb)
    la, lb = args.labels.split(",", 1)
    print(f"{la}: {fa.name}  {lb}: {fb.name}")
    print(f"world sharpness: {la} {m['world_a']:.2f}  {lb} {m['world_b']:.2f}"
          f"  ({m['world_b'] / m['world_a'] - 1:+.1%})")
    print(f"hud sharpness:   {la} {m['hud_a']:.2f}  {lb} {m['hud_b']:.2f}"
          f"  ({m['hud_b'] / m['hud_a'] - 1:+.1%})")
    print(f"hud mean |diff|: {m['hud_mae']:.2f} of 255   world: {m['world_mae']:.2f}")
    if args.out:
        side_by_side(fa, fb, args.out, (la, lb))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
