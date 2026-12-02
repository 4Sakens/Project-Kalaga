"""Writes the hardware-RT A/B config copies (docs/ray-tracing.md).

Base: the same-build control's config, pointed at the hardware-RT worktree.
rt:   plus the structure builder and AMD's hardware node test, the builder
      held until the run has been up `AFTER` seconds so the opening loads at
      its own speed.
rtsoft: the builder and the software node test (no AMD extension), to price
      the hardware test against the emulation alone.
rtbal: rt, with the title's GI preset retuned (ReVIctory's balanced profile:
      half the ScreenProbe rays, half the GI budget).
"""

from __future__ import annotations

from pathlib import Path

LOGS = Path(__file__).resolve().parent.parent / "logs"
TIP = LOGS / "rdna-config.samebuild-tip.toml"

HEADER = """# Hardware RT A/B, same build: D:/VIctory-RDNA-hwrt (branch hwrt), diag
# profile, the samebuild save copy and the quality preset's switches.
"""

RT_SWITCHES = """
# The title's own ray tracing, on: the structure builder's stages run, and
# the node test goes through AMD's IntersectBvhNode (opcode 0x22) on this
# card. The builder waits {after} s so the opening loads at its own speed and
# the structures are built, and traced, only in the world.
VICTORY_BVH_BUILDER = "1"
VICTORY_HW_BVH = "1"
VICTORY_BVH_BUILDER_AFTER = "{after}"
"""

SOFT_SWITCHES = """
# The builder on, the node test emulated in DXIL (no AMD extension): what the
# hardware test is worth.
VICTORY_BVH_BUILDER = "1"
VICTORY_BVH_BUILDER_AFTER = "{after}"
"""

RT_BALANCED = """
# The same lighting, with the title's GI preset retuned on the card
# (ReVIctory's balanced profile): half the ScreenProbe rays per tile and half
# the GI budget, the RT buffers left at half resolution.
VICTORY_RT_PRESET = "balanced"
"""


def main() -> None:
    text = TIP.read_text(encoding="utf-8")
    # The tip config's own header is three comment lines.
    body = "\n".join(text.splitlines()[3:])
    assert "victory_dir = 'D:/VIctory-RDNA-samebuild2'" in body
    body = body.replace(
        "victory_dir = 'D:/VIctory-RDNA-samebuild2'",
        "victory_dir = 'D:/VIctory-RDNA-hwrt'",
    )
    after = 200
    for arm, extra in (
        ("base", "\n# Ray tracing off: the control.\n"),
        ("rt", RT_SWITCHES.format(after=after)),
        ("rtsoft", SOFT_SWITCHES.format(after=after)),
        ("rtbal", RT_SWITCHES.format(after=after) + RT_BALANCED),
    ):
        out = LOGS / f"rdna-config.hwrt-{arm}.toml"
        out.write_text(HEADER + body + extra, encoding="utf-8", newline="\n")
        print(f"wrote {out}")


if __name__ == "__main__":
    main()
