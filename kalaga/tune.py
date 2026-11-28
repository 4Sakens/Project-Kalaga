"""``kalaga tune``: one switch at a time, measured on this PC.

``kalaga session`` picks the best preset. ``tune`` takes that preset and runs
it again with one of its newer switches turned off per run, plus a second run
of the preset as it is at the end (so warm caches and a hotter card show up
as drift, not as a switch's effect). A switch that is measurably faster off,
and not worse in the 1% lows, is turned off in ``[launch.extra_env]``; picture
switches are only reported (turning them off trades looks for speed, which
is the player's call).

The numbers come from the runtime's once-a-second frame line
(:mod:`kalaga.session`), seconds with over 1,000 draws only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Toggle:
    name: str
    #: What the run sets, over the preset.
    env: dict[str, str]
    #: "speed": adopted when measurably faster; "picture": reported only.
    kind: str
    what: str


#: The switches of the RDNA presets worth measuring one by one, newest first.
#: Each run turns the named thing *off*; the preset has it on.
TOGGLES: list[Toggle] = [
    Toggle("tearing", {"VICTORY_TEARING": "0"}, "speed",
           "presents shown at once (rdna 0092): off waits for the screen's refresh"),
    Toggle("card-steps-join", {"VICTORY_CARD_STEPS_JOIN": "0"}, "speed",
           "adjacent card-step reads in one copy (rdna 0090)"),
    Toggle("thin-bake", {"VICTORY_THIN_BAKE": "0"}, "picture",
           "bake draws translated at the call (rdna 0091): off can bake noise into clothes"),
    Toggle("textures-back", {"VICTORY_TEXTURES_BACK": "0"}, "speed",
           "textures made in PC memory moved back to the card when it has room (rdna 0095)"),
    Toggle("ambient-ao", {"VICTORY_AMBIENT_AO": "0"}, "picture",
           "horizon-based occlusion of the stand-in light (rdna 0096): off is the creases' shade"),
    Toggle("textures-in-pc", {"VICTORY_TEXTURES_IN_PC": "0"}, "picture",
           "textures in PC memory when the card is full (rdna 0083): off can leave them black"),
    Toggle("prelude-pool", {"VICTORY_PRELUDE_POOL": "0"}, "speed",
           "list preludes from a shared pool (rdna 0082)"),
    Toggle("passes-hot", {"VICTORY_PASSES_HOT": "0"}, "speed",
           "hot texture passes"),
    Toggle("ambient-specular", {"VICTORY_AMBIENT_SPECULAR": "0"}, "picture",
           "the stand-in ambient's reflections"),
    Toggle("ask-gap", {"VICTORY_ASK_GAP_KB": "1024"}, "speed",
           "asking the card for room less often (the askgap preset's one difference)"),
]

#: A switch off must be this much faster (fps median) to be turned off: under
#: it, run-to-run noise (the same stretch played twice differs by ~2 %).
WIN = 0.04
#: ... and its 1% low no more than this much worse.
LOW_SLACK = 0.05


def get(name: str) -> Toggle:
    for t in TOGGLES:
        if t.name == name:
            return t
    raise KeyError(f"unknown switch {name!r}; known: {', '.join(t.name for t in TOGGLES)}")


@dataclass
class Verdict:
    toggle: Toggle
    #: "turn off", "keep", "report", or "no data".
    action: str
    why: str


def _ok(stats: dict) -> bool:
    return bool(stats.get("world_s"))


def decide(base: list[dict], runs: dict[str, tuple[dict, bool]]) -> list[Verdict]:
    """Verdicts from the preset's runs' stats and each switch's (stats, crashed).

    ``base``: stats of the preset as it is (one or two runs; their mean is the
    reference, and their spread is added to the margin a switch must clear).
    """

    good = [b for b in base if _ok(b)]
    verdicts: list[Verdict] = []
    if not good:
        return [Verdict(get(n), "no data", "the preset itself never reached the world") for n in runs]
    ref = sum(b["fps_median"] for b in good) / len(good)
    ref_low = sum(b["fps_1pct"] for b in good) / len(good)
    drift = (max(b["fps_median"] for b in good) - min(b["fps_median"] for b in good)) / ref if len(good) > 1 else 0.0
    margin = WIN + drift
    for name, (st, crashed) in runs.items():
        t = get(name)
        if crashed and not _ok(st):
            verdicts.append(Verdict(t, "keep", "the run with it off crashed or never reached the world"))
            continue
        if not _ok(st):
            verdicts.append(Verdict(t, "no data", "never reached the world"))
            continue
        gain = st["fps_median"] / ref - 1
        low = st["fps_1pct"] / ref_low - 1 if ref_low > 0 else 0.0
        numbers = f"{st['fps_median']:.1f} vs {ref:.1f} fps median ({gain:+.1%}), 1% low {low:+.1%}"
        if t.kind == "picture":
            verdicts.append(Verdict(t, "report", f"{numbers}; a picture switch, left on"))
        elif gain >= margin and low >= -LOW_SLACK:
            verdicts.append(Verdict(t, "turn off", f"{numbers}: faster off, past the {margin:.0%} margin"))
        else:
            verdicts.append(Verdict(t, "keep", f"{numbers}: not past the {margin:.0%} margin"))
    return verdicts


def table(base: list[dict], runs: dict[str, tuple[dict, bool]], verdicts: list[Verdict]) -> str:
    rows = ["| Run | fps median (p10-p90; 1% low) | Prep / GPU ms | Hitches | Verdict |", "|---|---|---|---|---|"]

    def row(label: str, st: dict, verdict: str) -> str:
        if not _ok(st):
            return f"| {label} | never reached the world | | | {verdict} |"
        return (f"| {label} | {st['fps_median']:.1f} ({st['fps_p10']:.1f}-{st['fps_p90']:.1f}; "
                f"{st['fps_1pct']:.1f}) | {st['cpu_ms']:.1f} / {st['gpu_ms']:.1f} | {st['hitches']} | {verdict} |")

    for i, b in enumerate(base):
        rows.append(row(f"preset as it is ({'first' if i == 0 else 'last'})", b, "reference"))
    by_name = {v.toggle.name: v for v in verdicts}
    for name, (st, _) in runs.items():
        v = by_name.get(name)
        rows.append(row(f"`{name}` off", st, f"**{v.action}**: {v.why}" if v else ""))
    return "\n".join(rows)


def set_extra_env_in_config(text: str, values: dict[str, str]) -> str:
    """kalaga.toml with these keys set in [launch.extra_env] (made if missing)."""

    m = re.search(r"(?ms)^\[launch\.extra_env\][^\n]*\n(.*?)(?=^\[|\Z)", text)
    if not m:
        body = "".join(f'{k} = "{v}"\n' for k, v in values.items())
        return text.rstrip("\n") + "\n\n[launch.extra_env]\n# kalaga tune\n" + body
    body = m.group(1)
    for k, v in values.items():
        line = f'{k} = "{v}"'
        pattern = rf"(?m)^\s*{re.escape(k)}\s*=.*$"
        if re.search(pattern, body):
            body = re.sub(pattern, line, body, count=1)
        else:
            body = body.rstrip("\n") + ("\n" if body.strip() else "") + line + "\n"
    return text[: m.start(1)] + body + text[m.end(1):]
