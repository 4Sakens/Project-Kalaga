# Ray tracing: the title's own light, on this card

The game ray-traces its indirect light, its lamp shadows and most of what a
face's shaded side gets. Without it, anything the sun does not hit directly
is black: interiors, the shadowed side of a face, rooms lit by lamps only.
`docs/graphics-plan.md` has the history of getting there on the older fork;
this file is the state in VIctory-RDNA, on the RX 7600, measured.

**In one paragraph.** The title's structures build again, the traversal runs
its own traced light, and the console's node test is AMD hardware
(`IntersectBvhNode`, opcode `0x22`, RDNA 2+) with a per-lane software
fallback. It is behind switches and it is slow: the measurements below are
fps, the card's memory and the picture, with the run that produced each.

## What the title does

It does not use a ray-tracing API. From Vesper's `docs/ray-tracing.md`
(monte-alt/vesper, GPL-3.0), which mapped it:

- Traversal is ordinary compute-shader code: a per-thread stack in shared
  memory and loads through raw 40-bit addresses of title memory.
- The static world's acceleration structures ship **pre-built and packed** in
  the title's data, in the console GPU's node format (64-byte box nodes with
  four children and 16-bit bounds, 128-byte box nodes with 32-bit bounds,
  triangle nodes, instance nodes), and are unpacked on the GPU.
- A set of builder programs (from `XboxBvhBuilder.dll`) builds and refits the
  dynamic structures every frame, and rehydrates the static ones when they
  stream in.
- Only the node test is hardware: `image_bvh_intersect_ray` and
  `image_bvh64_intersect_ray`. One call tests a ray against a box node's four
  children (the hit ones, nearest first) or against a triangle node (the hit's
  numerator, denominator and barycentric numerators).

So mapping this onto DXR is not practical — the layer would have to know
geometry behind structures the title never describes to it, and the traversal
loops live in 64 of the title's own programs. What runs here is the title's
builder and the title's traversal, translated, with the one instruction either
emulated in DXIL or handed to the card's own hardware node test.

## What this tree has

| Piece | Where | Switch |
|---|---|---|
| The node test, emulated in DXIL, reference in Rust | `crates/victory-shader/src/{bvh.rs, emit/intersect.rs}`, card tests in `emit/intersect_tests.rs` | always on |
| The node test on the card: AMD `IntersectBvhNode` | `emit/intersect.rs::bvh_hw`, `emit/host.rs::enable_amd_bvh` | `VICTORY_HW_BVH=1` |
| Title memory by raw address, pages in arenas on the card | `crates/victory-gpu/src/memory.rs` | always on (the pages exist only when a shader asks) |
| The structure builder's stages | `crates/victory-gpu/src/pipeline.rs`, `memory.rs` | `VICTORY_BVH_BUILDER=1` |
| The builder held until the world | `pipeline.rs::builder_after` | `VICTORY_BVH_BUILDER_AFTER=<s>` |
| The title's GI preset retuned (ray budget, probe rays, RT buffer sizes) | `crates/victory-loader/src/rt_preset.rs`, ported from ReVIctory | `VICTORY_RT_PRESET=balanced\|performance` |

Two safety rules, both from Vesper and both kept: **the builder's stages run
all or none** (one stage without a host pipeline turns the whole builder off
and says why), and **the node test falls back per lane** — a node that is
unmapped, outside the address directory, unaligned, or straddling two 64 KiB
pages is tested by the emulation in that lane instead of by the card, so a
hole in the host's copies can never be read as geometry by the hardware.

`VICTORY_BVH_QUARANTINE=1` still exists: what the builder stores stays in the
host's copies and comes back to title memory nowhere. It is a first-run check,
not a way to play — the title also reads its own results back.

### The hardware node test

AMD's extension is not a D3D12 API. The driver module (`amdxc64.dll`, already
loaded on an AMD adapter) exports `AmdExtD3DCreateInterface`; the factory's
`IAmdExtD3DFactory` gives `IAmdExtD3DShaderIntrinsics`, whose `CheckSupport`
answers `0x19` for `IntersectBvhNode` on RDNA 2/3 (`0x0D` is the RDNA 4
answer), and `Enable`. The test itself is issued as a pair of **atomics on a
magic UAV** (`u0` in space `2147420894`): phase `0x50000000 | opcode` carries
the arguments (node VA, the ray's extent, origin, direction and inverse
direction, and the flag word `BoxSortEnable | ReturnBarycentrics`), phase
`0x51000000 | opcode` reads the four result dwords. That is AMD's published
`AmdExtD3DShaderIntrinsics` convention, not something invented here.

The shader needs the node's **host** address, and the title speaks in
console addresses. A second root SRV (`t252`) is a directory of 2^21 entries
of two dwords — one per 64 KiB of title address space — holding the host
GPU virtual address of each page's arena. The node's console address indexes
it; a page with no copy reads zero, which is what makes the per-lane fallback
decidable in the shader. The table exists only while the extension is up, and
the shader cache key carries the switch and the opcode only when they are on,
so the default software path keeps its cache.

Everything of that came in as `patches/rdna/0017` (Belobug #397 / MeMako's
design, adapted to this tree). This chat's work is the measurement, the
delayed start (`0154`), the GI preset port (`0155`), the preset and this
document.

**On this card it is real hardware.** The RX 7600 answers `CheckSupport`
`0x19` for `IntersectBvhNode` and the extension came up at device creation
(`AMD IntersectBvhNode enabled on AMD Radeon RX 7600: opcode=0x22,
support_code=0x19`). The live test —
`cargo test -p victory-shader --features host amd_hw_bvh_matches_the_reference_on_the_gpu`
— runs the same scene of box and triangle nodes through both the card's
instruction and the Rust reference, every lane's four result dwords compared
bit for bit: on this card all three arms pass
(`bvh64-sorted`, `bvh32-sorted`, `bvh32-unsorted`, each 106 box hits and 85
triangle hits) in 1.35 s, `logs/hwrt-test-gpu.log`. So the card agrees with the reference here, and the emulated path has its own
tests against the same reference (`the_{64,32}_bit_node_test_*`), which is
what makes the `rt`/`rtsoft` pair below a measurement of the instruction and
not of a guess.

## Why the builder waits

A frame with the builder on is seconds long - the older fork measured 0.3-0.5
fps (`docs/graphics-plan.md`) - and the title streams its opening at that
speed: at 0.3-0.5 fps the account picker's scripted keys and the first load
miss their seconds, and the run is void before the world. The older fork
solved it with a builder switch after N seconds (`patches/0006` there);
`VICTORY_BVH_BUILDER_AFTER=<seconds>` is the same rule in this tree: the
stages are held until the run has been up that long, then let go, once, with a
log line saying when. `VICTORY_BVH_BUILDER=1` still asks for the builder; the
delay only says when.

The cost of delaying is paid in the traversal, not shown in a capture: static
structures that streamed in before the switch stay packed, with no host copy,
so their node tests take the per-lane software path instead of the card's
instruction (`memory.rs`'s fallback above). What the delay buys is the dynamic
structures and everything streamed after it; a run with the builder on from
the start has all of it and cannot get through the picker.

## The measurement

`scripts/rtreport.py` reads a run's log; `scripts/measure-hwrt.sh` is the
runner (one booking, one save copy restored before every launch, the quality
preset's switches with ambient specular off in every arm - the fourth switch
the preset sets - and only the RT switches changing between arms). Arms: **base** (ray tracing off),
**rt** (builder + AMD node test), **rtsoft** (builder, node test emulated),
**rtbal** (rt with the GI preset retuned). `logs/measure-hwrt.log` is the
run of record. The runner is `scripts/measure-hwrt.sh`; its config copies come
from `scripts/make-hwrt-configs.py` (the same-build config, pointed at this
worktree), and the save it restores before every launch is a pristine copy of
the boat save (`logs/pc-data-samebuild-pristine`). Those two inputs are local
files and are not in the repo.

Seven launches (the first a warm-up), one build, one save restored before
each, the same scripted
keys (so the title's own clock lines the arms up). The figure is what
`python scripts/rtreport.py --steady 30 240` reports: the median of the frame
lines' own 30 s buckets, counted from the log's first timestamp, from 240 s on
(the builder's 200 s delay is over and the camera is in the world). A
whole-run median cannot hide which stretch of the boat's drift it covered;
this one is lined up by the run's clock. The same build and config run three
times as the base arm, and their spread is the noise floor. (`scripts/bench.py`'s
frame window is patch 0140 and is not in `kalaga-prs`, so the benchmark cannot
run on this branch; this is the strongest metric the tree has here.)

| Arm | Switches | fps, 240 s on | ms/frame (= 1000/fps) |
|---|---|---|---|
| base (warm) | none | 8.90 | 112 |
| base1 | none | 10.93 | 92 |
| base2 | none | 9.30 | 108 |
| rt1 | builder + `VICTORY_HW_BVH=1` | 6.05 | 165 |
| rt2 | same | 7.10 | 141 |
| rtsoft1 | builder, node test emulated in DXIL | 7.28 | 137 |
| rtbal | rt + `VICTORY_RT_PRESET=balanced` | 6.05 | 165 |

**The price.** The three base arms land on 8.90, 9.30 and 10.93 fps: a 2 fps
spread with nothing switched. The hardware-RT arms land on 6.05 and 7.10, so
the title's whole ray-traced light costs **2-5 fps, 24-45 % of the frame** here.
The range is the honest figure: rt1 and rt2 are the same build and config
1.0 fps apart, and each sits 44 % / 24 % under the base arm run just before
it. A cost this size survives the spread; the difference between rt and
rtsoft does not.

**The node test is not what costs.** rtsoft1, the builder with the node test
emulated in DXIL, lands on 7.28 - the top of the RT arms, inside their spread.
At this frame rate the card's instruction and the emulation cannot be told
apart; what costs is the builder's work and the light traced through it, not
the intersection itself. (The instruction is still worth having: the card matches the reference above,
the emulation has its own tests against it, and the fallback is per-lane, so
`rtsoft` is also the answer to "what if the card had no extension".)

**The GI preset bought no frame here.** rtbal, with ReVIctory's balanced GI
profile applied (the log confirms the table patch at `+0x6b4d860`), measured
6.05 fps: exactly rt1 and inside the spread, not faster than stock GI; what
it cost in light was not repaid in frames at this save. What it did change is
memory: 414 MB of title pages against 636-642, 8 arenas against 11-12, and 58
pages a frame with no copy against 7-20. On an 8 GB card that is the reason to
keep the switch, not fps.

| Arm | in use / budget | over | BVH arenas | title pages | turned down/frame |
|---|---|---|---|---|---|
| base1 | 8,413 / 6,279 MB | 2,134 | 0 | - | - |
| base2 | 8,052 / 6,286 MB | 1,766 | 16 | - | - |
| rt1 | 8,054 / 6,281 MB | 1,773 | 96 | 636 MB, 10,190 pages, 11 arenas | 2 |
| rt2 | 8,207 / 6,281 MB | 1,926 | 96 | 642 MB, 10,276 pages, 12 arenas | 15 |
| rtsoft1 | 8,456 / 6,288 MB | 2,169 | 80 | 536 MB, 8,582 pages, 10 arenas | 5 |
| rtbal | 8,108 / 6,286 MB | 1,822 | 96 | 414 MB, 6,634 pages, 8 arenas | 8 |

The arenas are the builder's: 80-96 MB once it runs, against 0-16 MB without it.
Everything else is the title's own memory, and the card is over its budget in
every arm, by 1.8-2.2 GB: what the copy policy turns down is decided by the
run as much as by the switches. That matters for the picture below.

## What it looks like

Every arm was captured at fixed times in its run: base at 300 and 420 s, the
RT arms at 320, 450 and 570 s, rtsoft and rtbal at 320, 450 and 520 s. The numbers are mean
luma in two fixed regions of the 1920x1080 captures - the cockpit
(`900,600`-`1250,820`) and open water left of the boat (`150,700`-`450,900`);
the sky is the control and stays within 6 of 189 in every shot (186.9-195.0).

| Arm | cockpit | water | what it looks like |
|---|---|---|---|
| base (3 runs, 5 shots) | 104.3 | 110.8 | the boat's shaded side lit by flat ambient |
| rt1 | 103.0 (-1 %) | 124.5 (+12 %) | cockpit as base, water brighter and more cyan |
| rt2 | 82.4 (-21 %) | 91.8 (-17 %) | seat and engines near black |
| rtsoft1 | 95.8 (-8 %) | 110.1 (-1 %) | cockpit down, water as base |
| rtbal | 93.8 (-10 %) | 106.7 (-4 %) | cockpit down, water a little down |

Each RT run is steady across its own three shots (rt1's cockpit 102.9, 102.5,
103.7; rt2's 84.1, 79.5, 83.5), so the gap between rt1 and rt2 is not an
exposure still settling after the switch. In the cockpit crops base keeps the
seat's grey and the hull's inner trim; rt1 keeps them, slightly darker; rt2
leaves the seat, the cup holder and the engines almost black, with only the
sunlit gunwale still bright.

**The emulated arm is the tell.** rtsoft1's node test is the same arithmetic
emulated in DXIL, with its own tests against the reference, and the card
matches that reference bit for bit (the live test above); it keeps base's
water and loses 8 % of the cockpit. So the node test is
not what changes the light - the builder and the light traced against what it
built are. One hardware run sits inside base's range; the other is 22 luma below it
(82.4 against 104.3), and the two runs differ from each other by 21.

Two runs cannot name why. The memory table is the lead: rt2 turned 15 title
pages a frame down where rt1 turned 2, on a card 1.8-1.9 GB over its budget in
both. Until that is understood the preset is opt-in, and this document does
not claim the picture is better than the retail game's - only that it is
different, and what it costs. Captures: `logs/shot-{warm,base1,rt1,rtsoft1,base2,rt2,rtbal}-*.png`.

## The preset

`rx7600-rdna-bestlight` is `rx7600-rdna-quality` plus four switches and
nothing else — the stock GI preset, because the point of this preset is the
picture the retail game has, not a cheaper one: the builder, the hardware node
test, its 200 s delay, and `VICTORY_AMBIENT_SPECULAR=0` (the flat highlight
quality adds to surfaces the sun does not light is what the traced light
replaces). A test pins the environment to exactly quality plus those four. On
the boat save it measured 6.05-7.10 fps against the base arm's 8.90-10.93
(24-45 %), 80-96 MB of BVH arenas, and 1.8-1.9 GB over the card's budget: an
experiment to look at, not the preset to play on. The measured arms ran
`--preset rx7600-rdna-quality` with a config copy carrying these four switches,
not the preset by name; the composed environment is pinned by the test.

`VICTORY_RT_PRESET=balanced` (or `performance`) is there for whoever wants the
frame back more than the last of the light; it measured no faster here (6.05
fps, inside the spread) but cut the title's RT pages from 636-642 MB to 414,
which is what an 8 GB card notices. It is deliberately not in the preset.

## ReVIctory's RT work: what was ported, what was not

ReTerryDavis/ReVIctory's ray-tracing commit (2026-11-30) is the newest work on
this path. Ranked by what it would do on an 8 GB card:

| Their change | What it does | Here |
|---|---|---|
| `VICTORY_RT_PRESET` (+ the GI preset field map) | Cuts what is cast: ScreenProbe rays per tile, the GI budget, the RT buffers' resolution | **ported** (`crates/victory-loader/src/rt_preset.rs`) |
| Unified BVH arena pool (`VICTORY_BVH_ONE_ARENA`) | 64 MiB chunks tiled into one 2 GiB reserved raw-UAV buffer, one descriptor slot for every static arena | not ported: this tree's arenas are separate buffers (80 MB at the boat); the pool is a memory-fragmentation win, not a frame-time one, and it touches every buffer copy and barrier |
| Cold static arena `GetWriteWatch` skip | Per-chunk dirty tracking, so untouched static chunks are not scanned: their 11.2 GB / 12 ms a frame became 4.6-5.3 GB / 5.1-5.7 ms | not ported: this tree's copy statistics already report the scan, and the frame here is the card's, not the submit thread's |
| GPU-local fault sink | After the fault table fills, faults stop crossing PCIe | not ported: `memory.rs` faults are already scanned on the card; the crossing is the results, not the sink |
| DXIL traversal v11 (one 64-byte node fetch, triangle vertices from registers, box tests one at a time) | Fewer loads and VGPRs in the **software** node test | not ported: with `VICTORY_HW_BVH=1` the node test is the card's, so it would only speed up the fallback lanes; it is the right next step for `rtsoft` |

## Credits

- **monte-alt/vesper** (GPL-3.0): `crates/vesper-shader/src/emit/intersect.rs`,
  `bvh.rs` and `docs/ray-tracing.md` — the layout of the nodes, the builder's
  all-or-none rule, the quarantine, and the account of what the instruction
  computes. The emulation and the safety rules in this tree follow it.
- **ReTerryDavis/ReVIctory**: the GI preset field map and the profiles behind
  `VICTORY_RT_PRESET`, and the ranked list above.
- **MeMako / Belobug #397**: the AMD extension setup and the magic-UAV node
  test as `patches/rdna/0017`.
