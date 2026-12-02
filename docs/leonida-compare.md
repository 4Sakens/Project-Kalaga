# Why ProjectLeonida/mandy's runtime is faster, and what we took (2026-11-30)

Sources: [ProjectLeonida/mandy](https://github.com/ProjectLeonida/mandy) (GPL-3.0,
a continuation of NotRexed's Leonida; its runtime is `d3d12/`, `leonida.exe`),
read at commit `d4fabd3fe` (2026-12-01) with the findings of its last two
weeks (`d3d12/docs/findings.md`, `d3d12/docs/switches.md`) and its README.
Our side: `VIctory-RDNA` branch `kalaga-prs` + `patches/rdna` through 0149
(this turn's ports are 0150/0151), worktree `D:\VIctory-RDNA-leonida` (branch
`leonida`), RX 7600 8 GB / Ryzen 5 5600X / 32 GB, Chapter I's boat.

Mandy's own numbers, unless said otherwise, are an RTX 4060 Ti (16-18 fps,
Series X, 2560x1440 output, the title's dynamic resolution 1080-1440 lines,
its own upscaler, ~10,500 draws a frame) or an RX 6800 with six cores
(14-16 fps walking downtown). The frame figures below are theirs.

## Prior evidence points away from the pixel-matched setting as the 2x

| | Ours (`rx7600-rdna-quality`) | Mandy's default |
|---|---|---|
| Output | 3840x2160 | 2560x1440 |
| Internal | 2574x1447 (0.67 scale, fixed) | 1920x1080 to 2560x1440 (dynamic, 1080-1440 lines) |
| Internal pixels | 3.72 Mpx | 2.07-3.69 Mpx |
| Output pixels | 8.29 Mpx | 3.69 Mpx |
| Draws a frame | ~3,900 | ~10,500 |
| Frame at the boat | ~120 ms (7-8.5 fps) | ~56 ms at 1080 lines, ~92 % card busy (18 fps) |

At the launcher's default their dynamic resolution **sat at 1080 lines** in
the measured run (`d3d12/docs/findings.md`, 2026-11-29): 2.07 Mpx, 1.8x fewer
pixels than our 3.72 Mpx. Their output is also 2.25x smaller. That is part of
the gap; the prior evidence does not make it the runtime's 2x. Their own A/B of 1080 against 1440 lines
(`findings.md`, 2026-11-28: 85.7 ms at 10,200 draws with the card 81 % busy,
against 95-104 ms at 99 %) puts the setting at 10-15 %, not a factor of two:
at 1440 lines both their card and their processor are at their limit, and the
frame is 57 ms plus 2.0 us a draw (44.5 plus 2.2 at 1080), so what is left is
per draw and per command. In prior runs this PC's own 1080p arm
(1920x1080 output, `VICTORY_RENDER_SCALE=1.0`, 2.07 Mpx drawn) cost the same
frame as 4K (`kalaga/presets.py`, `_SERIES_X_4K`: 6-8 fps against ~6, the CPU
the wall), and the card was ~95 % busy at ~113 ms at the boat whatever the
pixels. Their card does **more draws** in 56 ms. The prior evidence pointed at
the runtime's cost per command and per copy, not the resolution; the
pixel-matched A/B (below) confirms the equal-pixel setting, while the 2.07
Mpx dynamic arm was unmeasured then; since 2026-12-02 it is rdna 0153, the
retail preset: 9.9 fps against quality's 7.2 (`docs/retail-preset.md`).

The A/B against the **pixel-matched** arm (2560x1440 output at 1.0, 3.69 Mpx)
ran; [the measurement](#measured-here-what-we-took) below carries it, with the
HUD at both settings. The **Leonida-like dynamic** arm (the title's own
upscaler, 1080-1440 lines, 2.07 Mpx at its floor) was unmeasured here; it
is rdna 0153 now, the retail preset (`docs/retail-preset.md`).

## Ranked: their measured changes, and whether we have them

Gains are theirs, on their hardware, as their findings state them. "Have"
means our tree already contains an equivalent (the switch/files say where);
"ported" means this turn's patch. We did not re-port what we have, and we did
not port what our own `docs/performance.md` measured slower here (barrier
narrowing, wave32, the upstream VIctory-RDNA batch).

| # | What (mandy switch / finding) | Measured gain (theirs) | Ours | Files it maps to |
|---|---|---|---|---|
| 1 | Copies in the card's memory settled instead of merged under flights (`LEONIDA_MERGE_CARD_COPIES`, b1ef6eac3) | **-52.8 ms a frame** (their headline) | **Have**: `VICTORY_RELAY=2`, `VICTORY_RELAY_COPY=1`, `VICTORY_CARD_STEPS=2` in `rx7600-rdna-quality` (the relay merges title bytes under flights' writes and copies in the card's memory) | `crates/victory-gpu/src/host.rs` (relay, `Step::Placed`), `host/card_steps.rs` |
| 2 | A copy at its place in a list is the title's own when no flight declares its destination (`LEONIDA_PLACED_TITLE` + `LEONIDA_PLACED_UNDECLARED`) | -44-48 ms of the submitting thread at the save; 73.9 vs 88.5 ms in the phase comparison | **Not ported.** Our `VICTORY_FILL_TITLE` is the fill-side analogue (off; measured 88.8 vs 100.5 ms standing here), not the placed-copy side. Candidate, needs its own A/B | `host.rs` `fill_is_titles`/`late_blocked`, `host/place.rs` |
| 3 | Small upload/shared buffers in pooled 64 MiB blocks (`LEONIDA_SMALL_BUFFER_POOL`) | -1.5 ms walking, -0.66 standing; list threads' buffer making 238 -> 14.5 ms/s | **Partial**: rdna 0147's read-back pool serves 98.7 % of 40,112 asks; its upload pool serves 0 of 7,567 (shared buffers are not pooled). Candidate for the shared path | `crates/victory-gpu/src/churn.rs`, `host.rs` `shared_buffer`/`upload_buffer` |
| 4 | Heap buffer spans kept indexed (`LEONIDA_INDEX_HEAP_SPANS`) | -1.6 ms standing; ~-5 ms on the RX 6800 | **Have, stronger**: rdna 0143 `VICTORY_TABLED_ALL` took our heap pass 16.9 -> 2.1 ms | `crates/victory-gpu/src/host.rs` |
| 5 | Indirect records batched into longer executions (`LEONIDA_INDIRECT_BATCH=4`) | -2.1 ms | **Have**: rdna 0129 `VICTORY_INDIRECT_MERGE=2` (ours: +11-12 % at matching draws, ~1,200 of ~4,250 records windowed) | `crates/victory-gpu/src/host/card_steps.rs`, `host.rs` |
| 6 | Direct texture-to-texture alias copies (`LEONIDA_ALIAS_DIRECT`) | -2.6 ms a frame; card copy 1.9-2.0 instead of 3.6 ms | **Ported, 0150** (`VICTORY_ALIAS_DIRECT=1`, off) | `crates/victory-gpu/src/texture.rs` |
| 7 | Copies refreshed ahead forgotten only where a title write may change them (`LEONIDA_COPY_SCOPED`) | -0.76/-0.86 ms RTX 4060 Ti; 2-3.4 ms RX 6800 | **Ported, 0151** (`VICTORY_COPY_SCOPED=1`, off) | `crates/victory-gpu/src/host.rs` |
| 8 | Store beside the write, not through the copy (`LEONIDA_STORE_BESIDE`) | -1.7 ms walking, -2.36 at 1080 | **Have, off**: `VICTORY_STORE_BESIDE`; not measured here | `crates/victory-gpu/src/titlewrite.rs` |
| 9 | Remap spans in 16 MiB sections (`LEONIDA_SECTION_MB=16`) | -20 ms before, -1.3 after | **Have in another form**: `VICTORY_WINDOW_KB=256` + tails (rdna 0100), the same -1.3 ms level; our no-op remap skip found 0 of 1.9 M remaps already in place at the boat | `crates/victory-gpu/src/inplace.rs`, `churn.rs` |
| 10 | Lists closed ahead on a recycle thread / kept by list (`LEONIDA_CLOSED_AHEAD`, `LEONIDA_KEEP_BY_LIST`) | -1.3 ms | **Have in another form**: our lists are reset outside the submission lock (`HostList::reset_recycled`, `VICTORY_LATE_WAIT`); `keep` already takes the resource once | `crates/victory-gpu/src/host.rs`, `list.rs` |
| 11 | Texture hash backoff: a texture unchanged four turns is hashed 1 in 16 (`LEONIDA_TEXTURE_HASH_BACKOFF`) | -1.67/-0.76 ms | **Not ported**: a texture change may show up to 16 frames late; a picture risk we did not take without a tour | `crates/victory-gpu/src/texture.rs` |
| 12 | `LEONIDA_ENTRY_ONCE` (a bind identical to the last is skipped) | -0.55-0.7 ms | **Not ported**: our bind path already checks the pipeline's own state; the remaining duplicate-bind win is small | `crates/victory-gpu/src/host/pipeline.rs` |
| 13 | Batch kept per thread instead of made anew (`LEONIDA_BATCH_KEPT`) | -0.28/-0.35 ms | **Not ported**: small; our `Batch` tables are cleared with their room | `crates/victory-gpu/src/host.rs` |
| 14 | Alias views read in place through a castable format (`LEONIDA_ALIAS_CAST`) | -1.3 ms card | **Deferred**: needs `CreateCommittedResource3`/`CreatePlacedResource2` and relaxed format casting (`ID3D12Device10`); a larger change than this turn's two ports | `crates/victory-gpu/src/resource.rs`, `texture.rs` |
| 15 | Their dynamic-resolution launcher (1080-1440 lines, fc48622c2) | not a runtime switch; the setting behind their 2.07-3.69 Mpx | **Ported as rdna 0153**: `VICTORY_RENDER_SCALE_MIN` writes the title's own floor, the launcher's mechanism; measured at 9.9 fps against quality's 7.2 -- `docs/retail-preset.md` | `crates/victory-loader/src/resolution.rs`, `kalaga/presets.py` |

More submitting-thread ports in the same findings, smaller and taken or not on their own merits:

| What (mandy switch / finding) | Measured gain (theirs) | Ours | Files it maps to |
|---|---|---|---|
| A list's fronts found once at its close (`LEONIDA_LIST_FRONTS`) | -0.81 ms of the submitting thread | **Have**: `scan_fronts`/`list_front`, joined with `VICTORY_JOIN_PARTS=8` | `crates/victory-gpu/src/host.rs` |
| Fronts joined without a table of their copies (`LEONIDA_FRONTS_LEAN`) | -0.68 ms | **Have**: `join_fronts`/`join_keys` join the keys without a map | `crates/victory-gpu/src/host.rs` |
| A submission's bytes copied beside the recording of their list (`LEONIDA_SEND_TAKE_BESIDE`) | -0.54 ms | **Not ported**: our send takes the copies under the list's lock; the remaining overlap is small | `crates/victory-gpu/src/host/send.rs` |
| List scratch in the card's own memory (`LEONIDA_SCRATCH_CARD`) | -1.70 ms moving, -0.92 standing | **Blocked here**: this PC's card reports no `D3D12_HEAP_TYPE_GPU_UPLOAD` (the PCIe chat's measured fact), so the BAR path already falls back; not portable to this machine | `crates/victory-gpu/src/host.rs` `scratch` |
| The 32-bit heap's GPU read-only parts left out of declared shader writes (`LEONIDA_GPU_READ_ONLY_NO_BACK`) | -0.76 ms; 1,340 MB a frame were declared there | **Not ported**: our `Shadow::gpu_writes` declares a whole heap range; the five-part class split is title-specific and would need its own picture check | `crates/victory-gpu/src/shadow.rs` |

Measured slower or no gain, so skipped (their finding / ours):
barrier narrowing and barrier merges (theirs: no gain; ours: 7.00 -> 6.40 fps
when narrowed, so not taken), wave32 (ours: 7.70 -> 6.20 fps with it on),
wide-half forms (theirs: slower), copy-back elision (`LEONIDA_COPYBACK_ELIDE`:
446 vs 21.7 ms in their run), card windows (`LEONIDA_CARD_WINDOWS_MB`: 57.0 ->
66.2 ms), bake-ahead (no frame change), batch descriptors (no frame change),
and the upstream VIctory-RDNA batch (measured slower here).

## What we ported, and why these two

Both are narrow, behind an off switch, and testable on WARP without the game:

- **0150 `VICTORY_ALIAS_DIRECT`** (`texture.rs`): when a placed view's texture
  is R32_UINT/R32_SINT (42/43) and the view reads it as R9G9B9E5 (67), the
  copy is one `CopyTextureRegion` from texture to texture instead of two
  copies through a buffer of the texture's size, with two barrier pairs and
  the buffer's memory. Same texels, one 32-bit word each. Their card's copy
  went 3.6 -> 1.9-2.0 ms; the frame -2.6 ms. Our test compares the read-back
  bytes with the buffer path's, on WARP, and counts the direct copies.
- **0151 `VICTORY_COPY_SCOPED`** (`host.rs`): a title buffer copy or a placed
  copy writes a known range; only the copies brought up to date ahead whose
  spans that range (or a 64 KiB page shown elsewhere of it) touches are
  forgotten. Every other copy stays refreshed. Their RX 6800: 2-3.4 ms of the
  submitting thread; RTX 4060 Ti: 0.76-0.86 ms. Ours requires
  `VICTORY_ASK_ONCE` (the default), whose one asking and write notes are what
  make the kept copies valid; a step that runs our code still forgets all.

Neither is in `rx7600-rdna-quality` until the A/B below proves it.

## Measured here: what we took

**One valid pixel-matched A/B in game, not the title's dynamic arm.**
`scripts/bench.py ab` (a warm-up, then A B, 900 measured frames each, the
same tape and the head-to-head's data copy, not restored between launches):

| Arm | fps | Card busy | Preparing | Draws a frame |
|---|---|---|---|---|
| 4K (`rx7600-rdna-quality`, 3840x2160 at 0.67) | 4.21 | 93 % | 14.1 ms | 3,801 |
| 1440p (2560x1440 at 1.0, fixed 3.69 Mpx) | 4.31 | 85 % | 25.7 ms | 2,981 |

Both arms draw about 3.7 Mpx, so this prices **pixels at equal internal
resolution**, not Leonida's dynamic setting (its floor is 1080 lines,
2.07 Mpx). That arm is **still unmeasured on this build**; it is the retail
preset's (rdna 0153, `docs/retail-preset.md`). The pixel-matched
1440p arm is **2.3 % faster** on the bench's frame window, but the old
last-25-lines metric says **9.8 % slower** (4.10 against 3.70), so the
direction is not stable. One run each: the bench's own allowance is **0.00
fps** and it says **not proven**; the two arms are 0.10 apart, and the boat's
historical level range is 5.6-8.5 fps. The diag binary was built at 20:00,
before the fixes in 54c02358/f711115c; both arms run with the switches off,
and the alias-cache source-key change is not in the measured binary, so these
are pre-fix default-path numbers, not the final commits'. The HUD and minimap
stayed correct in both arms: `logs/leonida-4k/frame-3146.png` and
`frame-3170.png`, `logs/leonida-1440/frame-3192.png` and `frame-3216.png`
(the boat, water and bridge; the minimap lower left).

At equal pixels the head-to-head found **ours faster**: our 1440p at 1.0
5.8/6.6 fps against Leonida matched at 1.2/2.1, and our 4K at 0.67 4.9/5.5
against 1.4/2.2 (another chat, `docs/leonida-h2h.md`). Leonida's own default
sits at its 1080-line floor (2.07 Mpx, 1440p output) and is 10.9/11.2 fps
there; the rest of that default-setting gap is the pixels and how each
runtime scales with them, not the resolution alone. The earlier settings
booking was voided by a relative tape path, and the switch booking by the
wrong data copy (the account picker); the switch booking was then cancelled
to protect this slot. The switches (`VICTORY_ALIAS_DIRECT`,
`VICTORY_COPY_SCOPED`) remain **unmeasured in game** and stay off by default.

## What this says about the 2x

The pixel-matched A/B above has run: at 3.7 Mpx the setting is worth 2.3 %
on the frame window (and -9.8 % on the old metric), not the 2x; the 2.07 Mpx
dynamic arm was unmeasured here; it is rdna 0153 now (`docs/retail-preset.md`). The ranked table's point is that the largest measured items are already
here (the 53 ms relay, list fronts, index spans, indirect batch) or
blocked/risky (placed title, scratch card, hash backoff), and the two ports
are ms-scale. If the default-setting 2x is real on this PC, it is not one switch and not
the runtime alone: the pixels (2.07 against 3.72 Mpx) and how each runtime
scales with them, plus the per-command and memory costs, all sit in it. At
equal pixels the parallel head-to-head found ours faster (another chat's
`docs/leonida-h2h.md`).

## What we did not port, and why not

The ranked table's "not ported" rows are the answer in detail. In short: the
biggest single item they measured (settling copies in the card's memory, 53
ms) is the relay we already run; the next (placed copies treated as the
title's, 20-48 ms of the submitting thread) is real and still open, but it
changes when a copy is taken for the title's own and needs its own picture
tour; the small-buffer pool is half-covered by our read-back pool and needs
the shared-buffer path; the rest are 0.3-1.7 ms each, blocked on this PC, or
measured slower here (barriers, wave32). None of them is a 2x switch; the pixel-matched setting was
worth 2.3 % (frame window, not proven), and the dynamic arm is rdna 0153 now
(`docs/retail-preset.md`).
