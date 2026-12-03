# The retail Series X picture: the title's own dynamic resolution at 4K

`rx7600-rdna-retail` is the picture the console actually shows: a 3840x2160
output whose world is drawn at the title's own dynamic resolution, 1080 to
1440 lines, and brought up by the title's own upscaler. The HUD is laid out
for 4K, as retail's is. The quality preset draws the same 4K output at one
fixed scale, 0.67 (about 2573x1447, 3.72 Mpx); retail's range is the
console's 2.07-3.69 Mpx, and under this PC's load it sits at the 1080-line
floor.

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
`max(2/3, scale)`, mandy's disassembly reading and ours; the runs below sit
at the floor and so do not test the ceiling) is what its render targets are
made for. So on the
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
  wins if both are set: it pins, and `apply_asked` then does not write the
  floor at all.
- The log line names the place and the value:
  `resolution: the title's own upscaler's lowest scale (its dynamic
  resolution) (lowest 0.5) at title+0x28f1e7e: Done`.
- One unit test holds both facts: the floor's bytes are `OWN_SCALE`'s own
  tail, and 0.5 x 2160 = 1080 / (2/3) x 2160 = 1440. The loader's 60 tests
  pass.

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
- **Presents wait for the refresh** (`VICTORY_TEARING=0`, `_RETAIL_PACING`):
  no tearing; the frame shown is a whole one. It is in all three measurement
  arms, so the A/B prices pixels, not presents.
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
  (512-768 MB) in both. Its effect shows in the VRAM column. That is what
  "test the live budget in it" is here: no arm turns the live policy off,
  so the A/B prices the two pictures on the policy the play build carries;
  a 0148 on/off arm is a different question (`docs/performance.md`).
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
window (world+60 s to +300 s, 42-45 of the five-second reports). The six
logs are `logs/victory-20261201-{224519,225414,230312,231210,232107,233004}.log`,
and `python scripts/h2h.py read --window-after 60 --window 240 <log>` prints
any row again:

| Arm | fps | ms/frame | p99 (spread) | on the GPU (wait) | preparing | card busy | VRAM, in use / budget |
|---|---|---|---|---|---|---|---|
| Q 4K, 0.67, first | 6.7 | 149.5 | 1,746.5 (1,706) | 12.8 | 32.0 | 89 % | 7,922 / 6,176 MB (1,753 over) |
| Q 4K, 0.67, second | 7.8 | 128.0 | 515.4 (482) | 13.4 | 27.3 | 86 % | 8,146 / 6,274 MB (1,879 over) |
| R retail, first | 9.9 | 100.7 | 294.1 (230) | 6.8 | 32.2 | 73 % | 7,165 / 6,276 MB (896 over) |
| R retail, second | 10.0 | 99.9 | 216.0 (176) | 6.4 | 30.6 | 72 % | 7,229 / 6,266 MB (960 over) |
| RS retail+rtskip, first | 10.0 | 100.3 | 808.0 (763) | 6.6 | 30.3 | 73 % | 7,022 / 6,260 MB (762 over) |
| RS retail+rtskip, second | 10.1 | 99.0 | 251.1 (211) | 6.7 | 30.4 | 71 % | 7,212 / 6,274 MB (938 over) |

"Over" is the highest over-budget sample that run's card counter reported,
against the budget it reported; the used and budget in the column are
maxima from other samples, so used minus budget is a few megabytes off the
overrun (7,922 - 6,176 = 1,746 against the 1,753 shown).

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
independent evidence that R renders fewer lines is the submit thread's wait
for the card halving (13.1 -> 6.6 ms, a 0.50 ratio against the two pixel
counts' 0.56) and the card's busy falling 87.5 -> 72.5 %. The wait moves
with the pixels; the busy does not, because the card stops being saturated.

At 72 % busy about 72 ms of the 100 ms frame is still card work, but there
is headroom now. A higher floor would spend some of it and buy sharpness --
that is the dynamic range the preset leaves the title -- and at this PC's
frame times the title sits at the floor.

R also submits fewer draws (3,529-3,611 against 3,818-3,858). The arms are
separate launches, so that is an observation, not a measured consequence of
the scale; the title may cull and pick LODs against the render size.

### The picture

`scripts/retailreport.py` on the last capture of each arm (world+260, half
size 1920x1080):

| Pair | World sharpness | HUD sharpness | HUD mean abs. difference |
|---|---|---|---|
| Q1 -> R1 | 5.54 -> 5.13 (**-7.5 %**) | 4.63 -> 4.46 (-3.7 %) | 5.41 of 255 (2.1 %) |
| Q2 -> R2 | 5.42 -> 5.13 (**-5.4 %**) | 4.54 -> 4.47 (-1.5 %) | 6.68 of 255 (2.6 %) |

The HUD is laid out for the 4K output in both arms, and it measures the
same size and place. Its box (the bottom-left quarter from 70 % down) is
mostly water with the minimap in it, so the sharpness and difference
numbers are a consistency check rather than a HUD-only measure; the
side-by-side composites (`logs/retail/compare-q2-r2.png`,
`compare-r2-rs2.png`) show the minimap and the prompt bar sitting
identically, and the few levels of difference are the animated water behind
them and the captures' different moments.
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
recommends and does not switch it. Three things have to be true first, and
none of them is a preset line:

1. **The play binary must carry 0153.** `D:/VIctory-RDNA` at `4c770909` does
   not (`VICTORY_RENDER_SCALE_MIN` is in neither its source nor its
   binary); the measured 9.9 fps is `D:/VIctory-RDNA-retail`. The patch
   applies cleanly to the play tree: apply it there,
   `python -m kalaga build --config logs\rdna-config.toml`, and check the
   launch log for `lowest 0.5` (the line is `... its dynamic resolution)
   (lowest 0.5) at title+0x28f1e7e: Done`). Without that the
   switch is ignored and the title stays at its default 2/3 -- quality's
   picture at quality's speed.
2. **The shortcut's `--preset` must change.** `logs/play-rdna.cmd` passes
   `--preset rx7600-rdna-quality`; it becomes `rx7600-rdna-retail`. The CLI
   flag wins over the config, and `logs/rdna-config.toml` has no preset of
   its own. A bare `python -m kalaga launch --preset rx7600-rdna-retail` is
   not the same thing: without `--config logs\rdna-config.toml` it reads the
   repo's `kalaga.toml` and launches the old `D:\VIctory` fork.
3. **The play config's overrides stay.** Its `[launch.extra_env]` sets seven
   keys over the preset. Four match the measured arm by value (the pool
   threads, the ask gap, the key map); two are paths the arm also sets, to
   its own save and glyphs; the seventh is visual:
   `VICTORY_AMBIENT_SPECULAR=0` where the measured arm ran the preset's 1
   (no colored specular in shadowed surfaces). Either clear that line for
   the measured picture or accept the difference.

The 9.9 fps is the diag build the booking had to use (it carries the
scripted keys and the captures); a release build at this preset is not
measured, and the shortcut runs release. Then
`python -m kalaga prepare --preset rx7600-rdna-retail --config
logs\rdna-config.toml` once, so the launch stops saying it was not prepared
with this preset (0153 changes no shaders).

Quality stays one line away for stills. If the user would rather keep the
fixed 1,440-line world and accept 7 fps, quality is the answer instead --
but on this PC the 5-7 % of sharpness buys 28-48 % of frame rate, which is
the better trade.

## Frame generation on the retail picture: `rx7600-rdna-retail-fg`

`rx7600-rdna-retail-fg` is `rx7600-rdna-retail` plus AMD's FSR 3.1 frame
generation: the same switches, the same 3840x2160 output, the same pacing,
and AMD's proxy swap chain in the presenter inserting one generated frame
between each two the title makes. It is opt-in, and it needs the runtime
patches 0144 and 0173 ([performance.md](performance.md#frame-generation-fsr-31s-second-frame-from-the-titles-own-upscale-rdna-0144-2026-11-30)).

One thing cannot be the same. Retail's picture is the title's *own* dynamic
resolution; frame generation reads the title's *PC FidelityFX* upscale
(`VICTORY_FSR_4K`), and that path takes the preset's fixed render scale (the
FSR dispatch asked 2560x1440 at `quality` and 1920x1080 at `performance` in
the runs; the title's dynamic path is not involved at all). The preset draws
**1920x1080** through FSR 3.1.6 `performance` to the 4K output: 2.07 Mpx, the
count retail itself draws here, because its dynamic resolution sits on its
1080-line floor under this card's load (5.4-7.5 % less sharp at the captured
frames than quality's fixed 1,440 lines). The HUD is where this arm is honest about a limit:
the title draws its UI into the frame as it always has, so a generated frame
carries the UI interpolated with the rest of the picture, and text and the
minimap can smear on fast motion. The runtime can copy the UI layer out and
have the proxy composite it over every shown frame, un-interpolated, but that
path stops the title at the world's first generated frames on this card
(`VICTORY_FRAMEGEN_UI=1`; the arms are in
[performance.md](performance.md#the-abort-found-2026-12-03-the-ui-layers-path-at-the-worlds-first-generated-frame)).
Until that is understood the preset runs without it.

### Measured (2026-12-03)

One booking, eight launches, four each, interleaved `R F R F R F R F`: one
build (`D:/VIctory-RDNA-fgfix`, diag, with 0144, 0153, 0156 and 0173), the
retail booking's save restored before every launch (`logs/pc-data-retail-
pristine`), the same scripted keys, a 12-minute timeout each so every launch
had its full ten minutes of world, and captures at world+6/30/80/140/260 frames in
both arms. The configs are `logs/rdna-config.fg-{r,f}.toml` (environment
frozen by `logs/gen-fg-configs.py`), the runner `logs/fg-booking.sh`, the
reader `scripts/framegenreport.py` over each launch's log.

| | `rx7600-rdna-retail` (R) | `rx7600-rdna-retail-fg` (F) |
|---|---|---|
| draws a frame | 1920x1080 dynamic (at its 1080 floor) | 1920x1080, FSR 3.1.6 to 4K |
| native fps (median) | 8.9 | 7.9 |
| frame time p50 / p99 | 96 / 432 ms | 110 / 347 ms |
| displayed fps (proxy count) | the frame meter | 15.8 |
| frames generated | - | 4,590 a launch, on the presents the title upscaled (6,600 presents in all, the cutscene's among them) |
| aborts, device removals | 0 of 4 | 0 of 4 |
| launches | 4 | 4 |

Retail draws 8.9 fps and shows 8.9. Generation draws 7.9 and shows 15.8: 76 % more frames on the screen, with the worst frames better than retail's (347 ms p99 against 432 ms) because the proxy paces the two it shows between each pair the title draws. Generation ran on every present the title upscaled -- `generated_for` and `without_upscale` add to the presents since the last report (300 in the 300-present windows), and the windows the cutscene leaves without an upscale are exactly the `without_upscale` ones -- nothing aborted and no device was removed; the arm's cost is the title's own frame time, 15 ms a frame.

The exported series, which is what a checkout gets, was checked the same way: 150
patches with 0173 on top, built with the same `diag` profile, the same F switches
and 300 s (`logs/measure-fgseries6b.log`). The world's first generated frame is
by present 1,800, `generated_for=300` in each of its three steady 300-present
windows (1,373 frames counted up to present 3,900; the windows the title's
cutscene leaves without an upscale are counted as `without_upscale`), no abort
and no device removed.

### What it looks like

On the three captured pairs where both arms caught the world (the world's +260th frame): the world measures sharper through FSR, Laplacian 8.44 against retail's 5.11 (+65 %; retail's dynamic resolution and TAA are the softer picture); the HUD's own sharpness is 5.53 against 4.43, and the two HUD crops differ by 16.4 of 255 on average. Retail's fourth capture is the title's own `failed` banner over a red-tinted scene, not a world frame, so that pair is left out; the launch stays in the fps arms, where it can only narrow generation's lead:
its 9.3 fps is the arm's fastest.

### Latency

Frame generation trades latency for frames: the generated frame is shown
between this frame and the next, so what the screen shows is one generated
interval old -- half a title frame -- more than the plain path, plus the
proxy's own wait in `Present`. Measured: half a native frame by construction, 55 ms at F's 110 ms p50, and the proxy's own call time, 0.26 ms mean (worst 66.21 ms over the four launches). The title's own
input-to-present time is unchanged; what grows is the delay between a frame
being finished and being shown.

### What it costs

The generator adds its own dispatches to the card: about 0.7 GB more of the card at the same scene (7,720 MB in use against retail's 6,980 MB, the budget already over in both) and 15 ms of the title's frame time (7.9 fps against 8.9). The card's
budget was already over at 4K (`VICTORY_CARD_BUFFERS_MB`), and this arm draws
the same 2.07 Mpx as retail, so the extra is the optical-flow and generation
passes at 4K output. `+safe` drops `VICTORY_FRAMEGEN` and `VICTORY_FSR_4K`
for a retry after a crash.
