# Plan: fixing the lighting and graphics

Written 2026-11-24 from the test copy (`D:\VIctory-pc`, fork `main`
`31714de` plus the Project Kalaga patches) at native 1920×1080. All figures are
from the run logs named below.

## What is actually wrong

The models and textures load. Three separate faults make the picture look
wrong:

1. **No indirect light or lamp light.** The game ray-traces its bounce light,
   lamp light and most shadows in its own compute programs. That output does
   not reach the screen, so anything the sun does not hit directly is
   near-black: faces, clothing, interiors. Lamp fixtures glow but light
   nothing around them (cell capture, [shadow-mask-test.md](shadow-mask-test.md)).
   This is most of what looks like “colours are off”. The warm orange cast in
   the prologue is the game's own sunset grade.
2. **About 8 % of draws are dropped.** In gameplay the runtime draws about
   4,860 calls a frame and drops about 380 that have no host pipeline
   (`logs/victory-20261124-200726.log`). The dropped draws come from:
   - the AMD skip list: 43 programs (41 `CS_RaytracingResolve` variants and 2
     meshlet-culling programs), 2–3 draws each per frame;
   - `b22a16a178976e1b`, the transpose utility that gates the prologue light:
     14–28 draws a frame.
3. **Five programs still do not translate** on the fork's newest code:

   | Hash | Kind | Why |
   |---|---|---|
   | `b22a16a178976e1b` | compute | 16-bit wave sum where not every lane runs |
   | `ceb5eb68cd99cb07` | compute | a descriptor's address or format read as data |
   | `7d0f14ce44746d7e`, `2fd01fca16993001`, `6b6db9f1a526daeb` | pixel (deferred / composite) | a descriptor read only as data |

   The fork's newest `main` already fixed five others that failed at the
   stable base: the three “first-half interpolation” pixel programs and the
   two whole-wave programs (`5dc3…`, `6f22…`).

The dynamic BVH builder (the structure the ray tracing traces against) is
also off. When enabled it crashes the title ([bvh-test.md](bvh-test.md)).

## The plan, in order

Each step is tested the same way: a native run past the prologue, the frame
line (fps, dropped draws, device removals), and before/after captures of the
same shots (doorway, cell block, common room).

Revised 2026-11-25 after the survey in [related-work.md](related-work.md):
someone else already has the lighting rendering correctly with the builder on
(fork issue #543, at about 0.3 fps), so the order below follows that path.

### 1. Take PR #203 — done (partly kept)

PR #203 (`triippywhale:fix/shader-gaps`, saved as
[`patches/0004-pr203-shader-gaps.patch`](../patches/0004-pr203-shader-gaps.patch)
with its author) translates the 16-bit wave sum with lanes gone (`b22a…`),
the descriptor size/format reads (`ceb5…`) and the pixel “descriptor read
only as data” programs. It replaced both the old step 1 (porting the
approximate half-sum switch) and the old step 3. It was tested on an
RX 7900 XT, the same architecture as this card, and is part of the stack that
validates 98.1 % of the retail shader pack (#471).

**Result** (test copy, native, `logs/victory-20261124-211251.log` and the A/B
run after it):

- All five programs translate. The log has no “does not translate” lines at
  all. `victory-shader` tests: 215 passed, 3 ignored.
- Dropped draws fell from about 380 to about 345 per frame. Gameplay is still
  3.8–4.3 fps, with 0 device removals.
- **The compute fixes light the room.** At the cell doorway, the walls beside
  the door are now shaded by the sun instead of black. The area left of the
  door, black before, shows the outside horizon. Whether that is a real
  opening or a wall that no longer draws is not confirmed yet.
- **The three pixel programs light the jacket but corrupt it.** With them on,
  the jacket shows its colours under light, with noisy red/blue patches over
  it. With them skipped, the jacket is dark and clean.
  `logs/pr203-ab.png` is the side-by-side.
- Kept: PR #203 in the binary, with `7d0f14ce44746d7e`, `2fd01fca16993001`
  and `6b6db9f1a526daeb` added to the test config's skip list. Next for these:
  find which of the three makes the patches. The PR's own notes call its
  8-dword case (taking an unused descriptor as a 2D texture) a shortcut.

### 2. Replace the AMD skip list — in progress

The 43 skips work around AMD's shader compiler crashing
(`amdxc64.dll+0x85fd0f`). Fork issue #422 reports that `VICTORY_SHADER_OPT=59`
clears that crash on RDNA4. `59` keeps every clean-up pass except pass 4 (“one
instruction for one value”).

Results on the RX 7600 (test copy with PR #203, native):

| Run | Skip list | `SHADER_OPT` | Crash | Gameplay fps (warm) | GPU ms | Draws/frame | Log |
|---|---|---|---|---|---|---|---|
| reference | 43 AMD + 3 jacket | all passes | none | 3.8–4.3 | 120–160 | ~4,800 | `victory-20261124-211251.log` |
| A | 43 AMD + 3 jacket | 59 | none | 3.8–5.4 | 75–148 | 4,400–5,700 | `victory-20261124-214908.log` |
| B | 3 jacket only | 59 | **none in 10+ min** | 0.9–1.0 | 887 | ~6,800 | `victory-20261124-213256.log` |
| B′ | 3 jacket only | 59, GPU timing on | none | 2.0–2.1 | ~300 | 6,500–7,300 | `victory-20261124-215801.log` |

- `SHADER_OPT=59` costs nothing (A).
- **Without the skip list, AMD's compiler did not crash on this card.** 12 of
  the 43 programs were used in the prologue and all compiled: ten
  `CS_RaytracingResolve` variants and the two meshlet-culling programs
  (`eeed82b877b44b5f`, `fc5e66f8f873d3bb`). The other 31 were not used in
  these scenes.
- **But it is much slower and looks wrong in places.** Draws per frame rise
  from ~4,800 to 6,500–7,300, and gameplay drops to 0.9–2.1 fps. One capture
  of the common room has no ceiling (sky where earlier runs show the ceiling
  and lamps; `logs/step2-opt59-commonroom.png`). The rise in draws points at
  the two culling programs: with them running, more geometry is submitted, and
  some is culled wrongly. The prologue moves on by itself, so B and B′ are in
  different rooms from A. The fps numbers are not like-for-like, but the
  GPU-time gap is far larger than the scenes explain.
- Next: re-enable only the ten resolve variants (culling kept skipped) to
  split the two causes. That run (`logs/step2-resolves-config.toml`) was cut
  short when another session started a game. The list of the twelve is in
  `logs/step2-bound12.txt`.
- **Update (user priority: looks over speed):** the builder-on runs in step 3
  re-enable the ten resolve variants and keep only the two culling programs
  skipped. None of those runs crashed in AMD's compiler.

### 3. Turn the builder on — done; lit, slow, stable with quarantine

The user's priority is now correct lighting, not speed. All runs: native, OPT
59, the ten resolve variants on, skipped only the 3 jacket pixel programs and
the 2 meshlet-culling programs, `VICTORY_BVH_BUILDER=1`. Builds: step 1
(`D:\VIctory-pc`) and variants of the step 3 branch (`D:\VIctory-step3`, see
[step3-prep.md](step3-prep.md)).

| Build | Quarantine | Result | Log |
|---|---|---|---|
| step 3, all four patches | yes | crash 4 s after the builder starts (title null write, `+0x23cf683`) | `victory-20261124-220909.log` |
| step 1 (no BVH patches) | yes | lit cutscene; crash after ~5 min (title read of `0xffff…`) | `victory-20261124-221137.log` |
| step 3 minus “builder-only writes by address” | no | crash 26 s in, same `+0x23cf683` | `victory-20261124-221817.log` |
| step 1 | no | crash 14 s in; the crash in fork issue #16 | `victory-20261124-222024.log` |
| **step 1 + BVH absent-child sort fix** (also without the `s_round_mode` patch) | yes | **no crash in 25 min**; reached gameplay; 0.3–0.5 fps, 0 dropped draws, 0 device removals | `victory-20261124-222232.log` |

What the runs show:

- **The `s_round_mode` patch (SaymonMaster14) causes the early crash** on
  this tree: every build with it crashed within 26 s at the same title
  address. The subagent had to re-apply it by hand (its cherry-pick dropped
  helpers we need), so the port may be at fault, not the idea. Left out.
- **The BVH absent-child sort fix (#414 + #217's test) is what keeps the
  quarantined builder alive.** Saved as
  [`patches/0005-bvh-absent-child-sort.patch`](../patches/0005-bvh-absent-child-sort.patch)
  with its authors.
- **Without quarantine the builder still crashes the title in 14–26 s**, as
  every other tester reports (#16). Quarantine (builder stores kept out of
  title memory) is what makes it run.

What the picture looks like with the builder on:

- **Opening cutscene:** Lucia's face is fully lit and detailed, for the first
  time in any run here (`logs/quality-pc/007-t214.png`). The cell interior
  shows sunlight falling across the bunk and frame (`004-t123.png`). Some
  other characters are still solid black, and there is sparkle noise around
  the lamps.
- **Cell, gameplay:** the bunk beds and metal frames are visible and catch the
  light, where they were lost in black before (`logs/builder-compare.png`,
  builder off vs on; the camera angle differs slightly). A fine mesh-like
  noise covers the shaded side of the face. That is probably the traced light
  before the title's denoise pass resolves it. To check.
- Speed: 0.3–0.5 fps (2.2–3.3 s a frame), about 6,700 draws, 0 dropped. The
  CPU is busy and the GPU mostly idle: the runtime re-copies title memory the
  builder changes (step 4).

#### Black characters with the builder on — cause found, worked around

- **Cause: streaming, not lighting.** The title asks for its detailed models
  and textures a few per frame. With the builder on, a frame takes 2–7 s, so a
  scene entered that way shows the title's placeholder models for minutes:
  solid black or faceless, untextured figures. At the black cutscene frame,
  13,900 textures were still waiting (`victory-20261124-221137.log`).
- **A bigger upload budget does not help.** With `VICTORY_TEXTURE_STAGE_MB=768`
  and `_MS=3000`, uploads stall at about 20,400 with about 8,000 waiting,
  while upload time per frame is under 40 ms. The title has not asked for the
  rest yet. With 2048 MB / 15 s, two runs crashed early at title `+0x8f92a`.
  A third run with the same settings and freshly copied saves ran 20 minutes,
  so the builder setup still crashes now and then.
- **Workaround: load with the builder off, then switch it on.**
  [`patches/0006-bvh-builder-switch.patch`](../patches/0006-bvh-builder-switch.patch)
  adds `VICTORY_BVH_BUILDER_START=off`, `VICTORY_BVH_BUILDER_AFTER=<seconds>`
  and an F9 toggle (while the game window is in front). In
  `victory-20261124-231930.log` the opening ran at normal speed with fully
  detailed characters. The builder switched on by itself after 240 s, at the
  prologue doorway (`builder runs ... pipelines=53`), and ran 4 minutes until
  the window was closed by hand. The yard characters stayed detailed and lit
  (`logs/gate-compare.png`). **The F9 key itself is not verified yet:** the
  test run for it was cut short when the session ended.

Still open for correctness: (1) the mesh-like noise on faces (denoise /
temporal accumulation, which may need several frames that 0.3 fps makes look
worse); (2) the two meshlet-culling programs (ceiling) and the three jacket
pixel programs; (3) the crash without quarantine, and the occasional early
crash with it.

These patches are for the `victory-fork` base (`D:\VIctory-step3`, branch
`step3-builder` = step 1 + 0005 + 0006). The project's recommended runtime is
now VIctory-RDNA ([hardware-pick.md](hardware-pick.md)). Whether 0005/0006
apply there is not checked.

### 4. Make the builder affordable — large, open

With the builder on, every builder write invalidates host copies, and the
runtime re-copies 43–87 GB of title memory a frame (#543, #284). That is the
real wall between “lit but 0 fps” and “lit and playable”. Candidates: a
dirty-page mask instead of whole-range refreshes (#284), keeping builder
memory on the GPU instead of round-tripping it (SwavyJayden's fork), parallel
and adaptive copy refresh (Emiriley's fork). Then the crash without quarantine
(empty-box bounds, #16; the `s_round_mode` f16 fix in SaymonMaster14's fork).

### 5. Optional stopgap: shadow fill — small, cosmetic

While steps 2–4 are in progress, a switchable post-process could raise only
the darkest pixels toward a low ambient level, so faces and interiors are
readable. It would not be correct lighting, and it would be off by default.
Global gamma was already ruled out because it washes out the sunlit areas
([graphics.md](graphics.md)).

## What to expect

- Steps 1–2 are days of testing. Step 3 should show correct light, but at a
  frame rate that is not playable.
- Step 4 decides whether lit play is possible. Nobody has solved it yet. It is
  open-ended, and nothing here guarantees it.
- Frame rate (about 4 fps in the world) is a separate wall; see
  [performance.md](performance.md). Restoring the lighting will cost GPU time,
  not save it. Upstream noted about 40 ms a frame for the irradiance
  programs alone.
