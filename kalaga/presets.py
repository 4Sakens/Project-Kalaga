"""Named launch presets: a console profile plus VICTORY_* switches for one PC.

A preset is chosen with ``[launch] preset = '<name>'`` in kalaga.toml or
``kalaga launch --preset <name>``. Its switches are applied before
``[launch.extra_env]``, so anything set there still wins, and its console is
used only when ``[launch] console`` is not set.

The presets here target this project's machine (Ryzen 5 5600X, 32 GiB, Radeon
RX 7600 8 GB). Why these runtimes and values: docs/hardware-pick.md.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from .config import REPO_ROOT


@dataclass(frozen=True)
class Preset:
    name: str
    summary: str
    # Which VIctory checkout the switches belong to ("rdna", "belobug",
    # "revictory" or "fork"),
    # or "leonida" for mandy's own runtime, whose switches are LEONIDA_*.
    # Switches one fork reads are ignored by another, so a mismatch is
    # harmless but does nothing.
    checkout: str
    console: str
    env: dict[str, str] = field(default_factory=dict)
    # Append docs/amd-skips.txt as VICTORY_SKIP_PIPELINES.
    amd_skips: bool = False


# What Belobug's scripts\play.ps1 always sets (the settings its measurements use).
_BELOBUG_BASE = {
    "VICTORY_TEXTURE_NO_WAIT": "1",
    "VICTORY_RELAY": "2",
    "VICTORY_WIDE_BACK": "1",
    "VICTORY_CARD_REHASH_RUNS": "1",
    "VICTORY_JOIN_COPIES": "1",
    "VICTORY_INDIRECT_WINDOW": "1",
    "VICTORY_RELAY_COPY": "1",
    "VICTORY_CARD_STEPS": "2",
    "VICTORY_INDIRECT_BATCH": "2",
    "VICTORY_MAP_THREADS": "1",
    "VICTORY_TITLE_PRIORITIES": "0",
    "VICTORY_CARD_AWAKE": "1",
    "VICTORY_SHOW_AFTER": "1",
    "VICTORY_AMBIENT": "0.8",
}
# play.ps1 without -Safe.
_BELOBUG_FAST_WAYS = {
    "VICTORY_THIN": "1",
    "VICTORY_JOIN_PARTS": "8",
    "VICTORY_UPLOAD_AHEAD": "1",
}
# play.ps1 -Safe.
_BELOBUG_SAFE_WAYS = {
    "VICTORY_UNDER_WIDE": "0",
    "VICTORY_LAND_ECHO": "0",
}
# The renderer patches (off by default upstream while they are tested). They
# cut CPU time on the submit thread, which is what limits a 6-core 5600X.
_BELOBUG_PORT = {
    "VICTORY_PORT_CONSTANTS": "1",
    "VICTORY_PORT_DESCRIPTORS": "1",
    "VICTORY_PORT_CBV": "1",
    "VICTORY_PORT_GUARD": "1",
    "VICTORY_PORT_JOURNAL": "1",
}
# 32 GiB of RAM: under memory pressure (Windows' numbers, Belobug's
# RamBand Watch/High), let idle copies of title windows go down to this many
# bytes. Upstream saw them grow 2.8 -> 4.3 GB in eight minutes. A dropped copy
# is made again on its next read: no picture change.
_THIRTY_TWO_GB = {
    "VICTORY_WINDOW_BUDGET_MB": "1536",
}
# Write down every pipeline the title makes, so `kalaga prepare` (victory
# warm) can build them all before the next run: no first-time stutter.
_PIPELINE_BOOK = {
    "VICTORY_PIPELINE_BOOK": "1",
}
# Pools sized for 6 cores / 12 threads. Upstream's fixed counts (8 list
# threads, 6 compare threads) were set on a 24-thread i9; on the 5600X they
# compete with the submit thread, which is the wall. Untested here: an
# experiment, not a default. Left alone on purpose: VICTORY_VIEW_THREADS (it
# also sizes the descriptor-record pool the submit thread waits on) and
# VICTORY_PIPELINE_WORKERS (fewer workers = draws left out longer while
# their pipelines are made: missing objects).
_SIX_CORES = {
    "VICTORY_THIN_THREADS": "4",
    "VICTORY_UNDER_THREADS": "3",
}
# Series X profile at native 1080p. VICTORY_OUTPUT alone makes the title
# draw at its 2/3 render scale (1280x720) and upscale; VICTORY_RENDER_SCALE
# 1.0 (upstream run res-4) makes it draw all 1920x1080. That is ~2.1 Mpx a
# frame, less than the Series X default (2560x1440 for 4K), and sharper than
# Series S (also 720p internal at 1080p output).
_SERIES_X_1080P = {
    "VICTORY_OUTPUT": "1920x1080",
    "VICTORY_RENDER_SCALE": "1.0",
}
# Series X at its own 4K output, drawn at 2/3 (2573x1447) and brought up by
# the title's upscaler: the HUD at its size. Series X lays its HUD out for
# its 4K output; with the output cut to 1080p the minimap and prompts came
# out twice their size (2026-11-28, RX 7600 on a 4K monitor;
# VICTORY_DISPLAY_MODE does not reach it, the title uses its own mode list).
# The frame cost the same here (6-8 fps against ~6: the CPU is the wall).
_SERIES_X_4K = {
    "VICTORY_OUTPUT": "3840x2160",
    "VICTORY_RENDER_SCALE": "0.67",
}

# The retail Series X picture, as the console draws it: the title's own
# dynamic resolution between 1080 and 1440 lines and its own upscaler to the
# 4K output (so the HUD keeps its size). The title's own scale is 2/3 on
# Series X, the *lowest* scale its dynamic resolution may pick;
# VICTORY_RENDER_SCALE_MIN writes only that constant (rdna 0153, ported from
# ProjectLeonida/mandy's LEONIDA_RENDER_SCALE_MIN, GPL-3.0) and the title
# picks the scale above it by itself, as it does on the console. Its largest
# render size is max(2/3, this) = 2/3, so the range is 1920x1080 to
# 2560x1440: 2.07-3.69 Mpx, the console's own, not the fixed 0.67 (3.72).
# Under this PC's load it sits at the 1080-line floor. No
# VICTORY_RENDER_SCALE: that would pin the scale and take the dynamic range
# away.
_SERIES_X_4K_RETAIL = {
    "VICTORY_OUTPUT": "3840x2160",
    "VICTORY_RENDER_SCALE_MIN": "0.5",
}

# Retail's cadence: presents wait for the refresh (no tearing), and
# VICTORY_MAX_STEP_MS=100 (in _FEEL) keeps game time on the wall clock down
# to 10 fps, where the title's own 1/15 s cap would run the world at half
# speed. A 30 fps cap would be inert at this frame rate and this runtime has
# no such switch.
_RETAIL_PACING = {"VICTORY_TEARING": "0"}

# 8 GB card: a hard cap on title textures. On 8 GB cards Series X runs out
# of graphics memory in the first cutscene (i95's RTX 4060 runs, for Vice-Tay
# and VIctory-7900XTX, both this code family); every 8 GB setting on the
# board caps textures at 4-5 GB. The cap replaces the 90 % room test and does
# not reserve anything: below it, textures load as before.
# rdna 0148's live-budget card-buffer cap (512-768 MB) was measured only on
# rx7600-rdna-quality, at 4K (docs/leonida-cpu.md: 6.4 against 5.0/4.9 fps at
# the boat, 0.5 GB more VRAM). Every other 8 GB preset keeps the old 512 MB
# until it is measured itself; rx7600-rdna-quality is the one that leaves the
# cap to the policy.
_EIGHT_GB_SERIES_S = {
    "VICTORY_TEXTURE_BUDGET_MB": "5120",
    # foxhound pre.5: the Series S 3 GB targets reserve left ~1.7 GB idle on
    # 8 GB cards while textures stayed black; 1.5 GB is enough for targets.
    "VICTORY_CARD_ROOM_FOR_TARGETS_MB": "1536",
    "VICTORY_CARD_BUFFERS_MB": "512",
}
# Series X's bigger render targets need more of the card.
_EIGHT_GB_SERIES_X = {"VICTORY_TEXTURE_BUDGET_MB": "4608"}
# Series X's bigger targets without 0148's card-buffer share: the presets not
# measured with the live-budget cap keep the old 512 MB.
_EIGHT_GB_SERIES_X_PINNED = {**_EIGHT_GB_SERIES_X, "VICTORY_CARD_BUFFERS_MB": "512"}
# The host's copies of title memory outside buffers ("windows") are what
# the game's own memory does not explain: at the boat 1,132 of them held
# 4,065 MB while only 2,354 MB of their pages had ever been copied, because
# each took a whole 4 MiB cell however little was read. rdna 0100 makes both
# switches the runtime's default; set here as well so an unpatched build gets
# them too. Off switches: 4096 (the old cells), 0 (tails).
_WINDOW_SHAPE = {
    "VICTORY_WINDOW_KB": "256",
    "VICTORY_WINDOW_TAILS": "1",
}

# rdna 0124: objects smaller than 2 px are culled earlier on the engine side.
# Measured 2026-11-29 in the Chapter I boat: 6.90/6.10 fps off against 8.60/
# 6.50 on in the two pairs, draws and picture unchanged (nothing visible lost
# at 300/450 s); patches/UPSTREAM-PRS.md.
_SMALL_CULL = {"VICTORY_SMALL_CULL": "2.0"}

# AMD FSR 3.1 frame generation (rdna, opt-in): the launcher stages AMD's
# FidelityFX SDK DLLs next to victory.exe (kalaga/fidelityfx.py, SHA-256
# checked, from GPUOpen's release) and the runtime's presenter becomes
# FSR's proxy swap chain, which inserts one generated frame for each real
# one. The title asks for no frame generation: its own upscale's depth,
# motion vectors and constants are given to FSR, so the title must run its
# upscale through our PC FidelityFX path (VICTORY_FSR_4K below) rather than
# its console upscaler. FSR 3.1.6/3.1.7 by itself: the ML 4.x generator asks
# for an RX 9000, this card runs the analytical one.
#   VICTORY_FRAMEGEN=1          frame generation on (off by default)
#   VICTORY_FSR_4K=quality      the title's FidelityFX upscale, 4K output at 2/3
#   VICTORY_FSR_VERSION=3.1     FSR 3.1.6 (the default; 4 is the ML upscaler)
# VICTORY_RENDER_SCALE is left out: it patches the title's own upscaler, and
# under the FidelityFX renderer the FSR profile sets the render size itself.
_FRAMEGEN = {
    "VICTORY_FSR_4K": "quality",
    "VICTORY_FRAMEGEN": "1",
}
_SERIES_X_4K_FSR = {k: v for k, v in _SERIES_X_4K.items() if k != "VICTORY_RENDER_SCALE"}

# Retail's picture with frame generation (rx7600-rdna-retail-fg, opt-in).
# Frame generation's depth, motion vectors and camera are the title's PC
# FidelityFX upscale's, and that path takes the preset's fixed render scale,
# not the title's dynamic one: measured, the FSR dispatch asks 2560x1440 at
# quality and 1920x1080 at performance. Retail sits at its 1080-line floor
# under this PC's load (docs/retail-preset.md), so the preset draws exactly
# what retail draws -- 1920x1080, 2.07 Mpx -- through FSR 3.1 to the 4K
# output. VICTORY_RENDER_SCALE_MIN is left out on purpose: it patches the
# title's own upscaler, which this path does not use (one line of the log
# says so, "lowest" absent).
_RETAIL_FG = {
    "VICTORY_FSR_4K": "performance",
    "VICTORY_FRAMEGEN": "1",
    # The UI layer's copy and the proxy's composition of it stop the title at
    # the world's first generated frames on this card (every arm with the UI
    # path up aborted, every arm with it off ran its full booking;
    # docs/performance.md). With it off the title draws its UI as it always
    # has, into the frame, and a generated frame carries it interpolated.
    "VICTORY_FRAMEGEN_UI": "0",
    # The same for the HUD-less colour: with the UI in the frame there is
    # nothing to composite, and the colour generation reads is the frame's.
    "VICTORY_FRAMEGEN_HUDLESS": "0",
}

# How it plays, for every VIctory-RDNA and Belobug preset:
# - The world at real speed below 15 fps. The title never steps the world
#   more than 1/15 s a frame, so at 8 fps it runs at half speed (Vice-Tay
#   #124, patches 0013/0014). 100 ms: its author's value; real speed down to
#   10 fps. Only on the known build; ignored by an unpatched runtime.
# - GTA V PC-style keyboard and mouse (Belobug's VICTORY_KBM_GTA, patches
#   0018-0020 bring it to VIctory-RDNA): F2 or ` toggles mouse look,
#   LMB/RMB = shoot/aim, Shift sprint, Space jump, F enter, R reload, Tab
#   weapon wheel. A controller still works and takes over when used.
# - Full screen: the title's window as a frameless popup over the whole
#   primary monitor (Vice-Tay's VICTORY_FULLSCREEN, patches 0022/0020), as a
#   console fills its screen. Also what AMD Fluid Motion Frames needs (it
#   works only in full screen or borderless full screen).
_FEEL = {
    "VICTORY_MAX_STEP_MS": "100",
    "VICTORY_KBM_GTA": "1",
    "VICTORY_FULLSCREEN": "1",
}
# Once, on a fresh build: every pipeline the title creates is built at once
# (not only those an earlier run asked for), so the driver's own cache holds
# them for later runs. The first run is slower; later runs stutter less.
# Series X's textures, shadows and effects drawn at the Series S pixel count:
# 1080p output at the lowest scale the title's upscaler takes (0.67, VIctory-
# RDNA's author: lower made textures jump or crash), 1286x723 against Series
# S's 1280x720. The sharper Series X assets for about Series S's GPU cost in
# pixels (its effects still cost more), within the 8 GB Series X texture cap.
_SERIES_X_1080P_LITE = {
    "VICTORY_OUTPUT": "1920x1080",
    "VICTORY_RENDER_SCALE": "0.67",
}

_FIRST_RUN = {
    "VICTORY_EARLY_ALL": "1",
}

# Series X assets and settings at 1080p, drawn at 0.8 scale (1536x864) and
# brought up by the title's own upscaler: Series X's textures, shadows and
# effects for ~36 % fewer pixels than native 1080p, ~45 % more than Series S
# (1280x720). VIctory-RDNA's author: no scale under 0.67 (the title's
# upscaler assumes >= 2/3; lower made textures jump or crash).
_SERIES_X_1080P_BALANCED = {
    "VICTORY_OUTPUT": "1920x1080",
    "VICTORY_RENDER_SCALE": "0.8",
}

_BELOBUG_COMMON = {**_BELOBUG_BASE, **_THIRTY_TWO_GB, **_PIPELINE_BOOK, **_FEEL}

# XaviFortes/VIctory-RDNA: VIctory-7900XTX tuned for RDNA3 (the RX 7600's
# architecture). scripts/rdna-preset.json "base" and "fast", its default.
_RDNA_BASE = {
    "VICTORY_TEXTURE_NO_WAIT": "1",
    "VICTORY_RELAY": "2",
    "VICTORY_WIDE_BACK": "1",
    "VICTORY_CARD_REHASH_RUNS": "1",
    "VICTORY_JOIN_COPIES": "1",
    "VICTORY_INDIRECT_WINDOW": "1",
    "VICTORY_RELAY_COPY": "1",
    "VICTORY_CARD_STEPS": "2",
    "VICTORY_INDIRECT_BATCH": "2",
    "VICTORY_MAP_THREADS": "1",
    "VICTORY_TITLE_PRIORITIES": "0",
    "VICTORY_CARD_AWAKE": "1",
    "VICTORY_SHOW_AFTER": "1",
    "VICTORY_AMBIENT": "0.8",
    # Kalaga rdna 0080/0081: reflections whose rays find nothing take the
    # light estimate along the reflected direction instead of the bright
    # blue sky (eyes and floors glowing blue indoors); water and glass keep
    # the title's. foxhound's launcher sets 1. Under 0.15 ms a frame.
    "VICTORY_AMBIENT_SPECULAR": "1",
    # rdna 0096: horizon-based occlusion for that stand-in instead of the
    # creases' shade: under cars, in doorways and room corners the light is
    # held back by how much of the sky they really hide (strength, metres).
    "VICTORY_AMBIENT_AO": "0.8,1.5",
    "VICTORY_CARD_BUFFERS_MIN_MB": "1",
}
_RDNA_FAST = {
    "VICTORY_THIN": "1",
    "VICTORY_JOIN_PARTS": "8",
    "VICTORY_UPLOAD_AHEAD": "1",
    "VICTORY_PORT_CONSTANTS": "1",
    "VICTORY_PORT_DESCRIPTORS": "1",
    "VICTORY_PORT_CBV": "1",
    "VICTORY_PORT_GUARD": "1",
    "VICTORY_PORT_JOURNAL": "1",
    "VICTORY_PORT_BUFFERS": "1",
    "VICTORY_INPLACE": "2",
    # VICTORY_ASK_SPREAD is left off (VIctory-RDNA's preset turns it on,
    # unmeasured): kernel write-watch askings from several threads at once
    # wait on each other in the kernel. GPU-free frame benchmark, Kalaga's
    # bench branch: 35 ms of refreshes a frame with it, 27-29 without; time
    # in the askings 71 ms (all threads) against 7.
    "VICTORY_RESIDENCY": "1",
    "VICTORY_SYNC_FINE": "1",
    # Kalaga rdna 0067 (foxhound PR #13): copy helpers woken at each
    # submission's start, asleep right after (1 us). Longest frame 525 -> 145 ms
    # in foxhound's walk; longer values spin cores, bad on 6 of them.
    "VICTORY_PASSES_HOT": "1",
    # Kalaga rdna 0102 (the runtime's default too): a copy that took a range
    # whole asks the write journal for the pages written since, not for every
    # page ever written in it. The world's 174 MB heap is declared whole a
    # submission; GPU-free frame benchmark, 6-core 5600X: the asking 7.4 -> 6.2
    # ms a frame of the submit thread's time. Same bytes copied.
    "VICTORY_NOTE_FLOOR": "1",
    # Kalaga rdna 0129: a run of indirect records whose arguments the title
    # writes in place is clamped once, when the draw that reads it is recorded,
    # instead of once per record right before each runs. Every other command
    # ends the run, so the order the ordered port (above) needs is unchanged.
    # Boat, Chapter I, switch-only diag build: 7.40/9.20/9.30 fps (136/108/108
    # ms) against 6.40/8.30/6.60 (157/120/152), +11-12 % at matching draw
    # counts; ~1,200 of ~4,250 records a frame windowed. =1 (one execution a
    # run too) joins nothing in this title: 1.0 executions a call, because the
    # draws' own binds are recorded between them.
    "VICTORY_INDIRECT_MERGE": "2",
}
# Renderer port 1 keeps indirect executions that read the title's memory in
# place in order (each clamped right before it runs). VIctory-RDNA's own
# preset turned this off on 2026-11-27 (8ba4f34) for speed; its code says that
# with it off palms and trees went missing for runs of frames while the camera
# moved, and its README now lists distant vegetation flicker. Picture first:
# on here, explicitly.
_RDNA_ORDER = {"VICTORY_PORT_CONSTANTS_ORDER": "1"}
_RDNA_FAST.update(_RDNA_ORDER)
_RDNA_SAFE = {
    "VICTORY_UNDER_WIDE": "0",
    "VICTORY_LAND_ECHO": "0",
    # Kalaga rdna 0066 puts streaming workers below normal; a crash retry
    # runs them as before.
    "VICTORY_DSTORAGE_PRIORITY": "0",
    # and without the reflections stand-in (new code).
    "VICTORY_AMBIENT_SPECULAR": "0",
    # and each list keeping its own prelude (rdna 0082 pools them).
    "VICTORY_PRELUDE_POOL": "0",
    "VICTORY_TEXTURES_IN_PC": "0",
    # and presents waiting for the refresh (rdna 0092 shows them at once),
    "VICTORY_TEARING": "0",
    # and bake draws translated by our threads like others (rdna 0091).
    "VICTORY_THIN_BAKE": "0",
    # and every frame shown on a first start (rdna 0093 holds the loading screen).
    "VICTORY_FIRST_HOLD": "0",
    # and the creases' shade instead of horizon occlusion (rdna 0096),
    "VICTORY_AMBIENT_AO": "0",
    # and textures made in PC memory left there (rdna 0095).
    "VICTORY_TEXTURES_BACK": "0",
}
_RDNA_COMMON = {**_RDNA_BASE, **_THIRTY_TWO_GB, **_PIPELINE_BOOK, **_FEEL}

# The fxceless/victory-fork switches measured in docs/pc-test.md (run 3),
# exactly: this preset is the known-good fallback (Series X, 0 removals).
_FORK_PC_TEST = {
    "VICTORY_SHADER_LOOP_LIMIT": "256",
    "VICTORY_INPLACE_MB": "4096",
    "VICTORY_RELAY": "2",
    "VICTORY_INPLACE": "2",
    "VICTORY_WIDE_BACK": "1",
    "VICTORY_CARD_BUFFERS_MIN_MB": "1",
    "VICTORY_CARD_BUFFERS_MB": "1024",
    "VICTORY_JOIN_COPIES": "1",
    "VICTORY_CARD_REHASH_RUNS": "1",
}

# The switches rx7600-rdna-quality carries, shared with the presets that
# differ from it only in the picture (retail) or add opt-in features to it
# (bestlight). The 4,608 MB texture cap stays: the play build's 0148 (the
# live budget policy, crossducking/RAZDA4A-XEN #1) was A/B'd here for its
# card-buffer half (512 -> 756 MB, docs/leonida-cpu.md), not for the texture
# share. Dropping _EIGHT_GB_SERIES_X hands textures to 0148's 65 % of the
# live budget; the 4K booking measured that under contention across
# different scenes, not proven. The card-buffer cap is deliberately not
# pinned: it is the measured one, so the live policy sizes it.
# _SIX_CORES: 7.6 vs 6.8 fps median in the same boat scene on the 5600X;
# VICTORY_ASK_GAP_KB=1024 on top: 8.6 (2026-11-28).
# _WINDOW_SHAPE: the memory the crash report points at (4 GB of windows,
# 2.6 GB of it whole cells nobody read).
_RDNA_QUALITY_ENV = {
    **_RDNA_COMMON, **_RDNA_FAST, **_EIGHT_GB_SERIES_X, **_SIX_CORES,
    **_SMALL_CULL, **_WINDOW_SHAPE,
    "VICTORY_ASK_GAP_KB": "1024",
    # VICTORY_PC_KEYCAPS: the prompts show the keyboard's and the mouse's
    # own keys while the keyboard layer is on (docs/pc-prompts.md).
    "VICTORY_PC_KEYCAPS": "1",
    # VICTORY_RESIDENCY_PRIORITY=0: this PC's 32 GB is over the 24 GiB gate,
    # so the feature would switch itself on unproven (measured even:
    # docs/performance.md, rdna 0141). Ask for it with 1.
    "VICTORY_RESIDENCY_PRIORITY": "0",
}

# The title's own ray tracing, on: the opt-in "best lighting" preset. The
# structure builder's stages run (`VICTORY_BVH_BUILDER`) and the console's
# node test goes through AMD's hardware `IntersectBvhNode` on RDNA 2+ cards
# (`VICTORY_HW_BVH`), so the irradiance cache, the lamp shadows and the
# screen probes trace against the title's own structures instead of every
# ray missing. The builder waits for the world (`VICTORY_BVH_BUILDER_AFTER`):
# a frame with it on is seconds long, and the opening streams at that speed.
# Ambient specular is off, as in the measured arms: the flat coloured
# highlight the quality preset adds to surfaces the sun does not light is
# exactly what the traced light replaces (docs/ray-tracing.md). It is the
# quality preset with these four switches and nothing else.

_BEST_LIGHT = {
    "VICTORY_BVH_BUILDER": "1",
    "VICTORY_HW_BVH": "1",
    "VICTORY_BVH_BUILDER_AFTER": "200",
    "VICTORY_AMBIENT_SPECULAR": "0",
}

# ReVIctory 0.5.0 + luannzin/port-gellhorn's RX 7600 patch (patches/revictory).
# Its settings are Port Gellhorn's own preset file, vendored unchanged as
# patches/revictory/rx7600.txt, read here as its launcher reads it: every
# NAME=value line, with the "Threads" lines scaled to this PC's share of the
# 28 threads they were measured on (at least 2): 8 translating threads on a
# 12-thread 5600X. Owner's measurement on an RX 7600 8 GB, Series S, 1280x720
# drawn and 1920x1080 shown: 26.6-27.2 fps in the first room. Not run here.
#
# extremista13/extreme ran the same base on an RX 7600 with a 12-thread
# i5-12400F and 32 GB (~28 fps standing in the heavy city, 8 h with no driver
# reset) with fewer translating threads that split big lists, a card budget
# kept at 80 % (88 % for textures: its long sessions lost fps without), and 2 GB
# of title memory on the card: _EXTREME, the rx7600-revictory-extreme preset.
_EXTREME = {
    "VICTORY_THIN_THREADS": "6",
    "VICTORY_THIN_SPLIT": "1",
    "VICTORY_VRAM_TARGET_PERCENT": "80",
    "VICTORY_TEXTURE_ROOM_PERCENT": "88",
    "VICTORY_CARD_WINDOWS_MB": "2048",
}
_GELLHORN_FILE = REPO_ROOT / "patches" / "revictory" / "rx7600.txt"
_GELLHORN_THREADS = 28


def gellhorn_lines(text: str) -> list[tuple[str, str, str]]:
    """(name, value, the comment above it) for each NAME=value line."""

    out: list[tuple[str, str, str]] = []
    why: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#"):
            why.append(line[1:].strip())
        elif "=" in line:
            name, value = line.split("=", 1)
            out.append((name.strip(), value.strip(), " ".join(why).strip()))
            why = []
        else:
            why = []
    return out


def gellhorn_env(text: str, threads: int, console: str = "series-s") -> dict[str, str]:
    """Port Gellhorn's preset for a PC with ``threads`` hardware threads."""

    env: dict[str, str] = {}
    for name, value, why in gellhorn_lines(text):
        if why.startswith("Threads") and threads < _GELLHORN_THREADS and value.isdigit():
            # Its launcher's rule: the same share of the processor, at least 2.
            value = str(max(int(value) * threads // _GELLHORN_THREADS, 2))
        env[name] = value
    if console == "series-x":
        # Its larger picture needs the card's room (their measurement: 1.1 fps
        # with 2.5 GB of title memory on the card, 10.2-11.1 without).
        env.pop("VICTORY_CARD_WINDOWS_MB", None)
    else:
        # The Series S output the title's upscaler has tables for; another size
        # divides by zero at world load (0xC0000094 at +0x28f03e8).
        env["VICTORY_OUTPUT"] = "1920x1080"
    # Keyboard and mouse, as its launcher sets them unless switched off.
    env.update({
        "VICTORY_KBM_GTA": "1",
        "VICTORY_KBM_MOUSE": "1",
        "VICTORY_KBM_DRIVE": "1",
        "VICTORY_PROMPTS": "keyboard",
    })
    return env


def _gellhorn(console: str = "series-s", **extra: str) -> dict[str, str]:
    try:
        text = _GELLHORN_FILE.read_text(encoding="utf-8")
    except OSError:
        return dict(extra)
    return {**gellhorn_env(text, os.cpu_count() or 4, console), **extra}


PRESETS: dict[str, Preset] = {
    p.name: p
    for p in (
        Preset(
            name="rx7600-rdna",
            summary="VIctory-RDNA (RDNA3-tuned), Series S, its base+fast set, 5 GB texture cap (recommended start)",
            checkout="rdna",
            console="series-s",
            env={**_RDNA_COMMON, **_RDNA_FAST, **_EIGHT_GB_SERIES_S},
        ),
        Preset(
            name="rx7600-rdna-quality",
            summary="VIctory-RDNA, Series X at its 4K output drawn at 2/3: sharpest picture, HUD at its size",
            checkout="rdna",
            console="series-x",
            # The shared quality switches; the picture is the 4K output
            # pinned at 0.67.
            env={**_RDNA_QUALITY_ENV, **_SERIES_X_4K},
        ),
        Preset(
            name="rx7600-rdna-bestlight",
            summary="rx7600-rdna-quality with the title's own ray-traced light and shadows on (opt-in: the card pays for it)",
            checkout="rdna",
            console="series-x",
            env={**_RDNA_QUALITY_ENV, **_SERIES_X_4K, **_BEST_LIGHT},
        ),
        Preset(
            name="rx7600-rdna-retail",
            summary="VIctory-RDNA, the retail Series X picture: the title's own dynamic resolution (1080-1440 lines) and its own upscaler to 4K",
            checkout="rdna",
            console="series-x",
            # The quality preset's switches (_RDNA_QUALITY_ENV), with the
            # picture the console actually shows: no fixed 0.67 scale, the
            # title's dynamic resolution and its own upscaler to the 4K output
            # (docs/retail-preset.md).
            env={**_RDNA_QUALITY_ENV, **_SERIES_X_4K_RETAIL, **_RETAIL_PACING},
        ),
        Preset(
            name="rx7600-rdna-retail-fg",
            summary="VIctory-RDNA retail at 4K with AMD FSR 3.1 frame generation (opt-in: one generated frame for each real one, at retail's 1080-line floor)",
            checkout="rdna",
            console="series-x",
            # Retail's switches, output and pacing, at the 1080-line floor
            # retail itself shows here, with AMD's proxy swap chain inserting
            # one frame between each two (docs/retail-preset.md).
            env={**_RDNA_QUALITY_ENV, **_SERIES_X_4K_FSR, **_RETAIL_PACING, **_RETAIL_FG},
        ),
        Preset(
            name="rx7600-rdna-balanced",
            summary="VIctory-RDNA, Series X assets at 1080p drawn at 0.8 scale: near-native sharpness, less GPU",
            checkout="rdna",
            console="series-x",
            env={**_RDNA_COMMON, **_RDNA_FAST, **_SERIES_X_1080P_BALANCED, **_EIGHT_GB_SERIES_X_PINNED},
        ),
        Preset(
            name="rx7600-rdna-framegen-6core",
            summary="VIctory-RDNA quality at 4K, plus AMD FSR 3.1 frame generation (opt-in: one generated frame for each real one)",
            checkout="rdna",
            console="series-x",
            env={**_RDNA_COMMON, **_RDNA_FAST, **_SERIES_X_4K_FSR, **_EIGHT_GB_SERIES_X_PINNED, **_SIX_CORES,
                 **_SMALL_CULL, **_WINDOW_SHAPE, "VICTORY_ASK_GAP_KB": "1024",
                 "VICTORY_PC_KEYCAPS": "1", "VICTORY_RESIDENCY_PRIORITY": "0",
                 **_FRAMEGEN},
        ),
        Preset(
            name="rx7600-rdna-xlite",
            summary="VIctory-RDNA, Series X textures and effects drawn at Series S's pixel count (1080p at 0.67)",
            checkout="rdna",
            console="series-x",
            env={**_RDNA_COMMON, **_RDNA_FAST, **_SERIES_X_1080P_LITE, **_EIGHT_GB_SERIES_X_PINNED},
        ),
        Preset(
            name="rx7600-rdna-6core",
            summary="rx7600-rdna with list/compare pools sized for 6 cores / 12 threads (experiment: the CPU is the wall)",
            checkout="rdna",
            console="series-s",
            env={**_RDNA_COMMON, **_RDNA_FAST, **_SIX_CORES, **_EIGHT_GB_SERIES_S},
        ),
        Preset(
            name="rx7600-rdna-askgap",
            summary="rx7600-rdna asking the kernel about ranges up to 1 MiB apart together, not 8 (experiment: less walked, more calls)",
            checkout="rdna",
            console="series-s",
            env={**_RDNA_COMMON, **_RDNA_FAST, **_EIGHT_GB_SERIES_S, "VICTORY_ASK_GAP_KB": "1024"},
        ),
        Preset(
            name="rx7600-rdna-firstrun",
            summary="rx7600-rdna, once after a new build: builds every pipeline as the title creates it",
            checkout="rdna",
            console="series-s",
            env={**_RDNA_COMMON, **_RDNA_FAST, **_EIGHT_GB_SERIES_S, **_FIRST_RUN},
        ),
        Preset(
            name="rx7600-rdna-safe",
            summary="VIctory-RDNA, Series S, its base+safe set: try first when something breaks",
            checkout="rdna",
            console="series-s",
            env={**_RDNA_COMMON, **_RDNA_SAFE, **_EIGHT_GB_SERIES_S},
        ),
        Preset(
            name="rx7600-belobug",
            summary="Belobug runtime, Series S, the settings of Belobug's play.ps1, 5 GB texture cap",
            checkout="belobug",
            console="series-s",
            env={**_BELOBUG_COMMON, **_BELOBUG_FAST_WAYS, **_EIGHT_GB_SERIES_S},
        ),
        Preset(
            name="rx7600-belobug-quality",
            summary="Series X profile drawn at native 1080p: sharpest picture; needs the most VRAM",
            checkout="belobug",
            console="series-x",
            env={**_BELOBUG_COMMON, **_BELOBUG_FAST_WAYS, **_SERIES_X_1080P, **_EIGHT_GB_SERIES_X_PINNED},
        ),
        Preset(
            name="rx7600-belobug-6core",
            summary="rx7600-belobug with worker pools sized for 6 cores / 12 threads (experiment)",
            checkout="belobug",
            console="series-s",
            env={**_BELOBUG_COMMON, **_BELOBUG_FAST_WAYS, **_SIX_CORES, **_EIGHT_GB_SERIES_S},
        ),
        Preset(
            name="rx7600-belobug-fast",
            summary="rx7600-belobug plus the five renderer patches (VICTORY_PORT_*)",
            checkout="belobug",
            console="series-s",
            env={**_BELOBUG_COMMON, **_BELOBUG_FAST_WAYS, **_BELOBUG_PORT, **_EIGHT_GB_SERIES_S},
        ),
        Preset(
            name="rx7600-belobug-firstrun",
            summary="rx7600-belobug, once after a new build: builds every pipeline as the title creates it",
            checkout="belobug",
            console="series-s",
            env={**_BELOBUG_COMMON, **_BELOBUG_FAST_WAYS, **_EIGHT_GB_SERIES_S, **_FIRST_RUN},
        ),
        Preset(
            name="rx7600-belobug-safe",
            summary="Belobug runtime, Series S, play.ps1 -Safe: try first when something breaks",
            checkout="belobug",
            console="series-s",
            env={**_BELOBUG_COMMON, **_BELOBUG_SAFE_WAYS, **_EIGHT_GB_SERIES_S},
        ),
        Preset(
            name="rx7600-leonida",
            summary="ProjectLeonida/mandy's own D3D12 runtime: Series X at 2560x1440 with the title's dynamic resolution (1080-1440 lines), set up by its own launcher",
            checkout="leonida",
            console="series-x",
            # No switches: Leonida's launcher sets the project's own researched
            # LEONIDA_* defaults. In the head-to-head on this PC it ran 10.9-11.2
            # fps at the Chapter I boat where this project's Series X preset ran
            # 4.9-5.5 fps, but its picture is a 1440p one: 1440p output and HUD,
            # not 4K (docs/leonida-h2h.md).
            env={},
        ),
        Preset(
            name="rx7600-fork",
            summary="current fxceless/victory-fork checkout, Series X, docs/pc-test.md run 3 + AMD skips",
            checkout="fork",
            console="series-x",
            env=dict(_FORK_PC_TEST),
            amd_skips=True,
        ),
        Preset(
            name="rx7600-revictory",
            summary="ReVIctory 0.5.0 + Port Gellhorn's RX 7600 patch, Series S, FSR Quality + frame generation, 30 fps cap (owner: ~27 fps drawn, 30-40 shown)",
            checkout="revictory",
            console="series-s",
            env=_gellhorn("series-s"),
        ),
        Preset(
            name="rx7600-revictory-nofg",
            summary="rx7600-revictory without frame generation: the frame rate the runtime itself draws (for the bench)",
            checkout="revictory",
            console="series-s",
            env=_gellhorn("series-s", VICTORY_FSR_FRAMEGEN="0"),
        ),
        Preset(
            name="rx7600-revictory-extreme",
            summary="rx7600-revictory with extreme's settings from the same card and a 12-thread i5: 6 translating threads splitting big lists, card budget at 80 %, 2 GB windows (A/B arm)",
            checkout="revictory",
            console="series-s",
            env=_gellhorn("series-s", **_EXTREME),
        ),
        Preset(
            name="rx7600-revictory-x",
            summary="rx7600-revictory on Series X (1440p drawn, 4K shown): the sharper picture, owner measured 10-11 fps",
            checkout="revictory",
            console="series-x",
            env=_gellhorn("series-x", VICTORY_FSR_FRAMEGEN="0"),
        ),
    )
}


# Inherited variables a preset keeps: where files are, not how to run.
PATH_VARIABLES = frozenset({
    "VICTORY_CONFIG",
    "VICTORY_GAME_DIR",
    "VICTORY_CACHE_DIR",
    "VICTORY_DATA_DIR",
    "VICTORY_FIDELITYFX_DIR",
    "VICTORY_DXC_DIR",
    # Leonida's own places, not switches.
    "LEONIDA_GAME_DIR",
    "LEONIDA_CACHE_DIR",
    "LEONIDA_DATA_DIR",
})


# What each runtime's own -Safe leaves out (its newer, faster ways still on
# trial) and puts in instead; see play.ps1 / play-rdna.ps1.
_SAFE_DROP = {
    # Frame generation and the FidelityFX path it reads are this preset's
    # own (rx7600-rdna-framegen-6core): a crashed run is retried without them.
    "rdna": set(_RDNA_FAST) | set(_FRAMEGEN),
    "belobug": set(_BELOBUG_FAST_WAYS) | set(_BELOBUG_PORT),
}
_SAFE_ADD = {
    "rdna": _RDNA_SAFE,
    "belobug": _BELOBUG_SAFE_WAYS,
}


def safe_variant(preset: Preset) -> Preset | None:
    """The same preset (console, resolution, caps, feel) without the newer
    fast ways: what a crashed run is retried with. None if there is none."""

    if preset.checkout not in _SAFE_DROP:
        return None
    env = {k: v for k, v in preset.env.items() if k not in _SAFE_DROP[preset.checkout]}
    env.update(_SAFE_ADD[preset.checkout])
    if env == preset.env:
        return None
    return Preset(
        name=f"{preset.name}+safe",
        summary=f"{preset.name} without the newer fast ways (retry after a crash)",
        checkout=preset.checkout,
        console=preset.console,
        env=env,
        amd_skips=preset.amd_skips,
    )


def runtime_for(name: str, preferred: str = "victory") -> str:
    """Which runtime a preset launches.

    Every VIctory preset runs victory.exe (or the xcl one); mandy's own preset is
    a different runtime, with its own executable and its own launcher.
    """

    if name:
        try:
            preset = get(name)  # resolves a +safe variant as the launch does
        except RuntimeError:
            preset = None
        if preset is not None and preset.checkout == "leonida":
            return "leonida"
    return preferred or "victory"


def get(name: str) -> Preset:
    if name.endswith("+safe") and name[: -len("+safe")] in PRESETS:
        variant = safe_variant(PRESETS[name[: -len("+safe")]])
        if variant is not None:
            return variant
    try:
        return PRESETS[name]
    except KeyError:
        known = ", ".join(sorted(PRESETS))
        raise RuntimeError(f"unknown preset {name!r}; known presets: {known}") from None


def amd_skip_list() -> str:
    path = REPO_ROOT / "docs" / "amd-skips.txt"
    if not path.is_file():
        return ""
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return ",".join(line for line in lines if line and not line.startswith("#"))


def environment(preset: Preset) -> dict[str, str]:
    """The VICTORY_* variables the preset sets."""

    env = dict(preset.env)
    if preset.amd_skips:
        skips = amd_skip_list()
        if skips:
            env["VICTORY_SKIP_PIPELINES"] = skips
    return env
