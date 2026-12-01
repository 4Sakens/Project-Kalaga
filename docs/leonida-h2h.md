# Leonida against VIctory-RDNA on this PC

ProjectLeonida/mandy's own D3D12 runtime (`leonida.exe`) run beside the runtime this project plays
(`victory.exe`, patched in `D:\VIctory-RDNA`), on the same save, at the Chapter I boat, at each
project's own settings and at pixel-matched ones. Two game-slot bookings, interleaved launches,
every number read the same way from each runtime's own log.

## The short of it

- **At equal output *and* equal pixels, ours is the faster runtime, every time.** 2560x1440 in and
  out: **5.8 and 6.6 fps** (169 and 151 ms a frame) against Leonida's **1.2 and 2.1 fps** (803 and
  487 ms). 4K output at 2/3, 2573x1447: **4.9 and 5.5 fps** (204 and 183 ms) against **1.4 and
  2.2 fps** (690 and 445 ms). Both runtimes sit 1.4-1.9 GB over the 8 GB card's budget in those
  runs; ours answers by staying CPU-paced (100-116 ms of preparing, the card 54-75 % busy),
  Leonida by waiting for the card (358-684 ms of card wait, 97-98 % busy).
- **Leonida's one playable configuration is its dynamic one**: Series X at a 2560x1440 output whose
  render falls to 1080p lines when a frame runs long, 2.07 Mpx. It runs **10.9 and 11.2 fps** there
  (89-91 ms), reproducibly, at 785-918 MB over budget — but that is a visibly softer 1440p picture,
  and it freezes for 3.8-3.9 s inside a four-minute window (our p99 is 1.7 s).
- **Its CPU side is the cheaper one**, which is the interesting part: 39-70 ms of preparing a frame
  against our 100-116 ms. At equal pixels that does not save it — the card does — but it is the
  number to learn from (below).
- **The picture is not one-sided.** At the boat Leonida draws the water's surface, the wake and the
  phone's map; ours draws flat water and an empty phone card. In the intro's beach montage ours
  white-washes the frame for stretches of 4-24 s inside the measured window, in every run (Leonida
  draws that shot).
  The marsh's black wedge appears in both runtimes' captures of that stretch, so it is not counted
  against either.
- **So: not a switch.** `rx7600-rdna-quality` stays the default — it is 2.5 to 4.8 times faster in
  every like-for-like pair. Leonida goes in beside it as `rx7600-leonida`, which runs its one
  playable configuration (dynamic 1080-1440p, ~11 fps), for whoever wants that picture. Its cheap
  frame preparation and its live-budget memory policy are what to port here.

## The two builds

| | VIctory-RDNA (ours) | Leonida (mandy) |
|---|---|---|
| Source | `D:\VIctory-RDNA` at `f87c33f` (pinned base `c0d38c34` + `patches/rdna` 0001-0130) | `github.com/ProjectLeonida/mandy` at `cd9fe51` (2026-11-30), GPL-3.0, `d3d12/` |
| Built with | Rust 1.98.1 **GNU** + mingw-w64 (`D:\projectz-deps`), `profile = diag` | Rust 1.98.1 **GNU** + mingw-w64, `build --profile diag -p leonida --features diagnostics,mimalloc` |
| Build here | in the image (2026-11-29 17:47) | **2 min 56 s**, 126,855,884 bytes, `sha256 571bb47a…` unchanged before and after the runs |
| Binary used | `D:\VIctory-RDNA\target\x86_64-pc-windows-gnu\diag\victory.exe` | `D:\Leonida\d3d12\target\x86_64-pc-windows-gnu\diag\leonida.exe` |
| Launched by | `python -m kalaga launch --preset rx7600-rdna-quality --config <copy>` | its own `scripts/play-d3d12.ps1` (`-SeriesX -NoDlss -NoPrecompile`) |
| Saves | `logs\pc-data-leonida-h2h`, a copy (`logs\pc-data` was never written) | `D:\Leonida-data\data`, a copy of the same save |
| Shaders | translated by earlier sessions into the shared cache | `leonida shaders <dump>\shaders.rpf` once, **3 min 13 s** into `D:\Leonida-data\cache-2` |

Both are the **diag** build: in both trees the scripted Enter presses that pass the account picker
and the runtime's own frame captures live behind `diagnostics`.

mandy's README asks for **Visual Studio 2022 Build Tools**; this PC has none. The GNU toolchain
built it without a single change, in three minutes — that is the only way it can run here at all,
and it is worth knowing for anyone else on a mingw-only machine.

## The settings compared

| | ours, `rx7600-rdna-quality` | ours, 1440p arm (`v1440`) | Leonida, default (`ld`) | Leonida, matched (`lm`) | Leonida, 1440p arm (`l1440`) |
|---|---|---|---|---|---|
| Console profile | Series X | Series X | Series X | Series X | Series X |
| Output | **3840x2160** | **2560x1440** | 2560x1440 | **3840x2160** | 2560x1440 |
| World drawn at | **2573x1447** (`VICTORY_RENDER_SCALE=0.67`) | **2560x1440** (`VICTORY_RENDER_SCALE=1.0`) | 1920x1080 to 2560x1440, the title's own dynamic resolution (`-Lowest 1080`) | **2573x1447** (`LEONIDA_RENDER_SCALE=0.667`) | **2560x1440** (`-Resolution 1440`) |
| Pixels a frame | 3.72 Mpx | 3.69 Mpx | 2.07-3.69 Mpx, picked by frame time | 3.72 Mpx | 3.69 Mpx |
| HUD laid out for | 4K | 1440p | 1440p | 4K | 1440p |
| Switches | the preset's `VICTORY_*` set (quality text, 4K HUD, PC key caps, small-object cull, indirect merging, 6-core pools) | the same, at 1440p out and native 1440p | its launcher's `LEONIDA_*` set | the same | the same, with `-Resolution 1440` |

The honest pairs are `v1440` against `l1440` (both 2560x1440, out and drawn, same HUD size) and
`rx7600-rdna-quality` against `lm` (both 3840x2160 out and 2573x1447 drawn). `ld` is what
Leonida's launcher gives Series X by itself — its project's recommended setting — and it is the
only one of its configurations that is playable, because its dynamic resolution is free to drop
the world to 1920x1080 for a slow frame.

## How it was measured

- **Two bookings, both never overlapping another chat's game**, and both runners are in the repo:
  `python scripts/gameslot.py run --name leonida-h2h --minutes 70 -- bash scripts/measure-leonida.sh`
  (19:53-20:49: the build, the shader translation, both warm-ups, six measured launches) and
  `--name leonida-h2h-1440 --minutes 30 -- bash scripts/measure-leonida-1440.sh`
  (21:53-22:19: four measured launches at 1440p). Each generates its configs from
  `scripts/rdna-config.h2h.template.toml`.
- **Warm-ups, not measured**: Leonida default for 300 s of world (its first session makes the
  pipelines; that run read 0.4 fps while 1,014 pipelines were being made, then 11 fps) and ours
  for 180 s. This is the one place the two sides are not symmetric: Leonida paid for its pipeline
  book inside a warm-up, ours had been warmed by earlier sessions.
- **Ten measured launches, interleaved** so a drift in the scene or in the machine hits both
  sides: `ld · lm · v · lm · ld · v` (20:10-20:49) and `v1440 · l1440 · l1440 · v1440` (21:53-22:19).
- **A fixed window after the world**: each launch is ended 300 s after the first report with 1000
  or more draws a frame (menus and loading screens draw 3-13); numbers are read from **+60 s to
  +300 s of world**, 40-43 reports of ~5 s each, about ten turns of the idle camera.
- **One reader for both**: the two runtimes are the same code family and write the same lines
  (`<fps> fps, <ms> ms/frame (<ms> preparing …; <ms> on the GPU; …)`, `the card about <n>% busy`,
  `the card's own: budget <n> MB, in use <n> MB`). `scripts/h2h.py` strips the colour codes and
  takes the median and the 99th percentile over the window; `tests/test_h2h.py` covers the reader.
  `p99` here is **the worst 1 % of the window's five-second reports**, not one frame in a hundred —
  a per-frame distribution is not what these logs carry. `card wait` is the line's `on the GPU`,
  the submit thread's wait for the card, 0 when the card has already finished.
- **Same save every launch**: the save copy is restored from a pristine copy before each start.
- **Captures at the same moments**: each runtime's own capture (the same code in both trees)
  writes the presented frame at half size at the world's frame +2, +6, +30, +80, and at +140 and
  +260, plus every power-of-two frame. `logs/h2h/caps-*/`.
- **Brightness over a run**: `python scripts/h2h_brightness.py [run]` reads **every** capture a run
  wrote inside that same window (+60 to +300 s) at full resolution and prints the runs of frames
  whose mean is above 0.80 (white-out) or below 0.04 (black): first and last capture, how many
  there are, the span they cover and the brightest of them. It runs on either runtime's log:
  `python scripts/h2h_brightness.py vp-quality-1`.
- **Not measured**: input latency, sound, story progress, sessions longer than the window, and any
  second card (there is only the RX 7600).

## Measured

This is `python scripts/h2h.py table`'s output over `logs/h2h-results/*.json`, medians over the
window; "busy" is the card, "preparing" and "card wait" the submit thread's own work and its wait
for the card; VRAM is the highest the card's own counter saw against the budget it reported.

| run | config | fps | ms/frame | p99 of the reports | draws | card busy | preparing | card wait | VRAM in use / budget | reports | device removed |
|---|---|---|---|---|---|---|---|---|---|---|---|
| lp-def-1 | Leonida, default (1440p out, dynamic) | 11.2 | 89.1 | 3928.6 | 3625 | 79 % | 39.4 ms | 7.0 ms | 7072 / 6393 MB (**785 MB over**) | 43 | no |
| lp-match-1 | Leonida, matched (4K out at 0.667) | 1.4 | 690.3 | 1839.8 | 2871 | 98 % | 65.4 ms | 585.7 ms | 7884 / 6274 MB (**1612 MB over**) | 41 | no |
| vp-quality-1 | VIctory-RDNA, rx7600-rdna-quality (4K at 0.67) | 4.9 | 203.8 | 1755.6 | 3422 | 73 % | 115.5 ms | 7.9 ms | 8036 / 6115 MB (**1909 MB over**) | 42 | no |
| lp-match-2 | Leonida, matched (4K out at 0.667) | 2.2 | 444.6 | 1423.3 | 2603 | 98 % | 55.9 ms | 364.5 ms | 7922 / 6368 MB (**1664 MB over**) | 43 | no |
| lp-def-2 | Leonida, default (1440p out, dynamic) | 10.9 | 91.4 | 3794.1 | 3839 | 78 % | 40.5 ms | 6.2 ms | 7186 / 6408 MB (**918 MB over**) | 43 | no |
| vp-quality-2 | VIctory-RDNA, rx7600-rdna-quality (4K at 0.67) | 5.5 | 182.7 | 1661.5 | 3607 | 75 % | 111.8 ms | 7.4 ms | 7697 / 6263 MB (**1577 MB over**) | 43 | no |
| l1440-1 | Leonida, 1440p in and out | 1.2 | 803.1 | 2178.8 | 3754 | 97 % | 69.6 ms | 684.1 ms | 7629 / 6389 MB (**1408 MB over**) | 40 | no |
| l1440-2 | Leonida, 1440p in and out | 2.1 | 487.0 | 1473.3 | 2632 | 98 % | 57.5 ms | 358.5 ms | 7627 / 6384 MB (**1369 MB over**) | 41 | no |
| v1440-1 | VIctory-RDNA, 1440p in and out | 5.8 | 169.1 | 1251.5 | 3421 | 54 % | 105.1 ms | 5.5 ms | 7782 / 6323 MB (**1604 MB over**) | 42 | no |
| v1440-2 | VIctory-RDNA, 1440p in and out | 6.6 | 150.6 | 606.7 | 3693 | 59 % | 100.5 ms | 2.7 ms | 7532 / 6308 MB (**1367 MB over**) | 43 | no |

What the table says:

1. **Every like-for-like pair goes to ours, by 2.5 to 4.8 times.** 1440p both sides: 5.8/6.6
   against 1.2/2.1 (pair medians 6.2 against 1.7). 4K at 2/3 both sides: 4.9/5.5 against 1.4/2.2
   (5.2 against 1.8). The draw counts are close within each pair (3,421-3,693 against 2,632-3,754),
   and the two runtimes' VRAM overruns are the same size, so this is not one side carrying a
   heavier scene.
2. **The two runtimes spend their frame in different places.** Ours: 100-116 ms of *preparing* on
   the submit thread, then 2.7-7.9 ms of card wait — the CPU is the wall (the card idles at 54-75 %
   between submissions). Leonida: 39-70 ms of preparing, then 358-684 ms of card wait at 97-98 %
   busy. Both are 1.4-1.9 GB over budget; ours keeps its frame short by shedding texture detail
   (pictures), Leonida keeps the detail and waits for the card.
3. **Leonida's 11 fps is bought with pixels, not with a trick.** At 2.07 Mpx (its dynamic
   resolution at the floor) it is CPU-cheap and card-light: 6-7 ms of card wait, 78-79 % busy,
   785-918 MB over. Give it 3.69 Mpx and the same card disappears under it: 358-684 ms of card
   wait, 97-98 % busy, 1.2-1.7 GB over — 1.2-2.2 fps, whether the output is 1440p or 4K.
4. **Its hitches are the worst number in the table**: p99 3.8-3.9 s at its playable setting, i.e.
   one freeze of nearly four seconds inside a four-minute window, against our 1.7 s.
5. **No crash line and no device removal in any of the ten runs** (`crash_lines` empty,
   `device_removed: false`), and the diag binary's sha256 was the same before and after the booking.
   Every run's `exit` is 1 because the runner ends each launch itself 300 s after the world
   (`end: stopped 300 s after the world`), not because the title aborted.

## The pictures

Half-size frames, both runtimes' own capture, saved under `logs/h2h/caps-*/` (git-ignored: nothing
from the game goes into the repository). The runs pass the intro at very different speeds (1.2 to
11 fps), but the world anchor lines two of the pairs up exactly: the boat pair is 2 s apart
(world+260 s against +258 s), and the marsh shot is **the same second** on both sides (world+131 s
in each). The picks are copied to `logs/h2h/picks/final/`, also git-ignored — they render on this
PC, not in the repository's web view.

**The boat, gameplay, both at 3840x2160 output.** Ours at world+260 s, Leonida matched at +258 s:

![Ours at the boat](../logs/h2h/picks/final/boat-ours.jpg)
![Leonida at the boat](../logs/h2h/picks/final/boat-leonida-match.jpg)

- **Water**: Leonida draws the surface — ripples, the sun's glitter broken up by them, the wake
  behind the boat. Ours is a flat, milky sheet with a few glints. Both runs of ours show it, both
  runs of Leonida do not.
- **The phone**: ours shows an empty teal card with a key cap; Leonida shows the map with its red
  marker. Same widget, same corner, same size.
- **Prompts**: ours draws PC key caps (`VICTORY_PC_KEYCAPS`, in the preset), Leonida the pad's own
  glyphs (`-PcGlyphs` is off in these runs). Its "Follow the plane" line sits at the same place and
  size as ours.
- **HUD size**: identical at 4K, as it should be — both lay the HUD out for a 3840x2160 output.

**The intro's marsh shot, the same second both sides.** Ours at world+131 s of run 1, Leonida
matched at +131 s of run 2:

![Ours on the marsh](../logs/h2h/picks/final/whiteout-ours.jpg)
![Leonida matched on the marsh](../logs/h2h/picks/final/beach-leonida-4k.jpg)

- **Ours is white-washed here, and it is not one frame.** Inside the window, eight captures
  spanning **24 s in run 1** (world+120 to +144 s) come out above 0.80 mean brightness, three
  spanning **4 s in run 2** (+132 to +136), and in the 1440p pair five spanning **12 s** (+119 to
  +131) and seven spanning **12 s** (+129 to +140) — four runs out of four, at the same story beats;
  those frames are a white field with ghosted figures. At the same second Leonida draws the shot
  (second picture): the bridge on the horizon, the water, the lily pads, the man's shirt, all
  readable. `python scripts/h2h_brightness.py` is the measurement, on every capture in the window:
  Leonida has at most **one** frame above 0.80 in a run (0.83 at +124 s, 0.84 at +121, 0.83 at
  +127), and its default runs stay at or below 0.62 throughout.
- **The marsh's black wedge is in both arms.** Leonida's 1440p default at its +120 s shows a black
  slab where the near water should be (`beach-leonida.jpg`), and ours has one too at +160 s
  (`beach-ours.jpg`). So it is not evidence against either runtime's tree: it is the game's own
  missing water/ground geometry at this save, the fault our 0142 (a mesh dispatch record's first
  count alone) was written for. Both trees claim that fix; both arms show the wedge somewhere.

**Cinematics and faces.** Both are good: skin, hair and the orange window light read correctly in
both, and at 4K both are equally sharp. At its 1440p output Leonida is visibly softer (it is a
1440p picture, and its dynamic resolution may draw fewer lines than that), which is the honest
price of its frame rate.

## What each runtime does better

### Leonida

- **The cheapest frame preparation here**: 39-70 ms against our 100-116 ms, measured at the same
  shot with the same reader. At equal pixels the card hides it; at its dynamic 1080p it is why it
  reaches 11 fps. This is the part worth understanding and porting.
- **A memory policy written for small cards**: it reads the live budget, splits it on purpose (a
  share for textures, a reserve for render targets, a cap for host copies on the card) and says so
  in one line. It is 785-918 MB over at 2.07 Mpx and 1.2-1.7 GB over at 3.7 — but it never drops
  the picture's detail to stay inside; it lets the frame stretch instead.
- **The picture at the boat**: water surface, wake, phone map — the things our preset drops.
- **Its own in-game settings menu (F1) and numbers panel (F3)**, live, and `LEONIDA_AB`: a switch
  turned off and on by turns *inside one run*, which is how it avoids the run-to-run spread this
  project fights with.
- **Frame generation for cards without DLSS** (AMD's FidelityFX interpolation swap chain, off by
  default) and a much smaller picture-fix list written as a table in `d3d12/README.md` — one row
  per fault, the switch that owns it and the commit it came from.
- **It is where our prompt movie came from**: a different glyph movie per input device while
  playing (`tools/live_prompt_glyphs.py`), plus key caps for prompts it cannot rename.

### VIctory-RDNA (ours)

- **It wins every like-for-like pair on this card** (2.5-4.8x), and it stays playable 1.4-1.9 GB
  over the 8 GB budget by shedding texture detail instead of stalling on the card.
- **Its hitches are less than half as long** (p99 1.7 s against 3.8-3.9 s) and it never went over
  2 s.
- **A preset tuned for this card and this CPU**, with numbers behind each switch
  (`docs/performance.md`): 6-core pools, `VICTORY_ASK_GAP_KB`, the small-object cull, the single
  clamp per run of indirect records, PC key caps — and a picture-fix list that is broader than
  Leonida's on the shader side (ambient stand-ins, NaN scrubbing, BC7/dictionary decoding, the
  paired-wave form, decal-heap relocations).
- **A repeatable benchmark** (`scripts/bench.py`, patch 0140): a window counted in frames with the
  input replayed by frame.
- **What it does worse here**: the boat's water detail and the phone's map (above), and the
  4-24 s white-washed stretch of the intro's marsh shot in all four of its runs. Its 4K picture
  is the price it pays for staying inside the frame rate.

## What Leonida lacks of this project's AMD work

Read from `D:\Leonida\d3d12` at `cd9fe51` — each row says what was checked. "Present" means the
tree has the fix, not that it was measured here.

| Our patch | What it fixes | In Leonida | Checked |
|---|---|---|---|
| 0001 Belobug #363 | `ds_bpermute_b32` across a wave's two 32-lane halves | **Present** | `emit/lower.rs:7113-7120`, `emit/paired.rs:531` ("GFX10 bpermute addresses only the destination lane's own half") |
| 0123 | `s_min`/`s_max` set SCC to their comparison, not to "result is zero" | **Present** | `emit/lower.rs:8195-8204` (`scalar_minmax_scc`) |
| 0138 | Pixel wave operations over helper lanes | **Present** | `emit/lower.rs:6886-6953` (`helpers_read`, the whole-quad mode) |
| **0142** | A mesh dispatch record runs its **first count alone** (X, Y=Z=1): the near ground and sand at the water's edge were missing | **Present** | `leonida-gpu/src/indirect.rs:145`, test at `:2610` — and yet the marsh wedge above shows in its captures too (and in ours, which carry this patch), in a frame each |
| **0145** | Every prompt answered with this PC's keys by replacing the glyph movie | **Present** (it is Leonida's method; ours was ported from it) | `tools/prompt_glyph_movies.py`, `tools/live_prompt_glyphs.py` |
| 0128 / 0130 | Key caps drawn over the pad's prompts, the mouse's shapes | **Present**, its own form | `-PcGlyphs`, `d3d12/README.md` |
| **0125** | `v_mad_u64_u32`'s carry computed on the dwords, because AMD's D3D12 compiler answers one 64-bit compare wrong when the addend shares a register with the factor (124 of 324 cases) | **Missing**: still the one 64-bit compare our patch replaces | `emit/lower.rs:10432` (`IULT(r, x)` on the i64 result) |
| 0124 | Opt-in switches for the title's LOD / small-object cull | **Missing** | no LOD or cull switch in `leonida-loader/src/hooks.rs`; none in `docs/switches.md` |
| **0108** `VICTORY_ROOM_REAL` | No new textures while the card is at its budget | **Missing** as such (it has its own budget split: a texture share, a target reserve) | `LEONIDA_TEXTURE_ROOM_PERCENT` / `..._TARGETS_ROOM_MB`; no `ROOM_REAL` in `docs/switches.md` |
| **0135** texture fit / repack / small-when-full | Size classes and best fit, idle copies drained, small levels instead of black textures when the card is full | **Missing** | no `LEONIDA_TEXTURE_FIT` / `_REPACK` / `_SMALL_WHEN_FULL` in `docs/switches.md` |
| **0141** / 0133 residency priority | Render targets and depth get `RESIDENCY_PRIORITY_HIGH` first | **Missing** | no `RESIDENCY_PRIORITY` in `docs/switches.md` |
| **0132** hot windows | The title's hot, rarely-written windows copied into the card's own memory under a small cap | **Missing** | no `CARD_WINDOWS_HOT` in `docs/switches.md` |
| **0143** prepare | Wider snapshot pool, `TABLED_ALL` heap pass, merged heap runs | **Missing** | no `TABLED_ALL` / `ASK_SPREAD` in `docs/switches.md` |
| **0147** churn | Upload and read-back pools, remap skips | **Missing** | no `UPLOAD_POOL` / `READBACK_POOL` in `docs/switches.md` |
| **0129** indirect merge | One clamp and one `ExecuteIndirect` for a run of records whose arguments the title writes in place (+11-12 % at the boat here) | **Missing** (it has `LEONIDA_INDIRECT_WINDOW`/`_BATCH`, a different, older mechanism) | no `INDIRECT_MERGE` in `docs/switches.md` |
| **0136** split joins | One pipeline the driver's compiler never finished (222 predecessors joined) | **Missing** | no `SPLIT_JOINS` in `docs/switches.md` |
| **0140** bench | A window counted in frames, an input tape, a per-report frame time | **Its own** (`LEONIDA_AB` phases, `docs/replay.md`) | `docs/measuring_fps.md` |
| 0100 window shape | 256 KB cells with tails instead of 4 MiB cells | **Present** (its own values) | `LEONIDA_WINDOW_KB`, `LEONIDA_WINDOW_TAILS` in `docs/switches.md` |

**What that means in practice**: the three AMD shader fixes this project's brief named are in
Leonida already (the 64-bit lane exchange, the SCC after `s_min`/`s_max`, the helper lanes), and so
are the shore fix and the prompt movie. Of the *measured* wins on this PC, the ones it does not
have are the renderer-side memory work (0135, 0141, 0132, 0143, 0147), the indirect merge (0129)
and the small-object cull (0124) — plus 0125 and 0136, which are correctness/coverage fixes on
this driver.

## Recommendation

**Stay on VIctory-RDNA for playing this preset, and offer Leonida beside it.** The toolkit gains
one runtime and one preset. The one change to what plays is the quality preset's card-buffer cap,
now sized by the live budget and measured at +28-45 % at the boat (`docs/leonida-cpu.md`); the
4,608 MB texture cap is unchanged, and the other 8 GB presets (and their +safe retries) keep their 512 MB card-buffer cap until each is measured.

1. **`rx7600-rdna-quality` stays the default.** It is 2.5-3.5x faster at this project's 4K output
   and 3.1-4.8x faster at equal 1440p pixels, its hitches are less than half as long, and it is
   the one that keeps a playable frame when both runtimes are 1.5 GB over the card's budget.
2. **`rx7600-leonida` is new** — `python -m kalaga launch --preset rx7600-leonida`. It runs
   mandy's own runtime through its own launcher: the Series X profile with the title's dynamic
   resolution (1080-1440 lines), its one playable configuration, 10.9-11.2 fps here, with the boat
   water and the phone screen right. Its costs, plainly: a softer 1440p picture, 3.8-second
   freezes, and its saves in its own folder (`%LOCALAPPDATA%\Leonida\d3d12`), not this project's.
   It is **not** the faster runtime at equal pixels, and the doc says so.
3. **Done (2026-12-01): the 39-70 ms frame preparation is bisected and ported.**
   `docs/leonida-cpu.md` finds 43-55 % of our 104-115 ms in the snapshot pass: 215-242 MB a frame
   of title-buffer copies the 512 MB card-buffer cap had turned away, where Leonida holds 1,167 MB
   on the card and snapshots 2 MB. rdna 0148's live-budget cap (an eighth of the card's budget,
   512-768 MB) is now in the play build, and on that commit's worktree and play builds at the boat it gives 6.4/7.1 fps against
   5.0/4.9 (two full live arms, both above both base arms; a 60-180 s repeat agrees on the
   mechanism), preparing 31.6-32.3 ms against 104-112, snapshots 1.5-3.2 against 52-58. The texture half of
   the live-budget split still waits for a clean 4K A/B (the 4,608 MB cap stays; the 0148 booking measured the 65 % share under contention, not proven), and its in-run A/B
   switch pattern (`LEONIDA_AB`) is still the measuring idea to take.

None of that is a reason to stop using this runtime here; all of it is worth having inside it.
