# Performance: prologue frame rate on the RX 7600

Measured 2026-11-24 on Windows 11 26300, Ryzen 5 5600X, 32 GiB, Radeon RX
7600 8 GB, native D3D12, title `7952987A` v1.0.2.1, Series X profile.

The separate opening-pacing work (60 fps for the first 60 s, then the title's
30 fps) is in [opening.md](opening.md).

## Result

**The 15–30 fps target was not reached.** The best stable result is
**4.0–4.2 fps (240–249 ms/frame)** in the prologue, rendered at 640×360 and
scaled to the window. The scene is correct (yard, characters, watchtower,
sky) and the run had no device removal. Menus remain at 29–30 fps.

That is about **1.9×** the earlier 2.2 fps prologue result, but still short of
15 fps by 3.6×.

| Run | Build / render size | Configuration | FPS | Frame | GPU | Prepare | Readback | Draws |
|---|---|---|---|---|---|---|---|---|
| baseline | diag, 1080p | AMD skips, loop limit 256, DRED | 2.2 | 460 ms | 210 ms | 156 ms | 85 ms | ~5,000 |
| A | release, 1080p | low settings, in-place 2, 1 GiB card buffers, no relay | 2.7 | 373 ms | 230 ms | 88 ms | 46 ms | 4,970 |
| B | optimized diag, 1280×720 | in-place 2, GPU timing + DRED, no relay | 2.4 (timing on) | 420 ms | 262 ms | 100 ms | 48 ms | 4,966 |
| C | release, 640×360 | relay 2, in-place 1, card buffers | 3.5 | 285 ms | 162 ms | 114 ms | 195 ms | ~7,000 |
| **D** | **optimized diag, 640×360** | **relay 2, in-place 2, card buffers** | **4.0–4.2** | **240–249 ms** | **132–142 ms** | **96–97 ms** | **165–177 ms** | **4,900** |
| E | release, 640×360 | D + `VICTORY_INDIRECT_WINDOW=1` | **device removed** | — | — | — | — | 135,526 groups/frame |

Run D is the recommended configuration below. Run B's frame rate includes the
cost of timing every list; its value is the per-command breakdown, not its
fps.

## Where the time goes

Run B, one prologue frame, summed over the GPU's commands:

| Command kind | Time | Commands |
|---|---|---|
| indirect | 94–99 ms | 5,090 |
| dispatch | 35–37 ms | 3,787 |
| mesh | 4.9–5.5 ms | 378 |
| draw | 4.4–4.8 ms | 318 |
| alias copy | 3.9–4.0 ms | 78 |
| indexed, copy, texture, read | ~0.9 ms | 141 |

The GPU work is dominated by **single-record indirect mesh draws**, about
18 µs each. It is not fill rate: 1280×720 cut the total GPU section from
~230 ms to ~140 ms, but the indirect records still cost ~95 ms.

The steady 640×360 frame is three stages that the relay overlaps only partly:

- GPU 132–142 ms;
- preparation 96–105 ms, mostly 115–125 MB of title-memory copies per frame;
- readback 164–177 ms for 71–74 MB of shader-written title buffers.

Even with perfect overlap, run D cannot go below its largest stage, the
164–177 ms readback: that is ~6 fps. Without the relay but with in-place
stage 2, readback falls to 46 ms, but the GPU and preparation are then
serialized (run A: 373 ms, 2.7 fps).

In the no-relay stage-2 run, 3,518 title buffers (30 MB) were placed but
1,310 requests were turned down because they are view memory (the page
pool), which the host cannot open as a heap. The remaining 71–74 MB/frame is what the readback
costs. Stage 2 is also documented as incompatible with late waits, so it
cannot be combined with the relay's overlap.

## What was tried and rejected

- **`VICTORY_INDIRECT_WINDOW=1`** is the right optimization on paper: merge
  the title's one-record-per-call mesh draws into windows of up to 64,
  removing the per-record clamp. At `1684989` it folded in a 59,153-group
  record, asked for 135,526 groups/frame (normal is ~21,000), hung the GPU and
  removed the device (`0x887A0005`). Do not enable it on this commit.
- **`VICTORY_COPY_MODE=plain`** skips the mapped-page guard. It is documented
  as a timing aid, not a correctness mode, and was not used for the stable
  result.
- **XCL** is not an alternative yet: it has no release binary and its own
  reports for this title stop at world loading (issues #505 and #646: GPU
  watchdog / access violation). It was not built here because MSVC and the
  Windows SDK are absent.
- Resolution alone cannot reach the target: reducing 1280×720 to 640×360
  helped the GPU, but the 71–74 MB readback is title buffer state, not pixels,
  and did not shrink.

## Recommended configuration (run D)

Settings in the title's own `settings.xml` (backup before the experiment:
`logs/settings-before-perf.xml`, git-ignored):

```text
graphicsQualityPreset 0
lodScale 0.6
smallCullThreshold 0.5
grassLod 0
motionBlur false; motionBlurLimit 0; motionBlurScale 0
rtDynamicShadows false; rtLODLightShadows false
waterReflectionSSR false; ssroSampleCount 0
shadowParticleShadows false; shadowLongShadows false
fsrQuality 0
desiredFPS 60; frameRateLimit 60
```

Launch (release configuration, `logs/release-config.toml`):

```powershell
$env:VICTORY_SKIP_PIPELINES = (Get-Content docs/amd-skips.txt) -join ','
$env:VICTORY_SHADER_LOOP_LIMIT = '256'
$env:VICTORY_DISPLAY_MODE = '640x360'
$env:VICTORY_RELAY = '2'
$env:VICTORY_INPLACE = '2'
$env:VICTORY_INPLACE_MB = '4096'
$env:VICTORY_WIDE_BACK = '1'
$env:VICTORY_CARD_BUFFERS_MIN_MB = '1'
$env:VICTORY_CARD_BUFFERS_MB = '1024'
$env:VICTORY_JOIN_COPIES = '1'
$env:VICTORY_CARD_REHASH_RUNS = '1'
python -m kalaga launch --config logs/release-config.toml --timeout 900
```

### Quality profile at native resolution (2026-11-24)

The image was sharper at essentially the same frame rate, because the frame is
not fill-rate bound. This profile was tested at **1920×1080**:

```text
anisotropicFiltering 16
texLodScale_Mat_High 1.0
texLodScale_Mat_Med 1.0
lodScale 0.8
fsrQuality 0
gamma 15
vSync 2
```

with the same launch settings as above plus `VICTORY_INPLACE_MB=4096`. It ran
at **4.0–4.1 fps (244–252 ms/frame, 4,885 draws/frame)** with **0 device
removals**, versus 3.9 fps for the lower-quality native run. Hair, faces and
the uniform's printed panel are visibly sharper. The shadows and shadowed
clothing are still black; that is the missing ray-traced light in
[graphics.md](graphics.md), not texture filtering.

The run used the optimized diagnostics build (release profile with the
`diagnostics` feature); a plain release build may be marginally faster but
was not remeasured at 640×360. Logs: `logs/perf5-console.log`,
`logs/perf7-console.log`, and the matching `logs/victory-*.log` files.

## What would be needed for 15–30 fps

1. **Fix the indirect window.** Cap window records by their group/index count
   and reject a tail record that asks for more than a sane budget. Removing
   the ~95 ms of per-record cost is the only change here that plausibly moves
   the prologue into double digits. A safe window plus the current relay
   could put the frame near the readback floor (~165 ms, 6 fps), so it is
   necessary but not sufficient.
2. **Place view memory in place, or write shader results into title memory
   directly.** Removing the 71–74 MB readback is the other half. That is what
   takes the floor from ~6 fps toward 10–15.
3. Only after both: revisit resolution and the remaining compute passes.

Both are runtime changes in `D:\VIctory`, not configuration. Until they are
made and measured, 15–30 fps in the world is not a supported claim for this
machine.

## VIctory-RDNA, quality preset: where the 8.5 fps frame goes (2026-11-29)

Measured on the same PC with `rx7600-rdna-quality` (Series X, 4K output drawn
at 0.67, `VICTORY_PORT_CONSTANTS_ORDER=1`), the Kalaga patch series through
rdna 0099, on the Chapter I boat scene. Log:
`logs/victory-20261128-181255.log`; 90 s in the world.

| | |
|---|---|
| Frame | **8.4 fps, 118.5 ms**, 3,817–4,125 draws |
| Preparing (submit thread) | 87.3–101.9 ms: copies 14.7 ms / 17.1 MB, textures 1.7 ms / 26.7 MB |
| Copying back | 48.6 ms for 15.8 MB (relay thread) |
| "on the GPU" | 8.6 ms — **not the card's work**, see below |
| Card | nothing queued 5.5 ms, **about 95 % busy** |

### The frame line's "on the GPU" is a wait, not work

The frame line prints `SUBMISSION_US[1]`: how long the submitting thread
waited for the card. It is not the card's execution time. The card's clock
line (`the card's clock per frame`) measures the opposite: how long nothing
of ours was queued. At 8.4 fps that was **5.5 ms of 118.5**, so the card holds
roughly **113 ms of work a frame**. The world here is not CPU-bound.

This matters for the plan: the 100 ms of preparing and the 49 ms of copying
back run beside the card, and the card is starved for 5 ms of the frame.
Cutting preparation cannot take the frame below the card's ~113 ms.

### Where the preparing time goes

The `submitting phases per frame` line splits the 101.9 ms:

| Phase | ms | What it is |
|---|---|---|
| snapshots | 49.0 | 240.6 MB of title buffers' copies captured before the shaders run (the compare that finds what they wrote) |
| refresh_front | 15.3 | bringing copies up to date with the title's writes |
| ask_once | 9.9 | asking the write watch what was written |
| pre | 10.1 | |
| run_deferred | 4.3, prelude 2.5, card_before 1.5, heaps+waiting 4.1, send 1.1 | |

The 240 MB are the reason the snapshots cost 49 ms. Those copies live in the
PC's memory: the card's budget for buffer copies (`VICTORY_CARD_BUFFERS_MB`,
512 MiB on an 8–12 GB card) is full, so the card cannot do the compare
(240.0 MB of the 240.6 is in copies of 1 MiB or more, which a bigger budget
would move). `VICTORY_KEEP_SNAPSHOTS=1` would stop re-capturing unchanged
pieces; it is off by default because a shader writing through a view we did
not declare would leave stale bytes.

### Where the card's time goes

A diagnostics build with `VICTORY_GPU_TIMING=1` (each list timed alone, so
the run itself is ~2 fps; the weights are what matter) sums the noted
commands of a frame to 191.4 ms:

| Commands | ms a frame | Count | µs each |
|---|---|---|---|
| indirect (mesh and compute) | 127.6 | 4,725 | 27 |
| dispatch | 39.0 | 1,343 | 29 |
| alias copy | 14.8 | 84 | 176 |
| draw | 6.3 | 502 | 12.5 |
| mesh | 2.3 | 331 | 7 |
| copy | 0.9 | 80 | 11 |

The card's time is **per command, not pixels**: thousands of small indirect
executions at ~27 µs each. 4,598 of them a frame are bounded by our clamp
(a compute dispatch between two "wait for every earlier shader write"
barriers), and the title asks for another 920–940 barrier groups. The legacy
all-UAV barrier each of those records is a pipeline sync on the PC.

### The experiment that did not work: batching the clamps

`VICTORY_PORT_CONSTANTS_ORDER=0` (records clamped in batches or windows
instead of alone) with `VICTORY_INDIRECT_PROFILE=1`, same preset and save
(log `logs/victory-20261128-191305.log`):

| | ORDER=1 (preset) | ORDER=0 |
|---|---|---|
| fps median | **8.4** | **6.9** |
| frame | 118.5 ms | 145 ms |
| preparing | 87–102 ms | 100.6 ms |
| copying back | 48.6 ms | 57.9 ms |
| card busy | 95 % (~113 ms) | 59–64 % (~87 ms) |
| clamp routes a frame | 4,598 alone | 230 new batches, 4,907 batch hits |

Batching did what it says: the card's work fell by about 26 ms and the clamp
dispatches nearly vanished. But the frame got **worse**, because preparing and
copying back stayed where they were and the card began waiting for the CPU
(55–69 ms with nothing queued). It is also not shippable: with the records
clamped ahead, the title's culling passes fill them after the clamp has read
them, and VIctory-RDNA measured the boat scene's palms and trees missing for
runs of frames (`POPIN.md`, runs pop-5/11/12/13/15).

### What 15 fps needs

66 ms of card work, roughly half of today's. In order of what the profile
points at:

1. **The per-record clamp and its two all-UAV waits** (4,598 a frame). The
   waits are not the cost: naming the buffers a clamp orders instead of every
   shader write measured *slower* ("The clamp's barriers, priced" below), and
   the second wait is what keeps the budget and the scratch legal. Upstream's
   order-free batching is the other half and costs the picture.
2. **List boundaries.** 299 lists a frame; the least a list took 80 µs in the
   timing run (fence, signal, what of ours is recorded between lists).
3. **The 4,725 indirect executions themselves.** Merging records into windows
   cuts their number and is the only lever of that size; it needs arguments
   the culling passes have finished writing.
4. **Alias copies** (84 a frame at ~176 µs each), the runtime's format-change
   copies through a buffer.

Running the frame below 10 fps of CPU work (the snapshots) does not move the
frame until the card's work is cut: the two sides are already within 15 % of
each other.

## Cheaper GPU work: the programs, the translation, the second queue (2026-11-29)

The same preset, save, scene and timing log as the section above
(`logs/victory-20261128-192620.log`), asking a different question: can the
work itself be made cheaper? Two places were looked at — the translated
programs' own cost (A) and the graphics/compute overlap the console gets (B).

### A. Which programs the card spends its time on

A timing run's blocks are a second each: the sums by kind, then the forty
heaviest commands. The keys already name the programs (`[mesh <hash>, pixel
<hash>]`), so summing the blocks that reached the world (100 ms or more
commanded a frame) and dividing by their number ranks programs by the card's
time. `scripts/gpucost.py` does that; the log's 38 world blocks give:

| ms a frame | commands a frame | ms each | program |
|---|---|---|---|
| 13.14 | 77.4 | 0.17 | `alias copy` |
| 4.08 | 0.6 | 6.8 | `indirect [compute 8bbcbda6008eaa37]` |
| 2.53 | 1.0 | 2.5 | `dispatch [compute 34fb51b8a0312e82]` |
| 2.10 | 0.7 | 3.0 | `dispatch [compute 5cf00dc39042edaf]` |
| 1.94 | 9.9 | 0.20 | `indirect [mesh fd08d25a8c755b78, pixel 11f05e25425baf60]` |
| 1.69 | 0.3 | 5.6 | `indirect [compute 6697dff15287e544]` |
| 1.68 | 1.0 | 1.7 | `dispatch [compute df11dcd012cd7382]` |
| 1.47 | 27.7 | 0.05 | `indirect [mesh ef5409053e14aa82, pixel 94d281151ca58b4f]` |
| 1.42 | 20.5 | 0.07 | `indirect [mesh adc5c689b0552cc2, pixel 64ea0f3428db6a24]` |
| 1.42 | 125.2 | 0.01 | `indirect [mesh 9f1f95875944d82a, pixel f710ed8f1038035e]` |
| 1.36 | 72.9 | 0.02 | `indirect [mesh db875f50a166bd91]` |
| 1.23 | 0.5 | 2.5 | `dispatch [compute 0a5ecfee6b79e13b]` |

The heaviest single *programs* are two compute dispatches and two
mesh/pixel pairs, each between 1.7 and 6.8 ms a command — but the sums are
dominated by commands issued tens or hundreds of times a frame at 10–200 µs
each. The list is one long tail, which is why no single shader rewrite can
take a large bite: the biggest program is 4 of the card's 113 ms.

### A2. The translation is not where the time is

The eight heaviest programs above, translated offline (`victory translate
<container>`, the console containers dumped by `VICTORY_SHADER_SAVE`):

| program | IR instructions | vector ops | NaN/lane guarded | branches per lane |
|---|---|---|---|---|
| `8bbcbda` compute | 2,959 | 2,325 | 64 (2.8 %) | 63 |
| `34fb51b8` compute | 1,319 | 1,106 | 40 (3.6 %) | 38 |
| `df11dcd0` compute | 1,183 | 1,038 | 9 (0.9 %) | 14 |
| `fd08d25a` mesh | 899 | 644 | 6 (0.9 %) | 6 |
| `adc5c689` mesh | 5,276 | 4,137 | 83 (2.0 %) | 40 |
| `11f05e25` pixel | 6,552 | 5,703 | 218 (3.8 %) | 70 |
| `64ea0f34` pixel | 628 | 486 | 6 (1.2 %) | 4 |

The guards cost 1–4 % of a program's vector work, and the IR stays within
1.1–1.4 console instructions per instruction (the two mesh programs, with
their vertex fetch setup, are at the top of that range). `VICTORY_NAN_GUARD`
and the lane-mask bookkeeping are therefore not where 30–50 % could be won:
an instruction is not what the card is waiting on.

The one lever of that size in the translation is **occupancy**: what the
programs declare about their wave. Every one of the 1,083 compute programs
dumped from the scene comes from a console wave64 program, and 574 of them
have a thread group of exactly 32 threads. On the console a wave holds that
group alone. On the host, unless the translator declares a size, the driver
may put the group in a wave of 64 and leave half of it idle.

### A3. Declaring waves of 32: measured, slower, not taken

The one translation change that follows from A2 (`declared_wave` in
`crates/victory-shader/src/emit/lower.rs`, behind `VICTORY_WAVE_SMALL=1`)
declares `WaveSize(32)` for a console wave64 compute program whose thread
group is exactly 32 threads and that reads no other lane's value — 574 of the
scene's 1,083 compute programs, `8bbcbda` (the frame's heaviest single
program) among them.

Two runs of one binary, same preset and save, back to back in one game slot:

| | switch off | `VICTORY_WAVE_SMALL=1` |
|---|---|---|
| fps median (last 25 world seconds) | **7.70** | **6.20** |
| frame | 129.7 ms | 162.1 ms |
| draws in the window | 3,722 | 3,248 |
| nothing queued | 11.2 ms | 14.9 ms |
| card busy | 91 % | 90 % |

Logs `logs/victory-20261129-102255.log` (off) and `-102859.log` (on). The
off run's picture is `logs/gpucost-base-shot.png` (the boat); the on run's
capture at the same point caught a fade to black
(`logs/gpucost-wave-shot.png`), so the before/after rests on the off run's
frame and on the on run's log: no shader or pipeline failed in it, and the
safehouse scene that came before the boat drew correctly. So the card takes
the declaration — it draws **20 % slower** with it, at 13 % fewer draws in
view. The card already fills a 32-thread group's wave; naming the size costs
the driver its choice. **Not taken**: the branch `gpu-cost`
(`D:\VIctory-RDNA-gpucost`) keeps the switch, nothing goes into the series,
and the preset does not set it.

Two confounds, said plainly: both runs translated the scene's ~3,800 programs
during the run (the translator's source hash changed, so every entry was
cold), and the run with the switch on reached the world later, so its last 25
seconds sat earlier in the shader-warming curve (27 world seconds against 40).
A second pair with both caches warm was queued in the game slot and did not
run before this was written — the slot went to another agent's 85-minute job.

### B. The second queue

The console's async compute runs beside its graphics. On the PC the runtime
records everything into **one** `D3D12_COMMAND_LIST_TYPE_DIRECT` queue
(`host.rs:1098`, the submission's list); the only other D3D12 queue is a COPY
queue used for the readbacks and format copies (`host.rs:301`, `4990`). The
title's own compute queue is modelled inside the submission: `queue.rs` holds
its waits as values (`Held`), and what the title would have run on that queue
is recorded in the same list, in submission order. So every console "async"
list executes in the graphics stream, and there is nothing to overlap.

What a real second queue could win is bounded by how idle the card is, and it
is nearly never idle: the card's clock line says **nothing of ours queued
5.5 ms of 118.5** (95 % busy). Even if every dependency allowed every
independent compute list to run beside the graphics, the frame could not gain
more than those ~5.5 ms, about 4.6 %.

No prototype was built, and the ceiling is why. A second queue is not a
switch: the submission would need dependency tracking per resource across two
streams (today the order of the list is the dependency, so nothing is
tracked), and the readback each submission does — the copies whose results
the CPU reads — would have to be deferred to a fence on both queues. That is
a change of the submission model, for at most 5 ms of a 118 ms frame, before
the card's 113 ms of work is cut.

## The out-of-memory crash: where the 22 GB sits (2026-11-28)

The quality preset (`rx7600-rdna-quality`: Series X, 4K output drawn at 0.67,
`VICTORY_WINDOW_BUDGET_MB=1536`, `VICTORY_TEXTURE_BUDGET_MB=4608`) stopped with
an access violation inside the title (`victory-image ...+0x23cf683`, write
`0x0`) while loading, right after the runtime logged

```text
victory_gpu::residency: host memory pressure: reclaiming idle upload storage
  physical_free_mib=12243 available_commit_mib=3794 ...
```

with 3.6-3.8 GB of commit left, and the title's own crash report (its
`BacktraceBreakpad` lines) gave `memory.load_percent 70` and
`system.memory.swap.free 2634028` KB.

**The limit is Windows' commit limit, not VRAM.** Measured on this PC:
`GlobalMemoryStatusEx` reports 31.92 GiB of RAM and a commit limit of 42.9-45 GiB
(the 10 GB page file plus RAM; Windows has grown the page file to 49.6 GiB by
itself in later sessions, so the limit moves). At the crash the system was 39.9 GB
committed with the game at 22.6 GB private; the card was about 95 % busy and the
texture budget never came into it.

### The account at the boat

From the runtime's own memory line (`victory-20261128-192620.log`, the boat,
frames 1,200-1,500: 3,800-4,125 draws, 8.4 fps):

| What | MB | Note |
|---|---:|---|
| **Private bytes, peak** | **22,570** | 455 MB of commit left at the peak; 1.9 fps there |
| The title's own memory | ~11,600 | a Series X has 13.5 GB of game memory; not ours to cut |
| Host copies of title memory | 4,272 peak (4,065 at the boat) | 1,132 windows outside buffers |
| ... of them asked for without a length | 2,624 | 656 windows, a full 4 MiB cell each |
| ... pages ever copied, all windows | 2,354 | 1.7 GB of the 4.1 GB was never read by anything |
| ... shown by a descriptor slot | 2,788 | 673 windows: a slot keeps the buffer it views |
| ... held by a list or the heap pass | 2,752 | 666 windows |
| Host textures | 4,350 (5,358 peak) | 12,539 copies, 72,631 more placed in title memory |
| ... render targets the host renders to or writes | 2,903 | 723 of them; the sweep never lets those go |
| Snapshot buffers kept | 157 | |
| Texture staging | 53-66 | |
| Our own allocations | 1,643 | 1.69 M blocks; 308 MB of it in 1.67 M blocks under 4 KiB |

So the game's own memory is about half of the process. Of the rest, the two
largest live consumers are **host copies of title memory outside buffers**
(4.1 GB) and **host copies of textures** (4.3 GB, 2.9 GB of it render targets
whose pixels only exist there).

### Why the pressure response does not help

`residency::refresh` reacts at 3 GiB of free RAM or 4 GiB of commit, and what it
reclaims is *idle upload storage*: the staging pool, 53-66 MB. The window sweep
(`shadow::let_go_idle`) does shrink windows under the 1,536 MB budget, but only
those that nothing else holds; at the boat 673 windows were held by a descriptor
slot and 666 by a list, so the eligible remainder was already under the budget and
nothing was freed (no `sweep:` line in the log at all). The texture sweep likewise
will not touch a render target: its pixels are in the host copy.

That leaves the shape of the windows themselves: a window is the PC's memory, all
of it, however little of it is read. A root view (no length) took a whole 4 MiB
cell, and an ask with a length was rounded up to the same cell.

### The change: a window is what is asked for (rdna 0100)

The two switches that shape a window already existed and neither had a
measured value:

| Switch | Was | Now |
|---|---|---|
| `VICTORY_WINDOW_TAILS` | off | **on** (`=0` off) |
| `VICTORY_WINDOW_KB` | unset = 4 MiB cells | **unset = 256 KiB** (`=4096` puts the cells back) |

A tail begins an unsized window at the ask's 256 KiB step instead of the first
byte of its 4 MiB cell, and still ends where the cell ends, so nothing the root
view can reach is outside it. The finer grid rounds a sized window up to
256 KiB, so a window covers its ask instead of its cell. Both copies are of
title memory: the bytes are the same, the PC's memory for them is not.

Against the account above, the 4.1 GB of windows become roughly what was ever
asked for in them (the memory line's "pages ever copied", 2.4 GB) plus grid
rounding, and the 2.6 GB of full cells goes away. The exact figure is what the
live run is for; the runtime now prints the grid it used in its window line
(`windows outside buffers (grid 256 KiB): ...`).

**Builds and tests, but not yet played.** `cargo test -p victory-gpu` 449
passed, `cargo test -p victory-hle` 174 passed. The three loads before and
after were not run: every slot this evening was held by the other agents'
runs (`docs/agent-handoff.md`), and two game processes at once cannot be
measured. To run it:

```powershell
python -m kalaga build --diag --config logs\mem-config-mem.toml
scripts/run-mem.sh logs/mem-config.toml     memwatch-before.csv 300
scripts/run-mem.sh logs/mem-config-mem.toml memwatch-after.csv  300
python scripts/memreport.py logs/victory-*.log
```

The two configs are copies of `logs/rdna-config.toml` per build (`victory_dir`
pointing at `D:\VIctory-RDNA` and at `D:
dna-mem`) with
`[runtime] profile = 'diag'`, whose scripted `VICTORY_KEYS` presses A at the
account picker so a load needs nobody. `scripts/memreport.py` prints the private peak, the commit floor, the window and
texture peaks, and the median frame of the last 25 world seconds, from the
runtime's own lines, so the two logs read the same way. The switches can be
undone without a build: `VICTORY_WINDOW_KB=4096 VICTORY_WINDOW_TAILS=0`.

### What is left, and what the page file adds

Nothing else in the account can be reclaimed without risking the picture:

- 2.8 GB of the window copies are held by descriptor slots (a slot keeps the
  buffer it views) and 2.75 GB by lists; neither can be released under a draw.
- 2.9 GB of the host textures are render targets the host writes: their pixels
  exist only in that copy.
- the title's own 11.6 GB is its 13.5 GB Series X budget at work.

So the crash margin is the commit limit. The PC has 31.92 GiB of RAM; the page
file adds the rest, and Windows measures it as `GlobalMemoryStatusEx`'s
`ullTotalPageFile`. **Each extra GB of page file is one GB more of commit.** At
the measured 22.6 GB private with 18-22 GB of other commit:
a 10 GB page file leaves 3-4 GB (the crash), 16 GB leaves 9-10 GB. Two games
at once on this PC (an accident of two agents) pushed Windows to grow the file
until the limit read 63-64.8 GB, and neither crashed; the limit is not fixed at
42.9 GB in practice, which is why the same build both crashed and survived. The setting is the user's to make; no preset depends on it.

## The clamp's barriers, priced (2026-11-29)

4,598 of the frame's 4,725 indirect executions are each bounded by a compute
dispatch between two "wait for every earlier shader write" barriers. The list
above had it that the first wait could name only the buffers the clamp reads
and charges, and be cheaper than a wait on every shader write. It is correct,
and it is not cheaper.

The change (`D:\rdna-narrow`, commit `921af34`, `VICTORY_NARROW_BARRIERS=1`):
when the clamp reads a named argument buffer, a count buffer and the budget,
its first barrier becomes one UAV barrier per buffer read (1–3 entries) instead
of the single all-UAV wait. The second stays global, because it also orders the
budget's atomics for the end-of-list copy and the clamp's scratch for the draws.

Same diag binary (`target/x86_64-pc-windows-gnu/diag/victory.exe`, built
21:01), same config, same save, 640 s runs; median of the last 25 frame lines
with 1,000+ draws:

| | switch off | switch on |
|---|---|---|
| fps median | **7.00** (143 ms) | **6.40** (156 ms) |
| preparing | 85.0 ms | 94.2 ms |
| copying back | 50.6 ms / 15.9 MB | 53.0 ms / 16.0 MB |
| draws | 3,903 | 3,950 |
| card busy | ~93 % (10.9 ms nothing queued) | ~95 % (8.3 ms nothing queued) |

**9 % slower with the waits narrowed.** The session drifted under the other
agents' runs — the switch-off half, repeated 20 minutes later, read 6.50 fps
(154 ms, 3,890 draws) — so one clean pair is not precise to a few percent. It
is still the wrong sign: if the breadth of the all-UAV wait were the cost,
ordering three buffers instead of every shader write could not lose 13 ms.

The arithmetic points the same way. Narrowing adds up to two barrier *entries*
per clamp — 4,598 × 2 ≈ 9,000 more a frame — and 13 ms / 9,000 ≈ 1.4 µs an
entry. What the card pays is per barrier entry, not per buffer named, so a
cheaper wait would have to be a fewer-entry one; the second wait cannot go (the
budget and the scratch need it), and the clamp has no room left there.

The repeat never reached the world: another agent's title launched in the same
second (window closed after 37 s). The upper bound, both waits compiled out,
was built for the same reason it could not be run — every later slot had two
`victory.exe` or a `cargo test` binary beside it. In a quiet session that
number is one run: the diagnostics build's `VICTORY_BARRIER_TEST=indirect`
drops both waits (timing only; a shader may then read what is not finished).

**Not taken**: nothing is shipped and no preset changes. What it leaves
standing is item 3: the 4,725 individual indirect executions at ~27 µs each,
which merging records into windows would cut, once the culling passes have
finished writing the arguments.



## The card's memory: 1.3 GB over budget, and what sits in the PC's (2026-11-29)

Item B of the backlog asked: does the card read, every frame, from the PC's
memory (UPLOAD and emulated heaps, or resources the system demoted because
the process is over its VRAM budget), and is that why a command costs 27 us?

**Measured from a clean run** of the playing preset (`logs/victory-20261128-221513.log`,
the 0100+0102-on half of the evening's A/B, Chapter I boat, 6.60 fps median of
the last 25 frame lines with 1,000+ draws, 3,721 draws):

| The card as the system counts it | MB |
|---|---:|
| budget (it was 7,365 at startup and the system lowered it during play) | **6,432** |
| in use | **7,767** — **1,335 over** |
| the PC's memory shared with the card, in use (of 15,575) | 6,546 |
| our blocks of texture memory | 2,880 |
| ... of which a texture holds a piece | 1,324 — **1,556 MB of block memory holds no texel** |
| host copies the host renders to or writes | 2,952 |
| title buffers' copies on the card (cap 512 MB) | 506 |
| windows outside buffers, in the PC's memory | 1,577 (all of them) |
| title-memory-by-address copies in the PC's memory | 0 of 3 |

**What the per-command path reads is not in the PC's memory.**

- Indirect arguments and counts of title buffers of 1 MiB and more have card
  copies: 506 MB of a 512 MB cap; 10 buffers (38 MB) were turned down when the
  cap filled (`no card copy for a title buffer ...`), so small argument and
  count buffers still live in the PC's memory by design
  (`VICTORY_CARD_BUFFERS_MIN_KB=1024`).
- The clamp's own scratch is device-local by construction (`indirect.rs`'s
  header), and each list's indirect-work budget is in the card's memory by
  default (`VICTORY_INDIRECT_CARD_BUDGET`, on): the atomics the clamp charges
  it with do not cross the bus.
- BVH and structures read by address: 0 of 3 copies in the PC's memory
  (`title memory by address: of the 3 copies, 0 in the PC's memory`).
- Textures: `DEFAULT` heaps unless `VICTORY_TEXTURES_IN_PC` puts them elsewhere
  (the preset turns that off).

**What is in the PC's memory and read by shaders every frame is the windows
outside buffers, 1,577 MB**: every vertex, index and constant fetch from the
title's own allocator crosses the bus. Two switches put them on the card —
`VICTORY_CARD_WINDOWS_MB` (a card copy) and `VICTORY_WINDOWS_BAR_MB` (the
ReBAR path, `D3D12_HEAP_TYPE_GPU_UPLOAD`, the CPU fills it through the bus) —
both 0 by default, and both refused while the process is over its budget:
`window_room_for` and `card_room_for` want a fifth of the budget free.

**Why it is over.** The preset's `VICTORY_TEXTURE_BUDGET_MB=4608` is a hard cap
that never consults the WDDM budget: `resource::room` returns `filled < limit`
before it looks at `used`. The render targets' host copies (2,952 MB) are under
no texture cap at all. 4,608 + 2,952 + 506 already exceed the 6,432 MB the
system allows the process, so the process runs over budget by design and the
video memory manager is free to demote; nothing in the runtime asks it to.

**What is not explained by this.** The 4,725 indirect executions at ~27 us do
not read their arguments, counts, budget or scratch from the PC's memory. The
windows are the only shader-read bytes left there (1,577 MB of their pages
ever copied; 1,536 MB of them shown by descriptor slots and 1,532 MB held by
lists), and moving them needs room that the card does not have today. So item B's hypothesis is half right: system memory is read
every frame, but by vertices and constants, not by the indirect records.

### What changed in the build (instrumentation only)

- `copystat`: a `residency` line with the memory line (every ~5 s): budget,
  use, over/under, texture blocks, how much of them holds no texel and how
  many of those blocks are whole (the rest is fragmentation, which only a
  move of textures gives back), render targets' host copies, card buffer
  copies, windows on the card, BVH arenas,
  the rest; the PC's shared memory in use; and title buffer copies in the PC's
  memory (which shaders read over the bus) against all alive.
- `host`: `mapped_card_supported` asked at startup, so every run's log says
  whether `D3D12_HEAP_TYPE_GPU_UPLOAD` (a resizable BAR) exists here at all.
  Before this, `card memory the CPU maps` was only asked when
  `VICTORY_WINDOWS_BAR_MB` was already set.

### Not taken, and the next two experiments

- **Compaction of the texture pool** (1,556 MB of block memory with no texel in
  it) is the one picture-neutral way to get under budget, and it is the largest
  single number here. It is not a one-session change: a moved texture needs its
  descriptor slots, placed addresses and pending lists rewritten.
- **Card windows** (`VICTORY_CARD_WINDOWS_MB` with a texture budget that leaves
  room) is the direct test of the per-vertex/constant bus reads. It trades
  texture residency for window residency, so it must be A/B'd with screenshots.
- **`VICTORY_CARD_BUFFERS_MIN_KB=64`** puts every small title buffer's copy on
  the card (arguments, counts, constants): picture-neutral, +VRAM, needs the
  same room.

No fps number is claimed: the change adds a log line and changes no work.

## The 4,725 indirect executions: what each one is, and merging them (2026-11-29)

The frame's biggest cost is per command: ~4,725 indirect executions at ~27 us
apiece. This section takes them apart (from the code, and from the run that
counted them), then measures two changes to their number: clamping a run of
records once, and executing a run of records in one call. Both are behind
`VICTORY_INDIRECT_MERGE`; the measurement and its A/B are at the end.

### The call shape the title uses

Every one of them is a **one-record call**: `ExecuteIndirect(signature, 1,
arguments, offset, null, 0)`. The title never passes a count buffer, and it
never asks for more than one record in a call. In the shipped preset
(`rx7600-rdna-quality`) the log line says so for a whole run:

```text
renderer port 1: indirect executions with arguments or count in place per frame:
  4225, of them 4225 clamped after every shader write before them
  (VICTORY_PORT_CONSTANTS_ORDER)
```

(`logs/victory-20261129-124252.log`; 4,225-4,320 in the other runs of that
day.) Two facts in one number: the title's arguments are read *in place* from
its own memory (renderer port 1, `VICTORY_PORT_CONSTANTS=1`), and every one
of them is clamped **alone**, right before it runs.

The four call kinds, by signature (PC argument numbering, `crates/victory-gpu/
src/list.rs` "ExecuteIndirect"): mesh dispatch (kind 10, stride 12) is the
bulk, dispatch (2, stride 12) is the compute passes' culling and tile lists,
draw (0, stride 16) and indexed draw (1, stride 24) are the rest. A captured
frame of the lit scene had 3,523 mesh, 948 dispatch and 338 draw executions
(`draw.rs`, `batches()`); at the boat the same day's frame line counted
4,225. All of them ask for **one** record, and all of them share one signature
per kind (the title creates four command signatures and reuses them).

### What one execution records, before and after the execution

`State::execute_indirect` (`crates/victory-gpu/src/draw.rs`) for one record
with in-place arguments and `VICTORY_PORT_CONSTANTS_ORDER=1`:

| Recorded | Count | Where |
|---|---|---|
| all-UAV barrier + scratch to `UNORDERED_ACCESS` | 2 barrier entries | `record_clamp_as` |
| clamp root signature, PSO, 5 root arguments | 7 calls | `record_clamp_as` |
| clamp dispatch, 1 group of 64 threads | 1 dispatch | `record_clamp_as` |
| all-UAV barrier + scratch to `INDIRECT_ARGUMENT` | 2 barrier entries | `record_clamp_as` |
| pipeline, root signature, heaps, root constants, root views, tables, vertex/index buffers, target states | ~10-40 calls | `prepare_pipeline` |
| `ExecuteIndirect(signature, 1, scratch, 0, null, 0)` | 1 execution | `execute_indirect` |

So a frame's 4,225 records are **4,225 clamp dispatches, ~16,900 barrier
entries and 4,225 one-record executions**, plus the binding calls (host side).
The two full waits per record are the ones the barrier experiment priced: the
first orders the title's argument writes before the clamp reads them, the
second orders the clamp's writes before the draw reads the record. Narrowing
them was measured slower ("The clamp's barriers, priced"), so they stay.

### Why the two existing mechanisms do nothing in this preset

`draw.rs` has two ways to clamp fewer times: a **batch** (one pass for every
execution until something writes arguments) and a **window** (a run of records
clamped ahead of their draws). Both are off here, for one reason:

```rust
let ordered = in_place && in_place_order();     // port 1 + ORDER=1: true
let alone = ordered && in_place_alone();        // true
if ordered { ... self.window = None; }
let windowed = ... && !ordered && ...;          // false
```

With the arguments in the title's memory, a clamp that runs *before* the
title's culling pass has written the record reads an older frame: that is the
POPIN bug (`POPIN.md`, runs pop-5/11/12/13/15: palms and trees missing for
runs of frames). The reaction was to clamp every in-place record alone, at its
own execution, after a wait for every write before it. The batch and the
window were disabled with it — the window for the same reason, but a window
has a property a batch does not: **it is opened at a draw**, after every
shader write before it, and it is only *later* draws that read what it
clamped. If every command that can write the arguments ends the window, the
order is the same as clamping each record alone.

That is what the merge does. A run of the title's records that a window clamps
(after the writes) is executed by **one** `ExecuteIndirect` with the run's
record count, recorded at the point where its first record would have been
(every other command flushes the run first, so nothing is reordered). The
records are already contiguous in the scratch buffer, `step` bytes apart, so
the call is `ExecuteIndirect(signature(kind, step), records, scratch, 0, null,
0)`.

### What that is worth, per run

For a run of `k` records, the frame records 1 clamp, 4 barrier entries, one
set of bindings and 1 execution instead of `k` of each. At the boat the runs
are the title's mesh-draw runs: the records of one mesh list are 32 bytes
apart in its argument buffer (2,173 of a frame's 3,349 in the run-87 capture;
283 are 16 apart, which starts a new run). A run is at most 64 records
(`WINDOW_MOST`) and doubles from 16, so a long list of mesh draws costs
ceil(n/64) executions.

`VICTORY_INDIRECT_MERGE`:
- **unset/0**: as before;
- **2**: the window under the ordered clamp only (one clamp for a run, each
  record executed alone) — separates the clamps from the executions;
- **1**: window and one execution for the run.

The frame line gains one line while it is on:

```text
indirect merge per frame: N executions for M records (x.y a call); runs by records: ...
```

### Measured: the windows pay, the one-call run does not

Same diag build (`b161419`), switch only, one game at a time through the
game-slot queue, at the boat (Chapter I); median of the last 25 frame lines
with 1,000+ draws. Configs `logs/indirect-run-{base,w2,m1}.toml` (copies of the
quality preset plus `VICTORY_INDIRECT_PROFILE=1`), runner
`logs/measure-indirect.sh`, raw numbers `logs/measure-indirect.log`, logs
`logs/victory-20261129-{144213,145323,150434,151537,152649,153753,154853}.log`.

| Run | `VICTORY_INDIRECT_MERGE` | fps | ms/frame | draws | executions | clamps: window / standalone |
|---|---|---|---|---|---|---|
| base1a | 0 (unset) | 6.40 | 157.4 | 3,234 | 3,693 | 0 / 3,733 |
| base1b | 0 | 8.30 | 119.8 | 3,833 | 3,916 | 0 / 4,178 |
| base1c | 0 | 6.60 | 152.1 | 3,850 | 3,838 | 0 / 4,243 |
| w2a | 2 | 7.40 | 135.7 | 3,875 | 4,264 | 1,248 / 3,015 |
| w2b | 2 | 9.20 | 108.2 | 3,751 | 4,125 | 1,215 / 3,057 |
| w2c | 2 | 9.30 | 108.0 | 3,942 | 4,110 | 1,228 / 3,029 |
| m1a | 1 | 9.00 | 111.3 | 3,850 | 4,301 | 1,250 / 3,066 |

- **The windows pay about 12 %.** At matching draw counts, base1c (3,850
draws) reads 6.60 fps / 152 ms against w2a's 7.40 / 136 at 3,875, and base1b
(3,833) reads 8.30 / 120 against w2b's 9.20 / 108 and w2c's 9.30 / 108 at
3,751-3,942. The card's busy time falls from 93-94 % to 88-89 %, and the CPU
reports *more* idle while the frame is shorter (nothing queued 9.5-10.5 ms to
11.9-14.9), so the time left the card's command stream: ~1,200 of the ~4,250
records a frame are now clamped once per run instead of once each, taking
~1,200 clamp dispatches, ~4,800 barrier entries and their waits out of the
frame. The medians (6.60 against 9.20) are not a 39 % claim: this machine's
11-minute runs of one build and scene span 6.40-8.30 fps, so only the
matched-draw pairs are quoted, and they all read +11-12 %.
- **The one-call run joins nothing.** `m1a`'s frame line says `1561 executions
for 1561 records (1.0 a call); runs by records: 1: 1,558`. The records are
contiguous in the title's buffer, but the title records other commands between
two executions (a pipeline, heaps, tables, vertex and index buffers per draw),
and every one of those flushes the held run, so every run is one record. Its
fps is the same as the windows alone (9.00 against 9.20/9.30) within the
machine's noise. `=1` stays available for a title that does execute runs back
to back; the shipped preset takes `=2`.
- **Nothing missing or doubled.** Pictures at 300 s and 450 s in the w2 and m1
runs (`logs/indirect-{w2a,m1a}-shot{1,2}.png`): both characters in the boat,
the bridge and its cranes, the shore's trees, the sailboat's mast on the left,
the water's sparkle. The base runs of this campaign took no pictures -- the
runner's process count saw the launcher's seven processes, so its "one game"
condition never held -- and the reference is the 300 s and 450 s picture of the
same save from the up12 campaign's base run (pictures at 13:05 and 13:09) (`logs/shot-base1-{1,2}.png`), which shows
the same scene.
- **The alias copies do not move**: 84-86 a frame for 57 distinct views in
every run, 1,185-1,193 binds still needing none (below).

A note on the runs: the campaign's own gate was wrong (it counted every
`victory.exe` the launcher starts, so a run was always "dirty"), so each
config ran three times in a row instead of the planned A/B/A/B. The repeats are
used as samples here, and the m1 side has one run before the slot was handed
back to the queue.

### The 84 alias copies a frame: counted, not removed

The frame also makes 84-86 **alias copies** (13 ms of a 157 ms frame): a drawn
texture is an alias of another texture -- a placed `R9G9B9E5` view of a
compute-written `R32_UINT` one -- and the copy converts every level and layer
into the view's own texture on the copy queue. The instrumentation separates
copies from the views they are for (`alias_line`; `ALIASED`/`ALIAS_PAIRS` in
`texture.rs`, fed by `host.rs`'s `alias_source_changed`): 84-86 copies for
**57 distinct (view, source) pairs** in every run. The ~27 extra are the same
view copied again by another list in the same frame (the per-list cache already
avoids repeats inside a list), so a frame-wide cache would remove at most a
third of them (~4 ms), and only where the source was not written between the
two lists, which needs a validity check per list. The copies themselves cannot
go while the view's format differs from the source's; that would be a shader
translation change, not a port. 1,185-1,193 buffer views a frame still need no
copy at all. **Not attempted; no fps claimed.**

## Texture memory: the 1,556 MB with no texel, and small mips when full (2026-11-29)

The residency line (rdna 0113; "The card's memory: 1.3 GB over budget" above)
puts the card **1,335 MB over its 6,432 MB budget**, and says that
**1,556 MB of the 2,880 MB of texture block memory holds no texel**. The line
splits that number: whole free blocks, which the pool's spare rule can give
back at once, and free pieces scattered through used blocks ("fragmentation"),
which only a move of textures gives back. `crate::pool` cuts every host copy of
a texture the title fills from 64 MiB blocks. A piece is given back when the
last reference to its host copy goes (an object of ours the texture holds says
so); a copy a descriptor slot or a pending list holds is not given back, and at
the boat nearly every copy was held by one of the two.

Three changes, one switch each (rdna 0135):

### `VICTORY_TEXTURE_FIT`: size classes and the tightest hole

Pieces were cut at the size asked and given back at the size of the ask that
made them, in the first block with a hole. Two asks of 1,760,000 and 1,800,000
bytes therefore left holes neither could use again, and the blocks filled with
slivers: the 1,556 MB.

- **1** (recommended): the ask is rounded up to a class, the next 1/16 of the
  power of two above it (4 KiB floor), and the piece is
  cut from the hole that leaves the least over, across every block that may be
  used. A piece given back is then the size the next ask of its kind rounds
  to, and the tightest fit leaves slivers too small to matter.
- **2**: the tightest hole, at the size asked (no rounding).
- unset/**0**: as before.

The class arithmetic and the placement are unit-tested
(`pool::tests::classes_round_up_to_a_sixteenth_of_a_power_of_two`,
`best_fit_takes_the_hole_that_leaves_the_least`): a class is its own class
(so a freed piece is taken again by the next ask of its kind), the largest
rounding is at most 12.5 % (6.25 % in the middle of a power; a 4 KiB ask
rounds to 4 KiB, and a 1,026-4,096 byte ask by at most 512 bytes), and of two
holes the one leaving 10 bytes is taken before the one leaving 20.

### `VICTORY_TEXTURE_REPACK`: drain the emptiest block

While the card is over its budget (the residency line's own test), once a
second:

1. the pool picks the block with the least in it, if at most 32 MiB of it is
   taken, and marks it **draining**: no piece is cut from it until the drain is
   over, so the copies made meanwhile land in other blocks' free pieces;
2. every host copy in it that the title fills, that the host never wrote
   (a render target's pixels exist in its copy alone and cannot be made again),
   that nothing used for 2 s, and that **no pending list holds**
   (`references(&host.texture) == 1`) is taken out, as `promote_from_pc` takes
   one; its descriptor slots are made due again
   (`descriptor::host::reupload`) and the next texture pass makes the copy in
   another block;
3. the old copies are retired behind the submissions that were running when
   they were made (`host::retire`), so a list that recorded one is safe; the
   old pieces rest 2.5 s, as every piece does, and then join.

When the block is whole free the pool's spare rule (2 blocks; the
`VICTORY_SPARE_SCALE` cap is the VRAM residency chat's, not this work's) lets it
go. At most 16 MiB of copies move a second, so a drain takes a few passes; the
log's `repack:` trail says how many moved and how the block count changed.

### `VICTORY_SMALL_WHEN_FULL`: small mips, not a black or wrong texture

Port of trustno1-coder/VIctory-NVIDIA #2493, adapted to this tree (which
already clamps a view to the levels its host copy has: `from_base`'s
`own_mips`, from the held-levels work). While the card has no room, a texture
that cannot be admitted whole is made from its **small levels** and its slot
shows it — blurred, not the neutral texture (black surfaces indoors) or the one
it showed before (wrong textures, the whole world in long sessions):

- the level it begins at (`resource::small_base`) is the first level whose
  levels from it on take at most `VICTORY_SMALL_COPY_KB` (256 KiB by default)
  of the console layout, at a level the host can have as level 0 (2D, one
  layer, whole block-compressed blocks);
- `small_room` keeps small copies being made while the card, less the free part
  of the texture blocks, is under 97 % of its budget — counted without that
  part the card stood at 99 % with 1.7 GB free in the blocks and not one copy
  was made (#2493, run lt3);
- with room again, `grow_small` lets up to 64 MiB of them a pass grow back:
  the small copy is replaced by one with the levels its views ask for
  (`want_level`'s path: the old copy serves the slots until the new upload has
  run), so a texture that fit when the world loaded is whole again later.

The mip arithmetic is unit-tested
(`resource::tests::a_small_copy_keeps_only_the_small_levels`): a 2048x2048 BC7
chain (a byte a texel) within 256 KiB starts at level 3 (64 KiB on), never at
level 0, at a level `base_level` accepts; 64 KiB starts it higher; a texture of
one level is not cut. The descriptor side already clamps a view of a 4-level
copy that asks for 12 to the 4 it has.

### Measured: one block freed, the rest within the scene's own spread

Same diag build (`cd593e6`, the patch below), switches only, one game at a
time through the game-slot queue booking `texmem`, at the boat (Chapter I);
median of the last 25 frame lines with 1,000+ draws. Configs
`logs/rdna-config.texmem-{base,on}.toml` (copies of the quality preset plus the
three switches; `on` ran `VICTORY_TEXTURE_FIT=1` for the first two runs and
`=2` for the rest, changed in place at 18:49), runner
`logs/measure-texmem.sh`, raw numbers `logs/measure-texmem.log`, game logs
`logs/victory-20261129-{175158,180409,181508,182705,183819,184924,190025,191122,192232}.log`,
pictures `logs/texmem-base1-shot1.png`, `logs/texmem-on2-shot{1,2}.png` and
`logs/texmem-on3-shot1.png`.

The residency line's texture part: blocks, of them in no texture (whole free
blocks in brackets), card over budget.

| Run | switches | fps | ms | draws | blocks MB | in no texture | over budget |
|---|---|---|---|---|---|---|---|
| base1 | off | 7.60 | 107.2 | 3,684 | 2,688 (42 blocks) | 1,310 (48.7 %) | 1,050 / 6,491 |
| on1a | 1,1,1 (classes) | 7.00 | 118.6 | 4,131 | 2,880 (45) | 1,511 (52.5 %) | 1,219 / 6,639 |
| on1b | 1,1,1 (classes) | 8.10 | 101.8 | 3,909 | 2,816 (44) | 1,477 (52.5 %) | 943 / 6,668 |
| base2a | off | 5.60 | 135.9 | 3,924 | 2,816 (44) | 1,447 (51.4 %) | 1,070 / 6,495 |
| base2b | off | 5.60 | 141.5 | 3,892 | 2,880 (45) | 1,511 (52.5 %) | 1,946 / 5,803 |
| on2 | 2,1,1 (exact) | 7.00 | 119.1 | 3,912 | 2,816 (44) | 1,436 (51.0 %) | 1,149 / 6,520 |
| base3 | off | 7.10 | 115.3 | 3,867 | 3,200 (50) | 1,851 (57.8 %) | 1,596 / 6,524 |
| on3a (dirty) | 2,1,1 (exact) | 6.60 | 124.3 | 3,915 | 2,624 (41) | 1,262 (48.1 %) | 987 / 6,504 |
| on3b (dirty) | 2,1,1 (exact) | 6.80 | 117.9 | 3,932 | 2,816 (44) | 1,448 (51.4 %) | 1,220 / 6,476 |

Every run has both whole free blocks free (2 blocks, 128 MB) — the spare rule
releases them at once, and the drain only frees the third.

- **One block freed at matched work.** At 3,892-3,924 draws the base holds 45
  blocks with 1,447-1,511 MB in no texture; `on2` (exact best fit + drain)
  holds 44 with 1,436 MB — one 64 MiB block back and 11-75 MB less in no
  texture, and the drain moved 473 idle copies (34 MB) out of the blocks that
  were full. The classes (`FIT=1`) held 44 blocks too but with 1,477 MB in no
  texture at 3,909 draws: rounding a 5.8 MB mip 0 up to 6.3 MB is not worth
  it in this scene, which is why `FIT=2` is the mode this page keeps.
- **The last pair is wider, and it is the one that cannot be trusted.** The
  last baseline run (`base3`, 3,867 draws) held 50 blocks with 1,851 MB in no
  texture; the two `on3` runs, interrupted by another worktree's game, held 41
  blocks (2,624 MB, 1,262 MB in no texture) at 3,915 draws and 44 (2,816 MB)
  at 3,932: 576 MB fewer blocks in the first, 384 in the second, at the most
  draws of the campaign. Both `on3` runs are `dirty=1`, and the baseline arm
  alone spans 42-50 blocks (2,688 MB at `base1`'s 3,684 draws up to `base3`'s
  3,200 at 3,867), which is as wide as the gap between the arms. So the
  direction is right — the exact fit and the drain keep the count at the low
  end — but neither pair is tight enough to claim more than the one block of
  `on2`.
- **fps is the scene's, not the switch's.** The clean pair is 7.10 (`base3`)
  and 7.00 (`on2`); across the campaign the baseline gave 5.60-7.60 and the
  switch runs 6.60-8.10 at 3,867-4,131 draws. The spread of one arm (5.60-7.60
  fps, 35 %) is wider than any difference between arms: nothing in this run
  says the switches cost or save a frame.
- **The small levels never fired at the boat**: 0 made small, 0 grown (115
  `small levels` lines, all `0`). The title's stream at the boat leaves the
  pool room for everything it asks for — the block waste is the pieces, not
  admission — so #2493's path needs a scene that fills the card (city,
  interiors) to show; the arithmetic is unit-tested, the game side is not
  proven.
- **`VICTORY_SMALL_WHEN_FULL` stays off by default, and none of the three is
  in `rx7600-rdna-quality`**: the drain frees one block at the boat (a fair
  cost for a pass of 473 copy moves), the exact best fit is a wash, and the
  small levels could not be measured here. The next measurement is the city
  with `FIT=2` and `VICTORY_SMALL_WHEN_FULL=1` against `FIT=0`, at 10 minutes
  a run, watching `small levels ... since the start` and `device removals`.

Other worktrees' `victory.exe` runs counted as `dirty` for most of the
campaign: two `translate` jobs early (18:04-18:08, base1 and on1a), and other
chats' games for both `on3` runs (the render-target chat's `D:\\VIctory-RDNA-rtmem`
launched at 19:33:39, just as the retry ended). The runs are marked by their
`dirty=1` in `logs/measure-texmem.log`: `on2` and `base3` are the clean pair. No device removal in any run; one "no
room" line in each (the card is over budget from the start).

## The windows the card reads: which are hot, and putting the hot ones on the card (2026-11-29)

The account above says what is in the PC's memory and read over the bus every
frame: 1,577 MB of windows outside buffers, the title's own vertex, index and
constant data. The two switches that would move them (`VICTORY_CARD_WINDOWS_MB`
and the resizable BAR's `VICTORY_WINDOWS_BAR_MB`) did nothing on this PC: both
asked a fifth of the card's budget free, and the process runs 1.3 GB over it,
so every window was refused. Two questions follow, and this section answers the
first from the code and the second from a run: **which** windows are hot, and
does moving only those pay?

### The account: per window, what the card reads and what the host rewrites

`VICTORY_WINDOW_HOT=1` counts, for every window outside buffers, between two
frame lines:

| Counted | Where | What it is |
|---|---|---|
| binds | `Shadow::refresh` | draws (and dispatches) that bound a range of the window |
| read | `Shadow::refresh` | the bytes those binds asked for, summed: the bound range's length per bind, the most the card can read of it that frame |
| filled | `Shadow::update` | the bytes the host copied into it from title memory, as the write watch found the title's writes |

The frame line prints the windows ranked by **bytes read x draws**, with the
eight hottest named:

```text
windows the card reads per frame: N alive (M MB, K of them on the card in C MB);
  R were read: X MB in D draws, Y MB filled; the hottest by bytes read x draws:
  0x...: 4 MB read in 12 draws, 0 KiB filled, PC; ...
```

The bound length is an upper bound on what a draw reads -- a vertex buffer
view is bound whole, and the vertex cache reads less of it -- so the rank is a
rank of what the card may touch, not a count of transactions.

### The placement: the hot, rarely-written ones in the card's memory

`VICTORY_CARD_WINDOWS_HOT_MB=N` gives those windows a small cap of their own,
and it is spent **while the card is over its budget too**: what it moves is
read over the bus every frame, and the cap is the most these windows may take
the card past its budget by. A window goes there only if the account found it
read at least `VICTORY_WINDOW_HOT_KB` (default 512 KiB) a frame and filled at
most `VICTORY_WINDOW_HOT_FILL_KB` (default 128 KiB) a frame: a window the title
rewrites every frame would cost a copy over the bus every frame, which is what
it costs today, only with more steps.

There are three ways onto the card, all with the same correctness rule:

- **At creation**, where the last accounts saw a window hot and rarely written
  (a hint, kept for 60 accounts). It is made with a card side and a CPU side
  from its first bind.
- **Promotion** of a window that is already hot: it is rebuilt under the same
  key with a card side, while no descriptor slot views its buffer (a slot shows
  the buffer it was made with until the title writes the slot again). A list in
  the air is safe here: it bound the old buffer, reads the bytes it was
  prepared with from it, and its own hold keeps that buffer alive.
- **Demotion**: a window on the card that turns out to be filled more than four
  times the ceiling, twice in a row, goes back to the PC's memory.

Copy on change is the existing card-copy path (`Shadow::card`): the CPU's side
takes title memory as before, the ranges that changed in it go up before the
next submission (`Host::card_before`), and no snapshot or compare is made of a
window, because shaders do not write windows. The rule that makes it safe is
that **a window put on the card starts with no page taken**: its first refresh
takes every page of the bound range from title memory, and every byte it took
goes to the card's side before the draw that reads it. A card side is never a
frame of stale vertices, which would be wrong geometry.

Moving a window does not shrink the PC's memory: the CPU's side stays, because
that is what the title's writes land in. The hot cap buys bus reads, not VRAM.

### The budget: a line, not a wall

`window_room_for` and `window_mapped_for` asked a fifth of the card's budget
free, and on a PC 1,335 MB over it that refused every window, whatever their
cap. They now place while the card's use stays under **budget + the windows'
own cap** (the cold switch: `VICTORY_CARD_WINDOWS_MB`) or **budget + the hot
cap** (the hot one), and say once, with the numbers, when they refuse.

`VICTORY_WINDOWS_BAR_MB` is the only path that would let the CPU fill a window
in card memory (`D3D12_HEAP_TYPE_GPU_UPLOAD`, a resizable BAR). This PC has no
such heap -- `card memory the CPU maps supported=false` in both runs of
2026-11-29 16:27 and 16:38 -- so the switch logs that once and falls back to
the copy path automatically; with a BIOS setting and a driver that offer it,
the same switch places windows in BAR memory instead.

### What the A/B measures

One diag build (`D:\VIctory-RDNA-pcie`, branch `pcie`), switch only, same
preset and save (Chapter I, the boat), one game at a time through the game-slot
queue: A is the account alone, B is the account plus
`VICTORY_CARD_WINDOWS_HOT_MB=384`, interleaved A/B/A/B/A/B in one booking.
`scripts/pciereport.py` reads each log's fps (median of the last 25 frame lines
with 1,000+ draws), preparing time, the card's busy share, the residency line,
the window account and the promotions, and pictures are taken at 300 s and
450 s in each run to check that nothing is missing, doubled or flickering.

### What the A/B made of it

**Not measured yet: the shared game slot has not given the campaign a booking
that ran.** The account and the placement are built and unit-tested; the
campaign is written and back in the queue (the game-slot estimate for the
booking was 85 minutes behind `prepare`, `correct` and `bench`, so the numbers
land after those runs, not in this pass).

What is settled without the game:

- the patch compiles (`cargo check -p victory-gpu --features diagnostics`, diag
  build of `victory.exe`), and the suite is 535 passed, 2 failed in one run, 537 passed, 0 failed in
  another on the same commit `f87fd7aa` (`logs/test-audit7.log`) -- it is
  flaky, not red -- the failures are
  `timeline::report::tests::real_waits_are_recorded_with_who_ended_them` and
  `watch::tests::a_block_just_written_rests`, both from journals that are one
  per process; the first failed on the bare base too (patch 0113) because it
  asked for a symbol name DbgHelp cannot read from a GNU build, and 0161 fixes
  that -- with 39 ignored;
- `mod hot_tests` pins the five rules the correctness rests on: the rank by
  bytes read x draws (and that a window filled past the ceiling is never
  picked), the budget line (`window_line` = budget + the cap), promotion once
  per window, and that a window put on the card starts with every page
  uncopied, so its first refresh takes the whole bound range from title
  memory;
- the series applies in order: 0130 -> 0132 -> 0133 -> 0135.

**Status: rdna 0132, both switches off by default.** No number in this section
is a measurement yet. When the booking runs, `logs/measure-pcie.log` carries the
six runs, `scripts/pciereport.py <log>` the per-run numbers (fps median of the
last 25 frame lines with 1,000+ draws, preparing ms, card busy, the residency
line, the window account, the promotions) and
`logs/pcie-{a1,b1,a2,b2,a3,b3}-shot{1,2}.png` the pictures taken 300 s and
450 s into each run; the table and the verdict belong here.


## The card's render targets: the inventory, and what the console asks (2026-11-29)

"The card's memory" left the largest number unattributed: **the host copies of
the title's render targets**, which the census line reports as "host copies the
host writes" and nothing else names. The question this campaign was given was
what they are, and whether any of it is ours to give back.

### The inventory

`resource::target_inventory` walks the title textures that have a host copy,
keeps the ones the host renders to or writes (and those of textures the title
fills that the host has copied into), and groups them by **kind** — colour
target, depth, unordered access only, and whether it carries a colour twin — and
by **shape**: width, height, and the host copy's format against the title's own.
Each group carries three numbers: what **the host gives** it (the copies and
their twins), what their **first level alone** would take in the host's format
(so a chain that is mostly higher mips shows), and what **the console's own
layout** asks for the same descriptions (so a copy wider than the console's
shows). It is printed every twelfth memory line, about a minute, in a
diagnostics build; `scripts/rtmemreport.py` reads it back with the residency
line and the frame.

Boat, Chapter I, `victory-20261129-193339.log`, its 00:45 UTC memory line:

| kind | shape | copies | the host gives | first level alone |
|---|---|---:|---:|---:|
| colour (28, R8G8B8A8_UNORM) | 2,572×1,447 | 11 | 175 MB | 157 MB |
| colour (42) | 2,572×1,447 | 9 | 143 MB | 128 MB |
| colour (3) | 2,572×1,447 | 2 | 118 MB | 114 MB |
| colour (28) | 2,048×2,048 | 5 | 102 MB | 80 MB |
| colour (28) | 3,840×2,160 | 3 | 96 MB | 95 MB |
| colour (10, R16G16B16A16_FLOAT) | 2,572×1,447 | 3 | 91 MB | 85 MB |
| unordered access only (10) | 2,572×1,447 | 3 | 91 MB | 85 MB |
| unordered access only (42) | 2,572×1,447 | 5 | 79 MB | 71 MB |
| colour (17) | 2,572×1,447 | 2 | 61 MB | 57 MB |
| depth (19, D32_FLOAT_S8X24) | 2,572×1,447 | 3 | 61 MB | 85 MB |
| unordered access only (26) | 2,572×1,447 | 3 | 53 MB | 43 MB |
| unordered access only (71) | 5,808×5,808 | 3 | 52 MB | 48 MB |
| depth + colour twin (53) | 2,048×2,048 | 3 | 49 MB | 24 MB |
| colour (24) | 2,572×1,447 | 3 | 48 MB | 43 MB |
| colour (26) | 2,572×1,447 | 3 | 48 MB | 43 MB |
| depth + colour twin (53) | 512×512 | 16 | 46 MB | 22 MB |
| **the sixteen largest groups** | | **77** | **1,313 MB** | |
| **all of them** | | **731** | **3,028 MB** | **2,680 MB** |

The console's own layout asks **2,782 MB** for the same descriptions: the host
gives them **246 MB more, 8.8 %**. Of that, 81 MB is the twins (below). The one
row whose first level comes out larger than the host's copy is a depth whose
description carries samples the host's copy does not; no row is at a size the
title did not ask for.

### Is any of it ours?

Four candidates, each checked in the code and in the run:

**1. Targets at the full 4K output while the title draws at 0.67 — none.**
`host_texture_as` takes the title's description and changes only the layout, the
alignment, the flags and the format (`pc_format`, `target_format`); width,
height, depth, levels and samples are the title's own, so a host copy never
holds more texels than the texture the title asked for. The scene is
2,572×1,447 (0.6698 × 3,840 by 0.6699 × 2,160) and every scene row in the table
is that shape. The run's 4K rows are **three colour copies at 3,840×2,160, 96 MB,
95 MB of it in their first level** — the interface layer's surface, which the
title draws at output size on purpose (the HUD's size is why the preset insists
on 4K output at all). No 4K depth row exists.

**2. Duplicate copies — 81 MB.** The colour twins of depth textures (the console
writes unordered access into the depth texture itself; D3D12 will not) are all
the host adds to the target set: `twins of depth textures: 81 MB` at the boat,
56 MB in the 22:03 run. The 84-86 "alias copies" a frame are copies **into**
textures the title fills (69 MB of them) — a copy-queue cost, not a second
target. The snapshot buffers (157 MB) are the shadow system's copies of written
ranges in the PC's memory, not render targets.

**3. Transient targets that could share memory — 206 MB, and no switch for it.**
`0 of them placed`: the title's targets are committed allocations, it asks for
fresh memory for each, as it does on the console. But the aliasing counter —
a target made in memory another live target already lay in — **reads 208 copies
and 206 MB**: the title *does* alias, and the host, which cannot overlay a live
copy, gives each of those 206 MB of its own. Overlaying them needs lifetimes the
host's pool does not track; that is an allocator change, not a switch, and it
belongs with the pool (this row hands it over rather than landing a half of it).

**4. Formats wider than the console's — not in the boat's targets.** The
console's 16-bit depth with stencil (`118`-`120`, 3 bytes a texel) has no PC
format, so `pc_format` maps it to 24-bit depth with stencil (4 bytes). No target
row in this run is format 118, 119 or 120 — the scene depth is format 19 on
both sides — and `the host does not render to this format` appears in no log, so
`target_format`'s stand-ins (B5G5R5A1, B4G4R4A4, R9G9B9E5) are not in use
either. The console column totals the whole difference at 246 MB, 81 MB of it
twins.

### What that means for the budget

The same line reads: **budget 6,406 MB, in use 7,710 MB, over by 1,304 MB, 0 MB
free.** The inventory accounts for most of it directly — `host copies the host
writes 2,962 MB` a few seconds earlier is the same set the inventory counts at
3,028 MB — and the rest is `our blocks of textures 2,816 MB (1,458 MB of them in
no texture, 2 whole blocks of it)`, `title buffer copies on the card 512 MB`,
`windows 80 MB`, `BVH arenas 80 MB`, `the rest (swap chain, pipelines, placed
title memory) 1,259 MB`. Against a 6,406 MB budget, the targets are 3,028 MB
(39 %), nearly all of it the title's own descriptions at the console's own
shapes; the reclaimable parts of them are the 206 MB of aliased copies (the
pool's) and 81 MB of forced twins. **The lever that makes the card fit is
elsewhere:** 1,458 MB of texture blocks holding no texel (the texture-memory
chat's) and the preset's 4,608 MB texture cap against a 6,406 MB budget (the
residency chat's). Cutting targets cannot close 1,304 MB.

### What shipped

`patches/rdna/0137`, instrumentation only: `resource::target_inventory`,
`target_inventory_line` (the `targets:` lines every twelfth memory line), the
`ALIASED` counters fed where a host copy is made over a live target,
`scripts/rtmemreport.py` to read them with the residency line and the frame, and
a unit test for the first-level arithmetic. **No switch, no preset change, no
fps claimed.**

One run at the boat, 600 s, `logs/victory-20261129-193339.log`: **7.00 fps
(143 ms) median over the last 25 world frame lines, 3,917 draws, preparing
115 ms** — inside the boat's own 5.60-8.10 spread, so it says nothing about the
inventory's cost beyond it being unmeasurable at this frame rate. Pictures at
300 s and 450 s, `logs/rtmem-inv-shot1.png` and `-shot2.png`, the same moments
the other campaigns use. **There was no A/B/A/B/A/B because there was no switch
to compare**: the four candidates are three absences and one allocator change,
and interleaving a run with itself measures nothing. The slot was handed back
after 14 minutes rather than held for the 150 booked.

Handed over: the 206 MB of aliased copies and the 81 MB of twins to the pool
(`memreport`/`texmem`), the empty blocks and the cap to `residency`.

## A repeatable benchmark: a window in frames, an input tape, a quiet PC (2026-11-30)

Every chat measured speed as the median of the last 25 frame-log lines with
1,000+ draws in Chapter I (the boat). One unchanged build spans 5.6-8.5 fps
between runs, so a gain under about 30 % (7.0 to 9.1) is inside what the build
does by itself. This section is the account of where that spread comes from,
and the benchmark that removes it: `VICTORY_BENCH` in the runtime,
`VICTORY_INPUT_RECORD`/`REPLAY` in the input module, and `scripts/bench.py`.

### The metric's own noise: each line is a one-second mean

The frame line is made once a second from `Meter::frame`
(`crates/victory-gpu/src/host.rs`): `since` and `frames` are reset every
second, and the line printed every fifth second is `frames / elapsed` of the
**last second only**, not of the five since the report before. At the boat
that is about seven frames: at 7 fps one line is one sample of seven frames,
and the median of 25 lines is the median of 25 such samples, spread over the
scene's last two minutes. (Marvisak/VIctory #3847's review found the same
thing in the same line: "each logged report covers only the last >=1 s window
before it, not the 5 s since the previous report".)

The line now ends with the whole period's own figure, so every existing
reader gets a seven-times longer sample for free:

```text
7.2 fps, 138.4 ms/frame (...), 3712 draws/frame, ...; 5.0 s since the last report: 7.30 fps, 137.0 ms/frame
```

### The scene moves under the metric

| Measured over 98 runs that reached the world | Result |
|---|---|
| fps, today's metric, between runs | 0.20-9.30 (median 6.25) |
| one run's own 25 lines, spread | 0.10-9.40 fps (mean 2.33) |
| draws/frame in one run's own 25 lines, spread | 17-23 % of the median (six boat runs, one preset) |
| median draws/frame between those six runs | 3,867-3,932 (1.7 %) |
| correlation of a run's draws with its fps | -0.38 |
| correlation of a run's preparing with its fps | **-0.49** |

So: the last 25 lines are the same *scene* (their medians agree to 1.7 %), but
the individual lines are different frames of a scene that drifts - the boat
moves, the title streams, and `VICTORY_KEYS` presses at wall-clock seconds, so
a run 5 % slower slices the cutscenes at different frames.

### The gap between runs is the host's preparing time, not the card

Of the 98 runs, 48 measured 3,800-4,000 draws/frame - one scene:

| | lowest | highest | spread |
|---|---|---|---|
| fps (today's metric) | 4.6 | 9.3 | 4.7 |
| frame time | 217.4 ms | 107.5 ms | 109.9 ms |
| preparing (copies + texture refreshes) | 155.0 ms | 42.6 ms | **112.4 ms** |

The preparing spread is the frame-time spread: what differs between two runs
of one build on this scene is how long the *host* spends preparing
submissions (title-memory copies and texture refreshes, both CPU-side; other
processes and page state move them), not what the card draws. A benchmark
that does not hold that still measures the PC's other work.

### What the runtime does now

- **`VICTORY_BENCH=<warm>,<window>`** - frames, not seconds. The world is
  reached at the first presented frame with 1,000+ draws; `warm` frames after
  it are warm-up; the next `window` are measured, however fast they run. At
  the end one line carries exactly those frames and the process exits
  (`VICTORY_BENCH_EXIT=0` keeps it running):

  ```text
  bench: 900 frames in 121.44 s, 7.41 fps, 135.0 ms/frame, 3912 draws/frame, 108.2 ms preparing, 93% card busy, 600 frames of warm-up
  ```

  `VICTORY_BENCH` alone means 600,900. The line's fps is frames over the
  window's own wall time; preparing and card busy are accumulated per frame
  from the same counters the frame line prints.
- **`VICTORY_INPUT_RECORD=<file>`** writes, per presented frame, the pad, key
  and mouse state the title sees, whenever it changes, from the frame the
  world is reached at (`# world <frame>` in the file).
- **`VICTORY_INPUT_REPLAY=<file>`** returns those states **by frame**, rebased
  on the frame *this* run reached the world at. Before the world it passes
  the host's input through, so `VICTORY_KEYS` still gets through the account
  picker; after it, frame `world + k` always gets the recording's frame
  `world + k`. The load's duration and the frame rate no longer decide what
  the scene does. A tape that cannot be read refuses the run (exit 2) rather
  than measuring with live input.
- **`scripts/bench.py`** holds the game slot once for a whole booking, runs
  one throwaway warm-up launch (the first launch after a build translates
  shaders), interleaves A B B A so drift hits both arms equally, refuses to
  start while another `victory.exe`/`cargo.exe`/`rustc.exe` runs (and marks a
  run void if one appears during it), and prints per-run fps, card busy %,
  preparing ms, each arm's spread, and whether the difference beats the
  spread.

### The method every chat uses

```bash
# once per scene and build: a tape (Chapter I, the boat)
python scripts/bench.py record --config logs/rdna-config.bench.toml --out logs/bench-input.txt
# how repeatable is one build (the proof below)
python scripts/bench.py same --config logs/rdna-config.bench.toml \
    --input logs/bench-input.txt --runs 5
# is a change real: A and B, interleaved, one booking
python scripts/bench.py ab --a logs/rdna-config.base.toml \
    --b logs/rdna-config.patch.toml --input logs/bench-input.txt --runs 4
```

### When there is no tape

`--input` is optional for `same` and `ab`. Without it no replay runs, and the
window measures what the save shows once it settles. That is the right choice
for an A/B whose two arms are the same build with a switch flipped: a tape is
frame-indexed from the launch it was recorded on, so a tape recorded from a
different save (or a different spawn point) replays its camera route somewhere
else, the window then sits under 1,000 draws and the run is void — which is
what happened to the first recomp A/B on 2026-12-02 (`recomp-m1`: 474
draws/frame, no measured run). Without a tape the same save gives the same
resting view for both arms, and the 5.6-8.5 fps spread above still applies.

Rules that keep runs comparable: one diag build per booking (the bench line
and `VICTORY_KEYS` are diagnostics-only); the same data copy
(`logs/pc-data-bench`, never `logs/pc-data`); the same preset; the first
launch of a booking is not measured; a run is void if its bench line is
missing, its draws are under 1,000, or another victory/cargo/rustc ran during
it. Book the slot once for the whole booking, not once per run.

### Measured: the same build five times

**Owed, not run in this session.** The booking that answers it is one
`python scripts/bench.py same --config logs/rdna-config.bench.toml --input
logs/bench-input.txt --runs 5 --record --name bench`: the record run, a
warm-up launch, then five measured runs, all inside one game-slot booking.

It was not started here: at 2026-11-30 21:00 the slot was held by another
chat's booking and five more were queued behind it, the last expected around
02:20 the next morning, so the five runs could not begin in this session. The
booking is in the queue as `bench` (its output goes to `logs/bench-run.log`)
and prints the five runs and their spread when its turn comes.

What they must beat is the old metric's own noise on this scene: one run's own
25 lines span 0.10-9.40 fps (mean 2.33 over 98 runs), and six runs of one
preset at the boat spanned 5.60-7.10 fps. The new figure is the range of the
five `bench:` lines' fps - five fixed windows of the same 900 frames of the
same scene - and the spread is only "shrunk" if that range is small against
those numbers; the per-run card busy % and preparing ms say whether a run
that is still off had another process or a cold cache behind it.

## Residency: render targets keep their place on the card when Windows pages (rdna 0141, 2026-11-29)

Windows moves a process's memory off a card that is over its DXGI budget. With
every residency priority left normal it moved render targets with everything
else, and a render target is read and written again every frame: at the boat the
card is **886-1,900 MB over a 6,028-6,477 MB budget** while the PC's memory
shared with the card holds 6.3-6.6 GB.

trustno1-coder/VIctory-NVIDIA #1944 (by RomanFama592) asks for
`D3D12_RESIDENCY_PRIORITY_HIGH` on the memory the frame's draws cannot do
without: committed render targets, depth and UAV memory in the card's own
memory. Windows then pages textures first, which the title fills and can make
again.

### The switch

- `VICTORY_RESIDENCY_PRIORITY=1`: high, always. `=0`: never, all normal (the
  behaviour before this patch). Unset: high when the PC has
  `VICTORY_RESIDENCY_PRIORITY_MIN_RAM` (24 GiB) or more, normal under it.
- **The RAM gate is upstream's, kept.** What the card can no longer hold goes to
  the PC's memory, and on the 16 GB laptop of #1944 the priority was followed by
  a device removal; from 24 GiB the pages the targets push off the card fit.

The priority is given when a resource is made (`host::prioritise`, called at the
top of `host::resident`), counted, and the memory line (rdna 0113) now ends with
`high residency priority given to N objects`, so a log says whether the path
acted. A hint only: no byte reads or writes differently. Two unit tests hold the
two rules (`host::batch::memory_the_card_writes_is_kept_first`,
`host::batch::the_residency_priority_needs_ram_unless_asked`); `cargo test -p
victory-gpu` = 458 passed.

Upstream's change has a heap half too (`prioritise_target_heap`, for aliased
render targets). This tree has no `alias_rt.rs` and makes no aliased targets, so
that half has no counterpart and was not ported. #1944's *other* second half --
refusing a texture's first upload past the budget -- is already rdna 0108
(`VICTORY_ROOM_REAL=1`) here, and was left to its own measurement.

### Measured: A/B/A/B/A/B at Chapter I's boat

One booking, one build (`--diag`, worktree `D:\VIctory-RDNA-residency`), one
save (`logs/pc-data-residency`), the `rx7600-rdna-quality` preset; only
`VICTORY_RESIDENCY_PRIORITY` changed, off then on, three times, each run 600 s
(`logs/measure-residency.sh`, numbers `logs/measure-residency.log`, reader
`scripts/residencyreport.py`). A warm-up on the on-config ran first and is not
part of the pairs.

| run | switch | fps, last 25 | fps, whole run | preparing ms | draws | card over budget | prioritised | removals |
|---|---|---|---|---|---|---|---|---|
| warm | on | 6.80 | 6.80 | 116.7 | 3,932 | 1,301 MB | 2,989 | 0 |
| off1 | off | 6.70 | 7.35 | 118.8 | 3,879 | 1,386 MB | 0 | 0 |
| on1 | on | 7.80 | 7.95 | 102.9 | 3,980 | 886 MB | 2,947 | 0 |
| off2 | off | 6.90 | 6.90 | 122.4 | 3,852 | 1,208 MB | 0 | 0 |
| on2 | on | 6.20 | 6.20 | 130.9 | 3,771 | 1,377 MB | 2,989 | 0 |
| off3 | off | 5.90 | 5.70 | 134.6 | 3,714 | 1,202 MB | 0 | 0 |
| on3 | on | 6.10 | 6.20 | 133.4 | 3,916 | 1,900 MB | 3,058 | 0 |

The path acted in every on-run (2,947-3,058 objects, zero in the off-runs) and
no device was removed in any of the seven. The pairs are **+0.60, -0.70, +0.50
fps** on the rule's median (+0.13 mean, +2 %), inside the scene's own spread:
the off-runs alone walk 7.35 -> 6.90 -> 5.70 fps over 40 minutes as the machine
warms, and the on-run always came second in its pair, i.e. against it. **No gain
is shown, and the switch claims none.** The picture is unchanged: the boat
frames caught on both sides (`logs/shot-on1-2.png`, `shot-off2-2.png`,
`shot-on2-2.png`, `shot-on3-2.png`) are the same scene with every texture in
place -- water, sky, the hull's plates, the bridge -- and no run shows a grey,
blurry or missing texture.

**Status: rdna 0141, `VICTORY_RESIDENCY_PRIORITY=0` in
`rx7600-rdna-quality`,** so this PC (32 GB of RAM, over the 24 GiB upstream
turns it on at) plays exactly as before. Upstream measured 3.4 -> 14.9 fps on an
RTX 4060 Ti 8 GB; on this RX 7600, at 0.9-1.9 GB over budget, the hint changes
nothing measurable, and that is what it is judged by here.
## CPU prepare: the submitting thread's 115 ms, by phase and by thread (rdna 0143, 2026-11-29)

The card's time had been brought from ~93 % to ~88 % busy (rdna 0129, one clamp
and one ExecuteIndirect for a run of records), and the frame then sat where
`docs/performance.md`'s earlier account left it: **preparing about as long as
the card works**. This section prices the preparing itself — where the
submitting thread's milliseconds go, which of them are its own and which are
waits for the pools beside it, and what each of the CPU-side upstream ideas is
worth on this machine (Ryzen 5 5600X, 6 cores/12 threads, RX 7600 8 GB).

### How it was read

One diag build (`D:\VIctory-RDNA-prepare`, branch `prepare`, from `kalaga-prs`
f87c33f), the `rx7600-rdna-quality` preset, the Chapter I boat, A/B/A/B/A/B in
one game-slot booking (`logs/measure-prepare.sh`). `scripts/prepreport.py`
reads the runtime's own lines: the frame line, "preparing per frame, the
submitting thread", the snapshot account, and the heap pass. The window is the
project's (median of the last 25 frame-log lines with 1,000+ draws a frame).

`scripts/bench.py` (the repeatable benchmark) cannot measure this branch: its
driver needs the runtime's `VICTORY_BENCH` and `VICTORY_INPUT_REPLAY`, which are
not in `kalaga-prs` — the benchmark chat's runtime side lives on its own tree.
The numbers here are therefore the frame-line medians, against a same-build
baseline, as the handoff's rule 6 says.

### The account

A frame at the boat submits **17.1 times**, so each prepare below is a sum over
~17 preparings of 5-7 ms each. Medians of the last 25 world frame lines
(`logs/victory-20261129-193339.log`, the same preset's diag build):

| | ms a frame | on which thread | waits for |
|---|---:|---|---|
| **snapshots** | **52.7** | `wide` pool (3 workers) + the submitting thread | — (a barrier: the lists cannot go to the card before it) |
| **the lists' steps: refreshes** | **34.6** | planned on the submitting thread; the flushes on `land`'s 6 record threads | the flush's last copy |
| asking the write watch (`ask_once`) | 15.5 | the submitting thread; GetWriteWatch over runs on `spread_each` | the journal's lock |
| ... of it: finding what to ask | 3.6 | the submitting thread (a scan of every list's steps) | — |
| the heaps' records, and what is swept | 5.4 | `victory-heap-sync` thread; the submit thread waits at the end | a round of `sync_heaps` |
| putting title bytes under flights' writes | 3.3 | the submitting thread | flights of the relay thread landing |
| copies in the card's memory | 2.0 | the submitting thread | — |
| sending the lists | 2.1 | the submitting thread | the queue |
| waiting for the heaps' records at the end | 1.1 | the submitting thread | `sync_heaps` |
| **preparing (sum)** | **115-117** | | |

Two things are counted outside "preparing" because they run beside it, and
both compete for the same cores and memory bandwidth:

| | ms a frame | thread |
|---|---:|---|
| copying back (the relay) | 63-80 | `victory-relay` |
| the pass over the heap's views ("heap buffers") | 15.5-19.5 | `victory-heap-pass` (aside) |

The card: **nothing of ours queued 15.6 ms of a 143 ms frame (89 % busy)**. So
the frame is `card work (~127 ms) + the idle the CPU causes`, and the preparing
(115 ms) is close enough to the card's work that every millisecond of it that
runs late leaves the card idle.

### What the phases are, and why they cost what they cost

- **Snapshots (52.7 ms) are the biggest single item, and they are pure copying.**
  Before a submission's lists go to the card, every byte of title memory its
  shaders may write is copied into a snapshot, so that after the card runs the
  bytes that changed can be told and put back (240 MB a frame, `BACK_CLASS`).
  240 MB in 52.7 ms is 4.5 GB/s across four threads — 1.1 GB/s a thread, which
  is a quarter of what a memcpy of that memory costs, so the copy is bound by
  the pieces it is cut into and the pages it touches, not by DRAM.
- **The refreshes (34.6 ms) are mostly a search that finds nothing.** 5,414
  spans a frame are checked against the write watch's notes and **5,305 of them
  are known to copy nothing** — 98 %. The checking is the cost; the copying is
  18.6 MB.
- **Asking the write watch (15.5 ms) is 4.9 GB of pages a frame.** `GetWriteWatch`
  reports 4,922.5 MB of the 4,939.6 MB it is asked about as unchanged, every
  frame. That is the design: the whole of what the frame's draws read is asked
  about again each frame, because a shader may have written any of it.
- **The heaps' records and the heap pass** are the descriptor side, and this
  tree already has the fast paths upstream added for it (`quick_record`,
  a lock-free path for unmade slots, per-slot locks, batched page reads with
  `copied_begin`/`changes`, `VICTORY_TABLED_TEXTURES`'s per-slot stamps). They
  are 5-20 ms of *other* threads, not of the submitting thread.

### The changes, each behind a switch

| switch | what it does | from |
|---|---|---|
| `VICTORY_WIDE_THREADS=n` | the pool that takes the snapshots and finds the differing pieces: `n` threads (2-16) instead of a quarter of the machine's (3 here) | this work |
| `VICTORY_SYNC_BATCH=1` | a heap's changed pages are read as **merged runs** of up to 256 KiB (one read, one compare, one lock of the records a run) instead of a part per 64 KiB page | Marvisak#3139, by hand |
| `VICTORY_TABLED_ALL=1` | a changed record in a slot that a table held within `VICTORY_TABLED_ALL_FRAMES` (60) frames is left to the draws that table serves, not only one a draw *read* within 8 frames | fxceless/victory-fork#1414, by hand |
| `VICTORY_ASK_SPREAD=1` | the scan that gathers what to ask about is cut into pieces of 4,096 steps and run on `land`'s view threads, merged after (a span's ends are a min and a max, which add in any order) | this work, from RAZDA4A-XEN's "fused single-pass ask_once/scan" idea |

All four are off by default. What each is worth on this machine, and what the
A/B/A/B/A/B made of them, is the next subsection.

### What the A/B/A/B/A/B made of it

`logs/measure-prepare.sh` ran six 640 s arms in one booking, base and all-four-on
alternating, the same build both sides (`logs/measure-prepare.log`), the world
window each arm's last 25 frame lines with 1,000+ draws (3,756-4,185 a frame;
the camera drifts, so it is not the same window twice):

| arm | fps | frame | preparing | snapshots | steps | ask_once | heap pass |
|---|---:|---:|---:|---:|---:|---:|---:|
| base 1 | 7.60 | 131.7 | 106.4 | 47.2 | 32.7 | 14.6 | 16.9 |
| on 1 | 8.10 | 122.9 | 101.5 | 43.6 | 30.8 | 19.8 | 2.0 |
| base 2 | 8.00 | 125.7 | 107.5 | 54.4 | 30.7 | 16.5 | 13.9 |
| on 2 | 7.40 | 134.4 | 105.2 | 44.6 | 32.8 | 19.6 | 2.1 |
| base 3 | 6.90 | 145.8 | 117.6 | 52.3 | 35.0 | 17.4 | 17.0 |
| on 3 | 7.20 | 139.6 | 110.7 | 45.8 | 34.4 | 21.3 | 2.1 |
| **median of the three pairwise differences (on - base)** | **+0.3** | **-2.1** | **-4.7** | **-6.6** | **0.0** | **+4.1** | **-14.9** |

- **The heap pass falls 87 %: 16.9 → 2.1 ms.** That is `VICTORY_TABLED_ALL`'s
  target — the pass stops asking about records whose slots a table the title
  writes held recently — and it is the largest, most consistent effect here.
  It is a thread *beside* the submitting one, so it does not shorten preparing
  by that much; what it frees is a core and its share of the memory bus, which
  is why preparing's own fall (-4.7 ms) is smaller than the snapshot's.
- **The snapshots fall 13 % a byte: 5.0 → 5.7 GB/s** across four versus seven
  threads (the pool's three plus the submitting thread). `VICTORY_WIDE_THREADS=6`
  is worth 6.6 ms a frame at the boat, and it is the only one of the four that
  shortens the submitting thread without touching what is copied.
- **The refreshes' steps do not move** (`VICTORY_SYNC_BATCH`'s target, 0.0 ms):
  the boat's heaps have too few changed pages a round for merging them to be
  visible, so the switch is a wash here, not a win — on a scene whose heaps
  change more, it is the one to retest first.
- **`VICTORY_ASK_SPREAD` is a loss: +4.1 ms a frame** (+5.2/+3.1/+3.9, never
  once a win). The scan is 3-4 ms of a 110 ms prepare and the pool's dispatch
  and merges cost more than the spread saves. It stays in the tree (it is off
  by default) as the answer to "would the pools take it?" — no.
- **fps does not move: +0.3 of a frame a second, and the arms drift by 1.1**
  (6.9-8.0 on the *same* build). The frame is not CPU-bound in this window:
  preparing is 108 ms against ~127 ms of card work (89-95 % busy), so 4.7 ms
  off preparing buys nothing. This is the mirror of the earlier test that cut
  the card 113 → 87 ms and gained no fps — there the preparing was the longer
  one, here the card is. A CPU-side change can only show where preparing
  exceeds the card's time, and at the boat it does not.

### What this says about the CPU side of a frame

The pressing work is **copying title memory and then asking whether it
changed** — 52.7 + 34.6 + 15.5 ms of the 115, with 98-99.7 % of the asking
finding nothing — and it is nearly all *ahead of* the card, so its price is
only paid when it outlasts the card. The lever with room left is the design,
not the threads: a snapshot per submission of every byte a shader may write is
240 MB a frame, and the write watch re-asks 4.9 GB a frame to find 17-19 MB.
Cutting that (a page table the title itself maintains, or trusting the watch's
notes across frames) is a different project from widening pools, and nothing
in the three upstream works attempts it.

What this booking did buy: 15 ms of a side thread (`TABLED_ALL`) and 6.6 ms of
the submitting thread (`WIDE_THREADS=6`) for free at the boat, and a measured
"no" for the one idea that looked obviously parallel (`ASK_SPREAD`). None of
the four is in `rx7600-rdna-quality`: a switch that does not move the frame at
the boat is not proven, and `TABLED_ALL` trades picture risk (a slot left to
its table for 60 frames) for time that this scene does not need. They are one
env line away for a scene where preparing is the longer half.

### The pictures

`logs/prepare-{base,on}{1,2,3}-shot{1,2}.png`, 300 s and 450 s into each arm:
both arms, same preset, no missing or stale texture, no geometry left out.

## Frame generation: FSR 3.1's second frame, from the title's own upscale (rdna 0144, 2026-11-30)

The runtime has an opt-in path for a generated frame between the ones the
title makes (`VICTORY_FRAMEGEN=1`, off by default). AMD's FidelityFX frame
generation runs as a proxy swap chain in the presenter: the title still
renders, streams and reacts at its own rate, and the screen receives two
frames for each one it makes. The title used to abort under it, at its own
startup hang watchdog, once generation had produced its first frames; what
stops it is found below ("The abort, found"), and the preset that uses it,
`rx7600-rdna-retail-fg`, runs without the one path that still stops it
([retail-preset.md](retail-preset.md)).

### What it needs, and why the switches travel together

Frame generation is not an effect the title asks for. FSR needs a frame's
colour, depth, motion vectors and camera, and a title that neither renders
FSR nor asks for it exposes none of them. This runtime has exactly one place
where all four exist: the title's upscale when it is ours (`VICTORY_FSR_4K`,
through the HLE FidelityFX module). So the switches are used together:

```text
VICTORY_FSR_4K=quality     the title's FidelityFX upscale, 4K output at 2/3
VICTORY_FRAMEGEN=1         frame generation on
VICTORY_FSR_VERSION=3.1    FSR 3.1.6 (the default; 4 is the ML upscaler)
```

`VICTORY_FIDELITYFX_DIR` points at AMD's two DLLs; `kalaga launch` stages them
next to `victory.exe` from a SHA-256 pinned copy of the FidelityFX SDK 2.4.0
release (`kalaga/fidelityfx.py`), and `--framegen` on `kalaga launch` sets the
two switches and Series X. They are not in this repository. Without
`VICTORY_FSR_4K` the presenter says so once and presents as before, because
there would be no depth or motion vectors to give FSR.

FSR 3.1.6 is the right generator for this card. `VICTORY_FSR_VERSION=4` asks
for FSR 4's ML upscaler, which asks for an RX 9000 series card; the RX 7600
runs the analytical 3.1 path (SlaktarnVI's choice, and the reason its README
says "FSR 3.1 by itself on cards that are not RX 9000").

### How a frame is made

- **The upscale's inputs are kept.** At each host upscale the HLE FidelityFX
  module records the dispatch's settings — frame time, reset, the camera's
  position/up/right/forward and near/far or field of view, and the flags —
  with the depth and motion-vector resources. The last submitted list's
  copies are given to the next present (`VICTORY_FRAMEGEN_INPUTS=1`, the
  default: the copies are made in the upscale's own list, from its own pool;
  `0` reads the title's resources at the present, which a later list may
  already have overwritten).
- **The proxy swap chain.** The presenter creates the swap chain through
  `ffxCreateContext`'s frame-generation swap chain on
  `amd_fidelityfx_framegeneration_dx12.dll`, configures the generator's
  3.1.7 provider, and presents through it: `Present(1, 0)` on a present that
  was given a frame to generate, and the title's own flags on one that was not
  (the loading screens and every present before its first upscale). Its
  `Present` is where FSR inserts the
generated frame and paces both.
- **The HUD: interpolated by default, composited on request.** The title lays
  its interface over the frame in one full-screen premultiplied layer
  (`HostPipeline::over`, a three-vertex draw). With `VICTORY_FRAMEGEN_UI=1` the
  target as it is *before* that draw is copied as the HUD-less colour, the
  layer is copied to an RGBA8 texture, the draw is left out of the frame, and
  the layer goes to the proxy (`RegisterUiResource`) to be composited over both
  the real and the generated frame: subtitles, the minimap, health and menus
  reach every displayed frame as the title drew them. That path stops the
  title at the world's first generated frames on this card ("The abort,
  found" below), so it is off by default: the title draws its UI into the frame
  as it always has, and the generated frames carry it interpolated. Text and
  the minimap can smear on fast motion; that is the cost of the default until
  the path is fixed.
- **The HUD-less colour follows it.** `VICTORY_FRAMEGEN_HUDLESS` (unset: on
  only when the UI layer path is on) copies the frame before the title's UI —
  and, failing that, the back buffer before the presenter's own panel — as the
  colour generation reads, so the generated frames can be built without the
  interface. With the UI layer path off it is off too: a generated frame with
  no UI laid over it at all would flicker at half the shown rate.

A present that has no upscale's inputs waiting does not generate: the real
frame is presented with its HUD and the counters say so (`without_upscale`). A
present that cannot generate still registers the UI layer when the path is on,
so its HUD is not lost either.

### Switches

| switch | default | what it does |
|---|---|---|
| `VICTORY_FRAMEGEN=1` | off | frame generation (alias `VICTORY_FIDELITYFX_FRAMEGEN=1`) |
| `VICTORY_FSR_4K` | off | the title's FidelityFX upscale, whose dispatch carries the inputs; required |
| `VICTORY_FSR_VERSION` | `3.1` | `3.1` FSR 3.1.6 (this card), `4` the ML upscaler (RX 9000) |
| `VICTORY_FRAMEGEN_HUDLESS=0` | follows the UI layer | stop keeping the title's pre-UI colour and our pre-panel buffer (unset: kept only when the UI layer path is on) |
| `VICTORY_FRAMEGEN_UI=1` | off | take the UI layer out and composite it over every frame; stops the title at the world's first generated frames (below), so off |
| `VICTORY_FRAMEGEN_UI_DROP=1` | off | a present without generated frames drops the layer copies made for it |
| `VICTORY_FRAMEGEN_INPUTS=0` | on | read depth/motion at the present instead of copying them in the upscale's list |
| `VICTORY_FRAMEGEN_AHEAD` | `2` | the most presents a kept layer copy may wait for (1-4); one copy is reused once taken |
| `VICTORY_FRAMEGEN_FENCE_WAIT` | `0` | wait on the generator's fence each present (debugging) |
| `VICTORY_FRAMEGEN_DEBUG_VIEW=1` | off | each generated frame is the generator's own view |

The launcher side is opt-in twice: the preset
`rx7600-rdna-framegen-6core` is the quality preset plus FSR 4K and frame
generation, `rx7600-rdna-retail-fg` is retail's picture with it on
([retail-preset.md](retail-preset.md#frame-generation-on-the-retail-picture-rx7600-rdna-retail-fg)),
and `kalaga launch --framegen` adds the two switches to any preset
(Series X, the console FSR needs). `+safe` drops both switches, so a crashed
run is retried without frame generation.

### Fallbacks, counted

Nothing here is required for the title to run. Without the two DLLs the
presenter makes its plain swap chain and one line says why. Without an
upscale (or with its title-side path, the console upscaler) there are no
inputs and no frame is generated. A failed `ffxConfigure`/`ffxPrepare`, a
failed present, or a swap chain that is not RGBA8 turns generation off and
keeps presenting the real frames; the log's `FidelityFX frame generation:`
lines carry `without_upscale`, `ui_lost`, `ui_early`, `inputs_not_kept` and
`waited_ms` for the presents since the last report, and
`FidelityFX frame generation: N frames shown in ... (X fps displayed)` is the
proxy's own present count, generated frames included.

### The first runs (2026-11-30): no generated frame yet, and why (fixed above)

The port was built and unit-tested, but these runs put no generated frame on
screen; what they found is not what the trace showed, and this section stays as
the record of what the abort was not ("The abort, found" below). The runs used the
diag build of 2026-11-30 17:59; patch 0144 is the same code plus one later
move of the arming guard below the input check (the proxy swap chain is
untouched by it). The quality preset (`VICTORY_FSR_4K=quality`, 4K output at
2/3), configs `logs/rdna-config.framegen{,-fsr,-notearing,-fence,-debug}.toml`
over a copy of the saves (`logs/pc-data-framegen`), all through the game-slot
queue:

| run | switches | result |
|---|---|---|
| FSR 4K alone, 150 s | `VICTORY_FSR_4K=quality` | the title ran; 13 presents, boot-time shader translation, the run ended at its timeout, no crash |
| FSR 4K + frame generation, 75 s (twice) | `+VICTORY_FRAMEGEN=1` | the title aborted at `victory-image+0x2215c35` — its startup **hang watchdog** writing to address 0, see below — **30.7-33.4 s after the third present** |
| the same, plain flip swap chain (`VICTORY_TEARING=0`) | `+VICTORY_FRAMEGEN=1` | the same abort, same offset |
| the same, fence-wait pacing | `+VICTORY_FRAMEGEN=1`, `VICTORY_FRAMEGEN_FENCE_WAIT=1` | the same abort, same offset |
| the same, D3D12 debug layer | `+VICTORY_FRAMEGEN=1`, `VICTORY_D3D12_DEBUG=1` | the same abort, same offset (the debug layer is not installed on this machine: the host warns and continues) |

So tearing, pacing and the debug layer are ruled out; the proxy's presence
alone is enough. Every run presented three frames through the proxy
(1, 2, 4), then the title went 30.7-33.4 s without a present and aborted. The
abort is before the title's first upscale dispatch (the upscaler context
exists; no dispatch came), so no generator context was created and no `frames
shown in` line was written; no frame was generated.

### 0x2215c35 is the title's startup hang watchdog (checked 2026-12-01)

The offset is not an FSR error return and not a failed call: it is the title's
**hang watchdog**, already decoded in `fivestar/docs/loader.md` ("The game's
hang watchdog"). A thread the title starts early (function RVA 0x2215a60)
sleeps 1000 ms a round and reads `QueryPerformanceCounter`; a heartbeat the
title's main loops set must change at least once in 30 rounds, and when it has
not, the thread calls an optional crash callback and writes to address 0 — the
access violation at RVA 0x2215c35. Two consequences the runs above already
show:

- It is a **startup** budget: "everything the game's startup waits on, up to
  its first heartbeat, has about 30 s in total, however slow the PC". A round
  that took more than 2 s restarts the count, so a CPU-saturated boot stretches
  the deadline — and the two abort logs here run 43.0 s and 36.4 s to the
  abort, the crash landing 36.0 s and 34.4 s after the last present: the
  watchdog's 30 rounds, plus the few seconds of slow rounds before them.
- It races **our** work, not FSR's: a shim that spends the title's startup
  threads' time is enough to fire it.

So the question is not "did FSR fail" but "what did the title's presenting
thread stop doing, and where was it": inside the proxy's `Present` (a block —
the call never returns) or in our own present path (a present never made). The
logs narrow it without answering it. The same build, preset and save
**without** the proxy presents frames 1, 2, 4, 8, 16, 32 … 4,096 over 140 s
(`victory-20261130-180938.log`, the opening at its 30 fps); **with** it, frame
4 is the run's last present. The window between that present and the abort is
2,297 lines in `-180538` and 3,317 in `-182441`, of which 2,207 and 3,235 are
the runtime's pipeline creation (`pipeline`, `pipeline::host`); the rest are 48
`dstorage` file opens, a couple of device and port lines, and GameInput — the
title still loading — and **not one frame line**. So the title kept working
after frame 4 and stopped presenting: either its presenting thread was blocked
in a call or it was busy elsewhere (a pipeline made, a file read), and the log
cannot tell those apart.

### The instrument: every proxy call, and where a stuck one is

`VICTORY_FRAMEGEN_TRACE=1` (`kalaga launch --framegen-trace`) is the one
instrumented run the section above asks for. It is off by default and adds
nothing to a measured run. With it on:

- **Every call into the proxy is logged twice**, in and out: `proxy call in`
  carries the title's frame, the call (`Present` or `GetLastPresentCount`), the
  thread, the frames shown so far and the time since the previous present (the
  title's own frame wait); `proxy call out` carries the HRESULT, the time it
  took, the calls so far and their mean.
- **Our own path around it is marked**: `present begins` when the host starts a
  present and `present list sent` once the frame's copy list has gone to the
  queue, so a stall in the copy, the HUD-less copy or `prepare` is told from
  one inside the proxy.
- **A call that does not return is reported with its thread's position.** A
  monitor thread waits 1.5 s; if a proxy call is still in flight it suspends
  the presenting thread, reads its instruction pointer and the top of its
  stack, and logs them as `module+0xoffset` once a second (40 lines at most):
  `amd_fidelityfx_framegeneration_dx12.dll+0x…` is a block in AMD's code,
  `dxgi.dll+0x…` is a wait on the real swap chain, and `ntdll.dll+0x…` with the
  caller above it is a wait our own code put the proxy in. Naming the
  addresses happens after the thread is resumed, so the loader's lock is never
  taken while it is suspended.
- **Our own path is watched the same way.** From `present begins` until the
  present returns, the monitor reports the thread's position as
  `call = "our present path"` if the frame's copy, the HUD-less capture or
  `prepare` takes more than 1.5 s, so a stall before the proxy is located as
  well as one inside it. It is armed on the frames the trace marks (up to 24
  and every sixtieth after), which is where a startup run stops.

The run is queued in the game slot as `fgfix` (12 min,
`python scripts/gameslot.py run --name fgfix --minutes 12 -- python -m kalaga
launch --config logs/rdna-config.fgfix.toml`), on a config copy
(`logs/rdna-config.fgfix.toml`: worktree `D:\VIctory-RDNA-fgfix`, branch
`fgfix`, save copy `logs/pc-data-fgfix`, diag build 2026-12-01 21:45, checked last) with
`VICTORY_FRAMEGEN_TRACE=1`. The game slot had a holder and two bookings ahead
of it, so its log is not in this entry; what it will say, and the fix each
answer points to:

| # | the trace | what it means | the fix |
|---|---|---|---|
| 1 | `proxy call in` (frame 8) and `has not returned` lines, `rip` in `amd_fidelityfx_framegeneration_dx12.dll` | the proxy's `Present` blocks with the GPU idle or waiting | the present protocol: what the proxy is asked for at `Present` (sync interval, the UI/hudless resources, the configure it was never given) |
| 2 | the same, `rip` in `dxgi.dll` | the proxy's own real swap chain is waiting for a buffer | ours: the swap chain description we hand it (buffer count, flags, scaling) |
| 3 | `present begins` but no `Present in` for the same frame — and the log ends there inside 1.5 s | the block is in our path before the proxy | the copy list, the HUD-less copy or `prepare` |
| 4 | `call = "our present path"` with the thread's `rip` and stack | the block is in our own present, named by its address and stack | whatever that address is: the copy wait, the capture, the queue |
| 5 | `proxy call out` with a non-zero `hr` | a call returns an error the title treats as fatal | the call's arguments, from the same line |
| 6 | `proxy call out` for one frame and then no line at all — no `present begins`, no stuck call | the title stopped presenting by itself: its own thread is elsewhere | the title's frame loop between presents (its pipeline creation eats the 30 s startup budget); the tracer has nothing to add, and the fix is to give startup less to do |

One command reads it: `python scripts/framegen_trace.py logs/victory-<run>.log`
(no argument: the newest log that carries a trace) prints every present with
its HRESULT, its milliseconds and the wait since the previous present, the
count calls beside them, the call in flight when the log ends, the stall lines
with their `module+0xoffset`, and the row of that table it lands on; `--json`
gives the same numbers to a script. It was checked on the untraced logs above
(which it refuses: "no trace lines") and on synthetic traces of each row.

Neither upstream port special-cases the title's first frames (checked
2026-12-01: SlaktarnVI's `framegen.rs` and ProjectLeonida/mandy's
`leonida-gpu` have no startup hold or early-present path), so if the log says
the title stopped presenting by itself, the fix is in the title's startup
budget, not in what is ported.

The tracer is off unless asked for; every run that does not ask for it is the
code 0144 shipped plus the fix below.

### The abort, found (2026-12-03): the UI layer's path, at the world's first generated frame

The trace ran (2026-12-03 02:36) and the rows above are ruled out by it:

- At the account picker the proxy took **2,155 calls** (1,775 presents shown by
  its last steady line), every `proxy call out hr=0`, none taking 200 ms: the
  proxy alone does not block and does not fail.
- The world's first upscale ran at 02:37:39, and the proxy presented frames
  1776 and 1777, the last **0.4 s later**. The title's main thread never
  presented again: **30 s after that last present** it was at
  `victory-image+0x23cf683` through `+0x2215c35`, its hang watchdog writing to
  address 0 from its own thread.

The same build with the proxy made and generation off (`VICTORY_FRAMEGEN=0`)
reached the world at 77 s (its first frame over 500 draws) and ran it clean
for the rest of its booking:
generation is what stops it, not the proxy. Two waits of ours had hidden where:
the report of the first steady stretch was made after an
`ffxDispatch(SWAPCHAIN_WAIT)` that waits for the proxy's queued presents and, on
record, never returned, so the last line of every stopped run was the present
before it; and the generated frames were counted from that same report.

The arms that followed (one build, the same save, every run 260 or 300 s, the
world in its first 80 s; `logs/measure-fgdiag2.log` to `logs/measure-fgdiag5.log`):

| arm | switches | outcome |
|---|---|---|
| default | HUD-less and UI layer both on | stopped at the first generated frame (upscale 1763) |
| c2 | `VICTORY_READ_BACK=0` | stopped at the first generated frame (upscale 1792) |
| d2 | `VICTORY_FRAMEGEN_INPUTS=0` | stopped at the first generated frame (upscale 1744) |
| f1 | `VICTORY_FRAMEGEN_FENCE_WAIT=1` | stopped at the first generated frame (upscale 1772) |
| h2 | `VICTORY_FRAMEGEN_HUDLESS=0` | stopped at the first generated frame (upscale 1838) |
| h1 | `VICTORY_FRAMEGEN_UI=0` | ran its full 260 s (frame 2057) |
| e2 | `VICTORY_FRAMEGEN_UI=0 VICTORY_FRAMEGEN_HUDLESS=0` | ran its full 260 s (frame 2193) |
| e3 | the same | ran its full 300 s (frame 2173) |

Every arm with the UI layer path up stopped 0.4-0.6 s after its first generated
frame (its last present) and the watchdog killed the process 30-31 s later; every
arm with it off ran its full time. The title's read-backs (c2), the copies of its depth and motion (d2), the
fence wait (f1) and the HUD-less colour (h2, h1) are each ruled out by an arm
that dropped or kept it. With the wait gone, generation is counted where it
happens and says so: `generated frames frame=1774 rendered=3 continuous=2
generated=3 presents=4`, 1.1 s after the world's first upscale, then
`generated_for=300` over 300 presents at frame 2100.

What is still open is where in the UI layer path the title stops. It is not the
copy of the layer (h1 keeps the HUD-less path's copies and runs), not the draw
left out (with the path off the title draws its UI as it always has), and not
one of the proxy's calls (every one returns). The candidates left are the
proxy's composition of our UI texture, the per-present `ffxConfigure` that
names it, and the state our copy leaves it in; `VICTORY_FRAMEGEN_UI=1` puts the
path back for one instrumented run, and `ui_layers`, `ui_lost`, `ui_early` and
the tracer's per-call lines are what will name it.

Until then the preset runs the title's own UI in the frame and the generated
frames carry it interpolated, and the HUD-less colour follows the UI layer
(`VICTORY_FRAMEGEN_HUDLESS` unset: on only with the UI path), because a
generated frame with no UI over it at all flickers at half the shown rate.

`VICTORY_FRAMEGEN` stays off by default, so no run that does not ask for it is
affected — the FSR 4K runs above are the same build and preset without it. The
measured arms (native fps, displayed fps, frame-time p99, the motion captures
and the latency frame generation adds) are in
[retail-preset.md](retail-preset.md#measured-2026-12-03).

The whole tracked series (150 patch files, highest 0173) applies in
order on `c0d38c34` with plain `git am --keep-cr` (`logs/series-fgfix7.out`:
150 `Applying` lines, `git am` exit 0). The
runtime's unit tests are flaky, not red: the same commit `f87fd7aa` gives 535 of 537 on one
run (`logs/test-fgfix6.log`) and **537 passed, 0 failed, 39 ignored** on another
(`logs/test-audit7.log`); the failures are journals that are one per process —
the recorder, the guard and the landed blocks — and each passes alone
(`descriptor::host::tests::views_off_their_elements_get_a_copy_of_their_bytes`,
`watch::tests::a_block_just_written_rests`, the pair changing run to run). 0161
fixes the one that also failed even alone on this GNU toolchain: it asked for a
function name DbgHelp can read only from an MSVC PDB, and now asks for the
function's own name only where symbols exist (`module+0xoffset` otherwise, as
`Names::of` says). Nothing here is on the present path.

## Allocation churn: what a frame creates, and the 25 ms a warm pool takes off it (rdna 0147, 2026-11-30)

The prepare section above prices the submitting thread's milliseconds. This one
goes after the kernel calls inside a frame — `CreateCommittedResource`,
`CreateHeap`, `CreatePlacedResource`, `Map`/`Unmap`, the release at the end of
the list — and after the title's own page mappings, `XMemMapPhysicalPages` and
`XMemMapPhysicalPagesScatter`. The churn line has fields for all of those; what
is wired today is the host's upload and read-back buffers (`host::upload_buffer`,
`Host::read_back_buffer` — two of the tree's 47 `CreateCommittedResource`
sites), and the table marks the fields that are not instrumented. Then it
measures what serving those buffers from a warm pool does to the frame.

The interest came from elsewhere: RAZDA4A-XEN's changelog reports a median
WDDM allocation overhead of 16.30 -> 0.69 ms (-95.8%) from returning
single-reference upload buffers to a warm pool and keeping warm floors instead
of 1 Hz wipes, and 84% fewer remap calls from batching the scatter path and
skipping pages already in place; eikkapine/victory-amd's `ecd57c1d` did the same
pooling fix. This section is our tree's version, measured our way.

### How it was read

One diag build (`D:\VIctory-RDNA-churn`, branch `churn`, from `kalaga-prs`
f87c33f), the `rx7600-rdna-quality` preset, the Chapter I boat, six runs in one
game-slot booking (`logs/measure-churn.sh`): base, pool, map, base, pool, map.
The pool and map runs carried `VICTORY_AB=90,<switches>`: four 90-second phases
cycling through every combination, twice per run, so each switch is compared
against the same scene a phase apart.

`scripts/bench.py` cannot measure this branch (its driver needs
`VICTORY_BENCH`/`VICTORY_INPUT_REPLAY`, which are not in `kalaga-prs`), so the
numbers are the runtime's own lines, as in the prepare section: the frame line,
the `churn counts:` line `VICTORY_CHURN=1` writes once a second, and the
`A/B phase` lines. The window is the project's: the last 25 frame lines with
1,000+ draws a frame, and the counts periods after the first of them. The
reader is `scripts/churnreport.py`; its output for this booking is
`logs/churn-report.txt`.

Three caveats. Every one of the six runs overlapped another agent's
`cargo`/`rustc` (the runner's `cargo_max` says 4-21 compiler processes at the
worst moment), so the absolute medians are noisier than a quiet-PC booking's —
that is noise, and it cuts both ways: it could hide a small win as easily as
invent one. Both arms of every A/B pair sat in the same run, which is what the
pairs below use them for. The binary these logs come from was built before two
logging-only fields were added to the patch (a `released` count, and the pool
miss breakdown): every number here is from lines that binary wrote, and
neither added field changes behaviour. And a run's `A/B phase` line *names the
switches the phase that just ended ran with* (the runtime prints `was`, then
changes the bits), so each phase's numbers are the counts periods before its
line. The captures (`logs/shot-churn-*-{1,2}.png`) are taken at 5 and 20 world
frame lines, which landed in different moments of the opening — a cutscene, a
fade, the boat — so they show the title rendering in every arm but do not
compare one frame between arms; the phases are what compares.

### What a frame creates

Two base runs, every switch off, the measured window (3,849-3,944 draws a
frame, so the same boat):

| a frame, the measured window | base 1 | base 2 |
|---|---:|---:|
| **host upload + read-back buffers** | **22.07** | **20.81** |
| — upload buffers | 4.14 | 1.93 |
| — read-back buffers | 18.94 | 19.62 |
| shared, card-visible, UAV buffers | not instrumented | not instrumented |
| CreateHeap / CreatePlacedResource | not instrumented | not instrumented |
| Map / Unmap (of those buffers) | 22.00 / 19.62 | 20.80 / 19.71 |
| release at the end of the list | one per resource | one per resource |
| ms inside the creates (all threads) | 65.9 | 27.5 |
| fps / preparing / draws | 6.90 / 120.7 / 3,944 | 6.90 / 119.1 / 3,849 |

The milliseconds are the creates and their `Map` together (`created_ms`);
`Map`/`Unmap` are counted but not timed apart.

What is *not* counted: the shared, card-visible and UAV buffers the host also
makes, and every `CreateHeap`/`CreatePlacedResource` in the tree. Their
counters and report fields exist (`churn.rs`'s `SHARED`/`CARD`/`UAV`,
`made_heap`, `made_placed`) and nothing calls them yet, so the report's 0 for
them is "not instrumented", not "none made" — the module's own doc says so.
The numbers above are a measurement of the two pooled kinds, and the pools act
on exactly those.

The read-backs are the churn: 18.9-19.6 a frame, each a committed READBACK
resource, made on the threads that record the title's read-backs (the list's
own `read_back_buffer`, `texback`'s texture read-backs among its callers) and
released when the list's `Deferred` is dropped. The creates cost 25-66 ms a
frame across the threads that record them. Releases are one per resource, so
22.07 and 20.81 a frame: in the base runs the pools kept nothing (`pool_given`
0). The patch's `released` count — added after the measured binary — prints
what is let go *without* a pool; a pooled run's resources go to the pool
instead, and the pool's own let-goes are counted apart.

The title's own mappings are not a gameplay cost: at the boat `base 1` made
0.57 `XMemMapPhysicalPages` calls a frame and `base 2` 0.50 (0.8-0.9 ms). They
are a *loading* cost. Over the six runs, all of them: **1,884,914 calls,
2,501,294 pages, 192 s** inside `XMemMapPhysicalPages`, and **1,306 scatter
calls over 157,212 pages, 22 s** (16.9 ms a call, 0.14 ms a page) — and in a
run's first 90-second phase, while the world streams in, 59-83 calls and
3-24 ms a frame. **Not one call, of either kind, asked for pages already in place**
(`xmem_noops` 0, `scatter_skipped` 0 across all 1.88M calls). The title's
remaps are always moves to where the pages are not.

### The pools, and what they took off the count

`rdna 0147` adds two pools (`crate::churn`), both off unless switched on:

- **read-back buffers** (`VICTORY_READBACK_POOL`), filed by size class, warm
  floor two a class, 64 MB cap, and given back only when the `Deferred` that
  held the list is dropped — after the wait, so the card is done with them
  (`host::submissions().1` is the fence; `a_buffer_is_not_reused_while_the_card_may_still_read_it`).
- **upload buffers** (`VICTORY_UPLOAD_POOL`), the same shape, given back the
  same way, and taken only when the submission a buffer was given back under
  has finished.

At the boat, the read-back pool serves almost every ask: **21,329 hits against
243 misses** in `pool1` (kept 4.7 MB, 17 buffers) and **18,783 against 267** in
`pool2` (kept 6.2 MB, 26 buffers) — 98.7% of the asks, no kernel call, no map.
The upload pool never served one: **0 hits in 3,982 asks** (`pool1`) and
**0 in 3,585** (`pool2`), 8-12 MB kept and never taken. The code's reason: the
pool files a buffer at the bytes it was asked for, so a later ask of the same
class that is a byte bigger misses; and a texture's upload is one-shot by
nature. Which of the two dominates is what the patch's miss breakdown
(`misses_class`) would say, and that breakdown was added after the measured
binary — so here it is the code's reason, not a measured split. Making a
pooled upload at its class's size is the next thing to try; it is not in this
patch, and at the boat the upload side is 2-4 creates a frame, not the 19
read-backs.

The effect on the count is the whole of the read-back churn. Phase 3 (both
pools) against phase 4 (nothing) of the same run, same scene:

| a frame, same boat | `pool1` both | `pool1` none | `pool2` both | `pool2` none |
|---|---:|---:|---:|---:|
| CreateCommittedResource | 3.12 | 20.38 | 2.83 | 21.75 |
| — read-back | 0.00 | 17.43 | 0.00 | 17.69 |
| pool takes | 20.00 | 0 | 19.89 | 0 |
| ms inside the creates | 2.03 | 28.33 | 2.39 | 26.95 |

Twenty resources a frame became three, and 27-28 ms of creation became 2.

### The frame: it does not move

Phase 3 against phase 4 of every run (same run, adjacent phases, the same
3,790-3,986 draws a frame):

| pair | median on | median off | p99 on | p99 off | preparing on | preparing off | fps on | fps off |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| pools, `pool1` | 136.7 | 136.6 | 238.4 | 230.2 | 120.3 | 122.1 | 6.90 | 6.80 |
| pools, `pool2` | 129.1 | 128.8 | 233.7 | 222.5 | 114.5 | 110.4 | 7.50 | 7.60 |
| map, `map1` | 133.6 | 130.9 | 228.1 | 223.4 | 118.2 | 114.7 | 7.30 | 7.30 |
| map, `map2` | 144.7 | 143.7 | 241.2 | 249.0 | 119.5 | 121.1 | 6.50 | 6.80 |

The pools remove 18-19 of those buffers and 25 ms of `CreateCommittedResource`
a frame, and the frame time does not notice: +0.1 and +0.3 ms on the pool pairs
(in the *worse* direction), p99 within 12 ms either way, fps within 0.1. The
same for the map switches (+1.0 and +2.7 ms, both in the worse direction; 0.0 and -0.3 fps). That is the honest result: **at the boat, this churn is not on
the frame's critical path**. The reason is visible in the same table: the
submitting thread's preparing does not drop by the 25 ms the pools save
(120.3 against 122.1, 114.5 against 110.4), because the read-backs are recorded
by the title's own threads, not by the one that submits; and the card is ~90%
busy (127 ms of a 136-144 ms frame). The saving is real work removed from those
threads — and it buys no frame.

### The remap skips

`VICTORY_MAP_SKIP=1` makes `XMemMapPhysicalPages` (and the scatter path's own
per-page loop) return without unmapping and mapping again when the pages asked
for are already where they are asked to be; `VICTORY_MAP_SCATTER=1` makes
`XMemMapPhysicalPagesScatter`'s pages go in groups under one lock instead of
one `XMemMapPhysicalPages` call a page, even when the title's mapping seems
quick. Both are off by default.

Measured: **0 of 1,884,914 `XMemMapPhysicalPages` calls were already in
place**, in either mode, and 0 of 157,212 scattered pages were skipped. The skip has nothing to skip in this
title's Chapter I boat, and the batching has almost no work to batch there
(0-1 scatter calls a frame in the world, 34-103 pages, against 22 s of the
six runs' 1,306 calls in the loading bursts). So neither can pay at the boat,
and neither is in the preset.

### Switches

| switch | default | what it does |
|---|---|---|
| `VICTORY_CHURN=1` | off | one `churn counts:` line a second: the host's upload and read-back buffers, their Map/Unmap and releases, pool takes/gives, `XMemMapPhysicalPages`(Scatter) calls, no-ops and ms, ms inside the creates (heaps, placed and the other kinds are fields with no site yet) |
| `VICTORY_UPLOAD_POOL=1` | off | upload buffers from a size-class pool, warm floor 2 a class, 64 MB cap |
| `VICTORY_READBACK_POOL=1` | off | read-back buffers from the same pool |
| `VICTORY_MAP_SKIP=1` | off | a remap of pages already in place is skipped |
| `VICTORY_MAP_SCATTER=1` | off | the scatter path's pages in groups under one lock |
| `VICTORY_UPLOAD_FLOOR` | `2` | buffers kept of a class even when the pool is at its cap |
| `VICTORY_UPLOAD_POOL_MB` | `64` | the most bytes either pool keeps |

No switch is added to `rx7600-rdna-quality`: nothing here moved the frame.

### What is proven, and what is next

- Proven: a frame at the boat makes 21-22 host upload and read-back buffers
  (19 of them read-backs) and maps/unmaps about as many, 25-66 ms of kernel time spread
  over the threads that record texture read-backs; the read-back pool serves
  98.7% of them from 17-26 kept buffers (5-6 MB) and takes 25 ms a frame off
  that account; the upload pool serves none of its asks as filed; the title's
  remaps are a loading cost (1.88M calls, 192 s, 0 already in place), not
  a boat cost.
- Not proven, and not claimed: any frame time. The pools are off in the preset
  until a quiet-PC booking shows one, and neither a smaller frame nor a better
  p99 was seen here (+0.1 to +2.7 ms medians, p99 within +/-12 ms, fps within
  0.1, with every run sharing the machine with another agent's build).
- Next: make a pooled upload at its class's size (the one-line reason the
  upload pool never hits), and price the read-back pool where the threads that
  record read-backs are the limit — the loading and streaming stretches, where
  the mappings also live — rather than at the boat, which is card-bound.

## The card's live budget: what textures, targets and card buffers are sized by (2026-11-30)

nathanbzrr's crossducking/RAZDA4A-XEN #1, "fit 8GB safe profile to live VRAM
budget" (merged 2026-11-28), is the first memory policy of this code family
written for the budget Windows' video memory manager gives a process *in play*.
On an RX 7600 8 GB it measured the local budget at about 7.4 GB at boot and
about 5.9 GB in play - DWM and the title's first world frame lower it - so a
policy written against the boot number is written against ~1.5 GB that are
gone. At 78 % of the boot budget, 1,024 MB kept for render targets and
card-buffer copies up to 1,024 MB, that process stood 0.5-1.3 GB over the live
budget and stalled in 200 ms copy-backs (3.67 fps native). Its three numbers -
65 %, 2,048 MB, 768 MB - gave 12.7 fps native and a 6,169 MB peak against a
5,934-5,981 MB live budget (188-235 MB over it, against the 0.5-1.3 GB before),
0 out-of-memory and 0 device removals; a control run with the old 1,536/1,536
overrides gave 6.8 fps.

### What our runtime was doing

`rx7600-rdna-quality` sets `VICTORY_TEXTURE_BUDGET_MB=4608`, and
`resource::room` answers `filled < limit` before it looks at the card's budget
at all (the section above, "The card's memory: 1.3 GB over budget"): the
texture cap, the 3,072 MB kept for render targets and the 512 MB cap on card
buffer copies were each written against the boot budget, and the residency line
put the card 1,335 MB over its 6,432 MB budget at the boat.

### rdna 0148: the three numbers follow the live budget

`crates/victory-gpu/src/vram.rs` re-reads `DXGI_QUERY_VIDEO_MEMORY_INFO`'s
local budget while the title plays - at most once a second, on the first
question and whenever a policy number is asked for - and recomputes the three
numbers when the budget moves by 128 MB or more. The tier (8 / 12 / 16 /
large) is fixed from the first budget seen: a card does not change size
mid-run. On the 8 GB tier #1's numbers are kept as ceilings and taken as
shares of the live budget:

| 8 GB tier | boot budget (7,365 MB) | in play (5,573-6,432 MB across every run here) |
|---|---:|---:|
| textures may fill | 65 % | 65 % |
| kept for render targets | 2,048 MB | 1,852-2,048 MB (a third of the budget) |
| card buffer copies up to | 768 MB | 694-768 MB (an eighth of it) |

The 12, 16 and large tiers keep exactly the numbers they had (90 %, 3,072 MB
and 512 / 2,048 / a quarter of the budget respectively);
`VICTORY_TEXTURE_ROOM_PERCENT`, `VICTORY_CARD_ROOM_FOR_TARGETS_MB` and
`VICTORY_CARD_BUFFERS_MB` still win over the policy. A fixed
`VICTORY_TEXTURE_BUDGET_MB` still short-circuits all of it, and now says so in
the log, because it is what makes the card run over budget by design.

The residency line prints the policy beside the budget it was computed from:

```text
residency, the card as the system counts it: budget 6406 MB, in use 7710 MB (over by 1304 MB / 0 MB free); ...
the policy it is admitted at, from the live budget: textures at 65 % of it, 2048 MB kept for render targets, card buffer copies from 16384 KB to 768 MB (8 GB tier, live budget 6406 MB); ...
```

Four unit tests cover the tiers (`vram::tests`), and the card-limits test in
`shadow` now checks the live-budget numbers (768 MB at the boot budget, 741 MB
at 5,934 MB).

### Measured on this PC

At the Series X preset, at the boat (one booking, 5 runs, `logs/bench-input.txt`,
`VICTORY_BENCH=450,600`, captures at world+450 and world+1050):

| run | settings | fps | card busy | preparing | draws/frame | budget / in use | over |
|---|---|---:|---:|---:|---:|---|---|
| a1 | today | - | - | - | - | - | the title faulted (0xc0000005 at `victory-image+0x23cf683`, a write at 0x0) before the window, at 4,076 MB of a 7,366 MB budget - 3,290 MB under, no device removal: not memory pressure, and unexplained |
| b2 | live | 5.28 | 60 % | 14.2 ms | 1,001 | 5,726 / 7,408 MB | 1,682 MB |
| b3 | live | 4.53 | 77 % | 17.8 ms | 2,460 | 6,160 / 7,433 MB | 1,272 MB |
| a4 | today | 3.41 | 90 % | 25.0 ms | 3,264 | 5,573 / 7,708 MB | 2,135 MB |

The live arm's two runs average 4.91 fps against today's 3.41 (one run), and
carry 453-863 MB less over the budget, with the card 60-77 % busy instead of
90 % and preparing 14-18 ms instead of 25 - fewer 200 ms copy-backs, which is
the mechanism #1 describes. The policy line shows the numbers following the
budget in play: `textures at 65 % of it, 2048 MB kept for render targets, card
buffer copies from 16384 KB to 768 MB (8 GB tier, live budget 6174 MB)` at
6,160 MB and `... 1916 MB ... 718 MB (... live budget 5757 MB)` at 5,726 MB.

Three things keep this from being a proof, and they are why nothing below
rests on the fps alone: all three measured runs shared the PC with 7-10
cargo/rustc builds from other chats (the runner marks them CONTENDED); **the
runs are not in the same scene** - the input tape is frame-indexed, and at
2-5 fps the same frames land at different points of the chapter, which the
captures show directly (world+450 is a two-shot of the crew on the boat in
today's run and an iguana on the beach in the live one), so the 600-frame
windows compare different content, and the draw counts (1,001-3,264) differ
with it; and today's first run faulted in the title's own image before its
window. The runner's own test says the difference is **not proven** (+30.5 %,
gap 1.50 fps against a 0.38 fps allowance).

### The picture at the same moments

`logs/caps-quality-live/frame-2792.png` is today at world+1050 and
`frame-2739.png` is live at world+1050 (both 3,840x2,160, which `capture`
halves to 1,920x1,080): both runs are back at the boat, the same bridge and
the same shoreline, and at native pixels the engine covers' "320" decals, the
seats, the hull and the far trees carry the same detail in both - no missing,
late or blurred texture in the live arm. That is one moment, not a scene: the
earlier pair (world+450, `frame-2192` against `frame-2139`) is the two
cutscenes described above, so what this shows is that 65 % does not soften the
picture where the two runs can be compared at all.

### What 65 % does not do at 4K

The live arm still ran 1,272-1,682 MB over a 5,726-6,160 MB budget. At that
budget the floor without texture blocks is most of it - in b3, 3,014 MB of
host copies (title memory the host keeps, 1,916-2,048 MB of targets among
them), 760 MB of card buffer copies, 80 MB of windows, 80 MB of BVH and
~1,387 MB of the rest, against 6,160 MB - which leaves ~840 MB of the budget
for texture blocks, a share of about 14 %. So the card could only be brought
under by a texture share far below 65 %, which starves the picture: the share
is not a knob that buys both. #1's numbers fit the 1080p Series S profile it
measured; at Series X's 4K they halve the overrun, not remove it.

### The balanced preset (1080p)

`rx7600-rdna-balanced` was measured in a second booking, with the window moved
to 1,800 frames after the world: the first attempt's 450-frame window at 18 fps
landed inside the tape's recorded presses and measured a 59-draw screen
(`logs/victory-20261130-190444.log`).

| run | settings | fps | card busy | preparing | draws/frame | budget / in use | over |
|---|---|---:|---:|---:|---:|---|---|
| a1 | today | 8.80 | 62 % | 27.8 ms | 3,654 | 6,478 / 6,180 MB | under 298 MB |
| b2 | live | 7.16 | 52 % | 20.2 ms | 3,704 | 6,141 / 5,642 MB | under 499 MB |
| b3 | live | 8.51 | 61 % | 18.4 ms | 3,403 | 6,200 / 5,539 MB | under 662 MB |
| a4 | today | 8.76 | 64 % | 25.6 ms | 3,750 | 6,272 / 6,479 MB | over 207 MB |

Today 8.78 fps (spread 0.04) against live 7.83 (spread 1.35): today is 0.95 fps
faster - the runner's own test calls that not proven (gap 0.95 fps against a
0.70 fps allowance, Welch t 1.4) - and both fit or nearly do - today's two runs straddle the budget (298
MB under to 207 MB over, as the budget itself moved 6,272-6,478 MB between
runs) and the live arm leaves 0.5-0.7 GB free. So at 1080p the fixed 4,608 MB
cap is not what costs frames: it keeps ~1.5 GB more textures and runs faster,
207 MB over or not, which is the same thing the 4K arm shows from the other
side. `rx7600-rdna-balanced` is left as it was.

### The preset

`rx7600-rdna-quality` keeps `VICTORY_TEXTURE_BUDGET_MB` at 4,608 for now. The measured arms above are rdna 0148 in the binary (the policy line prints the live budget it used), and they say the picture holds and the card is 453-863 MB less over its budget at 60-77 % busy instead of 90 %. The *play* build now carries 0148 too: `kalaga-prs` fast-forwarded to 4c770909 on 2026-12-01 and its diag binary was rebuilt, so in `rx7600-rdna-quality` the card-buffer cap follows the live budget (768 MB at the boot budget, 756 MB in play) and the base arm is one env line away (`VICTORY_CARD_BUFFERS_MB=512`). The 4K card-buffer A/B that decided it is in `docs/leonida-cpu.md`: same binary, same save, the boat, 6.4/7.1 fps against 5.0/4.9 (two full live arms, both above both base arms; a shorter repeat agrees on the mechanism), snapshots 1.5-3.2 ms against 52-58, preparing 31.6-32.3 against 104-112, at 8.17-8.37 GB in use against 7.87-7.89 (no device removal). **`VICTORY_TEXTURE_BUDGET_MB` stays at 4,608**: that is the half of the split this A/B did not test, and dropping it hands textures to 0148's 65 % of the live budget; the 4K booking measured that share under contention across different scenes, not proven clean. `rx7600-rdna-balanced`, measured in its own booking above, keeps its cap on the numbers: today 8.78 fps against the live arm's 7.83 (not proven either way), both fitting or within 207 MB of it. The rest of the 8 GB presets (and their +safe retries) pin their old 512 MB cap in `kalaga/presets.py`; none of them was measured with the policy, and `rx7600-rdna-quality`'s +safe keeps the policy.

## Learn from Leonida: why ProjectLeonida/mandy's runtime is faster, and what we took

[ProjectLeonida/mandy](https://github.com/ProjectLeonida/mandy) (GPL-3.0, a continuation of
NotRexed's Leonida; its runtime is `d3d12/`, "grown from VIctory and its forks") measures 16-18
fps on an RTX 4060 Ti and 14-16 fps walking downtown on an RX 6800, at 2560x1440 output with the
title's own dynamic resolution (1080-1440 lines) and upscaler, about 10,500 draws a frame. This PC
runs 7-8.5 fps at the boat, 3840x2160 output at 0.67 scale. The ranked table of their measured
changes, what each maps to here, and what we already had is `docs/leonida-compare.md`.

**Prior runs point away from the pixel-matched setting as the 2x.** Their 2.07-2.49 Mpx with the title's upscaler against our 3.72 Mpx
is a real difference, but ours draws only about 3.9k commands a frame against their ~10.5k, and
our own 1080p arm cost the same as 4K: at this point the frame is not output-bound. The
4K-at-0.67 against 2560x1440-at-1.0 A/B measured +2.3 % on the frame window
(-9.8 % on the old metric, not proven); the 2.07 Mpx dynamic arm was
unmeasured then -- it is rdna 0153 now (9.9 against 7.2 fps,
`docs/retail-preset.md`).

**What we already had.** Their headline (settling copies in the card's memory, 53 ms a frame) is
our relay: `VICTORY_RELAY=2`, `VICTORY_RELAY_COPY=1`, `VICTORY_CARD_STEPS=2` (the handoff's relay
landings are 55-57 ms; this turn did not re-measure the 53 ms here). `LEONIDA_LIST_FRONTS`/`LEONIDA_FRONTS_LEAN` are our `scan_fronts`/`join_fronts`
(`VICTORY_JOIN_PARTS=8`); the small-buffer pool is half our read-back pool (0147); the prompt
movie is 0145.

**Two ports, each behind a switch and off by default** (next free numbers after main's 0149):

- **0150 `VICTORY_ALIAS_DIRECT`**: a placed R9G9B9E5 view of an R32_UINT/SINT texture the host
  writes is copied texture-to-texture instead of through a buffer (one `CopyTextureRegion` instead
  of two, no buffer, no second barrier pair). Mandy's `LEONIDA_ALIAS_DIRECT`, `2.6 ms` a frame
  (-0.9) on their RTX 4060 Ti, the card's copy 1.9-2.0 ms instead of 3.6. The cached copy is keyed
  by the path as well as the view, so `VICTORY_AB` measures it by turns. WARP test
  `alias_direct_copies_texture_to_texture` passed, with and without `VICTORY_D3D12_DEBUG=1`
  set (`VICTORY_D3D12_WARP=1`; the debug layer itself is not installed here, the
  variable only warns), plus the pair-table test.
- **0151 `VICTORY_COPY_SCOPED`**: a title buffer copy or a copy at its place in a list forgets only
  the ahead copies it can change (spans touching the write, or a 64 KiB page the title shows
  elsewhere of it), instead of every ahead copy; a step that runs our code still forgets all, and
  the switch needs `VICTORY_ASK_ONCE` (default on). Mandy's `LEONIDA_COPY_SCOPED`, 2-3.4 ms of the
  submitting thread on their RX 6800, 0.76-0.86 on their 4060 Ti. More than `MANY_VIEWS` views of
  a page, or more than 256 places, falls back to forgetting every copy. Tests:
  `a_title_write_forgets_only_the_copies_it_may_change`,
  `a_write_reports_every_other_place_its_pages_are_shown_or_none`, plus the counter line.

**Measured here.** One valid **pixel-matched** A/B (`scripts/bench.py ab`, a warm-up, then A
B, 900 measured frames each, the same tape and the head-to-head's data copy, not restored
between launches): 4K at 0.67 **4.21 fps**, 93 % card busy, 14.1 ms preparing, 3,801 draws
a frame; 1440p at 1.0 (fixed 3.69 Mpx) **4.31 fps**, 85 %, 25.7 ms, 2,981. Both arms draw
about 3.7 Mpx, so this prices pixels at equal internal resolution, not the title's dynamic
1080-1440 arm (2.07 Mpx), which is **still unmeasured here** (rdna 0153's retail preset measures it: 9.9 against 7.2, `docs/retail-preset.md`). The frame window says **+2.3 %**,
the old last-25-lines metric says **-9.8 %** (4.10 against 3.70), so the direction is not
stable; one run each, the bench's allowance is **0.00 fps**, not proven. The diag binary was
built at 20:00, before the fixes in 54c02358/f711115c; both arms run with the switches off,
and the alias-cache source-key change is not in the measured binary, so these are pre-fix
default-path numbers. The HUD and minimap are correct in both arms
(`logs/leonida-4k/frame-3146.png`, `logs/leonida-1440/frame-3192.png` and the +24-frame
pictures). At equal pixels the head-to-head found ours faster (5.8/6.6 against 1.2/2.1 at
1440p 1.0; 4.9/5.5 against 1.4/2.2 at 4K 0.67); Leonida's default 10.9/11.2 is at its
1080-line floor, 2.07 Mpx. The switch booking was cancelled to protect this slot, so the
two switches remain **off by default and unproven in game**; what is proven is the unit and
WARP coverage below and the 128-patch series.

**What this says about the 2x.** Neither port is a 2x switch, and the pixel-matched setting is
not either (2.3 % faster on the frame window, 9.8 % slower on the old metric). The rest of the
default-setting gap is the pixels (2.07 against 3.69 Mpx) and each runtime's scaling with them.
The ranked table's point is that the biggest measured items are already here or blocked/risky,
so the remaining direction is the runtime's per-command and memory costs, not one missing
switch.

**Not ported, and why.** `LEONIDA_PLACED_TITLE`/`PLACED_UNDECLARED` (20-48 ms of the submitting
thread) is the biggest remaining item we do not have; it changes when a copy is taken for the
title's own and needs its own picture tour, so it is left for a dedicated turn rather than claimed
here. `LEONIDA_SCRATCH_CARD` is blocked because this PC's card reports no
`D3D12_HEAP_TYPE_GPU_UPLOAD`. The texture-hash backoff risks the picture. The rest are 0.3-1.7 ms
each or measured slower here (barrier narrowing, wave32, the upstream VIctory-RDNA batch;
`docs/leonida-compare.md` has the full table).

## The 0131-0147 regression: no switch, the CPU fixed, the 4K frame still 1.6x on pixels (2026-12-02)

The FACTS were: the play build (0130 + 0148, `4c770909`) runs **8.0-8.4 fps** at Chapter
I's boat, the full series through 0147 runs **3.5 cold / 3.0 warm**, and turning two of its
switches off moved it only to 4.8-4.9 — so "something in 0131-0147 halves fps". Four
bookings later: **no default-on switch is the cost** (stage 1), **0148 closes the CPU gap
and the frame stays 1.6x behind** (stage 2), and what is left is per-pixel work on the
card (stage 5). The number is the median of the last 25 frame lines with 1000+ draws
(`scripts/regress_read.py`; the tables' h2h column is the booking runners' `scripts/h2h.py read`);
each profile row is the runtime's own per-frame lines inside those same 25 frames
(`scripts/regress_profile.py`, sharing `scripts/regress_common.py`).

### Stage 1: every default-on switch, one booking (2026-12-01)

One booking (`logs/measure-regress.log`, runner `logs/measure-regress.sh`, configs
`logs/rdna-config.regress-*.toml`): the play build as the control, the series build
(`D:/VIctory-RDNA-mainbuild`, through 0147) as the base, same preset
(`rx7600-rdna-quality`), same keys tape, and a dedicated save copy (`logs/pc-data-regress`,
a copy of the samebuild pristine, **restored before every launch**, so the title's autosave
cannot move the scene — the user's `logs/pc-data` is never touched). 615 s a run. The arms
ran in the order below: the base first and last, the play arm in the middle, so the
comparison does not assume an alternating schedule.

| arm (booking order) | switches | fps (last-25) | window | ms | draws | preparing | h2h window |
|---|---|---|---|---|---|---|---|
| series 0147, base 1 | — | **4.30** | 3.7-5.0 | 230.4 | 3,820 | 76.3 ms | 3.6 |
| 0142 off | `VICTORY_MESH_ONE_DIM=0` | **4.00** | 3.5-5.1 | 250.6 | 3,917 | 94.1 ms | 4.0 |
| series 0147, base 2 | — | **4.20** | 3.7-5.2 | 236.3 | 3,794 | 104.2 ms | 4.1 |
| **play build** (0130 + 0148) | — | **7.40** | 6.0-7.8 | 135.0 | 3,816 | 41.6 ms | 7.7 |
| 0142+0138+0136 off | 3 switches, warm-up (retranslates) | 4.50 | 3.6-5.6 | 222.0 | 3,851 | 81.9 ms | 3.9 |
| 0142+0138+0136 off | the same, measured | **3.90** | 3.7-4.9 | 253.6 | 3,882 | 79.4 ms | 3.5 |
| series 0147, base 3 | — | **3.90** | 3.0-4.4 | 254.7 | 3,817 | 71.6 ms | 3.3 |

The base's own spread over three runs is **3.90-4.30** (0.40 fps, 10 %). **No default-on
switch of 0131-0147 is the cost:**

- **0142 (`VICTORY_MESH_ONE_DIM`) is not the cost, and the terrain stays drawn.** Off, the
  frame is **4.00** against the base's 4.20-4.30 and 3.90 — inside the base's own spread,
  with 97 more draws. The terrain records that the switch starts drawing are free at the
  boat. The switch keeps its default (**on**): it is 0131-0147's one picture fix here.
- **0138 (`VICTORY_HELPER_LANES`) and 0136 (`VICTORY_SPLIT_JOINS`) are not the cost
  either.** All three off together is **3.90**, the same as the base's own last run; the
  arms' spread is the scene's, not a switch's. The 12-01 numbers that looked like +0.5-0.6
  each (hl0 4.90, sj0 4.80, `logs/measure-bisect.log`) came from a booking with **no base
  arm**; today's base is 4.2-4.3, so those were the same 10 % drift, read as a gain.
- 0137 (target inventory) is logging every twelfth memory line, 0139 is **test-only** (the
  fork's watch already had the behaviour; the patch adds the regression test), 0140 (frame
  time per report) and 0145 (the glyph movie) are startup/report costs, 0141 is `0` in the
  preset, and 0132/0135/0143/0144/0146/0147 are off by default and measured off
  (`docs/performance.md` has each). 0132's "line, not a wall" changes nothing on this PC:
  the card is 1.4-2.0 GB over the live budget, so a window is refused under either rule.

**What stage 1 could not test:** its series arms burn 121-124 ms in the submit thread's own
phases (below), so a card-side switch cost had slack to hide. Stage 3 re-asks that on the
tip.

### The same 25 frames, by field

Stage 1, one booking:

| | play (0130+0148) | 0147 base 1 | 0147 base 3 |
|---|---|---|---|
| fps / ms per frame | 7.4 / 135.0 | 4.3 / 230.4 | 3.9 / 254.7 |
| preparing | 41.6 ms | 76.3 ms | 71.6 ms |
| of it: asking the write watch | 11.6 | 10.1 | 9.1 |
| of it: the lists' steps (refreshes) | 22.5 (12.4) | 19.8 (11.9) | 18.2 (11.0) |
| of it: snapshots | **1.7** | **29.8** | **27.8** |
| of it: the heaps' records and what is swept | 2.2 | 41.0 | 51.1 |
| of it: at the end, waiting for the heaps' records | 1.5 | 8.1 | 6.9 |
| the submit thread stood waiting for the card | 0.5 | 35.8 | 45.1 |
| the submitting phases' own sum | 47.0 | 121.1 | 123.6 |
| the card had our work queued, share of the frame | 96 % | 97 % | 97 % |

Stage 2, a different booking, the same reader:

| | play | tip 0151 | 0147 base |
|---|---|---|---|
| fps / ms per frame | 8.2 / 122.2 | 5.2 / 193.6 | 4.9 / 205.7 |
| preparing | 34.1 ms | 38.2 ms | 78.3 ms |
| of it: snapshots | **1.4** | **1.6** | **40.0** |
| of it: the heaps' records and what is swept | 2.3 | 3.5 | 5.9 |
| the submit thread stood waiting for the card | 0.9 | 1.7 | **0.0** |
| the submitting phases' own sum | 38.1 | 42.7 | 85.6 |
| the card had our work queued, share of the frame | 97 % | 97 % | 96 % |

**The standing number swings with the booking, so it is not the mechanism.** The same 0147
binary stood **35.8 ms** in base 1 (another chat's `cargo`/`rustc`, 6 processes at 100 %,
was up), **45.1 ms** in base 3 (cargo gone from 22:04), and **0.0 ms** in stage 2's base arm
— while its snapshots grew from 28-30 to 40.0 ms. What is stable is the **CPU work**:
snapshots 1.4-1.7 ms in the play and the tip against 28-40 ms at 0147, and the phases
38-47 ms against 85.6-123.6. The card had our work queued 96-97 % of the frame in every 4K
arm of both stages, so neither booking shows it idle waiting for a starved submit thread;
the series does more work on both sides.

### Stage 2: the tip's CPU is within 5 ms of the play's, its frame is 1.58x (2026-12-02)

One booking (`logs/measure-regress2.log`), the same save restored per launch, three arms,
`fail=0`, `dirty=0`, no `cargo` in any arm: play **8.20** (7.9-8.4), the tip
(`D:/VIctory-RDNA-samebuild2`, 128 patches through **0151**) **5.20** (3.7-5.9), the 0147
base **4.90** (4.1-5.6).

- **0148 does what it was ported for.** Preparing **78.3 -> 38.2 ms**, snapshots
  **40.0 -> 1.6 ms**, the heaps' records **5.9 -> 3.5 ms**, the submit thread's own phases
  **85.6 -> 42.7 ms** — against the play's **38.1 ms in the same booking**. (0149 is
  test-only and 0150/0151 are off by default, so the CPU win is 0148's live budget.)
- **And the frame barely moves.** The tip is **+0.30 fps** over the base (5.20 against
  4.90, inside the base's own 0.40 spread) and **3.00 fps** under the play. The submit side
  loses **43 ms** of its own phases and the frame loses **12 ms**: most of the freed CPU
  does not convert, because the card had our work queued for **97 % of the frame** in both
  (188 ms of the tip's 193.6, 118 ms of the play's 122.2) with the same draws (3,832
  against 3,884). **The rest is per-frame work on the card.**
- **The comparison that matters is inside one booking.** The 0147 base measured 3.90-4.30
  in stage 1 and 4.90 in stage 2 — a booking-level drift of +0.6-1.0 fps; the tip's +0.30
  is measured against the base in the same booking, not across bookings.

### Stage 3: 0138 is not the bulk; the 1080p pair is CPU-bound (2026-12-02)

`logs/measure-regress3.log`, one booking, three arms, the same save restored per launch:

| arm | preset | fps (last-25) | window | ms | preparing | card queued | cargo up |
|---|---|---|---|---|---|---|---|
| play @1080 | balanced (512 MB cap) | **10.50** | 10.0-10.8 | 95.2 | 75.8 ms | 71 % | no |
| tip @1080 | balanced (512 MB cap) | **9.70** | 8.8-10.6 | 102.9 | 73.6 ms | 67 % | **yes** |
| tip @4K, 0138 off | quality (live cap) | **4.90** | 4.0-5.9 | 203.1 | 37.6 ms | 98 % | **yes** |

- **0138 cannot be the bulk of the gap.** With `VICTORY_HELPER_LANES=0` the tip measured
  **4.90** — against 5.20 for the same tree with the variant on in stage 2, and with
  `cargo` up in the off arm. That is far from the ~3 fps to the play, so the helper-lane
  variant is not what costs the frame; it stays on, and stage 5 repeats it on a clean arm.
- **The 1080p pair answers nothing about pixels.** `rx7600-rdna-balanced` pins the
  card-buffer cap at 512 MB, which re-opens the cost 0148 closed: snapshots are
  **27.1-27.3 ms** in both 1080p arms (against 1.4-1.7 at 4K) and the card had our work
  queued only **67-71 %** of the frame, so both arms are CPU-bound and measure the snapshot
  tax. The tip's arm also ran with `cargo` up, so its 9.70 against the play's 10.50 is
  contended, not a clean ratio.

### Stage 5: the excess is per-pixel work, not the command stream (2026-12-02)

One booking (`logs/measure-regress5.log`), four arms, each started only when no `cargo`
was up; the runner counted one arm contended — **play @1080, `cargo_seen=1`** — so that
arm is a lower bound. Same save restored per launch, 640 s a run.

| arm | output drawn | fps (last-25) | window | ms | preparing | card queued | cargo up |
|---|---|---|---|---|---|---|---|
| play @1080 | 1920x1080 at 0.8 (1.33 Mpx) | 13.00 | 10.2-14.1 | 77.0 | 37.0 ms | 89 % | **yes** |
| tip @1080 | the same | **13.60** | 9.4-14.2 | 73.6 | 31.1 ms | 89 % | no |
| tip @4K | 4K at 0.67 (3.72 Mpx) | **4.90** | 3.9-5.8 | 203.7 | 37.7 ms | 98 % | no |
| tip @4K, 0138 off | the same | 4.60 | 4.5-4.9 | 215.1 | 42.8 ms | 98 % | no |

- **At 1.33 Mpx the two builds meet.** The tip measures 13.60 against the play's 13.00,
  and the play's arm had `cargo` up. On the h2h window the same arms are play 14.2 against
  tip 12.9 — within ~10 % either way. The tip's 73.6 ms frame with work queued 89 % of it
  bounds its card work at **<=65 ms** — a build with 1.6x the play's card work (~110 ms)
  could not fit in that frame. **No per-draw excess of the 4K gap's size is left at 1.33
  Mpx.**
- **The tip's frame scales with the pixel count; the play's does not.** 4.90 -> 13.60 is
  **2.78x** for 2.8x fewer pixels, almost exactly linear. The play goes 7.4-8.4 -> 13.00,
  only **1.55-1.76x**, because at 1.33 Mpx its CPU side — preparing 37.0 ms plus 14.7 ms
  copying back — sets a 52 ms floor under its 77 ms frame. So the extra ~70 ms the tip spends per 4K frame is
  **pixel work the play does not do**, on the target/shader side: a per-draw, per-state or
  command-stream cost would not vanish when the pixels do.
- **0138 is not it, and is worth keeping.** With `VICTORY_HELPER_LANES=0` the tip drops to
  **4.60** and brings back a **35 ms** card wait ("on the GPU" 35.3 ms, stood waiting
  34.9 ms) that the tip otherwise does not have. The variant costs the frame nothing and
  takes that wait away; it stays on.
- **The tail moved too.** The tip @4K arm's p99 was **3.5 s** (stage 2's tip: 0.36 s) — one
  long stall inside the window; the medians above still order the arms, but the tip's 4K
  tail is not stable.
- **What is left:** name the pixel-side difference. It is not behind a switch: 0132, 0135
  and 0141 are off by default in the tip, 0142 off at 4K already measured 4.00 a frame in
  stage 1, and 0138 is cleared. So stage 6 split the range with a build; it is below.

#### Stage 6, the prefix split: the first half carries it (2026-12-02)

One booking at the same 4K preset, save restored per launch, nothing contended
(`logs/measure-regress6.log`, `fail=0`, `contended=0`). H1 is `D:/VIctory-RDNA-h1`
(0130+0148 plus 0132,0135,0136,0137,0138,0139,0140; the seven patches applied 7/7), built
in the same booking; the base is `D:/VIctory-RDNA-mainbuild`.

| arm | tree | fps (h2h median) | ms | p99 | draws (last-25) | preparing ms |
|---|---|---|---|---|---|---|
| play | 0130+0148 | **8.8** | 113.6 | 347 | 3,853 | 35.8 |
| H1 | +0132..0140 | **4.3** | 222.5 | 553 | 3,856 | 46.2 |
| base | 0130+0132..0147, no 0148 | **4.7** | 210.4 | 498 | 3,857 | 88.5 |

H1 runs at the base's speed (4.3 against 4.7, both inside the ~10 % either-way window) and
at half the play's, with the same draws (3,856 against 3,853). **The 4K frame's excess is in
0132-0140**, the seven patches before 0141; 0141-0147 add nothing measurable to it. The card
is busy 97 % in H1 and 95 % in play, so the extra work is the card's, not the submitting
thread's. This re-reads two earlier results: 0142's off-is-slower and 0148's CPU fix were
both measured on a tree that already had the first half's cost, so neither could see it.

#### Stage 7, splitting the first half: 0132 about a frame, 0135/0136 two more (2026-12-02)

One booking (`logs/measure-regress7.log`, `fail=0`), the same preset, save restored per
launch; h1a and h1b were built inside the booking (145 s and 140 s).

| arm | tree | fps (h2h median) | ms | p99 | draws | preparing |
|---|---|---|---|---|---|---|
| play | 0130+0148 | **8.6** | 116.1 | 1352 | 3,805 | 34.1 |
| h1b | +0132 | **7.7** | 129.4 | 643 | 3,862 | 35.7 |
| h1a | +0132,0135,0136 | **5.8** | 171.5 | 632 | 3,798 | 32.7 |

0132 alone is about a frame (11 %, at the booking window's edge); 0135 and 0136 together
another **1.9 fps**. The card is busy 94-96 % in all three arms, so this is card work again,
and it comes in steps rather than from one switch: no single patch of the first half costs
the whole 3 fps. The small memory lines are no help either — every arm, the play included,
is 1.5-1.8 GB over the card's budget (play 8,135 of 6,407 MB, h1a 7,830 of 6,405), so
paging is a background all the arms share, not the step.

#### Stage 8, swapping 0135 for 0136 costs 3.5 fps (2026-12-02)

One booking (`logs/measure-regress8.log`, `fail=0`, `contended=0`), the same preset and save
restored per launch; h1c and h1d built inside the booking.

| arm | tree | fps (h2h median) | ms | p99 | draws | preparing | card busy |
|---|---|---|---|---|---|---|---|
| h1c | +0132,0135 | **8.4** | 118.4 | 268 | 3,932 | 35.8 | 95 % |
| h1d | +0132,0136 | **4.9** | 203.1 | 824 | 3,895 | 32.9 | 97 % |
| play | 0130+0148 | **10.3** | 96.8 | 367 | 3,831 | 33.6 | 95 % |

The two prefix arms swap one patch for the other: h1c carries 0135 and runs at 8.4, h1d
carries 0136 and runs at 4.9 — **3.5 fps, 85 ms, for 0136**, at the same draws (3,895 against
3,932) and with the card busy in both. It is a level, not a window effect: h1d is 4.9 here
and 5.2-5.3 in stage 9. h1c is 1.9 fps under the play, which is 0132's and this booking's
spread (stage 7 measured 0132 at 11 % in its own booking); 0135 sits in the fast arm, 0136
in the slow one.

#### Stage 9, 0136's JOIN pass is innocent (2026-12-02)

What 0136 adds is a JOIN pass: `shader_opt()` ORs it back into every stage's clean-up unless
`VICTORY_SPLIT_JOINS` is 0, and it rewrites any block with more than four predecessors. One
booking (`logs/measure-regress9.log`, `fail=0`), the same preset:

| arm | fps (h2h median) | ms | p99 | draws | preparing |
|---|---|---|---|---|---|
| h1d, width 4 (the default) | **5.2** | 192.3 | 453 | 3,946 | 34.5 |
| h1d, `VICTORY_SPLIT_JOINS=0` | **5.2** | 189.0 | 1,339 | 3,862 | 36.8 |
| base + JOIN kept to compute stages | **4.7** | 210.4 | 1,527 | 3,866 | 86.7 |

The pass off changes nothing (5.2 against 5.2), and a compute-only JOIN on the whole range's
base is 4.7 — the base's own number in stage 6. **The JOIN pass and the relays it writes are
not the cost**; that fix (`D:/VIctory-RDNA-fixbase`, `74019cc3`) was dropped rather than
exported.

#### Stage 10, what 0136 costs: a compute program `warm` had given up on (2026-12-02)

0136's other change is `warm-bad.txt`, the list of pipelines `victory warm` gave up on.
Before it a line was `{key} …`; 0136 began reading `{fingerprint} {key} …` and drops a line
whose fingerprint is not this translator's and this driver's — which every pre-0136 line is.
The one line on this machine, 48 bytes from 11-28, names the program 0136 was written for:

    0743af219ca9056114e8d5aa6f099523 hung for 180 s

`compute`, shader `39f0e9aeb156a61c`, dispatched **1.1 times a frame**. Play and h1c refuse
it and count it dropped ("dropped 1.1/frame … refused [compute 39f0…]"); in stage 9's h1d
the host pipeline is made 1.2 s after the run's first frame and first bound at frame 1707.
h1d and the fixed arm carry the same translations (0136's cache key: the patch touches
neither `shader_opt` nor `host_settings`), so the refusal is the only difference between
their 4.9-5.3 and 8.6.

The line is stale: `warm-done.txt` holds the same key under fingerprint `5ced183ab1e0b493`,
and the program finished in about two minutes even with the JOIN pass off. 0136 is right
that it can be made; a run need not make it. 0163 keeps the line because the play build
does, and at 1.1 dispatches a frame it is 85 ms of the 4K frame that build does not pay.

#### Stage 11, the fix against the play in one booking (2026-12-02)

**0163** keeps a line with no fingerprint in it — 32 hex characters, where a fingerprint is
16 — so a line written before 0136 stays, as it did before it — deliberately, matching
0130+0148's frame; a line written since is still tried again under another fingerprint, and deleting the line still retries it. One booking
(`logs/measure-regress11.log`, same preset and save per launch; the play arm ran with
`cargo` up, `contended=1`, so its number is held down):

| arm | fps (h2h median) | ms | draws | preparing | card busy |
|---|---|---|---|---|---|
| play | **8.8** | 113.9 | 3,854 | 31.6 | 94 % |
| h1d + 0163 | **8.6** | 116.4 | 3,838 | 33.3 | 95 % |

with "dropped 1.0/frame without a host pipeline: refused [compute 39f0e9aeb156a61c]". The
prefix that measured 4.9-5.3 without it measures the play's frame with it; the title's
compute pass is refused again, as the play build refuses it. **The arm is the h1d prefix (0130+0148+0132+0136)**; the tip with 0163 is stage 12.

#### Stage 12, the tip with 0163 against the play (2026-12-02)

The whole series with the fix, not the prefix: `D:/VIctory-RDNA-amtest` is the tip
(`0e62d4fb` — 0160 plus 0161/0162) with 0163 on top, built just before the booking (`logs/build-regress-tipfix.log`, 4m 38s). One booking
(`logs/measure-regress12.log`, same preset and save per launch):

| arm | fps (h2h median) | ms | draws | preparing | card busy |
|---|---|---|---|---|---|
| play | **8.4** | 119.4 | 3849 | 37.7 | 94 % |
| tip + 0163 | **8.7** | 115.1 | 3856 | 38.6 | 94 % |

The whole series with 0163 is the play's frame in this booking (**8.7** against **8.4** — 0.3 fps and 4.3 ms the better): 0136's step was the series' remaining 4K excess, and the row's goal is met at 4K. `cargo` was up in both arms (`contended=2`), so the pair is a lower bound for both.

### The RT-only skip A/B: not taken, -18.1 %

`logs/measure-rtskip.log`, on the play build in one booking, `VICTORY_SKIP_PIPELINES` with
the 45 ray-tracing-only pipeline hashes (`logs/rdna-config.rtskip.toml`, nothing else
changed, save restored per launch):

| arm | fps (last-25) | window | draws |
|---|---|---|---|
| rtbase 1 | **8.20** | 7.5-8.5 | 3,848 |
| rtskip 1 | **6.40** | 5.5-6.9 | 3,798 |
| rtbase 2 | **8.40** | 8.1-8.7 | 3,810 |
| rtskip 2 | **7.20** | 6.5-7.5 | 3,819 |

Both pairs lose (mean **8.30 -> 6.80, -18.1 %**), and the windows do not overlap: dropping
those 45 passes is slower, so they are not free work — the list is **not** taken and nothing
in the preset changes.

### What the play build's own spread does and does not say

The play build's **measured** arms across bookings are **7.4, 7.4, 7.7, 8.2, 8.2 and 8.4
fps** — a 14 % spread. The two low arms, 6.4 on 11-30 and 4.8 on 12-01, are both each
booking's **first launch, labelled "warm-up, not the measure" by its own runner**: 92 % and
64 % card-queued with 95-107 ms preparing, i.e. still translating shaders. The regression is
therefore real, and every claim here is an inside-one-booking comparison.

### The cause, the fix, and what is left

**0136 is the step** (stage 8: 8.4 without it, 4.9 with) — and its JOIN pass is not
(stage 9: 5.2 with the pass off against 5.2 on; 4.7 for a compute-only JOIN on the base,
which is the base's own number). What costs is the compute program `0743af…` that `warm`
gave up on (the line is stale now — the program compiles in about two minutes): 0136's
fingerprint change stops reading it, the program is made in the run's first seconds, and
its 1.1 dispatches a frame are 85 ms of the 4K frame (stage 10). **0163** keeps a line written before fingerprints, and the h1d prefix
returns to the play's frame (stage 11: play 8.8 fps, the fixed arm 8.6).
Nothing else in the range needs a default flipped: 0142 off costs the picture (black
shores), 0138 on is 0.3 fps faster and removes a 35 ms card wait, and the rest — 0132 about
a frame, 0137-0140 another 1.5 — has no switch of its own (stage 5's scaling puts the
series' remaining excess in per-pixel work). What is left is the title's own work, and it is
conditional: on a cache with no legacy line a fresh install still makes the program and
still pays for it — the pass the play build silently skipped, not slow code; and the tip with 0163 runs **8.7** against the play's **8.4** (stage 12).

**The series' numbering moved while this was written:** `patches/rdna` holds **142
patches through 0165** (0153-0160 landed from other chats; 0161 is the frame generation
chat's timeline patch, 0162 the recomp patch `docs/recomp.md` describes, 0163 is this
section's fix, 0164 the recomp layer's writer patch, and 0165 the in-game verifier), so
the next free number is **0166**. `D:/rdna-regress-tip` holds 0001-0152 (129
patches, applies clean, never built); `D:/VIctory-RDNA-samebuild2` is through 0151 (128)
and is what stages 2, 3 and 5 measured.

## Per-pass card time at the boat (2026-12-02)

The card is the limit in Chapter I: the play build reads 12.4-12.8 fps at the
boat with the card 91-92 % busy and 33 ms of preparing, so what is left to cut
is the card's own work. This section measures *which passes* it is in, at the
boat, with a timestamp around every title command list, and separates the
runtime's own work from the title's.

### The switch and the reader

`VICTORY_GPU_PASS_TIMES=<file>` (diagnostics builds, rdna 0168) writes one
line per title command list a frame, for 400 frames from the world's first
frame (`VICTORY_GPU_PASS_FRAMES`, 400; the world is a frame that records 1,000
or more draws and dispatches), then a `# done` trailer:

```text
<frame> <index> <ms> <draws> <dispatches> <copies> <targets> <pipelines> <first>
```

The time is a timestamp at the list's first command and one at its close, in
the list's own query heap (the machinery `VICTORY_GPU_TIMING` uses, two stamps
instead of one per command); the targets are the colour targets and depth of
its first draw, and the pipelines are every pipeline it binds, whose names
carry each stage's translated-shader hash. The frame is waited for, so the
stamps are there when the frame is collected. `scripts/gpupasses.py` ranks the
file:

```text
python scripts/gpupasses.py read logs/gpu-passes.tsv --top 25 --trim 2
```

Everything is divided by the window's frames, not by the frames a pass runs
in, so a pass that runs in 49 of 400 frames costs its time in those 49 and
nothing in the other 351 (`--by first` also prints its own average, "ms when it
runs"); the shares add up to the window's card time.

### The run

Diag build of `D:/VIctory-RDNA-passtime` (the play series through 0167 plus
this switch), preset `rx7600-rdna-retail`, the save restored from the pristine
snapshot (the user's `logs/pc-data` is not read or written), one launch booked
through the slot: `logs/gputimes/run-pass.sh`, `logs/gputimes/pass.out`,
`logs/victory-20261202-220735.log`, `logs/gpu-passes.tsv`. Frames
1,767-2,166 are the 400-frame window: **74.28 ms of card time a frame on
average**, and 91.2-142.0 ms in the last sixteen frames, once the boat's
stream has settled. The timing mode waits for the frame, so the relay's late
stage is off; in the window's frame lines it is 0.9-5.0 fps, 12-154 ms on the
card, 37-280 ms preparing and 12-249 ms copying back. The card work
is what the stamps measure. The window's 74.28 ms a frame is its own average:
its last sixteen frames (2,151-2,166) are 91.2-142.0 ms and its first frames,
while the boat's stream settles, are lighter. The play build's ~73 ms card busy
is a steady figure, so the two agree as an order of magnitude, not as a
calibration: compare the table's ranks, not its absolute ms, with the play
build. A pass that waits on a copy queue also pays that wait inside its own
stamp, so the rows that wait are high, not the total.

### The table (top 25 of 244 passes)

| # | ms/frame | share | frames | ms when it runs | lists | draws | dispatches | copies | targets | shaders |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 6.64 | 8.9 % | 400 | 6.64 | 1.00 | 178 | 18.0 | 0.00 | 1920x1080 f10 depth 1920x1080 f19 | [compute 3932709b61f074d0] |
| 2 | 4.93 | 6.6 % | 400 | 4.93 | 1.00 | 5 | 2.1 | 0.00 | 640x360 f54 | [vertex 96c9731667f957ab, pixel 6800ca4531a415e8] |
| 3 | 4.46 | 6.0 % | 400 | 4.46 | 1.00 | 206 | 26.0 | 0.00 | - | [compute 6200a2bc2cf0e9e8] |
| 4 | 3.70 | 5.0 % | 400 | 3.70 | 1.00 | 2 | 3.0 | 0.00 | - | [compute 2dc364df5d3278b8] |
| 5 | 3.70 | 5.0 % | 307 | 4.82 | 0.77 | 138 | 0.0 | 0.00 | - | [vertex 25ebc92075b62822, pixel 1cd9bc634417a981] |
| 6 | 3.32 | 4.5 % | 400 | 3.32 | 1.00 | 15 | 58.8 | 0.00 | depth 960x540 f19 | [vertex ed8559670386bfe1, pixel 387423b7209fa45c] |
| 7 | 2.73 | 3.7 % | 215 | 5.08 | 0.60 | 222 | 0.1 | 0.00 | - | [mesh 9bfc2a16c35cb95b, pixel 6590393ed93ff071] |
| 8 | 2.65 | 3.6 % | 102 | 10.40 | 0.69 | 125 | 1.3 | 0.00 | depth 1024x4096 f53 | [compute 9146291b38ea9ce1] |
| 9 | 2.40 | 3.2 % | 65 | 14.79 | 0.16 | 94 | 0.0 | 0.00 | - | [mesh ab56a3caa428829c, pixel edd1598d58e33e4f] |
| 10 | 2.27 | 3.1 % | 49 | 18.56 | 0.12 | 91 | 0.0 | 0.00 | - | [mesh 903776ba469c8bac, pixel 47ec43235084505f] |
| 11 | 1.70 | 2.3 % | 235 | 2.89 | 1.67 | 255 | 1.7 | 0.00 | depth 2048x8192 f53 | [compute 9146291b38ea9ce1] |
| 12 | 1.68 | 2.3 % | 325 | 2.07 | 3.00 | 97 | 4.2 | 0.00 | - | [compute 9146291b38ea9ce1] |
| 13 | 1.61 | 2.2 % | 225 | 2.86 | 0.56 | 1 | 2.5 | 0.00 | - | [compute 0a5ecfee6b79e13b] |
| 14 | 1.61 | 2.2 % | 400 | 1.61 | 1.00 | 3 | 24.0 | 0.80 | 320x180 f28 | [compute c381deaed1adb29e] |
| 15 | 1.56 | 2.1 % | 220 | 2.84 | 0.82 | 87 | 0.8 | 0.00 | 1920x1080 f27,1920x1080 f28,1920x1080 f28,1920x1080 f28,1920x1080 f34,1920x1080 f28 depth 1920x1080 f19 | [compute 9146291b38ea9ce1] |
| 16 | 1.55 | 2.1 % | 398 | 1.56 | 0.99 | 28 | 12.9 | 0.00 | - | [compute 570f1473f4641b30] |
| 17 | 1.42 | 1.9 % | 140 | 4.05 | 0.35 | 46 | 0.0 | 0.00 | - | [mesh df4b2c7798c14c90, pixel d9fcb8a4425fc59b] |
| 18 | 1.23 | 1.7 % | 229 | 2.15 | 0.57 | 0 | 75.3 | 0.00 | - | [compute 0e45e59e93b736e4] |
| 19 | 1.04 | 1.4 % | 400 | 1.04 | 1.00 | 3 | 13.1 | 0.00 | 128x128 f10 | [vertex 88dc833624e2c5ec, pixel a7cfe758751c20aa] |
| 20 | 0.92 | 1.2 % | 368 | 1.00 | 0.92 | 22 | 26.7 | 0.00 | 160x90 f10 | [compute 93cbd0fbe56c13e3] |
| 21 | 0.88 | 1.2 % | 400 | 0.88 | 1.00 | 34 | 49.6 | 0.00 | - | [compute 4e7bba07ffbe5625] |
| 22 | 0.87 | 1.2 % | 305 | 1.15 | 0.76 | 15 | 2.3 | 0.00 | 1920x1080 f17 depth 1920x1080 f19 | [vertex 1df91ec81a678fd0, pixel 2d0cace65bc05bb2] |
| 23 | 0.83 | 1.1 % | 398 | 0.84 | 0.99 | 70 | 4.0 | 0.00 | - | [compute 8dd8d739047fe557] |
| 24 | 0.78 | 1.0 % | 368 | 0.85 | 0.92 | 13 | 11.0 | 0.00 | 1920x1080 f41,1920x1080 f61,1920x1080 f61 depth 1920x1080 f19 | [compute ce2378e5e8711aad] |
| 25 | 0.70 | 0.9 % | 400 | 0.70 | 1.00 | 0 | 17.1 | 0.00 | - | [compute fd3c748e840337a9] |

The top 25 are 55.21 of the 74.28 ms (74 %); the 24 passes that run in all 400
frames are 30.46 ms (41 %). The `draws` column counts a list's direct draws
and every `ExecuteIndirect` call, whatever it executes - a draw or a dispatch;
`dispatches` counts the list's own `Dispatch` calls. Neither counts the
clamp's dispatches (it records no op). The `shaders` column prints the first
pipeline the row binds, not the whole set; the TSV's `pipelines` field has the
set (a row can bind compute and vertex pipelines both).

### What it says

- **The biggest is one pass, 6.64 ms a frame (8.9 %).** Its rows' pipelines
  include `compute 3932709b61f074d0` (the first the table prints) and vertex
  pipelines as well, into the scene's 1920x1080 R16G16B16A16_FLOAT colour and
  its 1920x1080 D32G8X24 depth, with 18 direct dispatches and 178 draw and
  `ExecuteIndirect` calls a frame; every frame. The 178 are direct draws and
  indirect executions together (the column counts both), and only the indirect
  ones carry our clamp, so the clamp's share of the 6.64 ms is at most what 178
  records cost: 1.8-2.5 ms at the earlier campaign's 10-14 us a record (see
  "What was changed"). The table does not separate it.
- **Then the ocean's simulation** (640x360 R16_SNORM, 5 draws, 4.93 ms, 6.6 %),
  a compute list of 206 draws (4.46 ms), the title's tile lists (`compute
  2dc364df5d3278b8`, 3.70 ms), a 138-draw list that runs in 307 of 400 frames
  (3.70 ms a frame over the window, 4.82 when it runs) and the half-resolution
  depth pass at 960x540 with 58.8 dispatches (3.32 ms).
- **The virtual shadow map pages are 7.6 ms across four rows** (6.0 of it in
  the first three): 1024x4096 R16_UINT pages 2.65 ms (10.40 when they run, 102
  of 400 frames), 2048x8192 1.70 ms, the same program with no depth target 1.68
  ms and 1.56 ms into the scene's G-buffer.
- **The passes that record copies are 1.9 ms (2.5 %), and their copies are not
  all ours.** 1.61 ms of that is one 320x180 pass's whole time; it also records
  0.8 copy commands a frame, and the table counts copy commands, not their
  time. The counter takes the title's own `CopyResource` calls as well as our
  alias copies, and no column separates them. The passes that are copies alone
  are 0.04 ms (one runs in 173 frames, 3 copies a frame). There are no
  depth-plane passes: the frame line reads "depth twins: 0 alive, 0 depth
  textures left without one" and "depth planes: 0.0 drawn from their twins per
  frame".
- **The clamp is inside these lists and invisible to them.** The frame line
  reads 3,367-4,210 indirect executions a frame, every one "clamped after every
  shader write before them" (`VICTORY_PORT_CONSTANTS_ORDER`); our clamp
  dispatch binds its pipeline directly (`SetPipelineState` in
  `record_clamp_as`), so it neither names a pipeline in a row's shader list nor
  counts as a dispatch, and its time sits in the title's lists. The merge's
  windows (`VICTORY_INDIRECT_MERGE=2`, in this preset) take the part of that
  the ordering allows: the quality preset's campaign read 1,248 windows against
  3,015 standalone clamps a frame.

### The checklist, measured

| what | measured at the boat | verdict |
|---|---|---|
| extra copies or resolves | the passes that record copies are 1.9 ms a frame (2.5 %, the title's own copies among them); the copy-only lists are 0.04 ms | not the frame |
| barriers that serialise | the clamp's two all-UAV waits per standalone record (3,015 a frame in the earlier campaign); narrowing them was measured slower (2026-11-29), and batching them is the POPIN break | the merge already takes what order allows |
| translated shaders heavier than needed | 3,753 shaders translated; the top passes' DXIL instruction counts are not compared here (no console DXIL to compare against); the translation's wave handling is `set_host_max_wave`/`set_helper_lane_waves` | not measured this run |
| render targets in the wrong format or size | the top rows' targets are the title's own (f10, f19, f28, f34, f53); no stand-in is in use (no "the host does not render to this format" line; 0137 found none at the boat); format 53, the VSM pages' depth, is passed through unchanged ("console format 53 as host 53 (?)" - the log's name table has no name for it, which is not a stand-in); 1920x1080 is the title's own 0.5 floor of its dynamic resolution | none found |
| clears the console gets for free | the title's loads are recorded as it asks; no clear of ours appears as a pass | none found |
| compute passes the play build used to skip | "dropped 113.8/frame ... a stage of the ray-tracing structure builder, which is off" and "dropped 1.0/frame ... refused [compute 39f0e9aeb156a61c]" (the 85 ms/4K-frame program of the 0136/0163 story) | both skipped, as the play build skips them |

### What was changed

Nothing on the card, and that is this section's open hole rather than its
conclusion. What the table does separate is small: the passes that record
copies are 1.9 ms (2.5 %, the title's own copy commands among them), the depth
twins are 0, and no draw or dispatch of the runtime's own appears in a row's
counts - the passes that are copies alone (0.04 ms) could be the title's or
ours, and the table cannot tell them apart. But **the clamp is not separated at
all**: its dispatch binds its pipeline directly (`SetPipelineState` in
`record_clamp_as`), so it names no pipeline in a row's shader list and records
no dispatch count, and its time sits inside the title's lists - including the
biggest row, whose 178 indirect executions each carry a clamp. The earlier
campaign's merge put a price on part of it: windowing 1,200 of the frame's
~4,243 records (1,248 windows against 3,015 standalone clamps) read 152.1 ->
135.7 ms and 119.8 -> 108.0-108.2 ms on matched draws
(10-11 % of the time, +11-12 % in fps, quality preset): 10-14 us a record, and at that price row 1's 178
executions could be 1.8-2.5 ms of its 6.64. This table cannot say. Separating
it needs a timestamp pair around each clamp
(a bigger per-list query heap and a clamp-ms column) and one more run; that is
the next thing the switch should do, and it is why no card-side switch is
landed here: the biggest candidate is still unmeasured, and the merge that does
cut the clamp count is already in the preset, while the batch that would cut
the rest is the POPIN break measured on 2026-11-29.

The measurement did find and fix a defect in its own reader: the first version
divided a pass's time by the frames it appeared in, which overstated every
intermittent pass by up to 8x (the biggest row read 18.56 ms a frame, against
2.27 over the window); `scripts/gpupasses.py` now divides by the window's
frames and prints both numbers. The shipped switch also records targets at the
indirect execution, which the measured build did not.

### Limits of this table

- **Rows without targets.** Two reasons. Rows 18 and 25 record no draws at all
  (their work is dispatches), so there is no draw to describe. The other rows
  with "-" (3, 4, 5, 7, 9, 10, 12, 13, 16, 17, 21 and 23) ran on the switch's
  first build, which recorded targets at the direct draw paths only; the switch
  as shipped also records them at the indirect execution (`draw.rs`'s
  `State::execute_indirect`), so the next run fills these in.
- The timing mode waits for the frame (the relay's late stage off), so the
  frame is 0.2-1.1 s and a pass that waits on the copy queue pays the wait
  inside its stamp. The window's total is this mode's card time: its ranks
  compare with the play build's, its absolute ms do not. The
  individual rows that wait are high.
- The window starts at the world's first frame; the boat's stream settles over
  the first hundred frames, so passes that run in all 400 frames are the steady
  ones and the rest are diluted by the window. A warm-up (`world + N` frames)
  would sharpen the intermittent rows and is not in this switch yet.

## The boat's residency, by class, and the frames that waited (rdna 0171/0172, 2026-12-03)

At Chapter I's boat the retail preset's measured launches ran **505-719 MB over**
the RX 7600's budget, and the world's p99 was **365-751 ms**. The sections above
say what each class *holds* (the 5 s memory line) and what the card's budget
*is* (0148's live policy). Neither says how often a frame reaches a class, or
what happened in the frames that waited. This section adds both — an inventory
with a touch count per class, and a hitch line with the residency events inside
the frame — and then measures one change against the retail arm, four launches a
side in one booking: **cold host copies cut to their small levels while the card
is over its budget**.

### The instrument

`crates/victory-gpu/src/reslog.rs` keeps the three things the log did not have,
diagnostics-only (`VICTORY_RESIDENCY_LOG=0` turns the ring and the touches off,
`VICTORY_HITCH_MS=0` the frame record; in a release build the hooks compile out,
because `metered()` is a const false):

- **Touches**, once per class, written where the runtime gives card memory or
  takes it back: `host::resident` (a resource or heap mapped in, sized by
  `GetResourceAllocationInfo`), a host copy of a texture made (the title's
  targets and its pixels apart, by the resource's flags), a block of texture
  memory made or let go, a snapshot buffer taken or given back, a card buffer
  or a window placed, a host pipeline that took 50 ms or more, a descriptor
  heap re-uploaded, the swap chain's buffers made again, and DXGI's budget
  moving 128 MB or more (`vram::apply`).
- **The frames**: the present intervals of the frames that drew a world
  (`VICTORY_WORLD_DRAWS`, 1,500 draws — the menus run at 30 fps and would
  flatten every figure), p50/p99/p99.9 and the longest over the last 8,192, and
  every frame over `VICTORY_HITCH_MS` (200 ms) logged with the residency events
  since the frame before it, in order and with their sizes.
- **The inventory**, printed with the memory line every 5 s: each class's MB,
  whether it is ours or the title's, the touches a frame, the MB a frame and the
  share of presented frames (menus included) that reached it; the block memory
  with no texel in it; the total against the budget; and how many cold copies
  the run has cut.

`scripts/resinventory.py` reads those lines — the inventory as a table, the
hitches with their events, and the classes the events fall in — and
`tests/test_resinventory.py` checks it against the lines as the runtime writes
them. One hitch line, elided (the runtime prints six events and a count):

```text
hitch: frame 1938 waited 341 ms; since the frame before: 120 residency events: new memory +0.1 MB (made resident); ...; new memory +64.0 MB (made resident); texture blocks +64.0 MB (a block made); ...
```

### The inventory at the boat

Retail preset (`rx7600-rdna-retail`: 4K output, the title's dynamic resolution,
`VICTORY_TEXTURE_BUDGET_MB=4608`, residency priority off), the mean of each
run's last inventory line over the four 400 s launches. The touches column is
the final build's 210 s launch, whose line adds the last touch sites (render
targets, card buffers, descriptors, windows, BVH); it is a rate, and the A/B
binary logged the same memory without those counters.

| class | MB | ours / the title's | a frame | in |
|---|---:|---|---:|---:|
| render targets | 2268 | ours, the title's targets | 0.27 | 2 % |
| textures | 1274 | ours, the title's pixels (PC memory) | 21.6 | 20 % |
| texture blocks | 2640 | ours | 0.03 | 2 % |
| card buffers | 702 | ours | 0.00 | 0 % |
| snapshots | 7 | ours (PC memory) | 0.68 | 27 % |
| texture blocks, staging | 308 | ours (PC memory) | 0.03 (the class's) | 2 % |
| descriptors | 134 | ours (PC memory) | 0.00 | 0 % |
| windows | 80 | ours | 0.00 | 0 % |
| BVH arenas | 80 | the title's (final build's line) | 0.00 | 0 % |
| swap chain, pipelines, placed | 1151 | the title's | - | - |
| **total** | **6922** | of a 6346 MB budget | | **over by 576 MB** |

The card total is DXGI's local use. The rows in the PC's memory (the host
copies of the title's textures, the staging blocks, the snapshots and the
descriptors, which are the view table's own memory) are outside it; the card's
descriptor heaps are inside the 1151 MB row. The classes that are the card's
add up: 2268 + 2640 + 702 + 80 (windows) + 80 (BVH arenas) + 1151 = 6921 of
the 6922 MB. The inventory's "a frame" is every presented frame (the menus
included), and its "in" share is approximate (a frame's first touch is credited
to the next present); the hitch table's frames are the world's, over 1,500
draws.

Three numbers stand out:

- **The texture pool holds about 41 blocks of 64 MB and 21 of them have no
  texel in them**: 1366 MB of the 2640 MB (52 %) is allocated card memory that no
  texture uses. The pool's live texels are 1274 MB, the same pixels as the host
  copies row. This is the fragmentation number 0135's section measured on an
  earlier build (1,556 MB); the count moved, the shape did not.
- **The per-frame churn is copies, not allocation**: textures are touched 21.6
  times a frame and are in 20 % of the frames; snapshots 0.68 and 27 %. Render
  targets (0.27), blocks (0.03), card buffers, descriptors and windows (0.00)
  are long-lived at the boat — made while it loads, not once a frame.
- The card is **over by 576 MB on average** (505-692 MB across the four
  launches) and the pool's own 4608 MB cap is not the whole overrun: targets
  (2268 MB) and card buffers (702 MB) are the other large resident classes.

### What is ours and what is the title's

Of the card's 6922 MB, **1151 MB is the title's own** (swap chain, pipelines,
the card's descriptor heaps and memory the title placed itself) and **80 MB is
the BVH arenas**; everything else is memory the runtime holds for the title:
2268 MB of render-target copies, 2640 MB of texture blocks, 702 MB of card
buffers and 80 MB of windows.

The host side is ours alone and is not in that total: 1274 MB of host copies of
the title's pixels, 308 MB of staging blocks, 134 MB of descriptor views and
7 MB of snapshots, 1723 MB in the PC's memory. Correlating with `docs/performance.md`'s earlier sections: these are
the same copies 0137's target census counted (it saw 3,028 MB on its build; this
one holds 2,268 MB), and the block memory is the pool 0135 measured. Neither
class is a leak the frame grows: the touches say they are made while the boat
loads and then held.

### The hitches, and what landed on them

The frames record (`VICTORY_HITCH_MS=200`) over four launches a side:

| arm | world frames | hitches over 200 ms | s in them | share of the world's time | p99 | p99.9 | longest |
|---|---:|---:|---:|---:|---:|---:|---:|
| retail (4 runs) | 10,458 | 569 | 261.5 | 18.4-32.4 % | 365-658 ms | 891-1,968 ms | 13.2-14.9 s |
| fix (4 runs) | 9,796 | 715 | 340.8 | 20.2-34.3 % | 399-751 ms | 920-1,800 ms | 14.4-16.1 s |

**Every hitch had a residency event in the frame** — 569 of 569 in the retail
arm and 715 of 715 in the fix arm — with a median of 60 (retail) and 53 (fix)
events a hitch and a mean of 83 and 74. By class, the events in the retail
arm's hitches are `new memory` in all 569, `texture blocks` in 9 and `textures`
in 1; the fix arm adds `textures` in 18 (15 a sweep that cut, 3 a host copy
made) and `texture blocks` in
9.

The largest hitch of each of the eight measured launches is the boat's load:
**13.2-16.1 s, with 512
events** — the ring's cap, so it reports at least 512 — and the six it prints
are all `new memory` (a resource or heap mapped in). That one frame is 13-16 s
of the 51-99 s each run spends over 200 ms. The rest are 200-2,700 ms frames,
again with a burst of creation in them.

This is a line-up in time, not a proof of cause: the events are the frame's own
work — the title asking for resources while it loads the chapter — and the
instrument cannot say which of 512 creations the 14 s waited on. What it does
say is where the wait is: **resource creation, not per-frame texture touching**,
and that the 14 s frame is a frame full of creation rather than one with no
residency work in it.

### The fix: cold host copies give their levels back

`VICTORY_COLD_MIPS=1` (off by default) makes a sweep, beside `repack`, while
the card is over its budget: a title texture whose host copy is full-size
(`placed`, not already small), has not been used for `VICTORY_COLD_MS` (2,000
ms), is not a render target the host wrote, and has no list or descriptor
reference, is cut down to its small level, up to `VICTORY_COLD_MOST_MB` (64) a
sweep. The cut copy is put on `grow_small`'s list, and `may_grow` keeps it small
while the card is still over budget, so a cold texture that comes back is grown
when there is room instead of churning a full copy in and out. The counters are
in the inventory (`N cold host copies cut ... since the start`), and each sweep
that cuts adds one `textures` event to the hitch ring.

The measured arm changes two switches: `VICTORY_COLD_MIPS=1` and
`VICTORY_RESIDENCY_PRIORITY=1`. The priority switch on its own was 0141's A/B
(2,947-3,058 objects prioritised, pairs +0.60/-0.70/+0.50 fps, inside the
scene's spread); this booking does not separate it from the cold cuts, and the
next section's texture events are where the new work is.

### Measured: four launches a side, one booking

One booking, one binary, the save copy restored from `pc-data-retail-pristine`
before every launch, 400 s asked a run, order `base fix fix base base fix fix
base` so the scene's drift hits both arms. Only the two switches change:

| run | fps | p50 ms | p99 ms | p99.9 ms | hitches | s in them | MB over (last / worst) | blocks MB (no texel) | cold cuts |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| base1 | 11.80 | 88 | 658 | 1,968 | 183 | 90.9 | +692 / +759 | 2752 (1484) | 0 |
| fix1 | 11.60 | 88 | 751 | 1,451 | 176 | 92.1 | +530 / +547 | 2624 (1359) | 159 (76 MB) |
| fix2 | 12.20 | 78 | 588 | 1,401 | 194 | 91.9 | +719 / +731 | 2816 (1557) | 315 (104 MB) |
| base2 | 12.60 | 80 | 392 | 891 | 115 | 51.3 | +566 / +578 | 2624 (1350) | 0 |
| base3 | 12.40 | 79 | 365 | 1,121 | 109 | 52.2 | +505 / +577 | 2560 (1277) | 0 |
| fix3 | 12.20 | 78 | 399 | 920 | 124 | 57.6 | +626 / +629 | 2688 (1415) | 289 (104 MB) |
| fix4 | 11.70 | 79 | 626 | 1,800 | 221 | 99.2 | +695 / +698 | 2816 (1549) | 308 (110 MB) |
| base4 | 12.25 | 81 | 442 | 946 | 162 | 67.1 | +542 / +609 | 2624 (1354) | 0 |

Means: retail **12.26 fps**, p99 464 ms, p99.9 1,232 ms, 142.2 hitches;
fix **11.92 fps**, p99 591 ms, p99.9 1,393 ms, 178.8 hitches. The fix is
**-0.34 fps (-2.8 %), p99 +127 ms, p99.9 +162 ms, +36.5 hitches, +66 MB over**.

The pairs, by run number (the launch order was base1, fix1, fix2, base2,
base3, fix3, fix4, base4):

| pair | fps | p99 | hitches | MB over |
|---|---|---|---|---|
| base1 -> fix1 | -0.20 | +93 ms | -7 | -162 |
| base2 -> fix2 | -0.40 | +196 ms | +79 | +153 |
| base3 -> fix3 | -0.20 | +34 ms | +15 | +121 |
| base4 -> fix4 | -0.55 | +184 ms | +59 | +153 |

**All four pairs lose fps and p99.** p99.9 is mixed (fix1 and fix3 better,
fix2 and fix4 worse), so the honest statement is the p99 and the fps, not the
tail. The cold cuts themselves work: 159-315 a run, 76-104 MB, and the mean
staging falls from 308 to 228 MB. But the card does not get the room back: the
mean block memory rises from 2640 to 2736 MB and the block memory with no texel
in it from 1366 to 1470 MB. The cut levels come out of blocks that the pool
still holds whole, so the freed texels become empty block memory, not free
memory; the overrun is +66 MB on average, and three of the four pairs are
worse. Of the 18 fix hitches with a texture event, 15 carry a cold cut and 3 a host
copy made. Enabled, the switch holds a returning texture at its small level
while the card is still over budget — at this boat, always — so it can trade
visible texture detail for room; no picture check was made with it on, and it
stays off.

**Not taken: `VICTORY_COLD_MIPS` stays off (0) and no preset changes.** The
instrument ships; the lever it tested does not, because a pool that returns
only whole-empty blocks cannot turn a smaller host copy into card memory. What
the run does prove is the instrument: the same build, same scene, 4+4 launches,
and the inventory's blocks-with-no-texel is the number the next attempt has to
move.

### What is left

- **The block lifetime is the lever.** 1366 MB of the 2640 MB of texture blocks
  has no texel in it, and the pool returns a block only when it is empty. A
  drain or a smaller block size that returns part-empty blocks is the change
  that could turn the 0135/this section's empty memory into budget; cutting
  copies alone cannot.
- **Creation is the hitch.** Every hitch had a `new memory` event and the load's
  512-event frame is 13-16 s of the 51-99 s in hitches. The next instrument
  should split `new memory` by resource kind and size, and the next fix should
  batch or defer creation across frames, not shrink residency.
- **The instrument's own windows:** 0172 makes the touch counters and the
  frame record compile out of release builds and puts the hitches' share over
  every world frame of the run; before it the share was over the last 8,192
  frames while the hitches were the whole run's. These runs are shorter than
  that, so the figures here are the same either way.
- **The numbers to watch** (all in the 5 s line now): the blocks with no texel
  (1366 MB), the card's use against its budget (+576 MB), the frames over 200 ms
  (142 a 400 s run) and the share of the world's time in them (18-32 %).
  `scripts/resinventory.py` prints them from a log without the game.
