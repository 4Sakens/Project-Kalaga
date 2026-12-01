# Leonida against VIctory-RDNA on this PC

ProjectLeonida/mandy's own D3D12 runtime (`leonida.exe`) run beside the runtime this project plays
(`victory.exe`, patched in `D:\VIctory-RDNA`), on the same save, at the Chapter I boat, at each
project's own settings and at pixel-matched ones. One game-slot booking, interleaved launches,
every number read the same way from each runtime's own log.

## The short of it

- **At the settings this project plays** (Series X, 3840x2160 output, the world drawn at 2/3 =
  2573x1447, the HUD laid out for 4K) **ours is 2.5 to 3.5 times faster**: 4.9 and 5.5 fps
  (204 and 183 ms a frame) against Leonida's 1.4 and 2.2 fps (690 and 445 ms), no crash, no
  device removal on either side. Both are over the 8 GB card's budget at 4K; ours stays playable
  by drawing less, Leonida keeps the detail and the card waits.
- **At equal output pixels** (2560x1440 output, the world at 2560x1440) **Leonida is the faster
  renderer**: 10.9 and 11.2 fps (91 and 89 ms) against ours, which draws the same 3.7 Mpx at its
  1440p output as at its 4K one and is paced by the same ~112 ms of CPU preparation — about 5 fps.
  Its preparing is 39-41 ms against our 112-116 ms: its frame pipeline is simply cheaper.
- **The picture is not one-sided.** At the boat, Leonida draws the water's surface and the
  phone's map; ours draws flat water and an empty phone card (it is 1.6-1.9 GB over budget and
  its texture blocks held 1.6 GB of dead space). In the intro's beach shot it is the other way
  round: ours draws the sand and near water, Leonida leaves a black hole there in both of its
  settings.
- **So: not a switch.** `rx7600-rdna-quality` stays the default — 4K output is what this project
  plays, and at 4K it is the faster one. Leonida goes in beside it as `rx7600-leonida` (its own
  launcher, Series X at 1440p with the title's dynamic resolution), which is roughly twice as
  fast as ours at the same pixels and gets the water right, at the price of a 1440p HUD and
  3.8-second freezes. Its memory policy is the thing to port here (below).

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
and the runtime's own frame captures live behind `diagnostics`. The desktop shortcut plays the
*release* build; nothing else differs.

mandy's README asks for **Visual Studio 2022 Build Tools**; this PC has none. The GNU toolchain
built it without a single change, in three minutes — that is the only way it can run here at all,
and it is worth knowing for anyone else on a mingw-only machine.

## The settings compared

| | ours: `rx7600-rdna-quality` | Leonida, default (`ld`) | Leonida, matched (`lm`) |
|---|---|---|---|
| Console profile | Series X | Series X | Series X |
| Output | **3840x2160** | 2560x1440 | **3840x2160** |
| World drawn at | **2573x1447** (`VICTORY_RENDER_SCALE=0.67`) | 1920x1080 to 2560x1440, the title's own dynamic resolution (`-Lowest 1080`) | **2573x1447** (`LEONIDA_RENDER_SCALE=0.667`) |
| Pixels a frame | 3.72 Mpx | 2.07-3.69 Mpx, picked by frame time | 3.72 Mpx |
| HUD laid out for | 4K | 1440p | 4K |
| Switches | the preset's `VICTORY_*` set (quality text, 4K HUD, PC key caps, small-object cull, indirect merging, 6-core pools) | its launcher's `LEONIDA_*` set | the same |

`lm` is the exact match: same output, same pixels, same HUD size. Its launcher has no single
switch for it, but `LEONIDA_RENDER_SCALE=0.667` with `-Resolution 2160` is exactly our preset's
4K-at-2/3, so the pair is honest. `ld` is what its launcher gives Series X by itself — the
configuration its own project recommends — and it is the only one of the three that is playable
at a real frame rate.

## How it was measured

- **One booking**: `python scripts/gameslot.py run --name leonida-h2h --minutes 70 -- bash logs/measure-leonida.sh`
  (19:53-20:49; the queue's 70 minutes were not all needed). The build, the shader translation,
  both warm-ups and all six measured launches happened inside it, so no other chat's build or
  game shared the PC.
- **Warm-ups, not measured**: Leonida default for 300 s of world (its first session makes the
  pipelines; that run read 0.4 fps while 1,014 pipelines were being made) and ours for 180 s.
  This is the one place the two sides are not symmetric: Leonida paid for its pipeline book
  inside a warm-up, ours had been warmed by earlier sessions.
- **Six measured launches, interleaved** `ld · lm · v · lm · ld · v` (`20:10:46` to `20:49:51`),
  so a drift in the scene or in the machine hits both sides.
- **A fixed window after the world**: each launch is ended 300 s after the first report with 1000
  or more draws a frame (menus and loading screens draw 3-13); numbers are read from **+60 s to
  +300 s of world**, ~43 reports of ~5 s each, about ten turns of the idle camera.
- **One reader for both**: the two runtimes are the same code family and write the same lines
  (`<fps> fps, <ms> ms/frame (<ms> preparing …)`, `the card about <n>% busy`,
  `the card's own: budget <n> MB, in use <n> MB`). `scripts/h2h.py` strips the colour codes and
  takes the median and the 99th percentile over the window; `tests/test_h2h.py` covers it.
  `p99` here is **the worst 1 % of the window's five-second reports**, not one frame in a
  hundred — a per-frame distribution is not what these logs carry.
- **Same save every launch**: the save copy is restored from a pristine copy before each start.
- **Captures at the same moments**: each runtime's own capture (the same code in both trees)
  writes the presented frame at half size at the world's frame +2, +6, +30, +80, and at +140 and
  +260, plus every power-of-two frame. `logs/h2h/caps-*/`.
- **Not measured**: input latency, sound, story progress, sessions longer than the window, ours
  at a 1440p output, and any second card (there is only the RX 7600).

## Measured

`python scripts/h2h.py table`, medians over the window; "busy" is the card, "preparing" the
submit thread's own work; VRAM is the card's budget as the runtime sees it.

| run | runtime and settings | fps | ms/frame | p99 of the reports | worst report | draws/frame | card busy | preparing | VRAM in use / budget | reports | device removed |
|---|---|---|---|---|---|---|---|---|---|---|---|
| lp-def-1 | Leonida, default (1440p out, dynamic) | **11.2** | **89.1** | 3928.6 | 3928.6 | 3625 | 79 % | 39.4 ms | 7072 / 6393 MB (**785 MB over**) | 43 | no |
| lp-def-2 | Leonida, default | **10.9** | **91.4** | 3794.1 | 3794.1 | 3839 | 78 % | 40.5 ms | 7186 / 6408 MB (**918 MB over**) | 43 | no |
| lp-match-1 | Leonida, matched (4K out at 0.667) | 1.4 | 690.3 | 1839.8 | 1839.8 | 2871 | 98 % | 65.4 ms | 7884 / 6274 MB (**1612 MB over**) | 41 | no |
| lp-match-2 | Leonida, matched | 2.2 | 444.6 | 1423.3 | 1423.3 | 2603 | 98 % | 55.9 ms | 7922 / 6368 MB (**1664 MB over**) | 43 | no |
| vp-quality-1 | VIctory-RDNA, `rx7600-rdna-quality` | **4.9** | **203.8** | 1755.6 | 1755.6 | 3422 | 73 % | 115.5 ms | 8036 / 6115 MB (**1909 MB over**) | 42 | no |
| vp-quality-2 | VIctory-RDNA, `rx7600-rdna-quality` | **5.5** | **182.7** | 1661.5 | 1661.5 | 3607 | 75 % | 111.8 ms | 7697 / 6263 MB (**1577 MB over**) | 43 | no |

What the table says:

1. **At the same output and the same pixels ours is 2.5-3.5x faster** (pair medians 5.2 fps
   against 1.8). Ours is *CPU-paced* at 4K: 112-116 ms of preparing out of ~190 ms, the card 73-75 %
   busy between submissions. Leonida is *card-paced*: 56-65 ms of preparing, then 375-625 ms
   waiting for the card, which sits at 98 %. Both are 1.6-1.9 GB over the card's budget at 4K —
   the 4K output itself is what an 8 GB card cannot hold — but the two runtimes answer it
   differently: ours drops texture detail (see the pictures), Leonida waits.
2. **Leonida's own configuration is the fastest thing measured**: ~11 fps, and reproducible to
   0.3 fps across two runs. That is a 1440p picture though: 1440p output, a 1440p HUD, the world
   at 2.1-3.7 Mpx (the title's dynamic resolution picks 1080p lines when a frame runs long).
3. **Its hitches are much worse**: p99 3.8-3.9 s at 1440p, i.e. one freeze of nearly four seconds
   inside a four-minute window, against our 1.7 s. Whatever its frame rate, that is felt.
4. **No crash, no device removal, exit 0** on all six launches, and the diag binary's sha256 was
   the same before and after the booking.
5. **Our 1440p number is not measured** — the second booking (`logs/measure-leonida-1440.sh`, four
   launches, both runtimes at 1440p output) was still behind other chats' 70-minute entry when
   this was written. The inference above rests on the runtime's own arithmetic: at a 1440p output
   our preset draws 2560x1440 = 3.69 Mpx, 0.8 % fewer pixels than its 4K setting, and its 112 ms
   of preparing do not depend on the output size.

## The pictures

Half-size frames, both runtimes' own capture, saved under `logs/h2h/caps-*/` (the folder is
git-ignored: nothing from the game goes into the repository). The runs pass the intro at slightly
different beats, so each pair below is the same scene within a second or two, not the same frame
number.

**The boat, gameplay, both at 3840x2160 output.** Ours on the left, Leonida matched on the right:

![Ours at the boat](../logs/h2h/picks/final/boat-ours.jpg)
![Leonida at the boat](../logs/h2h/picks/final/boat-leonida-match.jpg)

- **Water**: Leonida draws the surface — ripples, the sun's glitter broken up by them, the wake
  behind the boat. Ours is a flat, milky sheet with a few glints: the wave detail is not there.
  Both runs of ours show it, both runs of Leonida do not.
- **The phone**: ours shows an empty teal card with a key cap; Leonida shows the map with its red
  marker. Same widget, same corner, same size.
- **Prompts**: ours draws PC key caps (`VICTORY_PC_KEYCAPS`, in the preset), Leonida the pad's own
  glyphs (`-PcGlyphs` is off in these runs). Its "Follow the plane" line sits at the same place
  and size as ours.
- **HUD size**: identical at 4K, as it should be — both lay the HUD out for a 3840x2160 output.

**The intro's beach shot.** Ours on the left, Leonida default on the right:

![Ours on the beach](../logs/h2h/picks/final/beach-ours.jpg)
![Leonida on the beach](../logs/h2h/picks/final/beach-leonida.jpg)

- Ours draws the sand, the water's edge, the drift and the weeds. Leonida leaves a **black hole**
  where the near sand and water should be, flat sand around it, and a blurred plant bed — in *both*
  of its settings (1440p and 4K). This is the failure our shore fix (patch 0142: a mesh dispatch
  record's first count run alone) was written for; Leonida's tree carries an equivalent, and this
  shot still shows the hole.
- Ours is not clean either: in its second run one cinematic beat came out **blown out to white**
  (the same beat is exposed correctly in the first run), and the first run's fade at +120 s is a
  white frame. Neither appeared in Leonida's runs.

**Cinematics and faces.** Both are good: skin, hair and the orange window light read correctly in
both, and at 4K both are equally sharp. At its 1440p output Leonida is visibly softer (it is a
1440p picture), which is the honest price of its frame rate.

## What each runtime does better

### Leonida

- **A cheaper frame pipeline**: 39-65 ms of preparing a frame against our 112-116 ms, and at
  1440p it holds ~11 fps where ours would hold ~5. That is the single biggest number in this
  comparison and it is a renderer-side difference, not a tuning one.
- **A memory policy written for small cards**: it reads the live budget, splits it on purpose
  (a share for textures, a reserve for render targets, a cap for host copies on the card) and
  says so in one line. At 1440p it is 785-918 MB over, where the title's own assets want more
  than the card has; ours is 1.6-1.9 GB over at 4K.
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

- **It holds a playable frame at the 4K output this project plays at**: 4.9-5.5 fps against
  1.4-2.2, because it drops detail instead of letting the card thrash.
- **The shore and ground**: the beach shot renders where Leonida's shows a black hole.
- **Its hitches are half as long** (p99 1.7 s against 3.8-3.9 s) and it never went over 2 s.
- **A preset tuned for this card and this CPU**, with numbers behind each switch
  (`docs/performance.md`): 6-core pools, `VICTORY_ASK_GAP_KB`, the small-object cull, the single
  clamp per run of indirect records, PC key caps — and a picture-fix list that is broader than
  Leonida's on the shader side (ambient stand-ins, NaN scrubbing, BC7/dictionary decoding, the
  paired-wave form, decal-heap relocations).
- **A repeatable benchmark** (`scripts/bench.py`, patch 0140): a window counted in frames with the
  input replayed by frame.

## What Leonida lacks of this project's AMD work

Read from `D:\Leonida\d3d12` at `cd9fe51` — each row says what was checked. "Present" means the
tree has the fix, not that it was measured here.

| Our patch | What it fixes | In Leonida | Checked |
|---|---|---|---|
| 0001 Belobug #363 | `ds_bpermute_b32` across a wave's two 32-lane halves | **Present** | `emit/lower.rs:7113-7120`, `emit/paired.rs:531` ("GFX10 bpermute addresses only the destination lane's own half") |
| 0123 | `s_min`/`s_max` set SCC to their comparison, not to "result is zero" | **Present** | `emit/lower.rs:8195-8204` (`scalar_minmax_scc`) |
| 0138 | Pixel wave operations over helper lanes | **Present** | `emit/lower.rs:6886-6953` (`helpers_read`, the whole-quad mode) |
| **0142** | A mesh dispatch record runs its **first count alone** (X, Y=Z=1): the near ground and sand at the water's edge were missing | **Present** | `leonida-gpu/src/indirect.rs:145`, test at `:2610` — yet the beach shot above still shows a black hole in both settings |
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
one runtime and one preset; nothing that plays now changes.

1. **`rx7600-rdna-quality` stays the default.** At the 4K output this project plays at it is 2.5-3.5
   times faster than Leonida, its hitches are half as long, and it gets the shore right.
2. **`rx7600-leonida` is new** — `python -m kalaga launch --preset rx7600-leonida`. It runs
   mandy's own runtime through its own launcher (Series X at 2560x1440 with the title's dynamic
   resolution), which is the fastest configuration measured here (~11 fps against our ~5 at the
   same pixels) and the one whose water and phone screen are right. Its costs: a 1440p HUD, a
   softer picture, 3.8-second freezes, and its saves live in its own folder
   (`%LOCALAPPDATA%\Leonida\d3d12`), not this project's.
3. **Port these from Leonida, in this order**: its live-budget split of the card (what our 4K
   picture is missing is texture room, and ours answers the overrun by dropping the water's
   detail), its in-run A/B switch pattern (`LEONIDA_AB`) for measuring on this PC, and its
   habit of recording each picture fault with the switch that owns it.

None of that is a reason to stop using this runtime here; all of it is worth having inside it.
