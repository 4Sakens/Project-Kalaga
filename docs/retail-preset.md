# The retail Series X picture: the title's own dynamic resolution at 4K

`rx7600-rdna-retail` is the picture the console actually shows: a 3840x2160
output whose world is drawn at the title's own dynamic resolution, 1080 to
1440 lines, and brought up by the title's own upscaler. The HUD is laid out
for 4K, as retail's is. The quality preset draws the same 4K output at one
fixed scale, 0.67 (2560x1440, 3.72 Mpx); retail's range is the console's
2.07-3.72 Mpx, and under this PC's load it sits at the 1080-line floor.

The mechanism is ProjectLeonida/mandy's (GPL-3.0): its
`LEONIDA_RENDER_SCALE_MIN` and its `scripts/play-X-1080-1440p.ps1`. This
project's runtime had no equivalent — `VICTORY_RENDER_SCALE` pinned the
scale, not its floor — so rdna 0153 ports it. The preset is
`kalaga/presets.py`; the switch is `VICTORY_RENDER_SCALE_MIN`.

## What the console does, in the title's own code

The title's own upscaler on Series X has a render scale of 2/3
(`mov dword [rcx+90h], 2/3` at title+0x28f1e78, the constant 0x3f2aaaab).
That constant is not a fixed scale: it is the **lowest** scale the title's
own dynamic resolution may pick. Each frame the title picks a scale above it
by how long its frames take, and its largest render size (+0x94,
`max(2/3, scale)`) is what its render targets are made for. So on the
console the world moves between 1080 and 1440 lines inside a 4K output and
the upscaler brings each frame up to 2160 lines ([`docs/leonida-compare.md`]
row 15 has the same conclusion from mandy's side).

Two consequences that the preset depends on:

- **At a 3840x2160 output, a floor of 0.5 is 1080 lines, and the largest
  render size stays 2/3**, i.e. 1440 lines. The dynamic range is exactly the
  console's 1080-1440; the title cannot climb to a full 4K render, and the
  card is not asked to.
- **The output does not move**, so the HUD is laid out for 3840x2160 exactly
  as in `rx7600-rdna-quality`. The handoff's HUD fact (`VICTORY_OUTPUT` must
  be 4K or the HUD is twice its size) is satisfied by construction.

## mandy's lever, and what it measured

From `d3d12/crates/leonida-loader/src/hooks.rs` (read at
`github.com/ProjectLeonida/mandy`):

- `LEONIDA_RENDER_SCALE_MIN=<s>` patches the four float bytes at
  title+0x28f1e7e (the 2/3 constant) and nothing else, and says so in its
  log: *"the title's own dynamic resolution: its lowest render scale set,
  the scale above it left to the title"*.
- `LEONIDA_RENDER_SCALE` pins the scale instead: it patches the same four
  bytes and turns the neighbouring `vmulss xmm0, xmm0, [rsi+90h]` into
  `vmovss xmm0, [rsi+90h]` so the maximum equals the minimum. Their launcher
  uses one or the other, never both.
- Their launcher (`scripts/play-nvidia.ps1`) maps `-Lowest 1080` to
  `0.75` at their 2560x1440 Series X output (`1080/1440`), and
  `-More @{LEONIDA_OUTPUT='3840x2160'}` is the 4K output. So their measured
  configuration is the same 1080-1440 lines at a 1440p output; ours is those
  lines at the console's 4K output, because this project's HUD needs it.

Their measured numbers for it (RTX 4060 Ti 16 GB, Series X, their default):
16-18 fps standing at the test save, the title's choice at its 1080 floor,
the card ~92 % busy, the submit thread ~56 ms, and **13 % shorter frames**
than the same output pinned at 1440 lines (57.0 and 59.6 ms against 66.0 and
67.9). Their README is explicit that a steady 30 rendered frames a second is
not reached there either (`d3d12/README.md`, "Where it stands").

## What we ported (rdna 0153)

`crates/victory-loader/src/resolution.rs`:

- `OWN_SCALE_MIN`: the same site as `OWN_SCALE`, but only its last four
  bytes (the 2/3 constant), at title+0x28f1e7e. The bytes are compared
  before they are written, as every site in that file is: another build of
  the title is left alone and said so.
- `VICTORY_RENDER_SCALE_MIN=<s>`, 0.5 to 1.0. `VICTORY_RENDER_SCALE` still
  wins if both are set (it pins; the floor would be written under it and
  fail its own byte check).
- The log line names the place and the value:
  `resolution: the title's own upscaler's lowest scale (its dynamic
  resolution) (lowest 0.5) at title+0x28f1e7e: Done`.
- Two unit tests: the floor's bytes are `OWN_SCALE`'s own tail, and
  0.5 x 2160 = 1080 / (2/3) x 2160 = 1440. The loader's 60 tests pass.

The preset (`kalaga/presets.py`):

```python
_SERIES_X_4K_RETAIL = {
    "VICTORY_OUTPUT": "3840x2160",
    "VICTORY_RENDER_SCALE_MIN": "0.5",
}
```

with the quality preset's switch set (`_RDNA_COMMON`, `_RDNA_FAST`,
`_EIGHT_GB_SERIES_X`'s 4,608 MB texture cap, `_SIX_CORES`, `_SMALL_CULL`,
`_WINDOW_SHAPE`, `VICTORY_ASK_GAP_KB=1024`, `VICTORY_PC_KEYCAPS=1`,
`VICTORY_RESIDENCY_PRIORITY=0`). No `VICTORY_RENDER_SCALE`: that would pin
the scale and take the dynamic range away.

### Pacing

Retail is a 30 fps game; this card cannot render it at 30 fps (mandy's
README says the same of an RTX 4060 Ti at the same setting). What the preset
does about pacing is what the runtime can do:

- **Game time keeps the wall clock at any frame rate down to 10 fps**
  (`VICTORY_MAX_STEP_MS=100`, `_FEEL`): the title's own cap is 1/15 s a
  frame, and below 15 fps the world would run at half speed. At 8-10 fps
  this preset's world advances as retail's does, not slower.
- **Presents wait for the refresh** (`VICTORY_TEARING=0`, `_RDNA_BASE`): no
  tearing; the frame shown is a whole one. (`_RETAIL_PACING` in the preset;
  it is in all three measurement arms, so the A/B prices pixels, not
  presents.)
- There is no frame-rate cap in this runtime (`grep FPS_CAP` finds nothing),
  and a 30 fps cap would do nothing at this frame rate. The steady-cadence
  question is measured below as the p99 frame time and the run-to-run
  spread, not asserted.

## How it was measured

- One booking, one binary: `D:\VIctory-RDNA-retail` (branch `retail`,
  `kalaga-prs` 4c770909 + rdna 0153), diag profile, built inside the
  booking. The same build runs all three arms, so no arm carries another
  chat's code.
- Arms, interleaved Q R RS Q R RS:
  - **Q** `rx7600-rdna-quality` (4K output, fixed 0.67), the baseline;
  - **R** `rx7600-rdna-retail` (4K output, dynamic floor 0.5);
  - **RS** R plus the rtskip list: the 45 RT-only pipeline hashes it exists
    for (41 `bvh_skinning` + 4 RT light probes) plus the AMD skips the list
    already carried, 88 in all (`logs/rdna-config.rtskip.toml`).
- Each arm's config carries its whole `VICTORY_*` environment
  (`logs/gen-retail-configs.py` freezes the preset's composed environment
  into `logs/rdna-config.retail-{q,r,rs}.toml`), so the launches do not read
  the shared `kalaga/presets.py` that other chats edit in this tree.
- The scope the task asks about — **the live budget (rdna 0148)** — is in
  the build and in every arm: the play base carries it, and neither Q nor R
  pins `VICTORY_CARD_BUFFERS_MB`, so the live policy sizes the card buffers
  (512-768 MB) in both. Its effect shows in the VRAM column.
- The save: `logs/pc-data-retail`, a copy of `logs/pc-data` (the user's save
  is never written), restored from `logs/pc-data-retail-pristine` before
  every launch, so the title's autosave cannot move the scene.
- The window: `scripts/h2h.py`'s, world+60 s to world+300 s, the same
  reader every doc in this repo uses (median and p99 over the window's
  five-second reports; VRAM is the highest the card's own counter saw
  against the budget it reported).
- Captures: `VICTORY_CAPTURE` per run, world+2/6/30/80/140/260, half size.
  `scripts/retailreport.py` reads the last capture of each arm: a
  Laplacian sharpness over the middle of the frame (the world) and over the
  minimap's corner (the HUD), and the two arms' mean absolute difference
  there.
- Contention: a launch with a second `victory.exe` up is marked and fails
  the booking; a run that never reaches the world (fewer than 1000 draws a
  frame) reports `fps=none` and fails it too.

## What it measured

The booking ran 2026-12-01 22:42 to 23:38: six launches of 525 s each, all
`dirty=0` (no second `victory.exe` ever ran), all reached the world, no
device removal and no crash line in any log. Each row is one run's h2h
window (world+60 s to +300 s, 42-45 of the five-second reports):

| Arm | fps | ms/frame | p99 (spread) | on the GPU (wait) | preparing | card busy | VRAM, in use / budget |
|---|---|---|---|---|---|---|---|
| Q 4K, 0.67, first | 6.7 | 149.5 | 1,746.5 (1,706) | 12.8 | 32.0 | 89 % | 7,922 / 6,176 MB (1,753 over) |
| Q 4K, 0.67, second | 7.8 | 128.0 | 515.4 (482) | 13.4 | 27.3 | 86 % | 8,146 / 6,274 MB (1,879 over) |
| R retail, first | 9.9 | 100.7 | 294.1 (230) | 6.8 | 32.2 | 73 % | 7,165 / 6,276 MB (896 over) |
| R retail, second | 10.0 | 99.9 | 216.0 (176) | 6.4 | 30.6 | 72 % | 7,229 / 6,266 MB (960 over) |
| RS retail+rtskip, first | 10.0 | 100.3 | 808.0 (763) | 6.6 | 30.3 | 73 % | 7,022 / 6,260 MB (762 over) |
| RS retail+rtskip, second | 10.1 | 99.0 | 251.1 (211) | 6.7 | 30.4 | 71 % | 7,212 / 6,274 MB (938 over) |

The pairs, which is how this repo reads a booking (same build, same scene
drift, one launch apart):

- **Q -> R: +47.8 % and +28.2 %** (6.7 -> 9.9, 7.8 -> 10.0 fps), frame
  time -32.6 % and -22.0 %, p99 1,746.5 -> 294.1 and 515.4 -> 216.0 ms,
  the card's busy 89 -> 73 and 86 -> 72 %.
- **R -> RS: +1.0 % in both pairs**, inside the spread the same build shows
  between its own Q launches (6.7 and 7.8), with the GPU wait mixed (-2.9 %
  and +4.7 %) and **p99 worse both times** (808.0 and 251.1 against 294.1
  and 216.0 ms). The rtskip list is not a win, and it is not in the preset.
- The mean of each arm's two launches: **7.2 fps Q, 9.9 R, 10.1 RS.**

Two checks that the arms are what they say:

- **The mechanism was applied, not inferred.** Q's log has
  `the title's own upscaler's render scale (0.67) at title+0x28f1e78: Done`
  (the pin); R's and RS's have `the title's own upscaler's lowest scale
  (its dynamic resolution) (lowest 0.5) at title+0x28f1e7e: Done` and no
  pin.
- **The configs are the presets.** Recomposing `rx7600-rdna-retail` after
  the runs leaves its 50 switches identical to R's frozen environment (no
  key missing, none added, none different); Q's is
  `rx7600-rdna-quality`'s plus the one `VICTORY_TEARING=0` that all three
  arms hold, so presents are priced the same everywhere.

The title does not log the scale its dynamic resolution picks. The
independent evidence that R actually renders fewer lines is the GPU wait
halving (13.1 -> 6.6 ms) and the card's busy falling to 71-73 %: those are
about the ratio of the two pixel counts (0.5^2 against 0.67^2, 0.56), and
nothing else in the arm changed. It also submits fewer draws (3,529-3,611
against 3,818-3,858), because the title culls and picks LODs against the
render size -- its own cost, not a switch of ours.

At 72 % busy the card is no longer the wall. What sets the 100 ms frame is
the title's own loop now: 30 ms of preparing is the submit thread's share,
and no resolution setting can spend the rest.

### The picture

`scripts/retailreport.py` on the last capture of each arm (world+260, half
size 1920x1080):

| Pair | World sharpness | HUD sharpness | HUD mean abs. difference |
|---|---|---|---|
| Q1 -> R1 | 5.54 -> 5.13 (**-7.5 %**) | 4.63 -> 4.46 (-3.7 %) | 5.41 of 255 (2.1 %) |
| Q2 -> R2 | 5.42 -> 5.13 (**-5.4 %**) | 4.54 -> 4.47 (-1.5 %) | 6.68 of 255 (2.6 %) |

The HUD is laid out for the 4K output in both arms, and it measures the
same size and place: the side-by-side composites
(`logs/retail/compare-q2-r2.png`, `compare-r2-rs2.png`) show the minimap
and the prompt bar sitting identically, and the few levels of difference
are the animated water behind them and the captures' different moments.
The world is the part that moves: 5.4-7.5 % less Laplacian energy, not the
44 % the pixel count falls by -- the title's upscaler and the half-size
capture keep most of it.

That is the console's picture, not a degraded one: 4K output, the title's
own dynamic resolution above its own floor, its own upscaler. The cost of
the preset is that on this PC the title sits at the floor most of the time,
so the world is 1,080 lines where the quality preset fixes 1,440.

### Memory

The live budget (rdna 0148) is in both arms and neither pins
`VICTORY_CARD_BUFFERS_MB`. R is **half the overrun of Q**: 896-960 MB over
the card's own 6.2 GB budget against 1,753-1,879 MB (means 928 against
1,816). Still over, so the 8 GB question is not closed -- that is the
texture cap's and the pool's work, not this preset's -- but the arm that
renders fewer lines also holds less of the card.

## Verdict

**Retail is clearly the faster arm and the one to play.** Mean 9.9 fps
against 7.2 (+37 %), and the pairs +28 % and +48 %; the tail is a different
shape: p99 216-294 ms against 515-1,746, a 2-6x shorter worst report. The
card's mean busy falls 87.5 -> 72.5 %: with the console's pixel count the
4K output stops being the wall.

The price is the console's own dynamic resolution: 5.4-7.5 % less world
sharpness at the captured frames, the HUD untouched. `rx7600-rdna-quality`
is the sharper-than-console arm (1,440 lines fixed) and remains the one to
look at for stills.

**Recommendation: make `rx7600-rdna-retail` the user's shortcut preset.**
It is the console's picture and 1.3-1.5x the frames, with a much shorter
tail and the card half as far over its budget. The user's
`logs/rdna-config.toml` is theirs (rule 8: never edit it), so this document
recommends and does not switch it; the preset is one line where the config
names its preset (`preset = 'rx7600-rdna-retail'`) or `python -m kalaga
launch --preset rx7600-rdna-retail`, and the exact 50 switches the play
config would carry are `logs/rdna-config.retail-r.toml`'s `[launch.extra_env]`
minus its keys, save and capture lines. Quality stays one line away for
stills. If the user would rather keep the fixed 1,440-line world and accept
7 fps, quality is the answer instead -- but on this PC the 5-7 % of
sharpness buys 28-48 % of frame rate, which is the better trade.
