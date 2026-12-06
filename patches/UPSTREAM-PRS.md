# Upstream pull requests picked for VIctory-RDNA and Belobug (2026-11-26)

`patches/rdna/` and `patches/belobug/` hold open pull requests from
Belobug/VIctory-Belobug-AMD (~250 open) and TaynanGT/Vice-Tay (17 open),
the two busiest trees of this code family. VIctory-RDNA has none of its own.
Each file is the PR's own commit, author and message kept.

**Status: each series applies cleanly to the base pinned in its
`UPSTREAM.toml`.** The **Runtimes** workflow (`.github/workflows/runtimes.yml`,
Actions tab) builds `victory.exe` and runs upstream's tests with the series on
a Windows machine on every change here and daily. **Verified 2026-11-27
(run 45929637837): both series build `victory.exe` and pass upstream's whole
test suite** — VIctory-RDNA 1,046 tests passed (1,026 unpatched: the patches
add 20), Belobug 1,087 (1,064 unpatched: +23). Two upstream tests that fail
on a GPU-less runner without our patches too are skipped
(`patches/rdna/KNOWN-FAILING.txt`). Not played yet.
Build, then play `-safe` first.

```powershell
cd D:\VIctory-RDNA            # or D:\VIctory-Belobug with --runtime belobug
git switch -c kalaga-prs
python -m kalaga patches --runtime rdna --dir D:\VIctory-RDNA   # skips and reports any that no longer apply
python -m kalaga build
python -m kalaga prepare --preset rx7600-rdna-safe   # 0001-0004 change shader translation
```

`kalaga patches` backs out a patch that no longer applies (after a
`git pull`, say) and applies the rest; the series is independent past 0002 (0002 is #442 with its test merged
next to #363's, which both add at the same place).

## What is in it

| # | PR | What it fixes | Kind | Switch |
|---|---|---|---|---|
| 0001 | Belobug #363 | `ds_bpermute_b32` read across a wave's two 32-lane halves; RDNA (GFX10/11) permutes each half on its own (LLVM, Mesa ACO). Wrong values in shaders that exchange lanes | picture | always |
| 0002 | Belobug #442 | Thread ids in 2-D/3-D groups on GPUs that fill groups in 2x2 quads: some ids never ran, some ran twice | picture | always |
| 0003 | Belobug #366 | Scalar results of divergent loops lost across wave32 halves | picture | always |
| 0004 | Belobug #345 | SGPR masks lost when an empty EXEC skips a compare-and-OR | picture | always |
| 0005 | Vice-Tay #114 | Parallel memory compares dropped the first partial piece: a title write could be missed (from fxceless/victory-fork #1407, found by Kelvaroq) | picture | always |
| 0006 (rdna) | Vice-Tay #112 | Parallel descriptor scans could overlap slot ranges (race) | stability | always |
| 0006 (belobug) | Vice-Tay #83 | Write-watch ranges already covered are not rescanned | CPU | always |
| 0007 | Belobug #372 | Idle draw lists (upstream: 9 GB of allocators) can be let go after N s | memory | `VICTORY_LIST_IDLE_TRIM_S=N` (off) |
| 0008 | Belobug #386 | Under memory pressure (≤ 3 GiB free RAM or ≤ 4 GiB commit) idle upload/staging memory is trimmed. With `VICTORY_RESIDENCY=1` (the rx7600-rdna presets) texture prefetch is also limited while under pressure | memory | always / with residency |
| 0009 (belobug) | Belobug #394 | Five memory switches for 32 GB PCs (resident waits for textures only, keep percent, staging in BAR, pressure by physical memory, windows BAR percent) | memory | all off by default |
| 0009/0010 | Belobug #410 | A pipeline still being made costs the full 500 ms wait only in its first frame | stutter | `VICTORY_PIPELINE_WAIT_AGAIN_MS=n` (off) |
| 0011 (rdna) / 0012 (belobug) | fxceless/victory-fork d036cea8 (#1366), what Vice-Tay #92 follows | **Device lost:** the fence then reads u64::MAX, and the relay took every flight as run and copied what the dead card's buffers held into title memory (a confusing crash later). A failed fence wait was ignored. Both now stop with a message naming the device removal. Ported by hand (Vice-Tay's own #92 only guards a readback pool these trees lack) | stability | always |
| 0010 (rdna) / 0011 (belobug) | Belobug #426 | XMA audio decoder at higher thread priority: no crackle when the CPU is busy (matters on 6 cores) | audio | always |
| 0012/0013 | Vice-Tay #123 | **Series S black world:** on Series S the title can pick AMD FidelityFX (type 7), whose DLL the host policy refuses: the world stays black. Both places the title asks (the picker and its per-frame copy) now return its own upscaler on the known build. `VICTORY_UPSCALER` still overrides; `VICTORY_TITLE_PATCHES=0` leaves the title's choice. On Belobug one hunk was placed by hand (`let mut prepared`) | picture | always on Series S |
| 0013/0014 | Vice-Tay #124 | **Slow-motion world below 15 fps:** the title never steps the world more than 1/15 s a frame, so at 8 fps it runs at half speed. `VICTORY_MAX_STEP_MS` (66.7-333; author: 100 is good) raises that limit on the known build; `VICTORY_STEP_LOG=1` logs game vs wall time | gameplay | `VICTORY_MAX_STEP_MS=100` (off) |
| 0014/0015 | Belobug #454 | **Upload-ahead race** (`VICTORY_UPLOAD_AHEAD=1`, on in every fast preset): a texture marked "upload pending" before its job was listed could be used before its texels arrived, or uploaded twice; a failed copy's waiters were still called | picture | always |
| 0015/0016 | Belobug #449 | Resource barriers from a state D3D12 does not allow (validation error, possible device removal); no-op barriers skipped | stability | always |
| 0016/0017 | Belobug #456 | `warm` on a fresh cache failed (os error 3: no pipelines folder): `kalaga prepare`'s first run at home. On VIctory-RDNA ported by hand (code only) | prepare | always |
| 0017/0018 | Belobug #397 | **AMD hardware ray tracing** (RDNA 2+): `image_bvh*_intersect_ray` through AMD's `IntersectBvhNode` intrinsic, per-lane software fallback. Reviewed: fully inert unless on (no shader gets its slots, the AMD extension is not loaded, the shader-cache key is unchanged). When on, a shader that needs the page VA table and does not get it is dropped with one log line. Ray tracing itself stays off in every preset | ray tracing | `VICTORY_HW_BVH=1` with `VICTORY_BVH_BUILDER=1` (off) |
| 0018-0020 (rdna) | Belobug ad0e5d5, 9460670, c485827 (in Belobug's base already) | **GTA V PC-style keyboard and mouse** (`VICTORY_KBM_GTA=1`): F2 or `` ` `` toggles mouse look, LMB/RMB shoot/aim, Shift sprint, Space jump, F enter, R reload, Tab weapon wheel, `VICTORY_MOUSE_SENS`, `VICTORY_MOUSE_INVERT_Y`; auto-hidden cursor; a pad takes over when used. VIctory-RDNA had only the keyboard-as-gamepad table (I/J/K/L camera). Code only (README excluded) | feel | on in every rdna/belobug preset |
| 0021 (rdna) / 0019 (belobug) | Belobug #420 | PS5 DualSense / Edge over HID (USB and Bluetooth, rumble) in pad slots XInput leaves empty: no Steam Input or DS4Windows. Xbox pads unaffected | feel | always |
| 0022 (rdna) / 0020 (belobug) | Vice-Tay 8ade3ab | **Full screen** (`VICTORY_FULLSCREEN=1`): the title's window a frameless popup over the primary monitor; AMD Fluid Motion Frames needs full screen. Vice-Tay's F11 toggle (3981f71) needs code these trees lack | feel | on in every rdna/belobug preset |

The presets do not turn the new switches on: none has a measured value yet.
To test one, put it in `[launch.extra_env]`, e.g. `VICTORY_LIST_IDLE_TRIM_S = '30'`.

## Looked at, not taken

| PR | Why not |
|---|---|
| Belobug #335 lazy list allocator retirement | No switch, no description, overlaps #372 |
| Belobug #394 on RDNA | Does not apply (RDNA changed the same lines) |
| Vice-Tay #103 held window copies counted in the RAM budget | Does not apply to either tree. Means `VICTORY_WINDOW_BUDGET_MB` (in the presets) may release less than set; harmless |
| Vice-Tay #109 integer bits in typed buffer stores | **Not needed:** it fixes Vice-Tay's NaN guard, which zeroed integers that look like NaN. VIctory-RDNA and Belobug have no NaN guard; their typed stores pass the bits through unchanged (a bitcast) |
| Vice-Tay #92 readback pool + device-removal check | The pool is Vice-Tay only; the device-removal fix it follows is ported from victory-fork instead (0011/0012 above) |
| Vice-Tay #113 cached mip publishing, #91, #111 | Do not apply; depend on Vice-Tay-only code |
| Second pass (2026-11-27 03:00 UTC): Belobug #451 exact-buffer pool rewrite (642 lines, perf), #453 "Radeon renderer fixes" bundle (576 lines, mixed), #444 (12 GB cards only); Vice-Tay #118 (readback-pool only), #125 monitor choice, #126 RAM keep-alive (Vice-Tay's RAM throttle only) | Not for this PC, too broad to take blind, or Vice-Tay-only code |
| Belobug #432 frame-rate samples for benchmarks | Useful for a future `kalaga bench`; not needed to play |
| Geometry shaders (#433), DualSense (#420, #367), Wine (#421), RDNA4 compiler (#422), translations, docs, tests-only PRs | Not about this PC or not about playing |

## Third pass: what the sibling trees fixed since VIctory-RDNA split off (2026-11-27)

VIctory-RDNA, Belobug and AvatarManz all branch from `c9c932c` (2026-11-26);
Vice-Tay merges from all of them. The commits since then that VIctory-RDNA
lacks were read (Belobug 31, AvatarManz 18, Vice-Tay 191) and these taken,
cherry-picked with `-x` (author and source commit kept):
`patches/rdna/0023-0042`, `patches/belobug/0021-0033` (those Belobug did not
already have and that apply).

| Source | What | Kind |
|---|---|---|
| Vice-Tay 00a21ef (from AvatarManz #206) | Under memory pressure idle texture copies go after 5 s. Measured on an RX 7900 XTX: 41 → 28.5 GB private at 18 min, 63.6 → 57.6 ms a frame. **The one for 32 GB** | memory, speed |
| Vice-Tay bd27027, 44b3757, 4ff4ea1 | Snapshot pool: let go of it when idle and shrink it under memory pressure; less lock contention between list threads | memory, CPU |
| AvatarManz 631400f, 3e04ca0, 15c3d0e | Renderer port 1 (`VICTORY_PORT_CONSTANTS`, on in the fast sets) ordering: indirect executions whose arguments the card reads in place are clamped alone. Its README: tree and lamp-lit room **flicker fixed** | picture |
| AvatarManz 4da7c0b, 8eaf2dc, 4aeb6d0 (rdna only) | Renderer port 2 (`VICTORY_PORT_DESCRIPTORS`): the frame allocator's table copies hooked; the fallback keeps the port's budget | picture, CPU |
| Belobug 5d6bd84 (rdna; Belobug has it) | Title textures uploaded in the submission prelude: **frame-order texture flicker** fixed | picture |
| Vice-Tay 8d56dd9 | BC7 channel rotation only in modes 4 and 5: **wrong texture colours** | picture |
| Vice-Tay 8fe3ccd | `v_fmac_f32` (VOP3) applies abs/neg to its accumulator: wrong shader maths. Only its own test kept (the conflict held Vice-Tay-only tests) | picture |
| Vice-Tay 17e3e2c | Wave sections scanned past an unmatched saveexec | picture |
| Vice-Tay 8cbd5cb, 53a1f16 | Texture retry deadlines kept when card room returns; pending texture changes kept when queues fill: **late or stale textures** | picture |
| Vice-Tay 7168410 (rdna only) | A panic while building one pipeline no longer kills its worker (every later pipeline on it went missing). Only its own test kept | stability |
| Vice-Tay 1fa36ec, 903aa10 (rdna only) | Warm-up worker failures; device-loss range pattern | stability |

Not taken: Vice-Tay c133996 (warm skipped on a fresh cache) solves what Belobug #456, already in the series, solves the other way (its test failed against it); Belobug 4ad8527 (port 2 sync parts) competes with AvatarManz's
port 2 rework above; Vice-Tay 3fe4811, 5307ba7, 7993c1b, e95a2f5, a550e0c
conflict with code these trees changed differently. Vice-Tay 2b51c6c (21 → 6
fps from exact copies of structured views) concerns cards without raw-twin
heaps (its RTX 4090); not this tree's path on AMD.

## Fourth pass (2026-11-27 morning)

**VIctory-RDNA moved** `2c5a395` → `68402ce` (merged AvatarManz 014d52d: the
port 1/2 ordering and prelude-texture fixes; an RX 7900 XT run of 23 min 50 s
at 20.8 fps median, 30.8 peak, 20.3 in heavy scenes). The rdna series is
re-pinned there: seven of its patches are now upstream and were dropped
(4da7c0b, 8eaf2dc, 4aeb6d0, 631400f, 3e04ca0, 15c3d0e, 5d6bd84); Vice-Tay
7168410 was ported by hand onto the new `Pending::make` (it skips keys the
driver's compiler crashed on; a Rust panic in one build is now caught too).

VIctory-RDNA's preset now sets `VICTORY_PORT_CONSTANTS_ORDER=0` (8ba4f34),
for speed. Its code says that with it off palms and trees went missing for
runs of frames while the camera moved; its README lists distant vegetation
flicker. Kalaga's presets set it to `1`. Its preset also sets
`VICTORY_THIN_THREADS=14` (+2.8 fps on a 24-thread CPU); not copied for a
12-thread 5600X (the session's `-6core` run tests the other direction).

New Belobug PRs taken (single commits, authors kept):

| PR | What | rdna | belobug |
|---|---|---|---|
| #460 | Two GPU reads that aborted instead of failing gracefully | yes | yes |
| #475 | A damaged shader operand no longer panics (parsers fuzzed in tests) | yes | yes |
| #552 | Device removal handled in the keep-awake fence | yes | yes |
| #612 | Shader translation: root constants' dword 0 as a dynamic offset | yes | yes |
| #614 | VRAM accounting and eviction count mapped tile bytes of levels-on-demand textures: **8 GB** | yes | yes |
| #548 | Only the indexed-texture batch due this pass is selected (CPU) | yes | yes |
| #560 | Matching copy-queue upload buffers reused (CPU, memory) | yes | yes |
| #565 | Straddling 16-bit global loads joined across dwords (picture) | no (does not apply) | yes |
| #569 | In-place memory turned on only after the host heap is checked coherent | no (does not apply) | yes |
| #537 | Idle thin recording buffers bounded by bytes (memory) | no (does not apply) | yes |

Looked at, do not apply to either yet (worth porting when upstream settles):
#470 failed texture detile retried, #618 LDS index clamp, #577 join EXEC
restore, #623 v_cube denormals, #555 texture-cache staging files, #497 XMA
audio on slow frames.

## Fifth pass: black and blurry textures (2026-11-27)

Both series (rdna 0049-0055, belobug 0044-0049):

| Fix | What it does on screen |
|---|---|
| up-d15d8e7 BC7 entry 0 | BC7 blocks that pick dictionary entry 0 decoded wrong: black or garbled patches on compressed textures |
| up-dbfb5a9 heap samplers keep point mips | anisotropic samplers from the heap blended mip levels the title asked to keep apart: a soft, smeared look on ground and walls at an angle |
| up-037c531 comparison sampler | a comparison sampler kept the filter's min/max reduction: shadow lookups came back all-dark |
| up-7ae1afc readback stays pending | a texture read back before its copy landed came back zeroed: black textures after a GPU write |
| up-26aeded sparse read of holes | a read of only unmapped tiles replaced the texture's digest, so the texture was never refreshed again |
| up-7993c1b GPU-written views copied | a view of a texture the GPU wrote after a CPU upload kept showing the old (often black) contents |

RDNA only: belobug-pr287 (avatarmanz#256) a texture the card had no memory
for kept a null, black view for good; it is now made again on the next ask.
Belobug's a-publier has no `resource::retrying` yet, so this one waits there.

Not taken: c92d5cf (publish cached mips; RDNA reworked the upload into
`PreludeUpload`, 6 conflicts), c44e2ce (#283 on-demand levels within the VRAM
budget, 525 lines), 79d0b2b (overlaps #287), #470 (detile retry, 360-line
conflict). 1ad6e67 (Series S black screen) is already in RDNA as 85a663d.

## Sixth pass: DexNom/VIctory and the original Marvisak/VIctory (2026-11-27)

DexNom/VIctory is a fork of Marvisak/VIctory carrying ZSlayerHQ's
victory-world Radeon line as one squashed import (570a941e, 170 files) plus
20 commits. Marvisak/VIctory is the original; it diverged from VIctory-RDNA
at ffe310e (2026-11-24), and many of its fixes are already in RDNA under
other wording. Both series (rdna 0056-0059, belobug 0050-0053):

| Fix | What it does |
|---|---|
| dexnom-76749ce5 wave64 mask from scalar copies | a wave64 mask parked in two SGPRs and restored dword by dword was not recognised: the voxel visibility shader failed to translate |
| dexnom-ddb73326 sampler chosen by a branch | a phi of two immediate samplers could not be lowered: DexNom counts 40 world shader variants lost (their draws were dropped) |
| dexnom-921d8d3b interior mips | a streaming texture with only its middle levels mapped counted as absent and stayed black |
| marvisak-78ed12eb null CBV | a null constant buffer description cleared nothing, so the slot kept another buffer's constants |

Already in RDNA: integer-target blending (`host_blend`), the base-2 LOD
fix, pixel quad reads reaching helpers, normalized buffer codes.

Not taken: DexNom 5f4c3df4 (City texture streaming and Radeon shadow
pipelines, 2,600 lines over 27 files) and bc3cd4b0/b8ff22e4 (ray tracing
preview), both built on the victory-world tree; the rest of 921d8d3b
(early depth pipeline queue: RDNA's queue is different; ray buffer views).
Marvisak 0736f8b3 (Series S UI planes composited) is already in both trees in
another form: `compose.rs` lays the second (UI) plane over the scene, on by
default (`VICTORY_PLANES`, from codec-d/cool_fox). 61bfc773
(placed unordered texture views), 842b0cb7 (depth bounds reach the host),
315cea18 (barrier start states): large conflicts. 4a53da72 fixes a bug in
discard handling that RDNA does not have. 77fd8195 (cube denormals) needs
an ftz helper RDNA lacks. e53474cd is an NVIDIA-only device removal. ea488a9f (typed UAV format
check) applies as text but needs helpers neither tree has (CI caught it).

## Seventh pass (2026-11-27 afternoon)

**VIctory-RDNA moved** `68402ce` → `9cd7782`: four docs commits, a 7900 XTX
benchmark. Its A/B confirms what our presets set: `VICTORY_PORT_BUFFERS=1` +
`VICTORY_INPLACE=2` take 3-5 ms of CPU preparation off a frame. The series
applies unchanged.

rdna 0060, **dexnom-5f4c3df4** (the idea, not the code): the texture pass
served every slot waiting for its memory before any new one, so a city's
backlog could keep new textures from ever being made (black or low-detail
surfaces). With both waiting, the waiting ones now take at most half a pass
and the two take turns; with room for all, nothing changes. The rest of
5f4c3df4 (packed masks, guest addresses for ray shaders, shadow pipelines)
is built on lowerer state VIctory-RDNA does not have.

**Belobug/VIctory-Belobug-AMD stopped answering anonymous fetches** today
(a login prompt from GitHub's own runners too: private, deleted or down).
The CI skips its legs with a warning until it comes back; the series stays
as it was (0001-0053) and is not extended, since nothing new could be built
or tested. A Belobug checkout made before today still works with it.

From the first `kalaga candidates` run (rdna 0061-0062):

| Fix | What it does here |
|---|---|
| fxceless-pr1442 pipeline library loads | loads of different pipelines shared 64 locks by name hash, so two unrelated loads could wait seconds on each other: stutter while pipelines come in. Now only the same name waits |
| fxceless-pr1491 audio DSP convolutions | TVs, phone calls and reverb go through the console's audio DSP, whose outputs were zeros: those were silent and reverb dry. Mono 1024-frame convolutions are computed now (`VICTORY_DSP_CONVOLVE=0` off, `VICTORY_DSP_GAIN`) |

Marvisak #2254 (v_mad_i64_i32 literal sign) applied as text, but VIctory-RDNA
does not translate v_mad_i64_i32 at all, so its test failed in CI: dropped.

rdna 0063 (Kalaga's own): GameInput says once which input kinds the title
asks for. Whether GTA VI's Xbox build ever asks for keyboard or mouse
readings decides how keyboard button prompts can be had: fed a real keyboard
and mouse if it does, or its pad button icons swapped if it does not. The
session summary and `kalaga bug` read the answer from the log.

## Eighth pass: VIctory-NVIDIA, foxhound, Kelvaroq (2026-11-27 evening)

New public projects from the PortWatch tracker: trustno1-coder/VIctory-NVIDIA
(80% story, ~20 fps, verified; shares history with VIctory-RDNA, ~800 commits
ours lacks, now based on foxhound), readmet3xt-lab/foxhound (NVIDIA-tuned,
history squashed to 2 commits: hand ports only), stellarr-studio/kelvaroq
(its own codebase, 25% story). CGBJ's codec-d/cool_fox went private.

rdna 0064, **vicetay-d8247162 NaN guard** (the "black blobs" fix VIctory-NVIDIA
describes): a NaN a pixel program exports to a colour target becomes 0 and an
infinity ±65504, the same for typed stores (only the GPU's own NaN pattern,
so integer bits pass). One bad pixel no longer spreads through the title's
history buffers, blur and upscaler into black patches on faces and in the air.
`VICTORY_NAN_GUARD=0` turns it off; part of the shader cache fingerprint.

Looked at, not taken:
- **FSR 3 frame generation** (VIctory-NVIDIA 29d8dbf7): runs on their
  Streamline layer, and without DLSS upscaling (any AMD card) the title stops
  on a check 5-11 s in, on either console (their issues #272, #308, #331; their
  df2daafe now refuses it without DLSS). Waits for a cause, and for a PC to
  test on. AFMF stays the frame generation for the RX 7600.
- **Open water without dark blocks** (35c15608): the two water light programs
  go dark only in the wave-wide form a 32-lane host needs. VIctory-RDNA on a
  Radeon declares their wave size (64) and runs them natively.

## Ninth pass: CPU time and long sessions, from foxhound (2026-11-27 night)

The frame rate on this runtime is set by one CPU thread that prepares and
submits each frame (VIctory-RDNA's own benchmark: ~30 ms of preparing a frame
on a 24-thread Zen 3 at 4K; foxhound: the card idle a third of the time where
fps drops). On a 6-core 5600X that thread matters most. From
readmet3xt-lab/foxhound 0.2.0-pre.4 (VIctory-RDNA pin moved to c0d38c3, docs
only upstream):

| Patch | What it does |
|---|---|
| rdna 0065 foxhound-texsweep | a texture whose host copy was let go kept its last-use stamp, so every later sweep sorted it and took its lock for nothing: sweeps grew through a session (3 ms after a minute, 14 ms after 30 in foxhound; "5 fps after 10 minutes", stuttering sound). The stamp is cleared when the copy goes |
| rdna 0066 foxhound-dstorage-priority | streaming workers (one per processor) run below normal, so the threads a frame waits for get the cores first while a scene streams in (`VICTORY_DSTORAGE_PRIORITY=-1`; 0 as before, which the `+safe` crash retry sets; `VICTORY_DSTORAGE_WORKERS`) |
| rdna 0067 foxhound-passes-hot | copy helpers woken at each submission's start (`VICTORY_PASSES_HOT=1` in the rdna presets, as foxhound's launcher; longest frame 525 -> 145 ms in their walk) |

Not taken: `VICTORY_TEXSPK_PASS_MS` (a frame's texture passes within 8 ms:
+20% fps in foxhound, but new textures show later; VIctory-RDNA gives texture
passes 250 ms and triples that while a backlog drains so surfaces are not
black, which is the problem being chased here), and the prelude pool (memory,
not time).

CI: the rdna bare and patched legs now run the runtime's GPU-free timing
tests (`Speed tests` in the job summary) so a patch that slows the CPU side
shows before a PC run.

## Tenth pass (2026-11-27 late)

rdna 0068 **foxhound-lds-first-init**: a compute program whose LDS set-up is
done by the group's first thread alone skipped it when that thread had left,
and on a PC the group then read leftovers: 71 of 124 such tiles of the water's
tiled light wrote nothing (dark slabs on water along the horizon and beside
rocks and hulls). The first thread now always does it
(`VICTORY_LDS_FIRST_INIT=0`: as the console). Not wave-size specific.

From the evening's candidates run (41 applied cleanly; taken where they help
this PC):

| Patch | What it does here |
|---|---|
| 0069 marvisak-pr3383 | XMA audio: voices boxed, inactive slots skipped in the pump, per-frame scratch reused (less audio CPU time beside the frame on 6 cores) |
| 0070 marvisak-pr2795 | XMA2 inverse MDCT 24-29% faster |
| 0071 marvisak-pr2663 | XMA: 10-bit VLC lookup table, 64-bit bit peeks, quant-factor table |
| 0072 marvisak-pr3629 | XMA: paired overlap samples walked directly |
| 0073 dexnom-pr96 | tests for XMA interleaving and empty packet chains (the fix itself is in VIctory-RDNA already) |
| 0074 marvisak-pr1437 | packed D16 image loads keep the unwritten high half |
| 0075 dexnom-pr140 | v_writelane_b32 takes its lane from S1[5:0] in wave64 (the RX 7600 runs those programs as wave64) |
| 0076 fxceless-pr1006 | the shader code table starts after the instructions (a device fault on RTX 5090, port of Marvisak #2143) |

Not taken: foxhound's `VICTORY_LDS_LOOP_ATOMICS` (cloud tiles' sort): built
on an LDS ordering pass VIctory-RDNA does not have; Marvisak #3631 (did not
apply after the other XMA changes); diagnostics, Proton/Linux, docs and
test-only PRs.

A backup bundle of VIctory-RDNA at c0d38c3 with a `kalaga-prs` branch (all
patches applied) was handed to the user, as Belobug's was.

## Eleventh pass: measured CPU work per frame (2026-11-27 night)

Kalaga's `bench` branch runs VIctory-RDNA's GPU-free frame benchmark
(`refresh_tests::frame_of_refreshes`: a recorded frame's 30 submissions of
buffer refreshes, 4,400 copies, a 174 MB heap with landed pieces) on the
patched tree with phase timers and the runtime's diagnostics counters, on
GitHub's Windows runner (4 threads; numbers are noisy run to run, so every
comparison is within one run).

- **`VICTORY_ASK_SPREAD=1` is slower**, and is now left out of the rdna
  presets (VIctory-RDNA's preset turns it on; its history says "not yet
  measured"). Several threads asking the kernel's write watch at once wait on
  each other inside the kernel: refreshes 35 ms a frame with it, 27-29
  without; kernel time in askings 71 ms (all threads) against 7.
- **rdna 0077 `VICTORY_ASK_GAP_KB`** (Kalaga's): how far apart a
  submission's ranges may be and still be one asking (8 MiB by default, as
  before). 1 MiB walked 1.0 GB a frame instead of 2.6 GB and took the
  refreshes from 18.5-21.0 to 15.6 ms (and 30-34 to 26-28.6 on a slower
  runner); 256 KiB was no better; 16 MiB was worse. Where each reset call
  costs more (more cores), a wider gap may win, so the default stays and the
  test session gets `rx7600-rdna-askgap` (1 MiB) to measure on the PC.
- `VICTORY_ASK_NORESET=1` was slower here too (not used).
- What is left in a refresh: `copy_stale` ~14 ms (all threads; ~124 MB a
  frame copied, mostly pieces the card wrote landing back through another
  copy of the same memory), `watch::writes` 7-8 ms. Cutting those means
  changing the journal's design; left for game-side profiles.

## Twelfth pass: lighting without rays (2026-11-27 night)

GTA VI ray traces its indirect light (probes, bounce, reflections). The real
thing (`VICTORY_BVH_BUILDER=1`) costs ~40 ms of a 7900 XTX's time a frame
and runs at 3-5 fps on the tracker's cards; on an RX 7600 it is out of reach.
Without it, everything the sun does not reach is black, and VIctory-RDNA's
stand-in (`VICTORY_AMBIENT=0.8`, on in the presets) estimates that light from
the frame. From trustno1-coder/VIctory-NVIDIA (readmet3xt-lab and Ahyildiz),
hand-merged with VIctory-RDNA's band and settling:

| Patch | What it does |
|---|---|
| rdna 0078 nvidia-826ba150 | the bluer kind of violet garbage the probes leave is dropped (a purple-blue glow on bright surfaces); the magenta kind was already |
| rdna 0079 nvidia-8cf0a752 | `VICTORY_AMBIENT_ONCE=1` (off): the stand-in's own light no longer comes back to it, one bounce of the title's light instead of settling 1.3-1.75x brighter (overexposed rooms). The pass's constants grew from 16 to 20 to hold it beside VIctory-RDNA's |
| rdna 0080 nvidia-2db59d48 | `VICTORY_AMBIENT_SPECULAR=<share>[,<sky>]`: reflections whose rays found nothing took the sky's light, 100-1000x the room and blue (eyes glowing blue-white, blue blotches on floors); now the light estimate along the reflected direction. Screen-space reflections still write over it. Also hooked on VIctory-RDNA's indirect dispatch path, where nothing is held back |
| rdna 0081 nvidia-9f6fb779 | only opaque surfaces (the alpha layer's depth is what lies behind glass and water: dark patches around boats); `VICTORY_AMBIENT_SPECULAR_ALPHA=1` puts it back |

The rdna presets set `VICTORY_AMBIENT_SPECULAR=1` (as foxhound's launcher);
the `+safe` crash retry sets it to 0.

## Thirteenth pass: RAM (2026-11-28 early)

rdna 0082 **foxhound-prelude-pool**: every host list kept its own "prelude"
(an allocator and a small list for the state changes before it) for as long
as the list lived: 1,140 alive in foxhound's 25-minute run, about 2.9 MB of
the PC's memory each in the driver (some 3.3 GB). They are now taken from a
pool while a submission runs and given back at the list's reset; about 190
stay alive. `VICTORY_PRELUDE_POOL=0` turns it off, which the `+safe` retry
does. Hand-ported: VIctory-RDNA takes a prelude in two places.

Looked at and not done: detiling textures on the card instead of the CPU.
Timed here with victory-formats' own `Layout::detile` (no game needed):
for real-sized textures it runs at 1.2-1.6x a plain memory copy (2048x2048
BC7 64KB_S: 0.50 ms against 0.40 ms), so moving it to the GPU saves little
while the CPU still copies the bytes into an upload buffer. What would pay
is the card reading the title's texture memory in place (no CPU copy, no
staging RAM), which needs the game running to build and check.

## Fourteenth pass: black textures on 8 GB cards (2026-11-28)

From readmet3xt-lab/foxhound 0.2.0-pre.5 (diff 3d52ac8a..7c535276):

- **rdna 0083, textures in PC memory.** When the card has no room for a host
  copy of a texture the title fills, the copy is now made in system memory
  (custom heap, L0) instead of being refused. Before this change those textures
  stayed black. The copy is made only while the PC's shared memory is under
  three quarters of its budget. Copies in PC memory are never pooled, so the
  aliasing barrier checks `in_card_heap`. Set `VICTORY_TEXTURES_IN_PC=0` (the
  `safe` presets do this) to go back to waiting for room.
- **Presets:** the Series S presets on 8 GB cards set
  `VICTORY_CARD_ROOM_FOR_TARGETS_MB=1536`. The default was 3072, and
  foxhound measured about 1.7 GB of that going unused while textures had no
  host copy.
- Not taken: foxhound's `texture.rs` pool condition. RDNA has no such upload
  path; its only aliasing barrier is in `host.rs`, and that one is now guarded.

## Fifteenth pass: VIctory-RDNA speed commits and three PRs (2026-11-28)

- **rdna 0084, up 0acbf5d4.** Only the GPU parts: descriptor/host, draw, host,
  spans and watch. Not taken:
  - the BCPack table removal and the `VICTORY_BCPACK_TABLES` requirement (the
    pin keeps its embedded tables);
  - upstream's controller configuration (the series already has DualSense and
    mouse input);
  - the launcher and rename churn.
  The 0082 pooled preludes stay. Upstream's `twins_writing` reset is merged
  alongside them.
- **rdna 0085, up bdb2875f.** Raises the in-flight list cap, moves deferred
  release off the relay thread, and adds refresh ranges. One series test was
  updated for the new `card_done` and `landed` signatures.
- **rdna 0086, up 4e3a4d2a.** Batches snapshot copies, adds 32-slot keep locks
  and caches unchanged SRV bindings. Upstream measured +55% FPS in scenes with
  about 9.4k draws.
- **rdna 0087, fxceless#1506.** 64-bit integer compares done on their two
  dwords, a backport of Marvisak#1599 (RX 7900 XT report).
- **rdna 0088, fxceless#1449.** Grouped resource footprints are padded to each
  member's alignment.
- **rdna 0089, Marvisak#3653.** Normalized rectangle attributes are rebuilt in
  storage units. This covers DexNom#144 too.
- CI run 46170018967 (`speed` branch) passed all required legs. "rdna (latest)"
  is red as before because upstream now needs external BCPack tables.

## Sixteenth pass: card commands, bake noise, present pacing (2026-11-28)

- **rdna 0090, from foxhound pre.5: card-step reads joined.** Reads of one
  host copy that lie within 4 KiB of each other now go to the card as a single
  copy. foxhound measured the copies per frame dropping from about 6,300 to
  1,781, with the card 92% busy. The presets use `VICTORY_CARD_STEPS=2`, so
  this applies to them. `VICTORY_CARD_STEPS_JOIN=0` turns it off.
- **rdna 0091, from foxhound pre.5 #17 (originally edsuuu/VI-BR-PORT c354528):
  bake draws translated at the call.** With `VICTORY_THIN=1` (on in the
  presets), a later list could take a texture slot before the decoration bake
  sampled it. The bake then picked up an unfinished upload, which showed as
  coloured noise baked into clothes. `VICTORY_THIN_BAKE=0` (set in the `safe`
  presets) goes back to the old behaviour. RDNA's translation profiling is
  kept.
- **rdna 0092, from VIctory-NVIDIA 8fc22547: tearing presents.** Frames are
  shown as soon as they are presented instead of at the next refresh. At a
  30 fps target on a 60 Hz screen, a frame just over 33 ms used to be shown at
  50 ms. FreeSync screens don't tear. If such a present is refused, the rest of
  the run presents at the next refresh. `VICTORY_TEARING=0` (set in the `safe`
  presets) turns it off.
- Looked at and not taken:
  - foxhound/NVIDIA `VICTORY_FAULT_UNLOCKED`: RDNA's renderer port #6
    (`VICTORY_PORT_GUARD=1`, on in the presets) already removes that lock wait,
    and the two designs conflict.
  - Marvisak#2054: RDNA's merge is already branchless.
  - fxceless `VICTORY_DYNAMIC_WAIT`: RDNA never settles under the lock there.
  - foxhound's wave32 underwater fix: AMD runs those shaders at wave64.
- CI run 46174786771 (`perf2`) passed all required legs.

## Seventeenth pass: first start, frame generation, measured tuning (2026-11-28)

- **rdna 0093, from foxhound pre.5 #19: picture held on first start.** On a
  cold start, while 64 or more pipelines are being built (for at most 120 s),
  presents are skipped and the loading screen stays up. Before, the first scene
  showed a black picture at 3–5 fps. The `safe` presets set
  `VICTORY_FIRST_HOLD=0`.
- **FSR 3 frame generation (VIctory-NVIDIA): not ported.** Upstream's df2daafe
  makes it require DLSS upscaling on both consoles. On Series S, with the
  title's own FidelityFX upscaler running alongside it, the title stopped on a
  check seconds into the start (their issues #272, #308, #331). The RX 7600 has
  no DLSS. For frame generation on AMD, use AFMF 2 in the driver; see
  `docs/amd-settings.md`. The presets already run full screen for it.
- **`kalaga tune` / `Tune-Kalaga.bat`.** Runs the picked preset as it is, then
  once with each speed switch off, then as it is again. A switch is turned off
  in `[launch.extra_env]` (with `--apply`) only if:
  - turning it off is at least 4% faster, plus the drift between the preset's
    two runs, and
  - the 1% lows are no more than 5% worse.

  Picture switches are measured only when named with `--switches`, and only
  reported.
- CI run 46176423291 (`tune`) passed all required legs.

## Audit (2026-11-28)

Fixed:
- **rdna 0094, cursor during mouse look.** The keyboard-and-mouse port kept
  `cursor_locked()` but left out the window-procedure hook that reads it, so
  the Windows arrow stayed in the middle of the screen while you looked around
  with the mouse. The hook is now ported from Belobug's `lifecycle.rs`.
- **Builds target this PC's CPU.** `[runtime] target_cpu = 'native'` is the
  default, which builds with `-C target-cpu=native` (AVX2, BMI2 and FMA on a
  Ryzen 5000) instead of the x86-64 baseline. The runtime's CPU time goes
  mostly to byte compares and copies, which benefit from these instructions.
  Set it to `''` for a build meant to run on another PC.
- **Runtime checkout line endings.** `kalaga home` now clones, or sets, the
  runtime checkout with `core.autocrlf=false`. That matches how CI tests the
  patches; Git for Windows' default would check every file out as CRLF.
- **Torrent manifest paths.** These were joined with a hard-coded `\`, which
  only works on Windows. They now use the platform's separator, which also
  fixes the two tests that failed off Windows.
- An unused import.

Checked and fine:
- Every `VICTORY_*` switch in every RDNA and Belobug preset is read, by its
  quoted name, somewhere in the patched runtime source.
- No preset switch works against another.
- The clippy warnings the series adds over the bare pin are lints and dead
  code, not bugs (except the cursor hook above).
- KNOWN-FAILING lists the same two tests for both the patched and bare legs.

Known trade-off, left as is: a texture made in PC memory while the card is
full (0083) stays there for the rest of the run. Sampling it is slower than
from card memory, but it no longer shows black. foxhound behaves the same.

## Eighteenth pass: closer to the console picture (2026-11-28)

- **rdna 0095: textures move back to the card.** Copies made in PC memory
  while the card was full now move back once it has room again. This runs once
  a second, moves up to 256 MB at a time, and needs a tenth of the budget free.
  The new copy goes through the next texture pass. Each slot keeps showing the
  old copy until the new one has uploaded, then switches to it through the
  same path used when a copy is replaced by one with more mip levels. The
  `safe` presets set `VICTORY_TEXTURES_BACK=0`.
- **rdna 0096: horizon-based occlusion for the stand-in indirect light.** It
  uses Jimenez 2016's slice integral, with 4 slices and 6 steps per side, plus
  a multi-bounce fit. It replaces the old shading, which only darkened
  creases. The RDNA presets set `VICTORY_AMBIENT_AO=0.8,1.5`; the `safe`
  presets set it to 0. A new test compiles every part of the stand-in's
  shader with D3DCompile on the Windows runner, and it passed in run
  46180528027.
- **`rx7600-rdna-xlite`.** Series X textures and effects at 1080p × 0.67,
  which is about the pixel count of Series S. It is now part of the default
  session.
- **`docs/amd-settings.md`.** Added Radeon Image Sharpening 2, on for the
  `victory.exe` profile only.

## Nineteenth pass: playing on a 4K monitor (2026-11-28)

- **rdna 0097: mouse look locks by itself.** With `VICTORY_KBM_GTA=1`, mouse
  look locked only on F2 or the backtick key, so it looked as if the mouse did
  not lock. It now locks when the game window first has focus, and again on a
  left click inside the window after Esc, P or another window freed the
  mouse. That click is not passed on as a shot. `VICTORY_KBM_AUTOLOCK=0`
  keeps only the toggle keys. Verified in the log (`mouse look locked ...
  by_click=false` at start).
- **HUD twice its size on Series X: `rx7600-rdna-quality` now outputs 4K.**
  The title lays the Series X HUD out for its 4K output. With the output cut
  to 1080p (`VICTORY_OUTPUT=1920x1080`), the minimap and prompts covered a
  third and half of the screen. `VICTORY_DISPLAY_MODE` does not reach this:
  the title uses its own mode list (`resolution.rs`). It was added to the
  presets in 9aaa560 and is removed again. The normal-size prompt seen then
  was on the Series S profile. The quality preset is now Series X at its 4K
  output drawn at 2/3 (2573x1447) and brought up by the title's upscaler. The
  HUD is the right size, and the frame cost the same (6-8 fps against ~6; the
  CPU is the wall).
- **rdna 0098: no more disco specks (`VICTORY_AMBIENT_TINT`, default 1).**
  Violet, red and blue specks the title's probe resolve leaves got past both
  existing filters (magenta, bluer violet) and covered walls, hair and faces.
  Where the colour the title left is far from the stand-in estimate's colour,
  that light keeps its brightness and takes the estimate's colour. Together
  with `VICTORY_AMBIENT_SPECULAR=0`, the parole-office cutscene's faces went
  from speckled to clean.
- **rdna 0099: mouths move (`VICTORY_HALF_BITS`, default on).** The face
  network (`compute_graph_ops`, `ped_standard_head_cs`) keeps its tensors in
  `R16G16B16A16_UINT` / `R16_UINT` views in its descriptor tables. 16-bit
  typed accesses through table views went by way of floats and read 0 (or
  were flushed as denormals). The tree already handled views picked from the
  heap, but not tables. Ported from fxceless/victory-fork #927
  (tippythetaidum), translator part only: the GPU side that remakes float
  views as unsigned ones is not taken, because the title's views are already
  unsigned. A cache-key marker forces retranslation. victory-shader: 332
  passed, 5 ignored. In the boat cutscene the talking character's mouth opens
  and closes with his lines.
- **Seen, not fixed:** stretched faces and arms on some characters (one or two
  vertices of a skinned mesh in the wrong place). It is fork issue #1301,
  also on an RX 7600 XT, and still open there. Turning the renderer ports off
  does not help: the picture went dark and blocky, at 2 fps.
- **`rx7600-rdna-quality` ran out of memory** twice during loading on this
  32 GB PC with a fixed 10 GB page file (title null write at `+0x23cf683`,
  host memory-pressure warnings, 3.6–3.8 GB of commit left). Set the page file
  to system managed ([amd-settings.md](../docs/amd-settings.md)).

## Twentieth pass: a frame profiled, nothing taken (2026-11-29)

The target was 8.5 → 15 fps on the boat scene. The profile says the frame is
not CPU-bound, and the one cheap experiment made it slower; no runtime patch
was taken. Numbers and method: [docs/performance.md](../docs/performance.md).

- **What the frame is.** `rx7600-rdna-quality`, 8.4 fps (118.5 ms): 87–102 ms
  preparing, 48.6 ms copying back 15.8 MB, and the card idle for 5.5 ms of the
  frame (about 95 % busy). The frame line's "8.6 ms on the GPU" is the
  submit thread's wait for the card, not the card's work (`SUBMISSION_US[1]`).
  The card holds ~113 ms of work; the CPU side runs beside it.
- **Where the preparing goes.** Snapshots 49.0 ms of the 101.9: 240.6 MB of
  title-buffer copies re-captured every frame before the shaders run, because
  those copies are in PC memory (the 512 MiB card-buffer budget is full), so
  the compare cannot run on the card. `VICTORY_KEEP_SNAPSHOTS=1` would cut it
  and was not tried: it is off for a correctness reason, and the card is the
  wall, so the 40 ms would not show.
- **Where the card's time goes.** Diagnostics build with `VICTORY_GPU_TIMING`:
  191.4 ms of noted commands a frame, 127.6 of it in 4,725 indirect executions
  (~27 µs each), 39.0 in 1,343 dispatches, 14.8 in 84 alias copies (~176 µs
  each). Per command, not pixels. 4,598 indirects a frame sit between two
  all-UAV waits for every earlier shader write, plus 920–940 barrier groups
  from the title.
- **Tried and rejected: `VICTORY_PORT_CONSTANTS_ORDER=0`.** Clamping records in
  batches instead of alone cut the card's work to ~87 ms (230 new batches +
  4,907 batch hits a frame) but measured **6.9 fps against 8.4**, because
  preparing stayed at 100 ms and the card then waited for the CPU 55–69 ms a
  frame. It also re-opens the pop-in upstream measured with order-free
  clamping (palms and trees missing for runs of frames, `POPIN.md`).
- **Not tried, and why.** Whole-page refreshes (Marvisak #3289) and appended
  snapshot capture (#3211) target bytes: here the copies are 17.1 MB and the
  snapshots 240 MB, but the frame is the card. The card's per-command cost is
  the next thing to attack: a wait naming only the clamped buffer instead of
  every shader write, fewer list boundaries (299 a frame), and windows for the
  4,725 small indirects with arguments that are finished being written.

## Twenty-first pass: the retail pack's shader coverage, offline (2026-11-29)

`victory translate "<dump>\shaders.rpf" --validate --list --jobs 10` over the
whole retail pack on this PC (RX 7600, `VICTORY_HOST_RDNA=1`, `dxil.dll` from
`D:\projectz-deps\dxc`), on `kalaga-prs` at `d929d81` in
`D:\VIctory-RDNA-shaders`: **25,623 of 26,084 programs translate and validate**
(98.23 %; 25,889 containers after 614 duplicates). Only two groups fail, and
they are the two the fork issue leaves open:

| Count | Stage | Reason | What it needs |
|---|---|---|---|
| 195 | Gs | `resources: an address in an SGPR that is no root parameter` | The merged ES+GS pair: fxceless #400 on its stack (#381, #373, #367, #309) plus JRamos1993's six-gap patch. This tree has no geometry emitter at all, and the ES half is another container, known only at pipeline creation |
| 71 | Ms | `validator: vertex plus primitive output size is greater than 32768` | fxceless #397: pack 16-bit outputs into 32-bit columns *and* declare the same packed layout in the pixel shader (a linked pair), with per-vertex barycentric reads |

The groups the fork issue lists as still open (a hardware SGPR input, a
descriptor read only as data, `v_permlanex16_b32`, `v_cvt_f32_f64`,
interpolation packing, out-of-bound coords, an opaque lane mask) are **closed
here**: no program of the pack stops on any of them, so #150/#112/#203/#25/#134
(or what covers them now) are already in `kalaga-prs`.

Measured on the way (details in [docs/shader-coverage.md](../docs/shader-coverage.md)):

- The 71 mesh programs are 128-vertex mesh shaders of 65-71 output scalars
  (33,280-36,352 bytes against 32,768). Declaring the values 16-bit does not
  help: with `dxc`/`dxv` a synthetic 65-scalar mesh shader fails the same way
  as `float` and as `min16float`. The emitted signature is the console's
  `OSG1` component for component and every row is written, so the emitter is
  not inflating anything.
- **The RX 7600 creates all 71 pipelines** (`--pipelines`: 71 created, 0
  refused) and the runtime does not validate before creating one, so those
  draws are not lost in game; the batch's validator is the only thing that
  refuses them.
- The mesh/pixel pairing cannot be recovered from the pack: the pixel shaders
  that share a program key declare a different semantic set (the `70522ddb`
  ones read `TEXCOORD 0-11, 15`, the mesh shader writes `0-13, 17, 19-21`), and
  2,543 pixel shaders in the pack (linear depth, shadow passes, fog volumes)
  declare inputs that are a subset of the mesh shader's outputs, so a subset
  test cannot name the partner. That is why #397 is a *linked* translation and
  why #400's own batch summary still reads `195 stopped at GS emit`.
- The executable's 15 embedded records all translate and validate already.

**No patch this pass.** Both groups need those unmerged upstream designs, and
neither raises the batch count without teaching `victory translate` to pair
containers the way the title's pipeline does, so there was nothing to take that
would move the number. The series stays 0001-0099. No game was run.


## Memory: the window copies, and the crash they feed (2026-11-28)

rdna 0100 (Kalaga's own, GPL-3.0 like the rest of the series) makes the series
0001-0100. **The windows of title memory outside buffers no longer take a whole
4 MiB cell each.** Both switches already existed (`VICTORY_WINDOW_TAILS`,
`VICTORY_WINDOW_KB`) and neither had a measured value; this makes them the
default, with `4096` and `0` as the way back.

Why: the quality preset was crashing with an access violation inside the title
while loading, at 3.6-3.8 GB of commit left (`docs/performance.md`, "The
out-of-memory crash"). At the boat the process peaked at **22.6 GB private**
against a commit limit of 32 GiB of RAM plus the page file (42.9 GB as the user
had it; Windows grew it to 63 GB by itself once). The game's own memory is about
11.6 GB of that; the runtime's largest live pieces were **4.1 GB of host copies
of title memory** and **4.3 GB of host textures** (2.9 GB of them render targets
that cannot be let go).

The window copies were shaped badly rather than pinned: 1,132 windows held
4,065 MB while only 2,354 MB of their pages had ever been copied, and 656 of
them (2,624 MB) were asks without a length that took a whole 4 MiB cell. A tail
starts such a window at the ask's 256 KiB step and still ends where its cell
ends; the finer grid rounds a sized window up to 256 KiB instead of 4 MiB. Every
ask stays covered by its window, and a window is a copy of title memory, so the
bytes are the same and the PC's memory for them is not.

Status: **builds and its tests pass, but it was never run on the card.**
`cargo test -p victory-gpu` 449 passed, `-p victory-hle` 174 passed; the
diagnostics build of the worktree is at `D:
dna-mem`. The three-load
before/after was not run: every slot that evening was taken by the other
agents' runs (`docs/agent-handoff.md`), and two game processes on this PC cannot
both be measured. So the default is on by design and arithmetic, not by
measurement. `scripts/run-mem.sh` with `logs/mem-config.toml` and
`logs/mem-config-mem.toml` runs the pair; what to compare is the memory line's
"windows outside buffers" (MB and count), the private peak and the commit
floor. `VICTORY_WINDOW_KB=4096` and `VICTORY_WINDOW_TAILS=0` put the old cells
back without rebuilding.

The rest of the account is not reclaimable without picture risk: a window a
descriptor slot or a list holds cannot be freed under it (2.8 GB of the 4.1),
and a render target's pixels only exist in its host copy (2.9 GB of the 4.3).
What is left is the page file: each GB added to it is a GB more of commit.

## The pad's prompts: no glyph page to redraw (2026-11-29)

rdna 0103 (Kalaga's own, GPL-3.0 like the rest of the series) makes the series
0001-0103 (0102 is the other agent's pass, committed an hour before this one).
It adds the diagnostics that answered where the button art comes from, and
the drawing and substitution a replacement needs. **It changes no
prompt in game**: the art it would redraw is not in a texture that can be
aimed at, and this section is the account of how that was established.

What was wanted: with `VICTORY_KBM_GTA=1` the pad's controls are keys and the
mouse (rdna 0018-0020, 0097), but every prompt still shows (A), (LT) and the
sticks, because the title is the console build and has no keyboard prompt set
of its own. The plan was to redraw the discs as key caps as the textures are
uploaded.

What 0103 has:

- `crates/victory-gpu/src/pcglyphs.rs`: the pad control to key table (from
  `GTA_BUTTONS`), key caps and mouse icons drawn in the title's own style (a
  white shape with the label punched out, as its discs are), the substitution
  (a texture's level 0 is decoded, the cells a table names redrawn, and only
  the 4x4 blocks those cells cover re-encoded, so every other block keeps the
  title's bytes), and its recognition by shape plus the digest of level 0.
- `VICTORY_TEX_DUMP=<dir>`: the level 0 bytes of every texture the title
  stages, once per content, named `tex-<w>x<h>-f<format>-m<mips>-<digest>.bin`,
  with `index.txt` giving each one's address as the 9th field;
  `VICTORY_TEX_DUMP_SIDE=<least>-<most>` picks the sides (0-1024 by default).
- `VICTORY_PC_GLYPHS=0` and `VICTORY_PC_GLYPH_TABLE=<file>`: off, and the
  cells to redraw (width, height, format, mips, digest, x, y, cell width, cell
  height, control), so a sheet found in a later run needs no rebuild.

The table, for the record (everything the prompts show):

| pad | key | pad | key |
|-----|-----|-----|-----|
| A | Shift (L/R), Enter | B | R, Backspace |
| X | Space, X | Y | F |
| LB | Tab | RB | Q |
| LT | Right mouse | RT | Left mouse |
| L3 | Ctrl (L/R) | R3 | C, Caps Lock, H, middle mouse |
| D-pad up | Up, M | D-pad down | Down, Z |
| D-pad left | Left, G | D-pad right | E, Right |
| View | V | Menu | Esc, P |
| left stick | WASD | right stick | mouse look |

**What the dumps say.** 3,891 textures were staged from the menus into Chapter
I (the dump stops at 256 MB); 3,779 decoded and were looked at, in contact
sheets and by filter: small white art, art that spans the whole page (a font
atlas), a round blob that fills its box and has a hole in it (the discs' own
shape), and the 1,158 64x64 BC7 map and emoji icons apart from the 53 64x64
BC3 HUD icons. None holds a white disc with a letter punched out. The 64x64
BC3 set is fuel, pills, O2, cars, locks, phones, chevrons and glow; the pages
are map icons, emoticons, shells, foliage, the Rockstar card. A "keyboard"
prompt set does not exist in the data either, and the title never asks for a
keyboard input kind that could select one (`gameinput.rs` logs the ask:
`kind=0x10` once at start, `0x40000` — the pad — otherwise).

**How the prompts are drawn.** `VICTORY_CAPTURE_FRAMES` also writes the frame's
draws to `frame-<n>-ops.txt`. The account picker's screen — `ACCOUNT PICKER
(Y) PLAYER (A)`, the smallest screen with two prompts — is ten indexed draws
and nothing else: one 60-index quad and nine batches of 1,719 to 4,596 indices,
each binding a constant buffer (`Cbv s0+0`). No entry in that frame's trace
names a texture with a size and a format; the one texture entry there is
`Srv s0+0: Descriptor`, a descriptor the title copied into the heap, whose
resource the trace does not name. The world HUD's text draws, for contrast, do
name theirs (`64x64 f77`, `256x64 f24`, 64-entry `1D` buffers), and none of
those is a disc.

So the discs and the letters inside them are either geometry the title builds
or a descriptor the trace cannot name, and in neither case is there a page to
put a key cap into. A replacement now needs a different lever: draw the caps
ourselves in screen space over the discs (they are a fixed size, white with a
hole, and the letter inside says which control) — a compute pass can find them
and a quad pass stamp the key, which is where the work goes next.

**Verified:** the diagnostics build (`--features diagnostics`) builds, and the
seven `pcglyphs` tests pass: the table names each control's key and every
label is in the panel font; a cap changes only the blocks its cells cover;
8-bit textures take caps too; blocks read back what was written; format block
rows; table lines parse. `cargo test -p victory-gpu --features diagnostics`
504 passed, 1 failed — `timeline::report::tests::real_waits_are_recorded_with_
who_ended_them`, which fails the same way on the bare base and is not ours.
**In game:** the game runs to Chapter I in the boat with 0103 in the build and
the account picker's legend was captured for before/after
(`logs/glyphs-menu/frame-240..600.png`, `logs/legend-crop.png`); nothing in the
picture changed, as expected — the switch draws nothing. **Not verified:** any
prompt showing a key, because this mechanism can no longer put one there; and
the frame rate, which is untouched because nothing is drawn (no measurement was
taken, and none is claimed).

## The pad's prompts: where they are drawn (2026-11-29)

rdna 0104 (Kalaga's own, GPL-3.0 like the rest of the series) makes the series
0001-0104 (0103 is the pass before it). 0103 ended on a lever: the art is
geometry, so a key cap has to be stamped over the disc in screen space, and a
new pass has to find the discs. This answers "where": a prompt's placement is
in the title's own UI constant buffer, and it reads as a position in NDC that
matches the picture to under a pixel. It stops one step short of drawing,
because the position is not the button.

`VICTORY_UI_DUMP=<dir>` writes, for each frame `VICTORY_CAPTURE_FRAMES` names,
every UI draw: its shaders, target and scissor, its index range and buffer, the
vertices those indices name, and the words of the constant buffers it reads
through its tables (40 frames a run; `VICTORY_UI_SHADERS=<hash,...>` narrows it
to those shaders, `VICTORY_UI_FROM=<n>` dumps every frame from n on instead).
The words are read at draw time out of title memory; no game data enters the
repository.

**The account picker's legend.** In the dump, nine indexed draws — a 60-index
quad and eight batches of 3,231 to 4,596 indices — all with the same shader pair (vertex
`d166c341988178de`, pixel `e370f602fa0db9b2`), to the 3840x2160 UI target with
a full scissor. They index one 16-bit index buffer into one vertex buffer,
stride 16 bytes: a colour `0xffffffff` and three 16-bit pairs whose values run
the whole -1..1 square. The glyph outlines are tessellated into it; no texture
and no page is behind any of it (0103's finding).

**Each draw binds one 1,536-byte constant buffer** through its table
(`Cbv s0+0`). Its 24 records of 16 dwords hold a 16-byte colour (four floats)
and a 32-byte placement, `[small, small, 0, x][0, small, 0, y]`, where x and y
are in NDC and the small words are ~1e-7 read as floats. Against
`frame-400.png`:

| the picture | in `frame-400.png` | in the buffer |
|---|---|---|
| the legend's line, y | -0.920 | -0.9204 to -0.9210 |
| the legend's letters, x | 0.6111 ... 0.9108 | 0.6111 ... 0.9108, within 0.001 |
| the two discs (the only two 27x27 white blobs in the band) | 0.8070, 0.9439 | 0.8072, 0.9440 |
| the letters inside them | the discs' x | 0.8069, 0.9440 |

So a prompt's disc, its letter, and the letters of the line around it each
have a placement with their own (x, y), and a cap would go at the disc's: 27 px
of a 1920-wide capture, i.e. 54 px of the title's 3840, a fixed size.

**What is not decoded: which button.** At one prompt's x sit three placements;
two carry the same 32-byte payload at both prompts (the disc's shape) and the
third differs (the letter's): `34493e3b 27bbd668` for (Y), `3450a54c 278dc78b`
for (A). In the line's own text those packed words are stable per letter within
one buffer (`P` at 0.7132 and at 0.8482, `E` at 0.7608 and 0.8977, `R` at
0.7739 and 0.9108 are bit-identical), so they do name a glyph at a size. But
the letter inside a disc is drawn smaller than the line's text, and its payload
matches no text letter, so a table cannot name the button from one screen: it
would have to be built from captures of every screen that shows prompts (the
pause menu, the HUD's prompts), or those packed words decoded, which needs the
shader's own reading of them (they are not positions, and the vertex format and
the constant buffer's layout do not agree on what they are).

**Verified:** the worktree builds (`cargo build --release -p victory-gpu`) and
its tests pass: `cargo +1.98.1-x86_64-pc-windows-gnu test -p victory-gpu
--target x86_64-pc-windows-gnu --lib` 456 passed, 38 ignored. (One run of
that suite failed `watch::tests::freed_memory_leaves_no_notes`; the same
binary then passed it alone three times and passed all 456 on the next full
run, so that test is order-dependent, not this patch.) In game: a
diagnostics build ran the account picker with `VICTORY_UI_DUMP` for 480 s and
wrote 28 dumps (`logs/keycaps-run1/ui/ui-*.txt`, with the frame's picture
beside them, e.g. `frame-400.png` from `VICTORY_CAPTURE_FRAMES=400`); the table
above is read from `ui-400.txt` and `frame-400.png`. **Not verified:** any
prompt showing a key, because nothing is drawn; and the frame rate, which is
untouched because nothing is drawn (no measurement was taken, and none is
claimed). The hook is compiled only into the diagnostics build
(`#[cfg(feature = "diagnostics")]`), so the build players run carries no
code from it and no switch. No preset changed.

## The pad's prompts: the PC's own key caps (2026-11-29)

rdna 0128 (Kalaga's own) is the step 0104 left open: every prompt shows the
keyboard's and the mouse's key, drawn by the title's own pipeline, as the title
would have drawn it.

**Which button, resolved.** 0104 could not name a letter from the constant
buffer's payload: the letter inside a disc is drawn smaller than the line's
text and its payload matches no text letter. The *outline* does match: the same
button's letter is the same mesh at every size, so its local box and its vertex
count are a stable name (`keycaps::fingerprint`, FNV-1a over the count and the
box at 0.25 of a unit), and a button drawn as more than one ribbon is one name
again (`keycaps::outline_hash`, FNV-1a over the sorted pieces). A table names
them: `VICTORY_GLYPHS=<file>` adds to it without a rebuild (`<hash> = <PAD>` a
line, the hash as `VICTORY_KEYCAPS_LOG=1` prints it), and
`logs/keycaps-glyphs.py` turns a UI dump into a sheet of every prompt's outline
for naming them.

**The cap replaces the disc.** A prompt draw is decoded at draw time
(`crates/victory-gpu/src/keycaps.rs`): its indices are grouped into runs of one
record slot; the disc is the round batch (a circle in pixels — its NDC width
over `9/16` is its height) with the button's letter inside it; the cap takes the
disc's own rectangle and the disc's record (its colour, its `add`/`mult`, the
vertex `COLOR1.w` that fades it). The draw is then issued as the title's own
kept index ranges plus one `DrawInstanced` of the cap, with the same pipeline:
no new pipeline state, no shader, nothing in the title's memory written.

**The cap's shape.** A rounded rectangle whose height is the disc's and whose
width is the key's label (a word grows it sideways) or the disc's for the
mouse. The label is our own condensed stroke font in `keycaps.rs` (no game art);
the mouse draws its own body with the left, the right or the middle button
filled, an arrow for the wheel, or the motion mark for the look. A cap wider
than its disc moves the text after it right, on its line, by re-uploading that
draw's vertices with the glyphs shifted — the title's memory is never written.

**One table for both sides.** `victory-gpu::keymap` is read by the input layer
that feeds the title (`victory-hle`'s GameInput stand-in) and by the prompts, so
a rebind changes both; `VICTORY_KEYMAP=<file>` rebinds it. The prompts follow
the last device used: the PC's keys while the keyboard or mouse is in use, the
pad's own buttons when a pad is (`VICTORY_PC_KEYCAPS=0` pins the pad's,
`VICTORY_SAW_PAD` in a diagnostics run is a pad for a stretch of a run).

**Verified:** run 4 (4K output, 68 captures) shows the caps on the account
picker (`ACCOUNT PICKER [F] PLAYER [ENTER]`), on the pause menu's bar (`PHOTO
STUDIO [X] SELECT [ENTER] BACK [B]` — the X and B discs were still the title's
until their outlines were named in the next run) and on the `CHANGE CONTROL
SCHEME?` dialog (`YES [ENTER] NO [B]`). The first capture caught what the unit
tests could not: a wide cap centred on its disc grew back over the word before
it (`ENTER` over `PLAYER`'s `R`), because the legend's words are draws of their
own and nothing on the cap's line was measured; the cap now starts at its
disc's left edge and grows right only, into its own draw's next glyph or the
screen's edge, and its label shrinks to the width it gets (**patch 0130**, 13
keycaps tests). Not yet verified: the fps A/B (runs 5 and 6, same build and
tour, queued), the settings page's own prompts (frames 3585-4008; the capture
list now reaches 5300) and the 1080p output (run 7).

## Twenty-second pass: CPU time, a frame's refreshes phase by phase (2026-11-29)

The target was the submit thread's CPU time, offline: Kalaga's bench branch
replays a recorded frame's GPU-free work in VIctory-RDNA itself,
`refresh_tests::frame_of_refreshes` (30 submissions of buffer refreshes, 4,400
copies, the 174 MB heap declared whole once a submission). Worktree
`D:\VIctory-RDNA-cpu`, branch `cpu-speed` off `kalaga-prs`, GNU toolchain,
`--release`, the game never launched. Patch: **rdna 0102**.

- **The benchmark now says what it costs, and where.** The patch's first half is
  instrumentation only (counters behind `cfg!(test)`; no runtime code): a frame
  prints the bytes it copies, its 1,813 `copy_stale` calls and the 90,374 pages
  they walk, a submission's phases, and inside the refreshing the asking and
  `copy_stale`'s own parts. A frame: **118 MiB copied, 26–31 ms of refreshes**,
  the asking 8–9.5 ms of that and the copies 16–20 ms of all threads.
- **What the 118 MiB is, and why the asking is dear.** The heap is a section
  *view* guarded in 64 KiB blocks, and the journal notes writes per block. Each
  of a submission's 55 landed pieces (4 KiB) costs its whole 64 KiB block's
  copy. Worse, every refresh pushed the whole history of each guarded block
  again — 2,664 notes a refresh for the heap alone, 1,813 refreshes a frame.
- **rdna 0102: `VICTORY_NOTE_FLOOR` (on; `=0` off).** A copy that took a whole
  range at asking R holds every page noted at or before R, so the journal needs
  only the pages written *after* R: `watch::writes_above` with a floor from
  `copied.ranged(from, to)` in `Shadow::update_free`. Pages at or below the
  floor cannot be stale for that copy, so the bytes copied are the same.

| a frame of 30 submissions | floor off | floor on |
| --- | --- | --- |
| the frame's refreshes (ms) | 30.41 | **29.36** |
| the asking inside them, all threads (ms) | 9.12 | **8.11** |
| bytes copied a frame (MiB) | 118.5 | 118.5 |
| the copies, all threads (ms) | 20.25 | 20.45 |
| notes pushed for the heap a refresh | 2,664 | **55** |

Five runs of each, alternated in one session, medians. This PC has other agents'
work running, so the absolute numbers drift ±10 % between sessions; the same
change measured **27.37 → 25.71 ms** of refreshes and the asking **7.43 → 6.20**
in a quieter session (5 pairs), and **33.05 → 31.90 / 9.62 → 8.47** in the
busiest one (3 pairs, the committed code). The notes pushed for the heap fall
from 2,664 to 55 a refresh — about 78,000 fewer a frame — and that is not noise.

- **Not taken.** (1) Walking only the pages written *and* noted in `copy_stale`:
  measured neutral (the journal returns the history either way) and dropped. (2)
  `VICTORY_ASK_GAP_KB=1024` halves the asking here (8–9.5 → 3.2–4.6 ms) but is
  already `rx7600-rdna-askgap` and set by `rx7600-rdna-quality`. (3) The ~105
  MiB of 64 KiB blocks re-copied for the heap's 4 KiB landed pieces needs
  per-piece write attribution the guards do not give; a wrong guess there is a
  stale buffer, so it waits for a session that can run the game and look.

**Status: builds and its tests pass, never run on the card.** `cargo test -p
victory-gpu` 449 passed, `-p victory-shader` 332 passed. The patch changes only
what the journal is asked for, and the benchmark's own accounting shows the
copies are the same bytes; in-game fps still needs a measured run, since the
game was not launched.


## The clamp's barriers, priced, and not taken (2026-11-29)

The profile's list had it that a wait naming only the clamped buffers should be
cheaper than the all-UAV wait the clamp records on both sides of its dispatch.
Built (`VICTORY_NARROW_BARRIERS=1`, worktree `D:\rdna-narrow`, commit `921af34`:
one UAV barrier per buffer the clamp reads — arguments, count, budget — and the
second wait kept global for the budget's atomics and the scratch) and measured
on the same diag build, same config, same save, 640 s runs, median of the last
25 frame lines with 1,000+ draws:

| | switch off | switch on |
| --- | --- | --- |
| fps median | **7.00** (143 ms) | **6.40** (156 ms) |
| preparing | 85.0 ms | 94.2 ms |
| copying back | 50.6 ms / 15.9 MB | 53.0 ms / 16.0 MB |
| draws | 3,903 | 3,950 |
| card busy | ~93 % (10.9 ms nothing queued) | ~95 % (8.3 ms) |

- **It lost 9 %.** The evening read 7.00 rather than the reference session's
  8.4 (other agents share the PC), so only the same-build A/B is read; the
  switch-off half repeated 20 minutes later at 6.50 fps is the drift.
- **Why.** Narrowing adds up to two barrier *entries* per clamp (~9,000 a frame)
  and the frame grew 13 ms: ~1.4 µs an entry. The card pays per entry, not per
  buffer named, and the second wait cannot go (the budget's atomics and the
  scratch both need it).
- **The upper bound is still unmeasured.** Both waits compiled out was built;
  every later slot had two `victory.exe` or a `cargo test` binary on the card,
  and the switch-on repeat lost its window after 37 s to another agent's
  launch. In a quiet session it is one run: the diagnostics build's
  `VICTORY_BARRIER_TEST=indirect`.
- **Leaves it at:** nothing taken, no preset changed. The lever is the 4,725
  executions themselves (~127.6 ms), i.e. merging records into windows once the
  culling passes have finished writing the arguments.

**Status: measured and rejected**, no patch. `cargo test -p victory-gpu` 449
passed on the candidate; the worktree keeps the commit.
## Twenty-third pass: geometry and mesh shaders, measured in the title (2026-11-29)

Offline the pack leaves two groups: 195 geometry programs (merged ES+GS
containers) and 71 mesh programs over D3D12's 32 KiB output limit. Before
porting #400 (the geometry stack), the question was whether either group is
asked for on screen. It was measured in the title rather than guessed:

- The pipeline book on this machine (`VICTORY_PIPELINE_BOOK=1`) holds
  **83,579 pipelines** created over the runs of 2026-11-24 to 11-28; their
  19,112 distinct shaders are 1,167 vertex, 8,526 pixel, 2,734 compute and
  6,685 mesh, and **no geometry shader at all** (nor hull, domain or
  amplification). Container for container, **0 of the 195 geometry containers**
  was ever created, while **50 of the 71 mesh containers** were (ped and skin
  transforms, fire and transmission-fire variants, decals, mirror reflections,
  the alpha prepass).
- A Chapter I diagnostics run prints each batch of frames' draws dropped
  without a host pipeline grouped by `stage hash`. Its only reasons are the
  ray-tracing structure builder (off by design) and one refused compute
  program; no geometry or mesh reason, and no translation failure, appears in
  any of the 48 logs of 2026-11-28. A second run at 23:19, on the geom
  worktree's own build with the book on, repeated it (88 world frame lines) and
  left the book's shader counts unchanged.

So #400 would change nothing on screen in these scenes and cannot raise the
batch count (its own summary still says `195 stopped at GS emit`), and the 71
mesh programs already draw here: this card creates all 71 pipelines, and only
the offline validator refuses the 32 KiB signature. Nothing was ported and no
translator code changed; the offline count stays **25,623 of 26,084 (98.23 %)**.

`docs/shader-coverage.md`, "Do they matter on screen?", has the tables, the
screenshots, and the format of the pipeline book for reproducing it.

## Item B, first half: the card's memory attributed, nothing taken (2026-11-29)

Backlog item B asked for the VRAM/PCIe account before any fix: the card's
budget and use from `IDXGIAdapter3::QueryVideoMemoryInfo`, what the GPU reads
from system-memory heaps each frame with bytes and users, then hot read-only
data into `DEFAULT` heaps and the process kept under budget.

**Measured** (clean run, `logs/victory-20261128-221513.log`, rdna 0100+0102 on,
Chapter I boat, 6.60 fps median of the last 25 frame lines with 1,000+ draws,
3,721 draws): the card's budget **6,432 MB**, in use **7,767 MB — 1,335 MB
over**; the PC's memory shared with the card 6,546 MB in use of 15,575. The
full table is in `docs/performance.md`, "The card's memory: 1.3 GB over budget".

- **The per-command data is where it should be.** Title-buffer card copies
  506 MB of a 512 MB cap (10 buffers, 38 MB, turned down when the cap filled);
  by-address (BVH) copies 0 of 3 in the PC's memory; the clamp's scratch
  device-local by construction; each list's indirect-work budget in card
  memory (`VICTORY_INDIRECT_CARD_BUDGET`, on, so its atomics do not cross the
  bus); textures in `DEFAULT` heaps.
- **What the card does read from the PC's memory is the 1,577 MB of windows
  outside buffers** — vertices, indices and constants fetched from the title's
  own allocator. `VICTORY_CARD_WINDOWS_MB` and `VICTORY_WINDOWS_BAR_MB` (the
  NVIDIA fork's, 578d459 and bd68f5e) put them on the card, and both want a
  fifth of the budget free; there is none, because the process is over it.
- **The overshoot's users:** blocks of texture memory 2,880 MB (1,556 MB of
  them hold no texel), render targets' host copies 2,952 MB, card buffer copies
  506 MB. The preset's `VICTORY_TEXTURE_BUDGET_MB=4608` never consults the WDDM
  budget (`resource::room` returns on the cap before it reads `used`), and the
  render targets are under no cap at all.

**What was added, with no behaviour change:**

- a `residency` line with the memory line (~5 s), attributing the card's use:
  budget, use, over/under, texture blocks, how much of them holds no texel and
  how many of those blocks are whole (the rest is fragmentation, which only a
  move of textures gives back), render targets' host copies, card buffer
  copies, windows on the card, BVH
  arenas, the rest, the PC's shared memory, and title buffer copies in the PC's
  memory (which shaders read over the bus) against all alive;
- `mapped_card_supported` asked at startup, so every run's log says whether
  `D3D12_HEAP_TYPE_GPU_UPLOAD` (a resizable BAR) exists on this PC at all.
  Before, `card memory the CPU maps` was only asked when
  `VICTORY_WINDOWS_BAR_MB` was already set, so no run on this PC said whether
  that path could work;
- `pool::texture_held`, `shadow::card_copy_bytes`, `shadow::window_card_bytes`
  for that line.

**Not taken:**

- **Compacting the texture pool.** The 1,556 MB of block memory with no texel
  in it is the largest picture-neutral way under budget, and it is not a small
  change: a moved texture needs its descriptor slots, placed addresses and
  pending lists rewritten. Doing it blind, without a quiet slot to measure,
  risks a stale texture (rule 7).
- **A texture budget that respects the WDDM budget.** It would refuse textures
  the preset wants (they wait, `VICTORY_TEXTURES_IN_PC=0`), which is a picture
  decision, and the preset's 4,608 MB was itself chosen for the picture.
- **`VICTORY_CARD_BUFFERS_MIN_KB=64`** (every small title buffer's copy on the
  card, arguments and counts included) and **`VICTORY_CARD_WINDOWS_MB`**: both
  are picture-neutral in principle and both need the room the card does not
  have today, so they follow the block slack, not precede it.

**Prepared for the next quiet slot** (configs are copies, git-ignored):
`logs/rdna-config.vram-base.toml`, `.vram-pooloff.toml`
(`VICTORY_TEXTURE_POOL=0`, gives the block slack back) and `.vram-windows.toml`
(that plus `VICTORY_CARD_WINDOWS_MB=1024`), for an A/B/A/B on this build.

**Status: builds; `cargo test -p victory-gpu --features diagnostics` 504 passed, 1 failed (`timeline::report::tests::real_waits_are_recorded_with_who_ended_them`, the bare base's known failure; one full run under load also lost `watch::tests::what_is_put_in_beside_the_guards_is_told_at_every_view`, which passes 3 of 3 alone); never run on the card.** Every slot this
evening went to the 0100+0102 A/B and then to two other agents' games (two
`victory.exe` from 23:07), so not one frame of this build was played and no
fps is claimed. The change adds a log line and changes no work.

## The programs, their waves, and the second queue: measured, nothing taken (2026-11-29)

The card holds ~113 ms of work in a 118.5 ms frame; the question was whether
the work itself can be made cheaper — the translated programs' own cost, and
the graphics/compute overlap the console gets. **No patch is exported**: the
one runtime change tried was measured slower, and the overlap's ceiling is
5 ms of the frame. The numbers are in `docs/performance.md`, "Cheaper GPU
work".

- **The programs, ranked.** A timing run's blocks name the program of every
  command, so summing the blocks that reached the world ranks them by the
  card's time: `8bbcbda` compute 4.08 ms a frame, `34fb51b8` 2.53,
  `5cf00dc3` 2.10, and a long tail of 10–200 µs commands issued tens or
  hundreds of times (one mesh/pixel pair is 125 commands at 11 µs each). The
  biggest program is 4 of 113 ms, so no single shader rewrite takes a large
  bite. `scripts/gpucost.py` prints the ranking from any timing log.
- **The translation is not the cost.** For the seven heaviest programs, the
  NaN/lane guards are 1–4 % of the vector operations (64 of 2,325 in
  `8bbcbda`) and the IR is 1.1–1.4 console instructions per instruction. The
  guards and the lane bookkeeping cannot be 30–50 % of anything.
- **Waves of 32: 7.70 → 6.20 fps, not taken.** 574 of the scene's 1,083
  compute programs have a thread group of exactly 32 in a console wave of 64,
  so `declared_wave` (`victory-shader/src/emit/lower.rs`, behind
  `VICTORY_WAVE_SMALL=1`) declared `WaveSize(32)` for them. A/B in one game
  slot, one binary, same preset and save: **7.70 fps / 129.7 ms** with the
  switch off against **6.20 fps / 162.1 ms** with it on (3,722 against 3,248
  draws; card 91 % against 90 % busy; no pipeline or shader failed in either
  run). The card already fills a group of 32's wave. The branch
  `D:\VIctory-RDNA-gpucost` keeps the switch; the series does not.
- **The second queue: analysed, not built.** The runtime records everything
  into one `D3D12_COMMAND_LIST_TYPE_DIRECT` list (`host.rs:1098`); the title's
  compute queue lives inside the submission as held waits (`queue.rs`), so
  every console "async" list runs in the graphics stream. With the card 95 %
  busy, overlap could return at most its 5.5 ms of idle a frame — a second
  queue needs dependency tracking across two streams and a deferred readback,
  which is a change of the submission model for ≤ 4.6 %. Not started.


## The 29 Nov upstream check: five small ports (rdna 0105-0109, 2026-11-29)

From the scheduled upstream report. Built on kalaga-prs in branch `upchk`
(worktree `D:\VIctory-RDNA-upchk`); crate tests pass (victory-shader 333,
victory-gpu 456, victory-hle 177); the whole series 0001-0122 applies in
order with these at 0105-0109. **Not run in game yet.**

- **0105, DexNom/VIctory#206.** Float inline constants (codes 240-248) in a
  64-bit operand are doubles, not f32 bits sign-extended: 64-bit compares and
  maths against 0.5, 1.0, 2.0, 4.0 (and the negatives, 1/2pi) were wrong.
  Shader cache key `kalaga-inline-f64-1`.
- **0106, TaynanGT/Vice-Tay#409.** XMem recycles freed physical page numbers
  before the title's 21-bit limit; allocation failed after ~124 GiB of total
  allocations in one long session.
- **0107, DexNom/VIctory#202.** Save migration publishes no snapshot when it
  can't read every blob; old saves are kept and the migration retried.
- **0108, after foxhound v0.8 (readmet3xt-lab/foxhound 4349ab5).**
  `VICTORY_ROOM_REAL=1`: no room for new textures while the card's memory in
  use is within 256 MB of its budget, also under a fixed
  `VICTORY_TEXTURE_BUDGET_MB` (which until now returned before the budget was
  looked at - the preset's 4608 cap is why the card ran 1.3 GB over, 0113).
  **Off by default here**; logged at the first such asking either way. For the
  VRAM chat to measure (blurrier textures are the risk).
- **0109.** Our own fix found by #206's test: `src64_dwords` (0087's dword
  compares) read codes 240-248 as f32 too.

Not taken: fxceless#1507 (same fix as DexNom#205, in branch up12); foxhound's
cutscene-stutter changes (`VICTORY_FAULT_ASK`, `VICTORY_PLANE_PIN`: this tree's
write-fault handler has no shared opening state and no plane upload path);
foxhound#23 / DexNom#182 XAsync race (conflicts in xasync.rs; rare); foxhound#36
(1,600 lines, CPU side, different tree); Marvisak#2549 (alias writes dropped
on remap; conflicts in watch.rs - worth a dedicated port).

## Backlog item A, up12: five sibling-tree ports, built, tested and measured (2026-11-29)

Five commits left unbuilt on branch `up12` (worktree `D:\VIctory-RDNA-up12`,
based on `kalaga-prs` `b9efb7a`) were built with the GNU toolchain
(`python -m kalaga build --diag`), tested, and exported as the next free
numbers:

| # | Port | What it changes | Switch |
|---|---|---|---|
| 0123 | trustno1-coder/VIctory-NVIDIA `532127a7` (after TaynanGT/Vice-Tay `3c83a339`; NVIDIA #71) | `s_min_i32`/`s_max_i32` set SCC to their comparison, not to whether the result is zero: a select or branch behind them could take the wrong side. Shader cache key bumped (`kalaga-sminmax-scc-1`) | always |
| 0124 | Marvisak/VIctory #3817 (lucaseddd; `engine.rs` and `site_patch.rs` from ToLIManl/VIctory-Hydra `85e7e07`, GPL-3.0) | byte-verified engine patches: `VICTORY_LOD_SCALE`, `VICTORY_SMALL_CULL`, `VICTORY_VEHICLE_LOD_BIAS`, `VICTORY_LOW_SHADOWS`, `VICTORY_LOW_VOLUMETRIC`; every site compared byte for byte first, all off unless set | all opt-in |
| 0125 | DexNom/VIctory #205 | `v_mad_u64_u32`'s carry computed on the dwords: as one i64 compare, AMD's DXIL compiler answers the carry wrong where the addend shares a register with the second factor (124 of 324 cases on an RX 7900 XT; WARP is right) | always |
| 0126 | Marvisak/VIctory #3805, hand port | 16-bit integer stage IO keeps its bits: VS/MS exports and PS flat inputs are widened/masked as integers instead of going through `legacyF16ToF32` and back, which changes half patterns that are NaNs or denormals; float16 attributes unchanged. The tree's flat-input path is laid out differently, so this is a hand port (the synthetic test file is not in this tree) | always |
| 0127 | Marvisak/VIctory #3715 | Sampler LOD bounds follow RDNA2: a static sampler with an inverted range keeps `MIN_LOD`, and a runtime sampler with no mip filter reads LOD 0 (the console ignores its LOD fields there). The two hardware tests need helpers this tree lacks; the unit tests are in | always |

**Build and tests.** `cargo +1.98.1-x86_64-pc-windows-gnu test --no-fail-fast
-p victory-shader -p victory-loader -p victory-gpu --target
x86_64-pc-windows-gnu`: victory-gpu **456 passed**, 38 ignored; victory-shader
**335 passed**, 5 ignored; victory-loader **59 passed**; its `title_dlls`
integration **1 passed**. The `load_probe` integration test fails with
"building hle-probe failed": the fixture's `build.rs` hands the linker MSVC-only
`/DELAYLOAD:` and `delayimp`, which GNU `ld` cannot use. It fails the same way
on `kalaga-prs` (`b9efb7a`, separate worktree), so it is pre-existing and
unrelated to these ports. The five patches re-apply to `b9efb7a` with `git am`
and reproduce the `up12` tree byte for byte.

**Measured** (Chapter I, the boat; diagnostics builds; one game at a time
through the game-slot queue; median of the last 25 frame lines with 1,000+
draws; config snapshots `logs/up12-run-*.toml`, runner `logs/measure-up12e.sh`):

| Run (13:00-14:07) | Build | `VICTORY_SMALL_CULL` | fps | ms/frame | draws/frame |
|---|---|---|---|---|---|
| base1 | `kalaga-prs` diag | off | 7.70 | 129 | 3,881 |
| off1 | up12 diag | off | 6.90 | 145 | 3,896 |
| on1 | up12 diag | 2.0 | 5.60 | 179 | 3,820 |
| off2 | up12 diag | off | 8.50 | 117 | 3,817 |
| on2 | up12 diag | 2.0 | 8.30 | 120 | 3,881 |

- **The set against `kalaga-prs`: no drop is visible, and nothing smaller can
  be claimed.** The two same-build cull-off runs bracket the base run (6.90 and
  8.50 against 7.70; mean 7.70 against 7.70). The machine's own spread over
  these 11-minute runs of one build and scene is ±20 % (5.60-8.50; the same
  pair read 6.50 against 5.90 at 11:00, and the up12 no-switch run at 09:56
  read 8.30), from other agents' builds and the card's clocks, so a one-pair
  test cannot resolve anything under ~15 %.
- **The small-object cull bought nothing here.** `VICTORY_SMALL_CULL=2.0`
  patched the title (`engine small-object cull threshold override (2.00) at
  title+0x2243651: Done`) and did not move draws or fps: 3,820 and 3,881 draws
  with it against 3,817 and 3,896 without; 5.60/8.30 fps with it against
  6.90/8.50 without. No visible object disappeared in the 300 s and 450 s
  screenshots (characters' faces and clothes, the water's sparkle, the bridge
  and its crane, the shore's trees and posts). **It is not in
  `rx7600-rdna-quality`**: a cull's only cost is distant small objects, and it
  bought no frames in the one scene it was measured in. The switch stays in
  0124 for a scene with many small objects.
- **Picture:** base and up12 screenshots at the same second of the boat look
  the same — the four always-on fixes are correctness ones (SCC after
  `s_min`/`s_max`, the `v_mad_u64_u32` carry, 16-bit flat IO bits, sampler LOD
  bounds) with no visible change here. One `off1` frame (13:17) showed a
  magenta patch where the bridge's crane stands; the same run's 450 s frame and
  every other up12 and base frame show it clean, so it is not attributable to
  these ports and did not repeat.
- One `on1` run (13:22) was voided: another agent's game started during it (two
  `victory.exe`); its retry (13:34) is the 5.60 above.

**Status: all five exported as 0123-0127, nothing dropped; the cull switch is
available but not enabled in a preset.**

## The indirect executions, merged: the windows are the win, one call a run is not (2026-11-29)

`docs/performance.md` ("The 4,725 indirect executions") takes a frame at the
boat apart: 4,225-4,320 executions, each one record, each clamped alone right
before it runs (renderer port 1 with `VICTORY_PORT_CONSTANTS_ORDER=1`), 120-157
ms of a 6.4-8.3 fps frame. `VICTORY_INDIRECT_MERGE` has three settings: unset as
before, `=2` clamps a run of records once when the draw that reads it is
recorded (every other recorded command still ends the run, so the order the
ordered port needs is unchanged), `=1` also executes the run in one
`ExecuteIndirect`.

Boat, Chapter I, one switch-only diag build, one game at a time through the
game-slot queue; median of the last 25 frame lines with 1,000+ draws:

| run | switch | fps | ms | draws | executions | clamps: window / standalone |
|---|---|---|---|---|---|---|
| base1a | 0 | 6.40 | 157.4 | 3,234 | 3,693 | 0 / 3,733 |
| base1b | 0 | 8.30 | 119.8 | 3,833 | 3,916 | 0 / 4,178 |
| base1c | 0 | 6.60 | 152.1 | 3,850 | 3,838 | 0 / 4,243 |
| w2a | 2 | 7.40 | 135.7 | 3,875 | 4,264 | 1,248 / 3,015 |
| w2b | 2 | 9.20 | 108.2 | 3,751 | 4,125 | 1,215 / 3,057 |
| w2c | 2 | 9.30 | 108.0 | 3,942 | 4,110 | 1,228 / 3,029 |
| m1a | 1 | 9.00 | 111.3 | 3,850 | 4,301 | 1,250 / 3,066 |

- **The windows pay +11-12 % at matching draw counts** (base1c 6.60 / 152 at
  3,850 against w2a 7.40 / 136 at 3,875; base1b 8.30 / 120 at 3,833 against
  w2b 9.20 / 108 and w2c 9.30 / 108). Card busy 93-94 % -> 88-89 %, and the CPU
  reports more idle while the frame is shorter, so the time left the card's
  command stream: ~1,200 of ~4,250 records a frame are windowed, taking ~1,200
  clamp dispatches and ~4,800 barrier entries (and their waits) out. The
  medians (6.60 against 9.20) are not a 39 % claim -- this machine's 11-minute
  runs of one build span 6.40-8.30 fps.
- **The one-call run is a negative**: `1561 executions for 1561 records (1.0 a
  call); runs by records: 1: 1,558`. The records are contiguous in the title's
  buffer, but the title records the next draw's pipeline, heaps, tables and
  vertex/index buffers between two executions, and each of those flushes the
  held run. `=1` therefore measures the same as `=2` and would only matter for a
  title that executes a run back to back; it stays behind the switch.
- **Picture:** 300 s and 450 s frames of the w2 and m1 runs (`logs/indirect-
  {w2a,m1a}-shot{1,2}.png`) show both characters, the bridge and its cranes, the
  shore's trees, the sailboat's mast and the water's sparkle, nothing missing or
  doubled. The base runs of this campaign took no pictures (the runner counted
  the launcher's seven processes, so its "one game" condition never held); the
  up12 campaign's base run is the reference: its 300 s and 450 s pictures (`logs/shot-base1-{1,2}.png`, 13:05 and 13:09) show the same save and the same scene.
- **Tests:** 462 victory-gpu tests pass, including 5 new run/window arithmetic
  tests and a WARP test that runs every record of a merged call. The alias
  copies did not move: 84-86 a frame for 57 distinct views, 1,185-1,193 binds
  built without a copy.
- The campaign's own gate was wrong, so each config ran three times in a row
  rather than A/B/A/B; the repeats are the samples above (m1 has one run before
  the slot went back to the queue).

**Status: exported as `patches/rdna/0129`, `VICTORY_INDIRECT_MERGE=2` on in
`rx7600-rdna-quality`; `=1` kept, proven inert in this title.**

## The pipeline the driver's compiler never finished: joins through relays (rdna 0136, 2026-11-29)

No upstream PR covers this and none of the sibling trees has it: it came out of
reading this tree's own record. Of the **83,582 pipelines** the title's book
holds and the 191 run logs on this machine, exactly **one** pipeline the title
asks for never had a host pipeline — `0743af219ca9056114e8d5aa6f099523`, a
32x1x1 compute program (`39f0e9aeb156a61c`) dispatched once a frame in Chapter
I. On the RX 7600 the driver's compiler (amdxc64.dll) never finishes it: 900 s
with no result offline, an access violation under it in the title, and
`victory warm` killing it at 180 s.

The program's translated DXIL has a loop header with **222 predecessors and 17
phis of 222 operands**, 208 of those predecessors carrying an identical value
tuple (17 distinct tuples). That width is the trigger: a 1,056,140-byte DXIL
whose widest join has 37 predecessors compiles in 128 s. Turning the wave ops,
the LDS atomics, the structuriser or the loop limit off changes nothing.

`bitcode::opt::JOIN` gathers predecessors that carry the same values behind a
relay block (which needs no phi), cuts a set still wider than the limit into
chunks of the limit through relays of its own, and repeats until the join is at
or under it. Exact by construction — every value forwarded, every edge
redirected, nothing moved across a phi — and tested on the translator's own
interpreter, input by input, with every join checked at or under the limit.
`VICTORY_SPLIT_JOINS` picks the width (4 by default, `0` off, 2 to 64
otherwise; ORed into `VICTORY_SHADER_OPT`'s bits and part of the translation
cache key).

Driver compile of the same pipeline, measured on this card: **never** before,
168 s at 8, **88 s at 4**, 149 s at 2 (57 s at 4 with the gathering alone, but
then a join whose predecessors carry a value each cannot be narrowed). Offline it now validates (`dxv`) and
`victory translate … --pipelines` prints `pipeline created`; `victory warm
--these 51034` (its index in the book) makes it.

Two smaller fixes ride along, both of which this needed: `warm-bad.txt` is now
`{fingerprint} {key} …` like `warm-done.txt`, so the pipeline the compiler died
on is retried after a translator change instead of being skipped for good; and
the frame line counts the ray-tracing structure builder's drops apart from
those for want of a host pipeline — they are off by design, not missing.

**Status: rdna 0136, on by default (`VICTORY_SPLIT_JOINS=4`).** The evidence,
the enumeration and the per-reason drop counts are in `docs/shader-coverage.md`
("The pipeline the driver's compiler never finished").

## Texture memory: #2493's small levels, and the allocator's slivers (rdna 0135, 2026-11-29)

Two upstream PRs were named for this work. **trustno1-coder/VIctory-NVIDIA
#1658 (`VICTORY_SPARE_SCALE`, empty texture blocks capped by the DXGI budget)
is left to the VRAM residency chat** (its row in `docs/agent-handoff.md` names
it as a companion of #1944), so no spare-block cap is added here and the two
works do not overlap. **#2493 (`VICTORY_SMALL_WHEN_FULL`) is ported**, by hand:
the NVIDIA tree has diverged too far for its diff to apply (its `draw.rs` pass
and `host.rs` are thousands of lines apart), so the mechanism was rebuilt on
this tree's own admission path:

| #2493 | here |
|---|---|
| `resource::small_base` (first level whose levels take <= 256 KiB) | the same function, on this tree's `texture_layout`/`read_from`/`base_level` |
| `Hosted.small`, `make_small`, `grow_small`, `small_room`, `SMALL` list | the same, with this tree's `REPLACED`/`unstage`/`grown`/`reupload` path for a replaced copy |
| `draw.rs` `!first_upload` -> `make_small` | `draw.rs` `heap_textures`: the `!room` branch that used to hold the slot now tries `make_small` before refusing |
| `from_base(desc, base, levels)` | already here: `from_base(desc, copy.base, own_mips)` clamps to the levels the copy has |
| the growth call at the top of the pass | the same, 64 MiB a pass; with no room, up to the free part of the blocks less 512 MiB |

What is **not** ported from #2493: its `VICTORY_REUPLOAD_WHEN_FULL` (this tree
has it already), its small-whole case (a one-level texture under 256 KiB is
left to wait, `SMALL_WHY[6]`), and its counters' names (this tree logs one
`textures made from their small levels` line instead).

The other two switches are this tree's own, for the 1,556 MB the residency line
reports as holding no texel: `VICTORY_TEXTURE_FIT` (size classes and the
tightest hole, `crate::pool`) and `VICTORY_TEXTURE_REPACK` (drain the emptiest
block's idle, unheld host copies into the free pieces of the others). Neither
exists upstream; both are described in `docs/performance.md`.

**Status: rdna 0135, `VICTORY_SMALL_WHEN_FULL` off by default (upstream's
default too); the A/B/A/B/A/B and its pictures are in `docs/performance.md`.**
Measured at the boat, one booking, 6 usable runs: the exact fit with the drain
held 44 blocks where the baseline held 45 at matched draws (one 64 MiB block,
34 MB of idle copies moved), the size classes were a wash or worse, and fps
stayed inside the scene's own 5.60-8.10 spread. **The small levels never fired
at the boat** (0 made small in every run), so #2493's game side is still
unproven while its mip arithmetic is unit-tested; the switches to try next are
`FIT=2` and `SMALL=1` in the city, at 10 minutes a run. None of the three is on
in `rx7600-rdna-quality`.

`rx7600-rdna-quality`; `=1` kept, proven inert in this title.**


## Render targets: the inventory, and what the console asks (rdna 0137, 2026-11-29)

No upstream PR was named for this one: it is this tree's own account. "The
card's memory" left its largest single number unattributed — the host copies of
the title's render targets, 2,512 MB in the 22:03 run and 3,028 MB in the 19:45
one, with no cap — so the diagnostics print their inventory every twelfth memory
line (`resource::target_inventory`, grouping by kind, shape, format and twin and
summing what the console's own layout would ask for the same descriptions), and
`scripts/rtmemreport.py` reads it with the residency line and the frame.

Boat, one run, `victory-20261129-193339.log`: **731 copies, 3,028 MB; the
console's layout asks 2,782 MB, 8.8 % less.** The four wastes worth looking for
came out as three absences and one allocator change:

- **4K copies: none in the scene.** `host_texture_as` keeps the title's width,
  height, depth, levels and samples; every scene row is 2,572x1,447, and the 4K
  rows are the interface layer's three colour copies at 96 MB.
- **Duplicates: 81 MB**, the forced colour twins of depth textures (the console
  writes unordered access into the depth texture itself).
- **Transient sharing: 206 MB that needs lifetimes, not a switch.** The targets
  are committed (`0 of them placed`), but 208 copies made since the start landed
  in memory a live target already lay in: the title aliases, and the host gives
  each its own memory. Overlaying them is the pool's work.
- **Wider formats: not in the boat's targets.** No target row is format 118-120
  and `the host does not render to this format` appears in no log, so neither
  the depth widening nor `target_format`'s stand-ins are in play here.

**Status: rdna 0137, instrumentation only: no switch, no preset change, no fps
claimed.** The 1,304 MB overrun is 1,458 MB of texture blocks holding no texel
and the preset's 4,608 MB cap against a 6,406 MB budget — the texture-memory and
residency chats' rows. The run and the numbers are in `docs/performance.md`.

## Pixel shaders' helper lanes (#3749) and a remap's aliases (#2549): rdna 0138, 0139 (2026-11-30)

Two correctness fixes from Marvisak/VIctory, ported by hand in
`D:\VIctory-RDNA-correct` (branch `correct`, from `kalaga-prs` f87c33f).
Neither applies: this tree's `host.rs`, `shader_cache.rs`, `emit/*` and
`watch.rs` have gone their own way since the pinned base.

### #3749 (a rebase of #2373 with #3571's test): wave operations over helper lanes

The console's whole-quad mode has a pixel program's helper lanes in EXEC, so
a loop that serves one lane's value per pass (`s_ff1` of EXEC, `v_readlane`,
`v_cmpx`) serves them too, and a quad read of a helper's result gives its
neighbour's value. The host's wave operations leave helper lanes out before
shader model 6.7's `WaveOpsIncludeHelperLanes`: a helper whose value no live
lane shares is never served and runs to the loop limit (upstream: a draw of
the world took longer than the driver allows, and the GPU was reset). What
the derivatives are built from (mips, normals, triangle edges) can differ.

| #3749 | here |
|---|---|
| shader model probed in `host::create` | `host::create`, with `emit::host::device_shader_model` (asks 6.7, then 6.6: an older runtime refuses a model it does not know) |
| `emit::set_helper_lane_waves` / `helper_lane_waves` | the same, beside `set_host_shader_model`; `helper_lanes_on(model)` is 6.7 and the switch |
| `Attr::HelperLaneWaves` (group 5, `waveops-include-helper-lanes`) | the same in `bitcode.rs`; the group is written only into modules that use it, so every other shader's bytes are unchanged |
| `dx.version` 1.7, `dx.shaderModel` ps_6_7, DXIL word `0x107`, program kind `0x67` | the same in `shader.rs` |
| `dx.valver` stays 1.6 | the same: the container's signatures are validator 1.6's, and 1.7 in the metadata failed validation |
| `first_lane` gives a helper its own value only without 6.7 | `Lower::first_lane` and the `v_readfirstlane` shortcut in `s_load`, ahead of `VICTORY_HELPER_OWN` (this tree's fix for the same defect without 6.7) |
| the cache keys on the setting | `host_settings()` now carries the device's shader model and whether the helper lanes are in (6 values), and `VICTORY_HELPER_LANES` is one of the env bytes in `build()` |
| `helper_lane_tests` (the triangle-edge test, un-ignored) | `emit/helper_lane_tests.rs`, un-ignored; a device below 6.7 skips the draw |
| `helper_lane_cache.rs` | `crates/victory-gpu/tests/helper_lane_cache.rs` |

**What it does on this PC.** The RX 7600 reports shader model 6.7, so the
switch's default is the new form; the triangle-edge test runs instead of
skipping and gives the same pair as upstream: with the old form, 8 of 136
pixels read their neighbour 0 instead of its key on the hardware and 18 on
WARP (`first (0, 0): neighbour 0 instead of 4`); with the new form, 0 and 0.
The first run of the port skipped this test: `helper_lanes_on` compared the
device's model against `0x670`, while `D3D_SHADER_MODEL` spells 6.7 `0x67`,
so the wave over helper lanes was never asked for and the switch was inert
everywhere. The skip is what showed it; with `0x67` the run above is what
this PC does.

**Switch: `VICTORY_HELPER_LANES`** - on by default where the device reports
shader model 6.7, `=0` for the old form. The device's model and the setting
are both in the shader cache's key, so the two forms' translations are kept
apart.

### #2549: remapping one mapping no longer marks its aliases changed

Upstream's `title_memory_remapped` marked `[at, at + len)` changed through
`changed()`, which follows the alias links: another mapping of the same
physical pages was marked changed with nothing saved, and a copy armed for a
marked write then found it changed with nothing saved and kept the title's
bytes, dropping the shaders' writes there (upstream #2414). The fix marks
only the pages remapped (`changed_here`).

**This fork's `watch.rs` has no `changed()` and no alias links**: it is the
block-based rewrite (views of one page guarded together, `crate::inplace`'s
view table). `title_memory_remapped` already marks only what it remaps -
`title_memory_changed` drops the range's alias notes, then `open` unguards
those blocks - so the defect the PR removes is not in this tree. What is
ported is the guarantee and its regression test,
`remapping_one_view_leaves_the_other_view_unchanged` (a section mapped twice,
the first view guarded and clean; remapping the second leaves the first clean
and read-only, and its next check reports nothing written). It fails if
`title_memory_remapped` ever follows the alias table again.

**Status: rdna 0138 (#3749) and 0139 (#2549).** `cargo test -p victory-shader
-p victory-gpu --target x86_64-pc-windows-gnu` passes (337 + 483 + the new
integration test, exit 0). **The in-game before/after is queued, not run**:
`correct` (45 min) joined the game-slot queue at 20:51 behind four bookings,
expected after midnight; the runner is
`logs/measure-helperlanes.sh` (pictures at 90/150/240/330/450 s in the game:
the opening cutscene's faces and hands, water and foliage edges, then the
boat), with `logs/rdna-config.correct-{off,on}.toml`. **No fps figure is
claimed**: handoff rule 6 measures with `scripts/bench.py`, which needs the
runtime's `VICTORY_BENCH`/`VICTORY_INPUT_REPLAY` and this branch has neither,
and the old median-of-25 method spanned 5.6-8.5 fps on one build. Nothing on
screen has been looked at yet, and `rx7600-rdna-quality` is unchanged.

## Residency: render targets keep their place when Windows pages (rdna 0141, 2026-11-29)

trustno1-coder/VIctory-NVIDIA #1944 by RomanFama592, first half, ported by
hand: committed render targets, depth and UAV memory in the card's own memory
get `D3D12_RESIDENCY_PRIORITY_HIGH` (`host::prioritise`, at the top of
`host::resident`), so a card over its DXGI budget pages the textures the title
fills instead of the targets every frame reads and writes again.

| what | where |
|---|---|
| `VICTORY_RESIDENCY_PRIORITY=1` high, `=0` normal, unset: high from `..._MIN_RAM` (24 GiB) | `host::residency_priority_wanted` |
| the resources: render-target, depth and UAV flags in a default (or L1 custom) heap | `host::residency_priority` |
| the count, on the memory line (rdna 0113) | `copystat::log_memory` |
| tests | `host::batch::memory_the_card_writes_is_kept_first`, `host::batch::the_residency_priority_needs_ram_unless_asked` |

**Not ported, because this tree has nothing for them to change:** upstream's
`prioritise_target_heap` (it raises the heap of an aliased render target; this
tree has no `alias_rt.rs` and no aliased targets), and #1944's second half that
refuses a texture's first upload past the budget -- that is rdna 0108
(`VICTORY_ROOM_REAL=1`) here already.

**Measured, and it is not a gain on this card** (`docs/performance.md`,
"Residency: render targets keep their place on the card when Windows pages"):
A/B/A/B/A/B at Chapter I's boat, 600 s a run, one build and one save, the
quality preset. The priority reached 2,947-3,058 objects with 0 device removals,
and the pairs were **+0.60, -0.70, +0.50 fps** (mean +2 %), inside the scene's
own 7.35 -> 5.70 fps drift over the 40 minutes; the picture is unchanged.
Upstream's 3.4 -> 14.9 fps was an RTX 4060 Ti 8 GB; on this RX 7600 at 0.9-1.9
GB over a 6.4 GB budget the hint changes nothing measurable.

**Status: rdna 0141, `VICTORY_RESIDENCY_PRIORITY=0` in
`rx7600-rdna-quality`** (this PC has 32 GB of RAM, over the 24 GiB upstream
turns it on at, so the preset has to say so). Off on every preset until a card
or a scene shows it worth a frame.
## The windows the card reads every frame: a budget line and a hot cap (rdna 0132, not a port, 2026-11-29)

Not from an upstream tree: this PC's account of what the card reads over the
bus, and the switch that keeps the hot, rarely-written windows in its own
memory. What changed on this tree:

- `Shadow` keeps a per-window account: binds, bytes read, bytes filled and the
  bytes the host rewrote between two frame lines, counted in `refresh` and in a
  new `update` wrapper, and printed from the frame line through
  `crate::shadow::hot_account` (`VICTORY_WINDOW_HOT=1`). The rank is bytes read
  x draws, the bound length being an upper bound on what a draw may read.
- `VICTORY_CARD_WINDOWS_HOT_MB` gives the hot, rarely-written windows
  (`VICTORY_WINDOW_HOT_KB`, `VICTORY_WINDOW_HOT_FILL_KB` as the ceilings) a cap
  of their own. They go on the card through the existing `Shadow::card`
  copy-on-change path: at creation from a 60-account hint, by promotion of a
  live window (refused while a descriptor slot views its buffer) and back by
  demotion when a window turns out to be rewritten. **A window put on the card
  starts with no page taken**, so its first refresh takes every page of the
  bound range from title memory: a card side is never a frame of stale
  vertices.
- `window_room_for` and `window_mapped_for` take **budget + the switch's own
  cap** as their line, instead of four fifths of the budget, so the cold
  (`VICTORY_CARD_WINDOWS_MB`) and hot caps work on a card that is over its
  budget; they log once, with the numbers, when they refuse.
- `VICTORY_WINDOWS_BAR_MB`, the `D3D12_HEAP_TYPE_GPU_UPLOAD` path that would
  let the CPU fill a window in card memory, checks once that the heap exists
  and falls back to the copy path: this PC reports `card memory the CPU maps
  supported=false`.

The diff is `patches/rdna/0132-windows-what-the-card-reads-of-each-and-the-hot-ones.patch`
(one commit, `victory-gpu` only: `shadow.rs` and three lines in `host.rs`), the
design and the method are in `docs/performance.md` ("The windows the card
reads: which are hot..."), and the five unit tests are `shadow::hot_tests`.
Both switches are off by default.

**Status: rdna 0132, built (diag) and unit-tested; the A/B/A/B/A/B on the boat
is queued on the shared game slot and had not run when this was written. There
is no number yet; `logs/measure-pcie.log` and `scripts/pciereport.py` will
carry it, and `docs/performance.md` gets the table.**

## The series applies in order again; the shore's ground (rdna 0142, 2026-11-29)

- **The series was broken at 0138 and 0140.** 0135-0141 were each written against the same
  `kalaga-prs` (through 0130) and each checked alone, never in order with each other. 0136
  (split joins) and 0138 (helper lanes) both grew `host_settings()`, to 5 and 6 values; 0136
  and 0140 (bench) both added to the frame line in `host.rs`. 0138 and 0140 are re-exported
  with both sides kept (`host_settings()` is 7 values: the join limit, the shader model,
  helper lanes). CI had been red since 99b6dc9. Checked: the whole series 0001-0142 applies
  to the pinned base in order (119 patches); victory-gpu 500 (with 0141 and 0142), victory-shader 341,
  victory-hle 181, victory-loader 59 and `translate_host_wave` 2 tests pass.
- **0142, after Slaktarn700/SlaktarnVI 69902468 (and ReTerryDavis/ReVIctory f1654756).**
  `VICTORY_MESH_ONE_DIM` (on): an indirect mesh record runs as `(x, 1, 1)` when its first
  count is not 0. The title's terrain tessellation writes `(n, 0, 0)`; multiplied out they drew
  nothing while the ground's depth was there, so beaches and shores were black. Fixed in both
  the per-execution clamp and the batched clamp (`VICTORY_INDIRECT_BATCH`, on in the presets).
  In game at the boat (one run): no errors, no device removal, picture unchanged, fps inside
  the scene's spread; the shore is too far from the camera there to see the sand, so the
  visible effect is not confirmed on this PC yet (their users saw sand and water plants).
## CPU prepare: #1414, #3139 and RAZDA4A-XEN's ideas, by hand (rdna 0143, 2026-11-29)

Three upstream works were named for the CPU side of a frame, and none of them
applies here as a diff: fxceless/victory-fork has its own `descriptor/host.rs`
and `sync_heaps`, Marvisak's `sync_ranges` sits on a different `HostHeap`, and
RAZDA4A-XEN ships a binary with a changelog. All were rebuilt on this tree's
own code, each behind a switch that is **off by default**.

The account they were aimed at (`docs/performance.md`, "CPU prepare: the
submitting thread's 115 ms"): the boat's preparing is 115 ms a frame against a
card ~89 % busy, and 98-99.7 % of the bytes the write watch is asked about are
unchanged — 4.9 GB a frame asked, 17 MB changed.

| upstream | here | switch |
|---|---|---|
| fxceless#1414 `VICTORY_TABLED_ALL`: every slot of a table a draw wrote counts as the draws' own, not only one a draw read | this tree already stamps a slot when a draw reads it through a table (`VICTORY_TABLED_TEXTURES`, `copied_tabled`, `COPIED_FRAMES` = 8). #1414 widens the *same* stamps to "in a table a draw wrote within 60 frames" (`HostHeap::copied_tabled`'s second test, `tabled_all_frames`) | `VICTORY_TABLED_ALL=1`, `VICTORY_TABLED_ALL_FRAMES` |
| Marvisak#3139 `sync_ranges`: one call per heap over merged slot ranges, records pre-read before the locks ("1.48 -> 0.61 ms on an RX 9070 XT") | this tree's `sync_heaps` already reads pages on several threads and compares with `copied_begin`/`changes`; what it did not do was *merge* the changed pages: it built one part per 64 KiB page. `merged_runs` sorts the changed ranges, clamps them to the heap, joins them where they touch (up to 256 KiB a run) and hands each run to one job | `VICTORY_SYNC_BATCH=1` |
| RAZDA4A-XEN changelog: "fast-path slot skipping in `heap_buffer_pass`, bypassing ~22.7k unchanged slots a frame", lock-free `mirror`, batched descriptor mirroring, canonical placed SRV/UAV views | the slot skipping is already here (`HostHeap::buffer_changes` + `buffer_slots_of::<16>`'s sixteenth a pass + `quick_record`'s lock-free path), so nothing was ported for it. What was taken is the *asking* side the changelog names beside it ("fused single-pass `ask_once`/scan"): the scan that gathers what a submission asks the write watch about runs on the view threads, in pieces of 128 steps, and the pieces' spans are merged after | `VICTORY_ASK_SPREAD=1` |

Not ported from RAZDA4A-XEN: its content-addressed SRV table (`FreshTable`'s
128-bit key, `TemplateTable` reuse) and its multi-range `CopyDescriptors`
mirroring. Both are rewrites of `ListViews`/`HostHeap` against a tree that has
already replaced the per-slot mirror path with `quick_record` and sharded
`made` locks; there is no measured gap here for them to close (the heap pass is
15-20 ms of a thread *beside* the submitting one, `docs/performance.md`).

A fourth switch is this work's own, and the largest lever the profile showed:
`VICTORY_WIDE_THREADS=n` widens the pool that takes a submission's snapshots
and finds the bytes that differ. The pool was a quarter of the machine's (3
threads of 12), and the snapshots — 240 MB a frame copied before every
submission's lists may go to the card — were 52.7 ms of the 115.

**Status: rdna 0143, all four off by default; the A/B/A/B/A/B and its pictures
are in `docs/performance.md`. Measured at the boat: `VICTORY_TABLED_ALL` cut
the heap pass 16.9 -> 2.1 ms (a thread beside the submitting one),
`VICTORY_WIDE_THREADS=6` cut the snapshots 6.6 ms a frame (5.0 -> 5.7 GB/s a
byte), `VICTORY_SYNC_BATCH` was a wash (the boat's heaps change too few pages
a round), and `VICTORY_ASK_SPREAD` was **worse** +4.1 ms in all three pairs.
Preparing fell 4.7 ms and fps did not move (+0.3, frames drift 1.1): the frame
at the boat is card-bound, prepare 108 ms against ~127 ms of card work. None
is in `rx7600-rdna-quality` — nothing moved the frame.**

## The prompt movie: every button prompt as a PC key (ProjectLeonida/mandy)

**Credit, and the licence.** The method, the movie's format and the generator are
[ProjectLeonida/mandy](https://github.com/ProjectLeonida/mandy) (`docs/prompt_glyphs.md`,
`tools/pc_prompt_glyphs.py`, `tools/ps_prompt_glyphs.py`, `d3d12/crates/leonida-hle/src/modules/glyphs.rs`),
which builds on NotRexed's original Leonida. mandy is **GPL-3.0**; the two ported Python
modules say so in their headers and keep the port's provenance
(`kalaga/promptgfx.py`, from `tools/ps_prompt_glyphs.py` — the SWF/GFX writer, `read_tags`,
`exports_of`, `build_over`; `kalaga/promptpics.py`, from `tools/pc_prompt_glyphs.py` — the
picture tracer, the shared-outline builder and the built-in key caps). `kalaga/promptmovie.py`
is this project's glue (archive scan, meta, prepare, CLI); the runtime module
(`crates/victory-hle/src/modules/promptmovie.rs`) is written against this tree's DirectStorage
and device state, not copied.

**What it does here.** The title draws every prompt from one Scaleform movie in `data.rpf`,
`input_icons.gfx`: 28,148 bytes inflated, 38 vector sprites exported as
`platform_xbsx.input_icons.Main_Button_<N>`. The HUD, map and generic movies load it once and
pick `"platform_" + os + ".input_icons.Main_Button_" + iconID` for every prompt. `kalaga
prepare` builds a movie with the same export and class names and the title's own non-drawing
tags, but this PC's key caps and a mouse; the runtime answers the title's zlib DirectStorage
read of the stream with it. No draw is patched, no game art is used, and the archive is never
written.

**What was changed from mandy.** The key map is `victory-gpu/src/keymap.rs`'s default (Enter,
R, Space, F, Tab, Q, Ctrl, C, Esc, V, W/A/S/D, the arrows, the mouse's buttons and motion)
instead of mandy's on-foot table; the stream is found by scanning the player's own `data.rpf`
for the zlib stream that exports the 38 sprites instead of a fixed offset (0x117d7000 on this
build, checked 2026-11-30); the movie is written beside `victory.exe` with a `.meta` naming the
archive, offset and inflated size, which is what the runtime matches; the service is chosen by
this tree's last-device state (`keymap::pc_last`), and the key caps are left as they are: a served
movie has no disc for them, and a movie the title rejects still gets them.

**Switch.** `VICTORY_PC_PROMPT_MOVIE=<file>` or `0`; unset, it is on while `VICTORY_KBM_GTA=1`,
as the caps are. Patch `patches/rdna/0145`. Docs: `docs/pc-prompts.md` ("The prompt movie").

## Frame generation: whose work this is (rdna 0144, 2026-11-30)

`VICTORY_FRAMEGEN` is a hand port, not a pulled patch. The runtime's frame
generation — the FidelityFX frame-generation API loading and provider choice,
the proxy swap chain, the recording of the upscale's depth/motion/constants,
the HUD-less colour and the UI layer — is **Slaktarn700/SlaktarnVI**
(`crates/victory-gpu/src/framegen.rs`, `crates/victory-gpu/src/framegen/inputs.rs`,
`camera.rs`, `depth.rs`; <https://github.com/Slaktarn700/SlaktarnVI>, GPL-3.0
like VIctory itself; read at commit `1afad58`, 2026-11-30). Its README's
"FSR 3.1 is used by itself on cards that are not of the RX 9000 series" and
its launcher are where `VICTORY_FSR_VERSION=3.1` and the 3.1.6/3.1.7 provider
choice come from; the two-DLL layout next to the executable is its
`linux/keep/fidelityfx/` arrangement. Changed here: this tree's upscale
dispatch (`victory-hle`'s FidelityFX module) is the input source instead of a
reimplemented FSR pass, the presenter's own copies and states instead of
theirs, and the UI layer is found at this title's full-screen draw
(`HostPipeline::over`) rather than by shader hash.

**crossducking/RAZDA4A-XEN** is binary-only; no code was read. Its changelog's
ideas are credited where used: a HUD-less colour captured beside the frame
(here the title's pre-UI target, RAZDA's "3-slot" idea trimmed to what the
proxy double-buffers), `VICTORY_FIDELITYFX_FRAMEGEN` kept as an alias of
`VICTORY_FRAMEGEN`, `VICTORY_FRAMEGEN_HUDLESS` and `VICTORY_FRAMEGEN_AHEAD`
as its names, and "the SDK's own frame-gen timing" in place of an EMA of ours
(the FSR 3.1.7 provider times the pair; no EMA is added in `framegen.rs`).

**foxhound** (`readmet3xt-lab/foxhound`) was read for design only — its DLSS
frame-generation notes on what a presenter must do between two presented
frames — and contributed no code to this port.

**AMD's FidelityFX SDK 2.4.0** (MIT) supplies the API headers and the two
signed DLLs, from AMD's official GPUOpen release
(`Kits/FidelityFX/signedbin`); nothing AMD ships is committed here, and the
launcher verifies each file's SHA-256 before use (`kalaga/fidelityfx.py`).

## A recomp layer over the title's own code (rdna 0146, 2026-11-30)

Not a port, and not upstream's: this tree's own framework for replacing the
title's hot functions one at a time. No upstream repository was read for it.

The premise is that the title's CPU code is already native x86-64 and already
runs in our process, so there is nothing to recompile — but the console's
model underneath it is what the PC pays for. Its writes into memory a card
copy covers are guarded, opened and copied; its command lists are clamped.
A *replacement* is one title function that stops doing that: verified bytes
at its entry, a jump to code of ours, the same result written where the PC
wants it.

What the patch adds:

* **one registry** (`crates/victory-loader/src/recomp/`): `Entry` with the
  id, the RVA, the bytes verified, what the replacement does and its switch;
  every patching module that already existed (`engine.rs`, `resolution.rs`,
  `frame_rate.rs`, `descriptor_sites.rs`, `write_sites.rs`) declares its
  entries and records what it installs, so one report at load names the lot;
* **the title's function bounds** (`crates/victory-core/src/recomp.rs`,
  `crates/victory-pe/src/image.rs`): its `.pdata`, 299,257 functions in this
  build, shared by the loader and the write-watch handler;
* **the hot list** (`crates/victory-gpu/src/sites.rs`,
  `scripts/recompsites.py`): exact write-watch faults per instruction, per
  function, with the blocks each opened and the time the fault's own open
  took on that thread (a wait on another thread's open is not this fault's
  cost), plus
  D3D12.X call sites sampled 1 in 16 and attributed to the title function
  that made them — written to a file every five seconds and once more as the
  benchmark window ends.

The patch is off by itself: it changes no behaviour (Phase 0's proof is an
A/B of the same build with the layer's registry only), and the attribution
only runs in diagnostics builds with `VICTORY_RECOMP_SITES` set.

### What the first measurement taught the meter

Counting from the moment the process started, the meter measured the loading
screens too: in the table it kept (`logs/recomp-sites.txt`) 86,887 of 119,571
faults (72.7 %) were Bink Video's decoder writing video frames into a buffer a
card copy covers (`bink2scarlett.dll`, offsets `0xc4b1`-`0x1cb8c`).
The meter now counts only the measured benchmark window's frames when
`VICTORY_BENCH` asks for one, so the hot list is the scene's and not the
loading screen's.

## Allocation churn: counts, warm pools and remap skips (rdna 0147, 2026-11-30)

Not a pulled patch: our tree's instrument and two of its own ideas, measured
here. No upstream repository's code was read.

**crossducking/RAZDA4A-XEN** (binary-only, changelog read) is where the work
came from: its changelog reports a median WDDM allocation overhead of
16.30 -> 0.69 ms (-95.8%) by returning single-reference upload buffers to a
warm pool — dropping the `Deferred`'s clones before the give — and keeping warm
pool floors instead of 1 Hz wipes (-542x kernel allocation churn), plus -84% of
remap calls from batching `XMemMapPhysicalPagesScatter` and skipping pages
already in place. **eikkapine/victory-amd** `ecd57c1d` (and its issue #13) did
the same pooling fix for the same reason; read for design, no code taken.

What this patch adds (`crates/victory-gpu/src/churn.rs`, `host.rs`,
`texback.rs`, `ab.rs`, `crates/victory-hle/src/modules/xmem.rs`):

* **the counts** (`VICTORY_CHURN=1`): the host's upload and read-back buffers
  (two of the tree's `CreateCommittedResource` sites: `host::upload_buffer`,
  `Host::read_back_buffer`), their `Map`/`Unmap`, releases, the pools'
  takes/gives/let-goes, the title's `XMemMapPhysicalPages`(Scatter) calls,
  pages, no-ops and milliseconds, and the milliseconds inside the creates — a
  sentence and a machine line (`churn counts:`) once a second, the latter read
  by `scripts/churnreport.py`. Heaps, placed resources and the shared/card/UAV
  kinds have counters and fields but no site reports yet; a 0 for them is
  "not instrumented", and the module's doc says so;
* **two size-class pools** (`VICTORY_UPLOAD_POOL`, `VICTORY_READBACK_POOL`),
  warm floor two a class, 64 MB cap, a buffer filed at its class and given
  back only when the list that held it is dropped, after the wait; the fence
  is `host::submissions().1`, and `Pool::take` hands a buffer out only when the
  submission it was given back under has finished (`a_buffer_is_not_reused_while_the_card_may_still_read_it`);
* **`VICTORY_MAP_SKIP`**: `XMemMapPhysicalPages`, and the scatter path's
  per-page loop, return early when the pages asked for are already where they
  are asked to be;
* **`VICTORY_MAP_SCATTER`**: the scatter path's pages in groups under one lock
  rather than one `XMemMapPhysicalPages` call a page;
* **p99 in the `A/B phase` line** (`crates/victory-gpu/src/ab.rs`), so a phase
  reports stutter as well as its median.

All four switches are off by default; `rdna 0147` changes no behaviour without
them. The pools' fences are the part that is ours: a kept buffer carries the
submission number it was given back under and is not handed out until the
completion counter has reached it.

Measured at Chapter I's boat (six runs in one booking, diag build,
`docs/performance.md`'s "Allocation churn" section): a frame makes 21-22 host
upload and read-back buffers, 19 of them read-backs, and maps/unmaps about as
many, 25-66 ms of kernel time on the threads that record texture read-backs; the read-back pool
serves 98.7% of its 40,622 asks (40,112 hits, 510 misses) from 17-26 kept
buffers and turns 27-28 ms of
creation into 2; the upload pool serves none of its 7,567 asks as filed; the
title's remaps are a loading cost (1,884,914 calls, 192 s, 0 already in place).
**No frame time was gained**: the paired phases moved +0.1 to +2.7 ms in the
worse direction, p99 within +/-12 ms, fps within 0.1. So the switches stay out
of `rx7600-rdna-quality`; the patch is the instrument and the pooling that
ran, for whoever wants them where the recording threads are the limit.

## The 8 GB card's memory in play: RAZDA4A-XEN #1 (rdna 0148, 2026-11-30)

crossducking/RAZDA4A-XEN #1 by nathanbzrr, "fit 8GB safe profile to live VRAM
budget" (merged 2026-11-28), measured on an RX 7600 8 GB that the DXGI local
budget a process is given is about 7.4 GB at boot and about 5.9 GB in play -
DWM and the title's first world frame lower it - so the 8 GB profile written
against the boot number (78 % of it for textures, 1,024 MB kept for render
targets, card-buffer copies up to 1,024 MB) left the process 0.5-1.3 GB over
the live one and stalling in 200 ms copy-backs: 3.67 fps native. Its three
numbers - 65 %, 2,048 MB, 768 MB - reached 12.7 fps native and a 6,169 MB
peak against a 5,934-5,981 MB live budget (188-235 MB over it, against the
0.5-1.3 GB before), 0 out-of-memory, 0 emergency reclaim and 0 device
removals; the old 1,536/1,536 overrides gave 6.8 fps.

Ported by hand as rdna 0148 (`crates/victory-gpu/src/vram.rs`). This tree has
no `compute_vram_policy`, so the policy has its own module and the three
consumers ask it (`resource::room`'s share, `resource::targets_room_kept`,
`shadow::card_limits`). One thing #1 does not do is taken as well: the numbers
are not fixed at boot but re-derived from the budget in play, re-read from
`DXGI_QUERY_VIDEO_MEMORY_INFO` while the title plays (once a second at most),
with the tier fixed from the first budget seen - a card does not change size
mid-run - and the numbers recomputed when the budget moves by 128 MB or more.
On the 8 GB tier #1's values are the ceilings of shares of the live budget:

| #1 (RAZDA4A-XEN) | here |
|---|---|
| an 8 GB safe preset that sets the texture share to 65 % | the 8 GB tier's default texture share; `VICTORY_TEXTURE_ROOM_PERCENT` overrides it |
| `CARD_ROOM_FOR_TARGETS_MB=2048` | a third of the live budget kept for targets, at most 2,048 MB; the switch overrides it |
| `CARD_BUFFERS_MB=768` | an eighth of the live budget for card buffer copies, 512-768 MB; the switch overrides it |
| one policy computed from the budget read at boot | the same numbers re-derived as the budget moves |

The 12, 16 and large tiers keep exactly the numbers they had (90 %, 3,072 MB
targets, and 512 / 2,048 / a quarter of the budget for card buffers), four
unit tests cover the tiers, and the shadow test now checks the live-budget
numbers (768 MB at the 7,365 MB boot budget, 741 MB at 5,934 MB).

**Measured on this PC** (RX 7600 8 GB, `rx7600-rdna-quality`, the boat, one
booking of 5 runs; `docs/performance.md`, "The card's live budget"): the
policy followed the budget in play - its own samples were 6,174 and 5,757 MB
in the two measured runs against 7,365 MB at boot, while the residency line's
last read in those runs was 6,160 and 5,726 MB - and sized targets to 2,048 /
1,916 MB and card buffers to 768 / 718 MB from it. The card stayed 1,272-1,682 MB over a 5,726-6,160 MB
budget (today: 2,135 MB over 5,573 MB), ran 60-77 % busy instead of 90 %, and
prepared 14-18 ms instead of 25. fps: 4.53 and 5.28 against 3.41 (one run);
the runs shared the PC with 7-10 other chats' builds and the scene drifted
(the tape is frame-indexed, and at 2-5 fps the same frames land at different
points of the chapter, so world+450 is a different cutscene in each arm), so
the runner calls the difference not proven. The one moment both arms reach
(world+1050, back at the boat) shows the same textures - no missing, late or
blurred one at 65 %. At 4K the overrun is the non-texture floor (~5.3 GB of a
6.2 GB budget before any texture block), so 65 % halves it rather than removing
it; the 1080p Series S profile #1 measured is where its numbers fit as
measured. At 1080p (`rx7600-rdna-balanced`, a second booking with the window at
1,800 frames) today's fixed cap fits or straddles the budget - 298 MB under to
207 MB over as the budget itself moved 6,272-6,478 MB between runs - and runs
8.78 fps (spread 0.04) against the live arm's 7.83 (499-662 MB under; the
runner calls the 0.95 fps gap not proven - 0.70 fps allowance): at that budget
the extra textures cost nothing and the 65 % share only loses frames, so the
balanced preset keeps its cap. The play build does not carry 0148 yet, so
`rx7600-rdna-quality` keeps its 4,608 MB cap until it does.

## Alias copies straight from the texture and scoped copy forgetting: ProjectLeonida/mandy (rdna 0150/0151, 2026-11-30)

[ProjectLeonida/mandy](https://github.com/ProjectLeonida/mandy) (GPL-3.0, a continuation of
NotRexed's Leonida; runtime `d3d12/`) is the closest sibling to this tree and measured 16-18 fps on
an RTX 4060 Ti and 14-16 fps on an RX 6800 at 2560x1440 with the title's dynamic resolution and
upscaler. Its commits and `docs/` record each change's measured gain; `docs/leonida-compare.md`
here ranks them against what we already run, and `docs/performance.md` has the full write-up.

Two were ported by hand, both off by default, both behind a switch and with tests:

- **`LEONIDA_ALIAS_DIRECT` -> `VICTORY_ALIAS_DIRECT` (0150)**: their `texture.rs` copies an R32
  view's words texture-to-texture when the view is a placed R9G9B9E5 of an R32_UINT/SINT texture
  (one 32-bit word a texel), instead of through a buffer of the texture's size: one
  `CopyTextureRegion`, one barrier pair, no buffer. -2.6 ms a frame (+-0.9) on their RTX 4060 Ti;
  the card's copy 1.9-2.0 ms instead of 3.6.
- **`LEONIDA_COPY_SCOPED` -> `VICTORY_COPY_SCOPED` (0151)**: their `host.rs` forgets only the
  ahead-refreshed copies a title write can change (its spans, or a 64 KiB page the title shows
  elsewhere), instead of every ahead copy; an unasked step still forgets all. 2-3.4 ms of the
  submitting thread on their RX 6800, 0.76-0.86 on their 4060 Ti.

What we did not take and why is the table in `docs/leonida-compare.md`: their headline
(`LEONIDA_MERGE_CARD_COPIES`, 53 ms) is already our relay; `LEONIDA_PLACED_TITLE` (20-48 ms) is
real but changes when a copy is taken for the title's own and needs a picture tour;
`LEONIDA_SCRATCH_CARD` needs `D3D12_HEAP_TYPE_GPU_UPLOAD`, which this PC's card does not report;
the rest are small, blocked, or measured slower here.

Measured here: the **pixel-matched** settings A/B ran in game (`scripts/bench.py ab`, one
warm-up, A B, 900 frames each): 4K at 0.67 **4.21 fps** (93 % card busy, 14.1 ms preparing,
3,801 draws a frame), 1440p at 1.0 (fixed 3.69 Mpx) **4.31 fps** (85 %, 25.7 ms, 2,981).
Both arms are about 3.7 Mpx; the title's dynamic 1080-1440 arm (2.07 Mpx) is still
unmeasured. The frame window says **+2.3 %**, the old last-25-lines metric says **-9.8 %**
(4.10 against 3.70), so the direction is not stable; one run each, the bench's allowance is
0.00 fps and it says **not proven**. The diag binary predates the fixes in
54c02358/f711115c; both arms run with the switches off, so these are pre-fix default-path
numbers. The HUD/minimap are correct in both (`logs/leonida-4k/frame-3146.png`,
`logs/leonida-1440/frame-3192.png`). At equal pixels the head-to-head found ours faster
(5.8/6.6 against 1.2/2.1 at 1440p 1.0; 4.9/5.5 against 1.4/2.2 at 4K 0.67); Leonida's
default 10.9/11.2 is at 2.07 Mpx. The two switches are **still unmeasured in game** (their
booking was cancelled to protect the settings slot) and stay off by default; no switch frame
gain is claimed. The unit/WARP tests and the 128-patch series check are what this turn proves.

## 2026-12-02: the title's ray tracing — ReVIctory's preset, and a builder that waits

The title's own traced light runs in this tree behind switches (the AMD
`IntersectBvhNode` node test as 0017, the structure builder as
`VICTORY_BVH_BUILDER=1`, title memory by address in `memory.rs`). Two pieces
were missing to run it in the world on an 8 GB card, and one upstream change
pays for it:

| patch | source | what | switch |
|---|---|---|---|
| 0154 | this chat | the structure builder's stages held until the run has been up `VICTORY_BVH_BUILDER_AFTER` seconds: with the builder on a frame is seconds long, so the opening's scripted keys and first streaming miss their seconds and the run is void before the world | `VICTORY_BVH_BUILDER_AFTER=<s>` |
| 0155 | ReTerryDavis/ReVIctory (`crates/victory-loader/src/rt_preset.rs`, MIT; Ghidra field map of `game_scarlett_master.exe` 1.0.2.1) | the Series X GI preset at image `+0x6b4d860` rewritten after comparing all 256 stock bytes: ScreenProbe rays per tile, the GI budget, the RT buffers' resolution, the trace distance. Their field map is kept as the module's documentation | `VICTORY_RT_PRESET=balanced\|performance` |

`docs/ray-tracing.md` has what the pair measures on the RX 7600 (fps, the
card's memory, the picture) and the rest of ReVIctory's RT work ranked by what
it would do here — the unified BVH arena pool, the cold-arena `GetWriteWatch`
skip, the GPU fault sink and the v11 DXIL traversal were read and are not
ported, each for a stated reason.

## 2026-12-05: the new repositories since 2 December, and six ports (rdna 0174-0179)

**The upstreams are gone.** `git ls-remote` asks for credentials (private, deleted or
taken down) for XaviFortes/VIctory-RDNA (this series' pin), Marvisak/VIctory,
trustno1-coder/VIctory-NVIDIA, readmet3xt-lab/foxhound, fxceless/victory-fork,
DexNom/VIctory, eikkapine/victory-amd and avatarmanz/VIctory-7900XTX. ReTerryDavis/ReVIctory
still answers.

What that means here:
- **CI no longer builds anything for rdna.** The rdna legs skip themselves (`available=false`)
  every day since, so a green "rdna (patched)" proves nothing now.
- **The six patches below were checked another way.** They were type-checked for
  `x86_64-pc-windows-gnu`, tests included, with `cargo check -Zbuild-std` (Rust 1.97 and the
  standard library's source from rust-lang/rust 1.97.0) on the whole series plus them. They
  have not been run.
- **The PC's own `D:\VIctory-RDNA` still holds the pinned commit.** Builds there are
  unaffected. A new machine cannot fetch it, and this repository does not re-host it: the pin
  carries the BCPack tables.

**Surveyed.** GitHub search, repositories updated since 2026-12-01, matching "VIctory", "Xbox
Series compatibility layer", "game_scarlett" and the like: 139 found, nearly all new.

Not read further:
- Launchers and trackers (Launcher-do-rafa, ViceLauncher, i95, VILauncher, portwatch copies).
- Re-uploads and backups of VIctory-NVIDIA (about 30).
- NVIDIA/Intel/RDNA4-only tunes (Turing, 1080 Ti, Arc, 9070 XT, RTX 50xx…).
- Linux/Proton ports.
- **Repositories that hand out the game's executable** (CODE-THEJ/game-scarlett-master,
  MxyEI and shrddr's game_scarlett_master) — not opened.

Read, the AMD runtime forks:

| Repository | Base | What it has that matters here | Taken |
|---|---|---|---|
| VGLALALA/ReVictory-RDNA3 | ReVIctory 0.5.0 | RX 7900 XTX 30 fps at 4K FSR; Zen 5 AVX-512 recompiled title kernels; packed DXIL cache | no: AVX-512 is Zen 4/5 only (the 5600X has none); the rest is ReVIctory's architecture |
| xSavunBeyHD/Nextena | eikkapine/victory-amd | RX 6600 8 GB: 0 OOM in 26 min, 7.8 → 5.8 GB, 10.7 → 17.1 fps; textures parked in L0 (our 0083/0095), DirectStorage coalescing, small-buffer pool | **0176** (thread-priority ceiling); the rest is allocator work on another base, by idea only |
| MTrv0/VIctory-AMD-UM | avatarmanz/VIctory-7900XTX | RX 9070 XT: even frame pacing, the first-shot freeze, draw caches | **0174** (show floor), **0175** (urgent pipeline workers) |
| GrandBigC/BigC | eikkapine/victory-amd + 34 patches | tattoos/prints, tree blinking, crash guards, by eye on RX 6000 | **0177** (library page-safe), **0178** (placed copies: tattoos/prints), **0179** (placed by view: tree/prop blink) |
| elaboratecl/VIctory-AMD-4K | eikkapine/victory-amd | RX 6800 24 fps; frame-table caches, DXR 1.1, ReBAR pools | no: its #11 fix reverts its own deferred residency (we make textures resident at once); ReBAR needs `GPU_UPLOAD`, which this card lacks |
| realKarasu/enVI, NootNoot1234/ReVictory-RDNA2, Giorma1/Giorma-VI, Dathinel/victory-4gb, EpicCrash05/victory-amd-6700xt | jaxe, ReVIctory, VIctory-NVIDIA | sample-mask twins, RDNA2 cache isolation, stretched triangles, 4 GB card | not yet: each is a rework on another base; enVI's `OMSetSampleMaskX` twins are the next to read |

**The six ports**, each behind a switch with a test where the source had one, and checked as
above:

| Patch | Switch | Default | What |
|---|---|---|---|
| 0174 | `VICTORY_SHOW_FLOOR=1` | off | Holds a short frame's present to 95 % of the median of the last eight, at most 30 ms. Short/long frames in turn (30/60 ms) settle at the mean. |
| 0175 | `VICTORY_PIPELINE_URGENT` | **on** (`=0` off) | A draw waiting for a pipeline raises the worker making it from lowest to normal priority. This is the freeze at the first shot or a new effect. |
| 0176 | `VICTORY_TITLE_PRIORITY_MAX=<n>` | off | Caps the title's thread priorities (time-critical audio is kept). |
| 0177 | `VICTORY_LIBRARY_PAGE_SAFE` | **on** (`=0` off) | A pipeline library file of whole 4 KiB pages is read with a page of room, not mapped. The AMD driver reads past the end: a crash at start. |
| 0178 | `VICTORY_PLACED_COPIED=1` | off | A GPU copy into a title texture also goes into the views placed over it, laid out alike, level by level. These are the decoration bake's tattoos, prints and lettering, which never showed. |
| 0179 | `VICTORY_PLACED_BY_VIEW=1` | off | A placed buffer view with no width takes the view's range. The tree and prop culling's records were lost, so props and trees blinked with the camera angle. |

None is in a preset: 0174, 0176, 0178 and 0179 change what is drawn or when, and need the
game's own A/B. 0175 and 0177 are on by default because they only act where the old path
stalls or crashes.

Why 0178/0179 first, when the game slot is free: the retail picture is the goal, and both
are picture fixes BigC's tester saw by eye. Run them in `rx7600-rdna-retail` with
`VICTORY_PLACED_COPIED=1 VICTORY_PLACED_BY_VIEW=1`: a character with a tattoo or printed
shirt, and the trees at the boat, are what to look at.

### The open pull requests of every live repository (same day), and rdna 0180

The GitHub API is not open to this session for other repositories, so pull requests were read
over git (`refs/pull/*/head`). That gives no open/closed state; "not merged" means not an
ancestor of the repository's main. The repositories and how many such pull requests each had,
counting only heads committed since 2 December:
- lobomfz/VIctory-xmem 205
- ReTerryDavis/ReVIctory 116
- dyshay/VCStore 112
- VGLALALA/ReVictory-RDNA3 6
- NootNoot1234/ReVictory-RDNA2, GrandBigC/BigC, Zelbrad/VIda: 1 each
- MTrv0/VIctory-AMD-UM, elaboratecl/VIctory-AMD-4K, SlaktarnVI: none

Nextena, enVI, Giorma-VI and VIctory-Plus have no pull requests.

They were read by subject for AMD, 8 GB, crash, hang, black, flicker, tattoo, trees and
water. What came of it:

| Pull request | Verdict |
|---|---|
| **ReVIctory #153** (range allocator, from xmem #466) | **taken as 0180.** The title's long-session hang/0xc0000005 in its range allocator, patched only on build `b99f876b` (the one this PC plays), opt-in `VICTORY_RANGE_ALLOCATOR_FIX=1`. Uses `resolution::matches`/`write` in place of ReVIctory's `constant_ring`. |
| ReVIctory #186 (water mosaic) | already here: `first_thread_init` is in our `emit/lower.rs` |
| ReVIctory #175 (three AMD device removals) | not needed: no zero-copy R9G9B9E5 alias here, and our `ID3D12GraphicsCommandList7` cast is already behind `enhanced` (`host/place.rs`) |
| ReVIctory #78 (R9G9B9E5 cast, black city on 7900 XTX) | same alias; not in this tree |
| ReVIctory #29 (VIda tree flicker) | its placed-views-by-range part is 0179 |
| ReVIctory #148 (8 GB VRAM policy), #108/#157 (copy filter), #89 (GPU detile) | not taken: built on ReVIctory's vram.rs/shadow rework. Our GPU detile was measured worse (2026-11). |
| ReVictory-RDNA3 #81 (recomp shift) | no `victory-recomp` crate here |
| VCStore (112) | its own runtime ("vcs-*" crates); nothing applies by patch |
| xmem (205) | mostly Linux/vkd3d/RADV, HWRT and CI. #466 came in via ReVIctory #153; #551 castable aliases and #306 tight texture alignment are allocator work on another base. |

**Bug check across the series and Kalaga:**
- The seven new patches pass `cargo clippy --tests` for windows-gnu (`-Zbuild-std`), with
  nothing left in their own lines.
- The whole series 0001–0180 (157 patches) applies with plain `git am --keep-cr` on
  `c0d38c34` and gives the same tree as the checked one.
- Kalaga's Python suite passes in full on Linux too. `scripts/slotboard.py` read the game's
  `D:\...` command line with the host's path rules, so its worktree column was empty
  anywhere but Windows; it now reads it as a Windows path.
