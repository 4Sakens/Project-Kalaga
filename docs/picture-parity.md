# Picture parity with the console

What the retail preset draws, what it does not, and why. The comparison is the
title's own picture on this card at the retail preset against the console's
render path as documented in `docs/ray-tracing.md`, `docs/retail-preset.md`,
`docs/leonida-h2h.md` and `docs/leonida-compare.md`. There is no console
capture in this repo and none was available to this chat: a difference below is
called a defect only when the pass responsible, the format or the switch that
causes it could be named. "Not seen" means the stills did not show it; it does
not mean it is absent.

## The scene set

One save copy (`logs/pc-data-retail-pristine`), one scripted key set
(`logs/gen-retail-configs.py`), retail preset `rx7600-rdna-retail`, 3840x2160
output (captures written at 1920x1080), the user's own play overrides (`VICTORY_AMBIENT_SPECULAR=0`,
`hdr=false`, `fsrQuality=0`). Two 520 s bookings on the same save:

| scene | where | what is in it |
|---|---|---|
| boat cockpit, open water | `caps-base/frame-3408..3544`, `caps-fix/frame-3405..3544`, `caps-r2/frame-4045..6429` | the opening boat before the bridge: hull, two engines, seat, two crew, the bridge span, sun glitter, the mission card |
| shoreline | `caps-r2/frame-3037..3061` | the beach walk: sharp "LORETA" shirt, mangroves, near-bush depth of field, shore water |
| face close-up in a cutscene | `caps-r2/frame-2077..2397` | Lucia in the prison, warm shaft from the left, hair strands, eye moisture, scar. The request's Jason close-up was not reached in 520 s; this is the save's prologue cutscene |
| HUD and prompts | `caps-base/frame-3536` (card, `LIFE`), `caps-r2/frame-592` (account picker) | the title's own UI, PC key caps on |
| night | not reached | the save's script reaches the boat in daylight inside 520 s; night is later in the story |

`caps-base` is the series through 0166; `caps-fix` is 0167 (this chat's patch)
on the same save, keys and overrides. `caps-r2` is the retail-preset run of
2026-12-02 (`logs/retail/caps-r2`, 706 frames to 6429).

## The defect table

| scene | defect | pass responsible | why ours differs | fix | cost | status |
|---|---|---|---|---|---|---|
| boat, shore | no reflection of the bridge, the mangroves or the boat in the water; the surface is a turquoise gradient plus a sun-glitter column (`crops/water-under-bridge.jpg`) | the title's traced reflections: the ray-tracing structure builder and its screen-space resolve, over the water layer (the resolve's hash was not decoded; the builder's stages are the ones logged `DROPPED ... off`) | the builder is off by design at the retail preset (`dropped 151-464/frame ... the ray-tracing structure builder's (off by design)`), so the traced pass has no scene to trace; the alpha water is not covered by the title's opaque screen-space fallback; the user's `VICTORY_AMBIENT_SPECULAR=0` also removes the cheap ambient estimate | none at the preset. The root switch is the builder/RT path (`rx7600-rdna-bestlight`); it was measured at **24-45 %** (8.90/9.30/10.93 -> 6.05/7.10 fps, `docs/ray-tracing.md`) and its light was not settled across two identical runs | +24-45 % frame time | **open, a measured trade-off, not a translation bug.** The console's advantage here is hardware RT the preset does not buy. The cheap A/B (specular 1) and an RT-on boat frame were not captured in this chat: the slot queue was three deep (one holder, 130- and 90-minute bookings waiting); the exact arm is in "Next measurement" |
| boat, early world | compute pass `39f0e9aeb156a61c` (pipeline `0743af219ca9056114e8d5aa6f099523`) refused ~1/frame through the run: 75 logged lines: 74 at 0.8-1.2/frame and one at 0.1, the last at 02:55:11 at 0.9 (`dropped 0.9/frame without a host pipeline: refused [compute 39f0...]`) | an indirect compute pass of 2040x1x1 groups, rooted in title constants and views into one 64 MB placed buffer, dispatched 1x/frame beside the builder's stages | a `warm-bad.txt` line from **2026-11-28** reads `0743af... hung for 180 s`. It predates fingerprints and the JOIN fix; 0163 made such a line permanent, so the driver's compiler was never asked again | **rdna 0167**: a line with no fingerprint is a hint, tried once per run; a crash or timeout writes a line under this translator and driver, which is skipped as before. Pinned lines are unchanged; `victory warm` reads them the same way | 0.19 s this run (the pipeline library already held it); 88-149 s cold in the background. Fps is unchanged at this preset (matched boat windows 8.6-10.8 base against 8.7-10.8 fix). The GPU time swings 0-16.6 ms (median 3.5) in the base against 0-16.7 ms (median 5.8) in the fix: a +2.3 ms median inside the scene and run spread, not a matched-window delta; the frame is CPU-bound (38-44 ms preparing), which is why the pass does not move it. The stage-10 handoff measured the same pass at **85 ms of a 4K frame** when made; that does not reconcile with this run's total GPU time and needs a matched A/B | **fixed and checked in the game**: retried at 03:12:50, host pipeline made 0.19 s later, first bind frame 1836, no `refused` line in the run. No visible change at the boat (mean pixel difference 8.14/255 with luma 157.1 against 157.2, explained by the water moving between the two captures), so what it draws is not visible in this scene |
| all | soft picture at 0.5 render scale | the title's own dynamic resolution at its 0.5 floor, bilinear upscale, FSR off (`fsrQuality=0`) | the runtime is 8.6-10.8 fps at this preset here; the title drops to the floor it was given to keep its frame, and the user's settings turn FSR off | none in the picture path. The floor is 0153's patch; the real lever is frame time | n/a | **open, performance-driven.** The captures are soft against the console's 4K output; no sharpening or ringing seen |
| cutscene face | none seen: pores, brow and eyelash hairs, eye moisture and the scar survive; shadow side is grainy but not banded | the skin/hair shading and TAA | - | - | - | **no defect found.** Laplacian variance 32.0 on the face against 24.6 on the smooth background |
| cutscene wall, sky | no banding | SDR presentation, dithering | - | - | - | **no defect found.** Sky: 19-36 levels over 600 px, row-mean steps <= 1.06. The light shaft: 7 levels over 600 rows, mean step 0.204, one step > 1.5 (an edge, not a band). `crops/shaft-2397-stretch.jpg` |
| loads | white-out held, then black, then fade-in (`caps-r2/frame-2941..2973`, mean luma 217.7; `3261..3389` black) | the title's load transition | it is a fade the title holds while streaming; frames differ but luma is nearly constant, and it ends in a fade-in | - | - | **not a defect** (not a tonemap or exposure bug) |
| HDR | none for this user | SDR presentation | `settings.xml` has `<hdr value="false"/>`; the log says `HDR mode: disabled (SDR presentation) preference=0` | - | - | **not a defect here.** An HDR display would need its own check |
| boat engines, hull | no blurry texture or LOD seam seen; the "225" decals are crisp, AO sits under the seat and along the hull line | texture streaming, the texture budget | - | - | - | **no defect found in the stills.** LOD pop needs motion, which stills cannot show |
| shadows | the face's shadow edge is clean and the boat's seat/hull AO is present; no wrong or doubled shadow seen | the title's shadow map and contact AO | - | - | - | **no defect seen in the stills.** The water gets no contact darkening from the boat, which is the reflection row's gap |
| AO | present under the seat and along the hull line; no AO popping in the pairs | the title's AO | - | - | - | **no defect seen** |
| fog and volumetrics | the prison shaft and the dusty backlit walk (`caps-r2/frame-1781, 2717`) read as haze and shafts; no banding in either | the title's volumetrics | - | - | - | **no defect seen** |
| gamma | mid-tones and blacks look right in the boat and face crops; the white-out is a fade, not a gamma step | SDR presentation | - | - | - | **no defect seen**, but there is no console frame to compare a curve against |
| sharpening | no ringing or halo on the bridge edge or the "LORETA" shirt; `fsrSharpen=0.2` is not applied because FSR is off | the title's upscaler | - | - | - | **no defect seen** |
| upscaler ghosting | FSR is off (`fsrQuality=0`); TAA grain is visible in the face's shadow side, no ghost trail in the stills | TAA | - | - | - | **not checked in motion**; ghosting needs a moving edge |
| black or flickering surfaces | the engines are dark but keep their decals and highlights; no black surface or flicker between the pairs | - | - | - | - | **no defect seen in the stills**; flicker needs a video |

The one visible picture gap the console has over this preset is the water's
reflections. Everything else in the table is either a load transition, a
performance-driven softness, or was not reproducible in the stills.

## Every refused or skipped pipeline

- **`VICTORY_SKIP_PIPELINES`**: not in the retail preset. The 80-line composed
  config has no such switch, so the 43-hash `docs/amd-skips.txt` list is not in
  play. Its hashes are container ids, not the pipeline cache's keys: 0 of 43
  were found in `%LOCALAPPDATA%\victory\cache\pipelines`, so the list cannot be
  mapped onto a pass from here and no picture claim is made for it.
- **`warm-bad.txt`**: one line, the 0743af timeout above. Fixed by 0167.
- **`dropped N/frame without a host pipeline`**: the base run's only refusal
  was 39f0 (~1/frame through the run; 0.9 at the last boat line). The fix run has none. The
  `dropped 151-464/frame` builder lines are the ray-tracing structure builder,
  off by design, not a host-pipeline refusal.
- **Device methods 0x1c8 and 0x218**: `crates/victory-gpu/src/device.rs` leaves
  both unimplemented; the title calls them (logged up to 16,384 and 2,048
  times) and goes on without the objects they would create. What they would
  draw is unknown; no picture difference has been tied to them.
- **Placed unordered texture views**: 4 views (formats 71/95/98, 128x64 and
  256x256) log `not mirrored (null: writes through it are lost)`. A write
  through such a view is dropped. Which pass writes and what reads it is not
  decoded; left open.

## The fix: 0167, a stale bad line gets one try

`warm-bad.txt` is a crash guard, not a verdict on a translator. The line that
disabled 39f0 was written by an older warm tool as a **timeout** ("hung for
180 s") before the JOIN work, and 0163 then kept it forever because it has no
fingerprint to pin on another build. 0167 splits the file's meaning:

- a line under **this** fingerprint: skipped, as before;
- a line with **no** fingerprint: tried once per run (and logged once), because
  the translator may have changed under it;
- a crash or timeout on that try: written under the current fingerprint, so it
  is skipped from then on.

The before/after in the game:

```
base: 02:46:56 WARN not made: the driver's compiler crashed on it before key="0743af..." shaders=[compute 39f0...]
      02:48:16 ... dropped 0.1/frame without a host pipeline: refused [compute 39f0...]
fix:  03:12:50 INFO a pipeline skipped since before fingerprints is tried again this run key="0743af..."
      03:12:50 INFO host pipeline shaders=[compute 39f0...]
      03:14:19 INFO first bind pipeline=0x23737e92b30 frame=1836 stage="compute" size=71816 hash=39f0...
```

No `refused` line follows in the fix log; `dropped 0 without a host pipeline`
holds through the boat. `crops/boat-base3536-fix3533.jpg` is the pair (base
left, fix right, difference below): the same frame of the same scene, the
water's own motion between the two captures, no new effect.

Tests: `cargo test -p victory-gpu -p victory-hle --lib` on
`x86_64-pc-windows-gnu`: 534 passed / 39 ignored and 188 passed / 3 ignored.
One run of the same suite failed `watch::tests::a_write_through_another_view_is_reported_at_the_guarded_one`
under parallel load; it passed alone and the re-run passed, so it is flaky,
not this patch.

## The series

`0167` was exported from the parity worktree (`D:/VIctory-RDNA-parity`,
commit `6dd9edad` on `650cd6a9`). On a clean `c0d38c34`:

- `git am --keep-cr` of the files in `patches/rdna` **in number order** (145 now; 0168 arrived after this export)
  applies 140 and stops at `0165-Recomp-VICTORY_RECOMP_VERIFY...`, a second
  export of 0164 that does not apply on top of it. So the literal 144-file run
  fails at a pre-existing file, not at 0167 (`logs/parity/series-144.out`).
- Both 0165 files are from parallel branches, not the linear series: `git
  merge-base --is-ancestor` says neither `9f340528` (trampoline page) nor
  `b3667902` (the second verifier export) is in `650cd6a9`; the tip carries
  `e96794be` and `650cd6a9` itself.
- Excluding those two files, **all 142 apply in order through 0167** with no
  output at all (`logs/parity/series-142.out`, 0 bytes); the tip after them is
  this patch. The result is 8 files away from the linear tip (3 insertions and
  237 deletions from the other branches' 0165 work), so the on-disk export is
  not identical to the linear history; that gap predates this patch.
- A `0168-Recomp-a-minidump-...` file appeared in `patches/rdna` after this
  export (another chat's, the number race rule 4 warns about). It does not
  apply on this base and is not part of this change.

The pre-existing duplicate and the branch exports are recorded here rather than
edited: another chat owns those files.

## Next measurement

The one open picture question is the water. One booking, same save and keys,
three arms, the same boat frame each: (1) retail plain (base), (2) retail plus
`VICTORY_AMBIENT_SPECULAR=1` (the preset default; the user's own config sets 0),
(3) `rx7600-rdna-bestlight` (the builder and RT on). Capture the bridge and the
boat's reflection, measure fps per arm, and keep the crops under `logs/`. Arm 2
is the cheap answer if it looks right; arm 3 is the console's own answer at the
price in the table above.

## Reproducing

```
python -m kalaga build --config logs/rdna-config.parity-base.toml --diag
python scripts/gameslot.py run --name parity-base --minutes 12 -- bash logs/parity/run-base.sh
python scripts/gameslot.py run --name parity-fix  --minutes 12 -- bash logs/parity/run-fix.sh
```

`logs/parity/run-base.sh` restores `logs/pc-data-parity` from
`logs/pc-data-retail-pristine`, then launches with `--timeout 520`. Captures
land in `logs/parity/caps-{base,fix}`; every picture stays under `logs/`, none
in the repo. `logs/parity/run-fix.sh` uses `logs/rdna-config.parity-fix.toml`
(identical but for the capture folder). The user's `logs/rdna-config.toml` and
`logs/pc-data` were not touched.
