# The CPU half of the Leonida gap: where our 110-116 ms prepare went (rdna 0148, 2026-12-01)

`docs/leonida-h2h.md` measured ProjectLeonida/mandy's own D3D12 runtime preparing a frame in
39-70 ms where this runtime's submitting thread needed 110-116 ms at the Chapter I boat, and put
"understanding why their submit thread is three times cheaper" above any single switch. This is
that bisect, and the port that closed most of it.

**Answer: 43-55 % of our prepare was the snapshot pass, copying 215-242 MB a frame of title-buffer
copies that the 512 MB card-buffer cap had turned away from the card. Leonida keeps 1,167 MB of
those copies on the card and snapshots 2 MB a frame. rdna 0148's live-budget cap - an eighth of the
card's budget in play, clamped 512-768 MB - moves 28-32 more copies (507-506 -> 753-767 MB of title
copies; the host line counts 80 MB of windows too) to the card, and on the same commit (two builds of it), the same
save and the same preset the snapshots fall from 51.7-57.8 to 1.5-3.2 ms, preparing from
104.3-112.4 to 31.6-32.3 ms, the frame from 199.3-203.8 to 140.7-155.1 ms, and the frame rate from
4.9-5.0 to 6.4-7.1 fps (two full live arms, both above both base arms; a shorter repeat agrees on
the mechanism).**

## How the split was read

`python scripts/h2h.py phases <logs>` reads the runtime's "preparing per frame" line over the same
window the head-to-head used (the 240 s from world+60 s) and prints each phase's median. It was
written for this bisect; four tests are in `tests/test_h2h.py`, and the existing `table` and `read`
output is unchanged. The medians are per phase and do not add to the frame's prepare median (each
is separately ranked); the `preparing` column below is the frame line's own median.

| run | setting | ask | put | lists' steps | of them refreshes | snapshots | card copies | sending | flights | heaps | share of the named phases | preparing |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| vp-quality-1 | ours, 4K output at 0.67 | 13.6 | 3.1 | 35.9 | 23.5 | 51.7 | 1.9 | 1.8 | 9.8 | 4.5 | 48 % | 115.5 |
| vp-quality-2 | ours, 4K output at 0.67 | 13.8 | 3.2 | 35.2 | 22.9 | 50.5 | 2.0 | 2.0 | 7.0 | 3.9 | 47 % | 111.8 |
| v1440-1 | ours, 1440p out and drawn | 13.3 | 2.6 | 35.0 | 23.4 | 45.0 | 1.7 | 1.8 | 4.8 | 4.6 | 45 % | 105.1 |
| v1440-2 | ours, 1440p out and drawn | 14.6 | 2.1 | 34.9 | 23.6 | 43.0 | 1.8 | 2.0 | 3.3 | 4.1 | 44 % | 100.5 |
| lp-match-1 | Leonida, 4K at 0.667 | 6.0 | 5.2 | 38.9 | 23.4 | **0.5** | 6.0 | 1.7 | 182.3 | 13.8 | 1 % | 65.4 |
| lp-match-2 | Leonida, 4K at 0.667 | 5.9 | 5.6 | 35.1 | 19.0 | **1.1** | 5.9 | 1.8 | 120.6 | 5.8 | 2 % | 55.9 |
| lp-def-1 | Leonida, 1440p dynamic (2.07 Mpx) | 5.1 | 3.7 | 15.8 | 7.5 | **0.0** | 4.7 | 1.6 | 6.5 | 1.7 | 0 % | 39.4 |
| lp-def-2 | Leonida, 1440p dynamic (2.07 Mpx) | 5.1 | 4.1 | 16.2 | 7.7 | **0.0** | 4.9 | 1.6 | 6.3 | 1.7 | 0 % | 40.5 |

The share column divides by the six named phases, not by `preparing`; snapshots/`preparing` is
42.8-45.2 % across the table's four ours arms; 55.4 % in the A/B's 512 MB base arm (`cb-base-1`). `flights` is not a like-for-like phase: the two runtimes use the
field differently, and Leonida's 120-182 ms is not part of the answer.

The split is unambiguous. **The snapshots are the only phase that differs by an order of
magnitude**: 43-52 ms on ours, 0.5-1.1 ms on Leonida at the same pixels, 0.0 at its dynamic setting.
The lists' steps (35-39 ms) and the write-watch ask (6-14 ms) are the *same work* on both, and
ours is **8 ms slower at the ask** (13.6-13.8 against 5.9-6.0 ms). So ~45-50 of the ~65 ms gap at
pixel-matched settings is the snapshot pass; the rest is the ask and smaller items.

## What the snapshots are copying

The snapshot system is this runtime's write tracking: before a submission's lists go to the card,
every byte of title memory its shaders may write is copied into a snapshot, so that after the card
runs the bytes that changed can be told and put back. `docs/performance.md` priced it at 239.3 MB a
frame in 28 title-buffer copies at this preset. Those copies are the card's mirror of the title's
buffers; when one does not fit under `VICTORY_CARD_BUFFERS_MB`, **the buffer is not mirrored on the
card and every one of its written bytes is snapshotted on the host instead** - per frame.

In the head-to-head's 4K window the cap was full: **507 of 512 MB of title-buffer copies on the
card** (`vp-quality-1`; 506-507 in the A/B's base arms), and 13 buffers / 42 MB were visibly turned
down by the live-budget path in `vp-quality-1` (10 in `vp-quality-2`). The snapshot back line
compares **215-242 MB a frame in 26-30 copies** (`vp-quality-1`'s last line 215.0 MB/26; the A/B
base's 241.8 MB/30), and `docs/performance.md`'s 0143 account prices the peak at **239-240 MB in 28
copies**. Leonida's matched arm held **1,167 of its 1,536 MB** of card copies, at 64 KiB
granularity, and compared **2.0 MB in 12 ranges** a frame. So the cap was not a memory saving for
us; it moved the same bytes from the card to the CPU's copy pass, every frame, at 4.5 GB/s across
four threads.

## The port: rdna 0148, live-budget card-buffer cap

rdna 0148 (`crates/victory-gpu/src/vram.rs`, from nathanbzrr's RAZDA4A-XEN #1) re-reads
`DXGI_QUERY_VIDEO_MEMORY_INFO`'s local budget while the title plays, at most once a second, and
sizes the three policy numbers from it on the 8 GB tier: textures 65 %, targets a third of it
clamped 1,024-2,048 MB, **card-buffer copies an eighth of it clamped 512-768 MB**. The 12, 16 and
large tiers keep their numbers, and the three `VICTORY_*` switches still win over the policy.

It landed on a fresh worktree of the play build, `D:\VIctory-RDNA-livebuf` (branch `livebuf`, from
`kalaga-prs` f87c33f), as commit **4c770909**, applied clean with `git am -3`; `cargo test -p
victory-gpu vram` passes 4/4. With `rx7600-rdna-quality` the only number that moves is the
card-buffer cap, because the preset fixes `VICTORY_TEXTURE_BUDGET_MB=4608` and
`VICTORY_CARD_ROOM_FOR_TARGETS_MB=1536` and deliberately leaves the card-buffer cap to the policy
(`kalaga/presets.py`). The policy is left to `rx7600-rdna-quality` (and its `+safe` retry) only; every other 8 GB preset, `+safe` included, pins the old 512 MB cap until it is measured. The log says so:

```text
card buffer limits live_budget_mb=7365 card_buffers_min_kb=1024 card_buffers_max_mb=768
card buffer limits live_budget_mb=6051 card_buffers_min_kb=1024 card_buffers_max_mb=756
```

The base arm of the A/B pins the old value with `VICTORY_CARD_BUFFERS_MB=512`; the live arm leaves
it unset. That is the only difference between the two arms.

## The A/B

One commit (two builds of it), one save, one preset, the Chapter I boat, 4K output at 0.67 (3.69 Mpx), window
[world+60 s, world+300 s]. Base and live alternate; each launch restores the same data copy. The
second live launch sat on the title's first-run legal notices (39 draws at 30 fps) and was killed;
the second base ran after it. A fifth, shorter live arm (`cb-live-3`, 180 s) repeated the
mechanism, and a sixth (`cb-live-4`, the shipped play binary, the full 300 s window) closed the
2x2.

| arm | cap | fps | draws | frame | preparing | snapshots | lists' steps | p99 | card busy | title copies on the card | VRAM in use / budget |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| cb-base-1 | 512 MB | 5.0 | 3,885 | 199.3 ms | 104.3 ms | 57.8 ms | 27.5 ms | 865.8 ms | 86 % | 65 copies / 507 of 512 MB | 7,868 / 6,096 MB |
| cb-base-2 | 512 MB | 4.9 | 3,405 | 203.8 ms | 112.4 ms | 51.7 ms | 34.7 ms | 907.7 ms | 81 % | 68 copies / 506 of 512 MB | 7,887 / 6,227 MB |
| cb-live-1 | live (756 MB) | **6.4** | 3,857 | **155.1 ms** | **32.3 ms** | **3.2 ms** | 16.4 ms | **387.9 ms** | 89 % | 96 copies / 753 MB (cap 756) | 8,374 / 6,075 MB |
| cb-live-4 | live (768 MB) | **7.1** | 3,836 | **140.7 ms** | **31.6 ms** | **1.5 ms** | 17.0 ms | 1,215.9 ms | 88 % | 97 copies / 767 MB (cap 768) | 8,174 / 6,367 MB |

The `host copies in the card's memory` line counts ~80 MB of windows on top (587, 833 and 847 MB); the
residency line's `title buffer copies on the card` is the 506-767 MB above. The base pair reads close (5.0/4.9 fps, 0.1 fps and 4.5 ms apart) even though the camera drifted
(3,885/3,405 draws); the snapshots are 6.1 ms apart and the 65-68 copies hold 506-507 MB. The live
arms hold **28-32 more copies and 246-261 MB more on the card** (753/767 against
506-507), snapshots **94-97 % less** (1.5-3.2 against 51.7-57.8 ms), and preparing falls by 72-81
ms. The frame falls by 44-63 ms, not all of that, because part of the prepare had been overlapped
with the card - and the card is now the wall: 88-89 % busy against 81-86 %, with ~124-138 ms of card
work in a 141-155 ms frame. That is why the win is 28-45 %, not the 80 ms the prepare gap
suggested: the CPU was ahead of the card for part of the frame even before the port. The p99 is
not consistently better: live-1's falls to 388 ms, but live-4 has one 1.2 s frame (p99 1,216) -
the median is the robust number.

The repeat arm (`cb-live-3`, the same config, a 180 s after-world window) reads over 60-180 s
against the two base arms over that same sub-window:

| 60-180 s | fps | draws | frame | preparing | snapshots | p99 | card busy |
|---|---:|---:|---:|---:|---:|---:|---:|
| cb-base-1 | 4.2 | 2,458 | 240.5 ms | 105.9 ms | 47.4 ms | 865.8 ms | 57 % |
| cb-base-2 | 4.3 | 1,409 | 235.2 ms | 90.0 ms | 44.1 ms | 907.7 ms | 52 % |
| cb-live-1 | 5.7 | 2,349 | 175.9 ms | 41.6 ms | 3.0 ms | 387.9 ms | 80 % |
| cb-live-3 | 4.9 | 1,840 | 205.7 ms | 33.0 ms | 1.3 ms | 426.3 ms | 72 % |

The mechanism repeats exactly: 94 copies / 838 MB on the host line (753 MB of title copies +
windows), snapshots 1.3 ms (4 % of the prepare), the cap line at 755 MB. The frame gain is smaller
in this earlier window (4.9 against 4.2-4.3 fps) because it is less card-bound (52-57 % busy in the
base arms) and the camera is at a different point of the chapter; the prepare is still cut by
57-73 ms and the live p99 is half the base's. Over the full window, where the boat is, the gain is
the 28-45 % above.

The two full live arms close the one-run caveat: 6.4 and 7.1 fps, both above both base arms
(5.0/4.9), a paired gap of +1.4 to +2.2 fps. The live pair spans 0.7 fps (scene, card drift, and two
builds of the same commit) and
the base pair 0.1, so the direction is a paired result, not a single launch; the exact gain
(28-45 %) still depends on the window and the scene. The mechanism is what every live arm repeats:
1.5-3.2 ms of snapshots against 51.7-57.8, 753-767 MB of title copies against 506-507, and the same
31.6-32.3 ms prepare.

VRAM is the price: 8,174/6,367 and 8,374/6,075 MB in use (1.8-2.3 GB over, against 1.7-1.8 GB
over in the base arms). Those are the full-window live arms; the 60-180 s repeat read 7,771/6,224
because the earlier scene had streamed less, and no other scene or 8 GB preset was measured with
the policy. The card is 8 GB, the title's own budget is 6.1 GB, and every arm here is over it; the
live arms are 0.04-0.53 GB further over. There was no device removal and no crash in the 370 s window, and the policy's
target reserve is untouched, but this is a real trade and the reason the switch stays a policy with
an escape hatch (`VICTORY_CARD_BUFFERS_MB=512`), not a hard-coded 768.

## What this does and does not explain

- **It explains the CPU gap.** Our prepare is now 31.6-32.3 ms at 3.69 Mpx, below Leonida's 55.9-65.4 ms
  at the same pixels and below its 39.4-40.5 ms at 2.07 Mpx. The head-to-head's "three times
  cheaper submit thread" was mostly a card-buffer cap: once the copies fit on the card, the
  snapshots that dominated our prepare are gone.
- **It does not explain the rest of the head-to-head's 2.5-3.5x in our favour at equal pixels.**
  That ratio is the card, not the CPU: Leonida's frames are 445-690 ms at 3.69 Mpx (p99 1.4-1.8 s)
  where ours are 155-204 ms (p99 0.4-0.9 s), and at the boat our card is the longer half of the
  frame after the port. Fixing our prepare cannot make our GPU path slower; it makes our CPU stop
  waiting on the card.
- **The remaining CPU work is the lists and the ask** (16.4 + 7.6 ms in the live arm). Cutting
  those is the next CPU project, but at 89 % card busy at the boat it would not move this frame;
  the earlier `docs/performance.md` finding (a CPU cut only shows when preparing outlasts the card)
  applies in reverse here.

## The state of it

- Worktree `D:\VIctory-RDNA-livebuf`, branch `livebuf`, commit `4c770909` (rdna 0148 on
  `kalaga-prs` f87c33f); binary `target\x86_64-pc-windows-gnu\diag\victory.exe`, built with the
  GNU toolchain.
- The play tree `D:\VIctory-RDNA` (branch `kalaga-prs`) fast-forwarded to 4c770909 on 2026-12-01,
  and its `diag` binary was rebuilt from it (`target\x86_64-pc-windows-gnu\diag\victory.exe`,
  105,856,275 bytes). The shortcut runs the **release** profile, and that
  binary was still the 2026-11-29 build; it was rebuilt from 4c770909 at 11:35
  (`target\x86_64-pc-windows-gnu\release\victory.exe`, 59,397,369 bytes), and both
  live-policy log strings are in it, so the play shortcut launches the policy build too and
  not just the benchmark binary.

  A 50 s release run on the playcheck save copy (2026-12-01 11:48,
  `logs/victory-20261201-114815.log`, via `logs/rdna-config.releasecheck.toml`) stayed at the account picker and logged
  `card_buffers_max_mb=768` at `live_budget_mb=7365` and the fixed 4,608 MB texture
  cap; it timed out at 50 s as intended, with no device removal. The release
  initializes the policy, not just the diag; the in-world proof is the diag's
  `cb-live-4` A/B. 4c770909 changes no shader files, so no `kalaga prepare` was
  needed.

  The A/B binary was this commit's build in the worktree; the play binary is
  the same source. The shipped diag binary was then launched on 2026-12-01 08:38-08:42
  (`logs/h2h-playcheck.log`, 254 s): it ran to the boat (4,239 draws a frame at the end), no device
  removal, with the policy line's 768 MB clamp at the 6,363 MB live budget and 762 MB of title
  copies on the card. Its 5.1 fps / 195.6 ms window is the earlier, heavier part of the intro and
  is not a second A/B measurement. The same shipped binary was measured at the boat over the full
  window as `cb-live-4`: 7.1 fps, 140.7 ms, 31.6 ms preparing, 767 MB of title copies, no device
  removal.
- Runner `scripts/measure-cardbuf.sh` (A/B) and `scripts/measure-cardbuf-live3.sh` (the repeat);
  configs `logs/rdna-config.cb-*.toml`, logs `logs/h2h-cb-*.log`, results
  `logs/h2h-results/cb-*.json`.
- The bisect reader is `python scripts/h2h.py phases`; `--window-after`/`--window` read any
  sub-window (the live-3 repeat uses 60-180 s).
- The old cap is one env line away: `VICTORY_CARD_BUFFERS_MB=512`; the new numbers print in the
  `card buffer limits` and residency lines.
