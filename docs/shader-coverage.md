# Shader coverage: the retail pack, offline (2026-11-29)

How many of GTA VI's console shader programs the fork translates and DXIL
validates, what still fails, and what it would take to close the rest. The
counts are the offline translator over `shaders.rpf`; the section "Do they
matter on screen?" is measured in the title, and no translator code was
changed.

## What was run

| | |
|---|---|
| Runtime | VIctory-RDNA at `kalaga-prs` `d929d81` (patch `0099`), worktree `D:\VIctory-RDNA-shaders`, branch `shader-coverage-kalaga` |
| Build | `cargo +1.98.1-x86_64-pc-windows-gnu build --release -p victory --target x86_64-pc-windows-gnu`, GNU linker `gcc.exe`, target dir inside the worktree |
| Translator | `victory.exe translate "D:\GTA 6\GTA6.Xbox.v1.0.2.1-CYBERLEEK\shaders.rpf" --validate --list --jobs 10` |
| Validator | `dxil.dll` from `D:\projectz-deps\dxc` (`VICTORY_DXIL`) |
| Host | `VICTORY_HOST_RDNA=1` (the RX 7600 the title runs on), otherwise default switches |
| Machine | Ryzen 5 5600X (12 threads), Windows 11 26300 |

`victory translate` reads `shaders.rpf` directly: the archive holds two SGD5
tables (at `0x9000` and `0x1028_1000`) whose records are found by their marker.
`--list` prints one line per program and outcome, `--validate` adds the
`dxil.dll` check, and the tail of the output is the failure tally by reason.

## The number

**25,623 of 26,084 programs validate (98.23 %).** Two independent runs of the
whole pack print the same 52,197 per-program lines.

| | count |
|---|---|
| Containers found | 26,503 (614 duplicates of an earlier container's code skipped) |
| Programs translated | 26,084 |
| Programs emitted and validated | **25,623** |
| Programs stopped | 195 geometry (one group), 71 mesh (one group) |

| Stage | Programs | Validated |
|---|---|---|
| Vertex (Vs) | 2,191 | 2,191 |
| Pixel (Ps) | 12,056 | 12,056 |
| Compute (Cs) | 2,682 | 2,682 |
| Mesh (Ms) | 8,765 | 8,694 |
| Geometry (Gs) | 195 | 0 |

The 195 merged geometry containers also hold an ES half each. The batch
translates the ES half but has no ES or GS output, so it is counted in
`programs` and never emitted or listed: 25,889 listed programs + 195 ES halves
= 26,084.

## What still fails

| Count | Stage | Reason | Example |
|---|---|---|---|
| 195 | Gs | `resources: an address in an SGPR that is no root parameter` | `GS_VoxelizeGeneric_b300ca2e_Wrapped` `#f3ce8cbe0a878df5`, at `0x44` |
| 71 | Ms | `validator: vertex plus primitive output size is greater than 32768` | `MSNC_VS_PedTransformSkinTransmissionFire_70522ddb_Wrapped` `#785fa27c88588b16` |

That is the whole of it: every other program in the pack translates, emits and
validates. The queue of groups the fork issue lists as open (a hardware SGPR
input, a descriptor read only as data, `v_permlanex16_b32`, `v_cvt_f32_f64`,
interpolation packing, out-of-bound coords, opaque lane masks) is **closed in
this tree**: those fixes are in `kalaga-prs` and no program of the pack stops on
any of them.

## Group 1: the 71 mesh programs over 32 KiB

Every one of the 71 is a 128-thread, 128-vertex mesh program (`threads 128`,
`SetMeshOutputCounts(128, 128)`) whose output signature has 65–71 scalars:

| Scalars | Programs | Bytes at 128 vertices (`4 × scalars × 128`) |
|---|---|---|
| 65 | 6 | 33,280 |
| 66 | 33 | 33,792 |
| 67 | 15 | 34,304 |
| 68 | 8 | 34,816 |
| 69 | 6 | 35,328 |
| 71 | 3 | 36,352 |

D3D12 charges 4 bytes per signature component per vertex and caps a mesh
shader's vertex plus primitive output at 32,768 bytes, which is 64 scalars at
128 vertices. The console's limit is larger, so the title ships programs that
only just pass it.

Checked, and the emitter is not at fault:

- **The signature is the console's own.** For the checked program
  (`#785fa27c88588b16`) the emitted DXIL's 20 elements and 66 components are
  component-for-component the container's `OSG1` rows (four `float4`, thirteen
  16-bit rows of 2–4 components, one `uint`, `SV_Position`), and all 19
  non-system rows are written by the program (verified in the emitted IR's
  `storeVertexOutput` calls). Nothing is declared that the console does not.
- **Declaring the values 16-bit does not help.** Measured with `dxc.exe` and
  `dxv.exe` on a synthetic mesh shader of 65 output scalars at 128 vertices:
  the `float` and the `min16float` (`-enable-16bit-types`) forms both fail with
  the same message. The validator charges 4 bytes per component whatever its
  width, as upstream's PR #397 also found.
- **There is no slack in the vertex count.** Every one asks for
  `SetMeshOutputCounts(128, 128)` from 128 threads, and the loops can write all
  128 vertices; lowering the maximum would drop vertices the program writes.
- **This PC's driver accepts all 71.** With `--pipelines` on the same 71
  containers the RX 7600 makes all 71 pipelines (`71 pipelines`, no failure),
  and the runtime does not validate a shader before creating its pipeline. So
  these are **not** lost draws in game today; the validator is stricter than
  the hardware here. The batch's count is what refuses them.

What would close it: pack two 16-bit values into one 32-bit column in the mesh
shader's output signature *and* declare the same packed layout, with
per-vertex barycentric weighting, in the pixel shader that reads it. That is
**[PR #397 by RenzoWit35](https://github.com/fxceless/victory-fork/pull/397)**
(mesh store packing, `eval_packed` pixel reads, a host pipeline that uses the
pair when the driver reports barycentrics and otherwise falls back to the
separate translations). It is unmerged, and it is a *linked* translation: both
stages change together, so the pair is only known when the title creates the
pipeline.

Why the batch cannot measure it: the pairing is not in the container. The
pixel shaders that share a program key declare **different** semantics from the
mesh shader's outputs. For the `70522ddb` family, the pixel shaders read `TEXCOORD15`, which the mesh
shader does not write at all (it writes `TEXCOORD0–13, 17, 19–21`). Pairing on "the pixel shader reads a subset of the outputs" is
not sound either: 2,543 other pixel shaders in the pack declare inputs that are
a subset of this mesh shader's outputs, so a subset test cannot identify the real partner. Only the title's
pipeline knows it.

## Group 2: the 195 geometry programs

Each is a merged ES+GS stage: one container holds an ES (vertex) half and a GS
half. The batch translates both halves; the ES half is never emitted (no ES
output path), and the GS half stops in resource tracing:

```
GS_VoxelizeGeneric_b300ca2e_Wrapped #f3ce8cbe0a878df5 ~859cc4f2 Gs at 0x44
  resources: an address in an SGPR that is no root parameter
```

The printed layout shows why: for a merged stage the record's root-parameter
table is not the layout the parser reads. `native.rs` says so in its own notes
("Merged stages keep their stage data in another layout (not read)"), and the
container reports a page of sampler and descriptor-table entries whose base
registers and table offsets do not form any valid root signature.

Even with that traced there is nowhere to go: **this tree has no geometry
emitter.** `HwStage::Gs` appears only in the native-record tables and the
shader cache; `emit/` has no `gs` module, and `lower` never produces a GS.
A GS half's input vertices come from the ES half's LDS records, and that ES
half is a *different container*, supplied only when the title creates the
pipeline.

What would close it: **[PR #400 by Revens2](https://github.com/fxceless/victory-fork/pull/400)**
and the four PRs it is stacked on (#309, #367, #373, #381), plus the six-gap
patch JRamos1993 posted on #400 (paired LDS accesses, SDWA word selects, the
merged wave's thread-count prologue, short last rows, `high_half` masks). With
all of it, the pair translates into a vertex and a geometry shader and makes
host pipelines for all 195 containers. It is unmerged, and *even there* the
batch tool still shows the geometry programs as failing: its own summary says
`195 stopped at GS emit`, because the batch cannot pair the halves. So no
batch-visible count is gained by porting it; any gain would be in game
(geometry pipelines that exist instead of being dropped), and no geometry
pipeline has ever been seen in the title — #400's author reports none in
their runs, and the measurement below finds none here.

## Do they matter on screen? (measured in the title)

Before writing an emitter, the two groups were measured in the title. The
preset was `rx7600-rdna-quality` (Series X, 4K output at 0.67 render scale) on
the diagnostics build, which prints each batch of frames' draws dropped
without a host pipeline grouped by shader (`stage hash`) and can keep every
pipeline the title creates (`VICTORY_PIPELINE_BOOK=1`).

### What the title has ever created

The pipeline book this machine kept for the runs of 2026-11-24 to 11-28
(`%LOCALAPPDATA%\victory\cache\pipelines\known-pipelines.bin`) holds
**83,579 pipelines**. Their distinct shaders, by stage:

| Stage | Distinct shaders |
|---|---|
| Vertex | 1,167 |
| Pixel | 8,526 |
| Compute | 2,734 |
| Mesh | 6,685 |
| Geometry | **0** |

Hull, domain and amplification are zero too: the console build's tessellation
is mesh work. Matching the containers themselves, not the names, gives the two
groups directly:

| Group | Containers | Ever created by the title |
|---|---|---|
| Geometry (the 195) | 195 | **0** |
| Mesh over 32 KiB (the 71) | 71 | **50** (26 of the 38 program names) |

The 50 mesh containers that are used are real work: ped and skin transforms,
fire and transmission-fire variants, decals, mirror reflections and the alpha
prepass. They are asked for, and they draw, because this card creates all 71
pipelines (Group 1).

### What the frame logs say

A diagnostics run on 2026-11-28 22:04 (630 s, timed out at 640 s) went through
the start screens and loading into Chapter I ("Gone Fishing", the boat) and
stayed in the world. Its per-reason drop lines, every few seconds, contain
only:

| Reason printed | Per frame |
|---|---|
| `a stage of the ray-tracing structure builder, which is off` | up to ~900 |
| `refused [compute 39f0e9aeb156a61c]` | ~1 |
| `being made` | start-up only |

No geometry or mesh shader appears among the reasons. Across the 84 frame
lines with 1,000+ draws in that run, draws dropped without a host pipeline are
66 at the least, 130 at the median and 921 at most per frame, all of it the two
reasons above. All 48 logs of 2026-11-28 hold **no** `shader does not
translate` line at all and no `stage="geometry"`: by then every shader the
title asked for translated.

A second run on 2026-11-28 23:19 (this worktree's own diagnostics build, 700 s
from boot, pipeline book on) repeated it across 88 world frame lines: no
translation failure, no geometry or mesh reason among the drops, 59 at the
least, 83 at the median and 333 at most per frame, and the book's shader
counts were identical before and after it — 19,112 shaders, still none
geometry.

### What it looks like

The 450-second screenshot (`logs\shot-abold1-2.png` on this machine) is the
Chapter I boat: both characters, the outboard, water, the shoreline with grass
and trees, the HUD. Nothing in it is attributable to either group, and the
300-second frame is the mission's own map (`GONE FISHING`), not a missing
surface. The only passes absent by design in these measurements are the
ray-tracing structure builder's. The second run's 540-second screenshot
(`logs\shot-geom-540.png`) shows the same boat under way across the water.

### What this means

- **The 195 geometry programs are never asked for.** Porting #400 would change
  nothing on screen in these scenes, and it cannot raise the batch count:
  #400's summary still prints `195 stopped at GS emit` because the batch cannot
  pair the halves.
- **The 71 mesh programs are asked for and already draw.** The 32 KiB check
  refuses them in the batch; this driver does not. #397 would only matter on a
  driver that enforces the cap.
- The scenes measured are the start screens, loading and Chapter I, plus every
  session the book recorded. A scene not yet reached could still create a
  geometry pipeline; nothing recorded on this machine does.

## What was tried and is not the answer

| Attempt | Result |
|---|---|
| 16-bit output declarations | Same 4 bytes per component; the 65-scalar case still fails (measured with `dxc`/`dxv`) |
| Dropping outputs the program never writes | All 19/20 rows are written; nothing to drop |
| Dropping outputs "no pixel shader reads" | The pixel shaders of the same key read a different semantic set, and 2,543 unrelated pixel shaders are subsets; the real partner is only known at pipeline creation |
| Refusing over-limit mesh outputs | Already what `VICTORY_MESH_OUTPUT_STRICT=1` does; it removes programs instead of adding them |
| The executable's embedded shaders | `game_scarlett_master.exe` holds 15 records; all 15 translate and validate |
| Reducing the declared maxima | Already at the lane count (128); lower drops emitted vertices |

## Regressions

None. No translator change was made in this pass, and two independent runs of
the full pack print the same per-program outcomes (25,623 validated), so every
program that validated before still does. In the title, the runs above see no
geometry or mesh shader among their dropped draws.

## Still needed

- **Wider scene coverage.** The measured runs cover the start screens,
  loading and Chapter I, plus everything the pipeline book recorded; a scene
  not yet reached could still create a geometry pipeline. Nothing recorded on
  this machine does.
- **The 71 mesh programs** are asked for here (50 of the 71 containers) and all
  71 draw on this card. #397 would only matter on a driver that enforces the
  32 KiB cap, and it cannot be measured offline because the pair is known only
  at pipeline creation.
- **The 195 geometry programs** are unused in the measured scenes: #400 would
  change nothing on screen, and it would not raise the batch count either.

## The pipeline the driver's compiler never finished: compute 39f0e9aeb156a61c (2026-11-29)

### What the title asks for, and the one it never gets

`VICTORY_PIPELINE_BOOK=1` records every pipeline the title creates:
**83,582 keys — 80,848 graphics, 2,734 compute — over 19,114 shaders**
(vertex+pixel 55,989, mesh+pixel 21,857, mesh 2,957, compute 2,734, vertex 45).
The 191 run logs on this machine (start screens, loading, the opening cutscene,
Chapter I to the boat) hold exactly **one** pipeline the title asked for and did
not get:

| Pipeline | Key | Shaders | Why it has no host pipeline |
|---|---|---|---|
| compute, 32x1x1 | `0743af219ca9056114e8d5aa6f099523` | compute `39f0e9aeb156a61c` | the driver's compiler crashed on it — 900 s, no result |

At the boat (`victory-20261129-162701.log`, 4,133 draws/frame) the frame line
reads `dropped 86 without a host pipeline (0 being made)`, and the per-reason
lines name both halves: **85.0/frame** the ray-tracing structure builder, which
is off by design, and **1.0/frame** `refused [compute 39f0e9aeb156a61c]`. No
other reason appears in any run.

The other `refused` pipelines across those 191 runs — `[mesh f5e50eb2108c425b,
pixel ce3f0432a08f1d35]` (40 frames), `[compute 13dfdd3b1136e407]` (5), and five
more once each — are all in the book: they were dropped while being made and
made afterwards. Refusal is "not yet"; `0743af` is the only permanent one.

### What the program is

Translated from a 71,816-byte container to 119,304 bytes of DXIL (16,101
vector instructions, 4,066 blocks) over 74,594 native instructions running 32
threads in one wave of 32:

- **1,377 `s_getpc_b64` / `s_setpc_b64` pairs** — the console compiler built it
  as subroutines called from all over, and the translator inlines them. Of the
  2,734 compute programs the book holds, this is the only one with more than 15
  call sites (2,734 surveyed; the next largest is 15).
- 1,989 `v_readfirstlane` (462 `dx.op.waveReadLaneFirst`), 2 `ds_add` on LDS
  (11 of the 2,734 compute programs use LDS atomics at all, all with 1–23 of
  them), 31 image reads/writes, 2 `textureGather`, 2 `sampleLevel`, 12 stores
  through pointers, 2 raw buffer stores and an `dx.op.atomicBinOp`.
- Dispatched once a frame from frame 1671 on (`first bind … size=71816`), and
  dropped every frame after that.

What it is *for* could not be named from the container alone: it is a world
compute pass that reads a constants table and a buffer of handles, does per
thread a linked walk through LDS with atomics, and writes a buffer. The
capture run records its root signature and group count, which is what a menu
label would need; the picture without it is the pass's output target missing
its writes, not a black screen.

### Why the compiler dies: the width of one join

The translated program's loop header has **222 predecessors, and each of its 17
phis lists a value per predecessor**; 208 of those 222 predecessors carry an
identical tuple (there are 17 distinct tuples). That is what the RX 7600's
compiler (amdxc64.dll) cannot take: with the same program, a 1,056,140-byte
DXIL whose widest join has 37 predecessors compiles in 128 s.

Bisected offline (`victory translate <container> --pipelines --list`, a
watchdog at 90–127 s): `VICTORY_SHADER_OPT=0`, `VICTORY_WAVE_WIDE=1`,
`VICTORY_STRICT_JOINS=0` and `VICTORY_SHADER_LOOP_LIMIT=64` all still hang, so
neither the wave ops, the LDS atomics, the loop limit nor the structuriser is
the trigger. In the title the guarded compiler sees an access violation under
it, and `victory warm` kills it after 180 s.

### The fix: joins reached through relays (`VICTORY_SPLIT_JOINS`)

`bitcode::opt::JOIN`, run last in `optimise`:

1. predecessors of a block that carry the *same* values through its phis are
   gathered behind one relay block — the relay needs no phi, it passes the one
   tuple on;
2. a set still wider than the limit is cut into chunks of the limit, each
   through a relay of its own, repeated until the join is at or under it.

Every incoming value is forwarded, every edge redirected, and no value moves
across a phi, so the program is unchanged: the unit tests run the translator's
own interpreter over the module before and after, input by input, and check
that no join is left wider than the limit and that a block with two edges from
one predecessor is left alone.

| Switch | Join left | Driver compile of pipeline 0743af |
|---|---|---|
| unset (0) | 222 | never: >900 s, and the guard catches the crash in the title |
| `VICTORY_SPLIT_JOINS=8` | ≤8 | 168 s |
| **`VICTORY_SPLIT_JOINS=4` (default)** | ≤4 | **88 s** |
| `VICTORY_SPLIT_JOINS=2` | ≤2 | 149 s |

The 57 s figure quoted in the commit without step 3 is what the same program
compiled at once the gathering alone was in; step 3 costs it 31 s and is what
makes a join of single-predecessor values narrow at all.

`VICTORY_SPLIT_JOINS` is `0` for off, 2 to 64 otherwise, and its bit is ORed
into `VICTORY_SHADER_OPT` so `VICTORY_SHADER_OPT=0` still turns every pass off.
It is part of the translation cache key (`host_settings` and the cache's magic
string), so no shader is reused across the change.

Offline, on this card: `victory translate logs/pipelines/39f0e9aeb156a61c.cso
--validate --pipelines --list` prints `validated` and `pipeline created`, and
`victory warm --these 51034` (the pipeline's index in the book) now makes it.

### Ray-tracing builder drops, counted apart

The builder's stages are off by design and stay off; what they would have run
is now counted on its own: the frame line reads `dropped N without a host
pipeline (M being made), R the ray-tracing structure builder's (off by design)
and K indirect`, R from `pipeline::take_builder_drops()`, and `N` excludes it,
so "missing" and "off by design" no longer share a column.

### The bad list is retried after a translator change

`warm-bad.txt` was a bare list of keys, so the pipeline the compiler died on
was skipped for good — the fix above would never have been tried by the title.
It is now `{fingerprint} {key} …`, as `warm-done.txt` already was, with the
fingerprint covering the translator and the driver; a key from another
translator is ignored and the pipeline is tried again.
## Reproduce

```bash
cd D:\VIctory-RDNA-shaders
export PATH="/c/Users/Light/.cargo/bin:/d/projectz-deps/mingw64/bin:$PATH"
export CARGO_TARGET_DIR=/d/VIctory-RDNA-shaders/target
CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER=gcc.exe \
  cargo +1.98.1-x86_64-pc-windows-gnu build --release -p victory --target x86_64-pc-windows-gnu
VICTORY_DXIL=D:/projectz-deps/dxc/dxil.dll VICTORY_HOST_RDNA=1 \
  ./target/x86_64-pc-windows-gnu/release/victory.exe translate \
  "D:/GTA 6/GTA6.Xbox.v1.0.2.1-CYBERLEEK/shaders.rpf" --validate --list --jobs 10
```

`VICTORY_TRANSLATE_ONLY=<hash,...>` restricts a run to a few containers (a
hashed label contains the 16 hex digits), and `VICTORY_EMIT_DUMP=<dir>` (outside
the repository) writes each emitted shader; `VICTORY_FAIL_DUMP` and
`VICTORY_DUMP_MATCH=<dir>;<text>` take containers for inspection.

The title's own record can be read without the game: `known-pipelines.bin` is a
sequence of a `u32` length, then 16 key bytes, a `u8` stage count, that many
`(u8 stage, 32-byte hash)` pairs, a graphics flag and its state;
`known-shaders.bin` is `u8 stage, 32-byte hash, u32 length, container`. Stage
numbers are 0 vertex, 1 pixel, 2 domain, 3 hull, 4 geometry, 5 compute,
6 amplification, 7 mesh.