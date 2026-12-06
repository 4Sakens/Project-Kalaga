# PortWatch integration review

Three PortWatch repositories were reviewed against Project Kalaga on
2026-12-01, on this PC (Ryzen 5 5600X, 32 GiB, Radeon RX 7600 8 GB, Windows
11).  The goal was not to collect projects: it was to find anything that makes
this machine faster, more stable or easier to diagnose, and to leave the
working runtime alone when it does not.

**Result in one line:** one integration and one proposed opt-in runtime port — a
read-only build inspector (`python -m kalaga inspect`) and a clamp-buffer
pool (`VICTORY_CLAMP_POOL=1`, patch 0152) — and **no change to the default
runtime**: the port is off by default; three in-game runs could not separate it
from scene differences, so no fps or card-memory win is claimed.  The low-end
fork's separate 64 KiB card-copy trim remains inert at
this preset's 1 MiB card-copy floor.

| Repository | Commit reviewed | Licence | Size | Verdict |
|---|---|---|---|---|
| `caiocpl/victory-low-end` | `738b5f9` (2026-12-01), 1,840 commits | GPL-3.0 | 18 MB, 281 files | **Research; one candidate port.** Tested on an RX 7600 8 GB but a 4C/8T CPU; its wins are CPU-side, its card-copy trim does not apply at our floor, and its clamp-buffer pool is proposed as 0152 (off by default, no win measured). |
| `DexNom/VIctory` | `5683783` (2026-11-30), 554 commits | GPL-3.0 | 12 MB, 210 files | **Research only.** README now marks it outdated; tuned for an RX 7900 XTX 24 GB at 1.1–1.3 fps with ray tracing. Its transferable shader fixes are already covered here; its RT and FSR 4.1.2 paths do not fit RDNA3/8 GB. |
| `kry-vex-gta/XBOX-Inspector` | `0a3d067` v0.3.0 (2026-11-23), 1 commit | MIT | 30 MB, 65 files | **Integrated as an idea, independently implemented in Python.** `kalaga inspect`: inventory, RPF9 header profile, bounded PE intake, preflight, JSON/Markdown, run-to-run diff. |

The clones live outside the Kalaga source tree, in `D:\portwatch\`:

```text
D:\portwatch\caiocpl-victory-low-end
D:\portwatch\DexNom-VIctory
D:\portwatch\kry-vex-gta-XBOX-Inspector
```

## How the review was done

- Each repository was cloned in full, and its README, licence, docs, tests and
  the source of the features named below were read at the commit in the table.
- Claims were treated as leads.  Nothing here repeats a fork's fps figure as if
  this machine had measured it.
- The inspector's Rust was built and tested on this PC:
  `cargo test -p xbs-ranges` passed 30 tests and `cargo test -p xbs-core
  -p xbs-report` passed 1, with the installed 1.98.1 GNU toolchain standing in
  for the pinned 1.100.0 (the repository's `rust-toolchain.toml` names 1.100.0,
  which is not installed here).  Both crates are the parsing core; the GUI
  (`xbs-app`, `eframe`/`rfd`) was not built.
- The two runtimes were not built or run as-is: both need their own game copy,
  a FidelityFX provider or a different base, and building a second full runtime
  would not answer "does this help the RX 7600 here".  Their code was checked
  against ours at the exact functions named below.
- The port was then validated against the real, authorised dump
  (`D:\GTA 6\GTA6.Xbox.v1.0.2.1-CYBERLEEK`, 109 files, 208.6 GiB), read-only.

## 1. `caiocpl/victory-low-end`

A fork of VI-BR-PORT (itself a VIctory derivative) aimed at weak PCs: an
i7-4790 (4C/8T), an **RX 7600 8 GB**, 32 GB of RAM, Windows 10 22H2, 1280×720
upscaled to 1080p.  Its README is unusually honest: one run per row, changing
routes, settings not identical across arms, "playable-ish, not smooth".  It is
GPL-3.0 and contains no game files.

It takes time off the CPU's threads (list translation, locks, per-frame buffer
creation, audio decode), adds PC FidelityFX upscaling/frame generation, and
reduces the card's memory use.

### Its measured claims (self-reported, not reproduced here)

| Claim | Scene / evidence |
|---|---|
| 97 → 91–95 ms at 3,000 draws; 150 → 131–136 ms at 9,000 | one changing route; "after" settings not all identical |
| ~9 rendered fps in the middle; 17–19 shown with frame generation | same route, frame generation on |
| ~1.5 GB less card memory; 22-minute session peaked at 6.8 of a 7.25 GB budget (8.2–8.5 before) | 64 KiB buffers taking 256 KiB of the card; thousands of them; lists' buffers reused |
| 5–15 s freezes gone in three sessions (17/17/22 min) with `VICTORY_TITLE_PRIORITY_MAX=0` | title's highest-priority threads held at normal |
| No freezes claim; card still stopped responding twice in ~2 h | driver reset, one page fault unmatched; `VICTORY_BURY_LAG=64` is "a precaution, not a proven fix" |

### Idea-by-idea against our runtime

| Upstream idea | Our state (checked) | Decision |
|---|---|---|
| Reuse the lists' clamp buffers instead of making one per list (`VICTORY_CLAMP_POOL`) | **Not covered before:** `SPARE_BATCH` pools 256 KiB *batch* buffers, not the 64 KiB `indirect_args` clamp buffer, which every clamping `HostList` allocates for its life and `reset_recycled` did not return. Patch 0152 adds a pool (up to 64 of the 65,280-byte buffers) and sizes a first buffer for a clamp that fits at 65,280 bytes, under the driver's 256 KiB bucket; a larger first clamp stays on 64 KiB steps. | **Proposed, opt-in (0152), no win measured.** |
| Size a small card copy below 64 KiB so the driver's 256 KiB bucket is not used (`VICTORY_CARD_COPY_TRIM`) | Not present. Our `card_limits()` admits a card copy only at ≥ 1 MiB, pinned by the quality preset (`VICTORY_CARD_BUFFERS_MIN_MB=1`, `kalaga/presets.py:246`; the Eight tier's own default is 16 MiB), so no 64 KiB copy ever gets a card side and the trim would change nothing. | **Conditional; not enabled.** See below. |
| Put *all* small copies on the card (`VICTORY_CARD_BUFFERS_MIN_KB=64`) and trim them | Our switch exists but the preset leaves it at 1 MiB. Lowering it would reallocate the same card-buffer cap (512 MB, up to 768 MB under the live policy) toward thousands of tiny buffers, evicting larger copies; it is not a cap increase, but it is a poor trade on a card already 1.3–2.1 GB over budget. The fork's net −1.5 GB depends on its own allocator and a CPU-bound frame. | **Rejected for now**, unmeasured here. |
| Hold the title's threads at normal priority (`VICTORY_TITLE_PRIORITY_MAX=0`) | Our runtime never raises the title's threads: only its own helpers are set below/above normal (`release.rs`, `picked.rs`, `pipeline/make.rs`, `queue/behind.rs`). There is nothing to cap. | **Not applicable.** |
| Delay dropping objects by 64 submissions (`VICTORY_BURY_LAG=64`) | Already the default (`host.rs::bury_lag`, 64; 16 on a RAM-limited host). | **Covered.** |
| PC FSR upscaling and FSR 3.1 frame generation | Present: `VICTORY_FSR_4K`, and `VICTORY_FRAMEGEN` (rdna 0144). Frame generation was measured here and aborts before its first upscale; off by default. | **Covered**, different provider path. |
| Audio decode ahead of the mixer (XMA), Opus on its own thread | Our audio is the HLE's own `xapu.dll` implementation (`victory-hle/src/modules/apu.rs`), not this fork's; no audio stall has been measured on this PC. | **Not portable**, no evidence of a problem here. |
| A view table that grew ~800 MB in 17 minutes (views differing only in unused bytes) | That table is this fork's view bookkeeping. Our descriptor path is block-based and on by default (`VICTORY_VIEW_BYTES`); the churn campaign (rdna 0147) found 0 remaps already in place and no such growth. | **Not applicable.** |
| Read a declared range whole once per N submissions (`VICTORY_CARD_COMPARE_EVERY`) | Ours hashes 64 KiB pieces on the card (`card_hash_bytes`/`card_hashed`), a different mechanism. The read-back cost here was measured at 27–28 ms/frame → 2 ms with the pool, with no frame gain (rdna 0147). | **No port**, mechanism already cheaper. |
| Clamp indirect records in runs | Ours: rdna 0129, measured +11–12 % at matched draw counts, on in the quality preset. | **Covered, and already taken.** |

### The card-copy trim (conditional)

If the card-copy floor is ever lowered to 64 KiB, port the trim **with** that
change, not after it.  Our allocation site is
`shadow.rs::card_for(size)`, called with
`size = len.next_multiple_of(1 << 16)`; upstream's `card_bytes(len, size)`
returns `size.min(65_280)` when `len <= 65_280`, which keeps a copy in the
driver's 64 KiB bucket instead of the 256 KiB one.  The saving is 192 KiB of
committed card memory per such copy on an RX 7600 (upstream's own measurement,
not ours).  A unit test should assert the five sizes upstream tests:
`1040, 65_280, 65_281, 65_536, 65_537 → 65_280, 65_280, 65_536, 65_536, 131_072`.

Until then it is a no-op, so it is documented rather than shipped.

### The clamp-buffer pool (proposed, opt-in)

The clamp buffer is not a card copy and is not subject to the 1 MiB floor.
`HostList::indirect_scratch` allocates `prev * 2`, at least 64 KiB, rounded to
64 KiB, and keeps it for the list's life; `reset_recycled` returned the batch
buffers but not this one.  The 2026-12-01 run
(`logs/victory-20261201-122446.log`) had 691–1,540 host lists alive, so the
opportunity is per clamping list, not per frame.

Patch 0152 adds `VICTORY_CLAMP_POOL=1`:

- a first clamp buffer for a clamp that fits is 65,280 bytes
  (`clamp_bytes_for`), which the driver commits in its 64 KiB bucket instead
  of the 256 KiB bucket an exact 64 KiB buffer takes (upstream's RX 7600
  measurement, not ours); a larger first clamp is rounded up to 64 KiB steps
  as before;
- `reset_recycled` returns a 65,280-byte buffer to a pool of up to 64, and the
  next list takes one that is large enough; grown buffers are not pooled, so
  the pool cannot hold a lot of the card;
- off by default: with the variable unset, the allocation, naming and reset
  paths are unchanged.

Checks run: `cargo test -p victory-gpu clamp_tests` (2 passed: the 65,280-byte
boundary and the pooled/grown allocation widths), and with the switch on and
one test thread, `cargo test -p victory-gpu a_reset_list_lends --
--test-threads=1` (a host-device test where a second list takes the first list's
pooled buffer).  The full series (129 patches, 0001–0152) applies in order on
`c0d38c34`; `cargo check -p victory-gpu` passes at its tip.  In game, three
launches were run after the slot freed (off 170 s, on 170 s, off 230 s, same
preset and save); the on log confirmed the switch
(`first_fitting_buffer_bytes=65280`), but the arms loaded different texture
sets.  At matched 2,688 MB textures the on arm was 6,919 MB in use against
off's 7,126 MB (−207 MB), while another off run at 2,752 MB textures was
6,913 MB, so the scene difference is larger than the expected effect.  A
second on-arm was blocked when `switchab3` took the slot; no win is claimed,
and the port stays off.  The exact repeat, for a free slot, is in
"Follow-ups".

## 2. `DexNom/VIctory`

A community fork of Marvisak's VIctory, AMD-first, now labelled **OUTDATED** in
its own README.  Its tested system is an RX 7900 XTX (24 GB), Core Ultra 9
285K, 64 GB, Windows 11, Series X, ray tracing on, 2560×1440 render → FSR 4.1.2
Quality → 3840×2160.  GPL-3.0-or-later; the BCPack format tables are supplied
separately and are not in the repository.

Its own City result is the honest ceiling: warm samples **1.1–1.3 fps** with
zero dropped draws, some materials still black.  That is a 24 GB card.

### Idea-by-idea

| Upstream idea | Our state | Decision |
|---|---|---|
| Ray-traced lighting/BVH on the GPU | Our builder is off by design; the fork's own 24 GB card reaches ~1 fps; our 8 GB card is already 1.3–2.1 GB over budget and 4–5 fps in 4K quality. The BVH test here crashed the title. | **Rejected for the RX 7600.** Research only. |
| FSR 4.1.2 Quality (ML upscaler) | Our RTX/RDNA3 path uses the analytical FSR 3.1 provider (`kalaga/fidelityfx.py`); the ML 4.x generator asks for an RX 9000. | **Rejected**, hardware requirement. |
| 2×2 neighbour reads preserve values at triangle edges (32 → 0 wrong pixels in their two tests) | Same defect class as our helper-lane work: rdna 0138 `VICTORY_HELPER_LANES` plus the triangle-edge test, which on this RX 7600 went from **8 of 136** wrong pixels to **0** and 18 → 0 on WARP. | **Already covered and tested.** |
| Cube-map sampling selects the right mip for explicit gradients; honours the shader's min mip | Not verified against our emitter; no patch exported. Could be a picture fix, but there is no capture showing the defect here. | **Lead only** for the shader chat; not ported blind. |
| Streamed textures upload with only middle pages resident; merged memory notifications | Partly covered: rdna 0135 (`VICTORY_TEXTURE_FIT`, `REPACK`, `SMALL_WHEN_FULL`) and 0148's live-budget admission. Their sparse path is not a drop-in for our block allocator. | **No port**, overlapping work already measured. |
| GPU readback identifies changed pages and combines adjacent ranges | Ours: rdna 0147's read-back pool (98.7 % hits, 27–28 ms → 2 ms) and 0151 `VICTORY_COPY_SCOPED`; no frame gain measured. | **Covered.** |
| CPU upload fills on 4 workers (`VICTORY_FILL_WORKERS`) and parallel prelude recording (`VICTORY_PARALLEL_PRELUDES`) | No counterpart enabled here. Our preparing is 14–31 ms in the measured 4K arms and the card is 89–98 % busy, so no fps is expected; it would need a CPU-bound scene to show one. | **Not ported**, unproven. |
| Descriptor slots: contiguous search, admit already-resident textures under pressure | Our allocator is block/size-class based; 0135 and 0148 cover the pressure cases measured here. | **No port.** |
| `--sparse-textures`, `--no-upload-ahead`, `--capture-readbacks` flags | Our equivalents are the window shape (`VICTORY_WINDOW_KB/TAILS`), the texture budget, and diagnostics switches already in the presets. | **Covered.** |

## 3. `kry-vex-gta/XBOX-Inspector`

A Rust desktop/CLI tool (v0.3.0, MIT, one commit) for inventorying an Xbox
Series X|S build, checking its open ranges and doing a launch preflight.  It
never modifies the source folder and writes reports to a separate `work\`
directory.  It is the successor to SimuXBOX 0.1.0 (MIT), whose format
observations and snapshot-bound indexes it reuses; the Rust is independent.

It is a real tool, not a mock-up: versioned report schema
(`xbox-inspector-report/1`), a 300-check register, SHA-256 sums, a selftest
that builds its own streams, integration tests for range indexes (including
Cyrillic and spaces in paths), and a bounded ZLIB verifier (64 MiB per block,
2 GiB per session, Adler-32 and end-of-stream checks).  Its `xbs-ranges` crate
builds and passes 30 tests here; `xbs-core` builds and passes 1.

### What was integrated, and how

The *method* was integrated as a new Kalaga command,
`python -m kalaga inspect`, written from scratch in Python for our glue layer.
No Rust source was copied.  The package docstring and this document credit
the upstream project.

| XBOX-Inspector | `kalaga/buildinfo/` |
|---|---|
| Recursive inventory; symlinks/reparse points never followed, recorded as skipped | `inventory()` + `_is_link()`; `SKIPPED_LINK` entries |
| Prefix classification (RPF9, RDS5/ETPF, PE, XVD, regf, mrm_pri2, PNG, XML, Bink, empty) | `classify_prefix()` and `quick_pe_kind()`; same observable prefixes |
| RPF9 64-byte profile: words at 0x04/0x08/0x0c/0x18/0x1c, variant at 0x2c, header SHA-256, candidate catalog `[64, word_04)`, status `ENCRYPTED_OR_UNRESOLVED` | `read_rpf9()`; same fields and the same refusal to claim encryption |
| Bounded PE intake: machine, DLL flag, entry in executable code, sections, imports | `parse_pe()`; PE32 and PE32+, ≤ 1024-byte optional header, ≤ 96 sections, import names capped |
| Preflight: declared executable, static PE, missing dependencies, blockers, "launch ready" only as a static statement | `preflight()`; **changed**: console-only imports (`xmem.dll`, `d3d12_xs.dll`, `GameInput.dll`, `chad.dll`, `xg_xs.dll`, `XCRDAPI.dll`, `xapu.dll`, `AcpHal.dll`, `xgameruntime.dll`) are reported separately because VIctory-RDNA's HLE supplies them |
| Versioned JSON report; Markdown export | `kalaga-build-inspection/1`, `--out`/`--md` |
| Range indexes and their verification | Not ported; `--diff PREVIOUS.json` answers the practical question "did this extraction lose or shrink anything?" |
| Report folder separate from the source | `write_report()` refuses a path inside the inspected root |
| Deep RDS5 block expansion, Bink index, GUI, MCP server, fonts, snapshot-bound indexes | Not ported; see "Rejected" below |

The upstream preflight would have blocked on this PC's real dump, because it
does not know the console modules: it lists `xmem.dll`, `d3d12_xs.dll`,
`GameInput.dll`, `chad.dll`, `xg_xs.dll`, `XCRDAPI.dll`, `xapu.dll`,
`AcpHal.dll` and `xgameruntime.dll` (when imported) as missing.  Our port
checks the module names VIctory-RDNA's
`victory-hle` registers (`crates/victory-hle/src/lib.rs` and the `dlls:` tables
in `modules/*.rs`, checked 2026-12-01) and reports them as supplied by the
layer.

### What it reports on the real build

```text
build      : D:\GTA 6\GTA6.Xbox.v1.0.2.1-CYBERLEEK
identity   : Grand Theft Auto VI (id=7952987A version=1.0.2.1)
files      : 109  (208.6 GiB)
types      : PE DLL 16, PE executable 1, PE without an executable entry 1,
             PNG image 5, PRI resources 1, RDS5 texture store 57,
             Registry hive 1, RPF9 container 22, Unknown 1, XML text 3,
             XVD disk image 1
preflight  : game_scarlett_master.exe found; x64 executable,
             entry 0x56a1ec8 in executable code; ready (static only)
issues     : 0 error(s), 0 warning(s)
```

- 22 RPF9 headers, each with its candidate catalog region (for example
  `levels.rpf` `0x40..0x1b070`) and header SHA-256; 0 bad headers.
- 64 imports on the executable; the eight console modules this executable
  imports are separated (nine names are known).
- 57 RDS5 texture stores (62.2 GB) identified by signature only.
- `Catalog000.bin` (815,104 bytes) is classified as a PE without an executable
  entry, which is what it is.
- Wall time: **0.34 s** for 109 files / 208.6 GiB, because only 64-byte
  prefixes and header ranges are read.  The JSON is 54 KB, the Markdown 4 KB.

## What Kalaga already covered before this review

| Area | Where |
|---|---|
| Live DXGI budget sizing textures, targets and card-buffer copies (8 GB tier) | rdna 0148, `docs/performance.md` "The card's live budget" |
| Texture allocation: size classes, best fit, drain, small mips when full | rdna 0135, "Texture memory: the 1,556 MB with no texel" |
| Residency priority for render targets | rdna 0141 (off in the preset: no frame here) |
| Indirect clamp merging | rdna 0129, "The 4,725 indirect executions" |
| Read-back and upload pools, remap skip measurement | rdna 0147 |
| Helper-lane / triangle-edge correctness | rdna 0138, 0139 |
| Copy scoping and direct aliases from the Leonida comparison | rdna 0150, 0151 |
| Fixable benchmark (fixed frame window, input replay, spread and verdict) | rdna 0140, `scripts/bench.py` |
| FSR 4K and FSR 3.1 frame generation | `VICTORY_FSR_4K`, rdna 0144 |
| Save copies, game-slot queue, slot dashboard | `scripts/gameslot.py`, `kalaga/gameslot.py`, `scripts/slotboard.py` |

This is why the low-end fork's headline items are not new here: most of them
are the same ideas under different switch names, already ported and, in
several cases, already measured on this PC.

## RX 7600 8 GB compatibility assessment

| Feature | Fits the RX 7600? | Why |
|---|---|---|
| Low-end clamp buffer pool | Yes, opt-in (0152) | 65,280 bytes stays in the 64 KiB bucket; off and unmeasured in game |
| Low-end 64 KiB copy trim | Only with a 64 KiB card-copy floor | Inert at our 1 MiB floor; lowering it reallocates the same cap toward tiny copies |
| Low-end title-priority cap | Nothing to cap here | Our runtime does not raise title threads |
| Low-end CPU-side work (thin lists, XMA ahead) | Not applicable | Their frame was CPU-bound on 4C/8T; ours is GPU-bound on 6C/12T |
| DexNom RT/BVH | No | ~1 fps on a 24 GB card; our builder is off and already crashes the title |
| DexNom FSR 4.1.2 | No | ML generator requires RX 9000 |
| DexNom quad/helper-lane fixes | Yes, already here | 0138 + triangle-edge test |
| DexNom upload fills / parallel preludes | Not shown | Needs a CPU-bound scene; unmeasured |
| XBOX-Inspector inventory/preflight | Yes | GPU-agnostic; 0.34 s on the real dump |

## Licensing

- **Kalaga tooling:** GPL-2.0-or-later.
- **XBOX-Inspector:** MIT.  Its method was reimplemented independently in
  Python; the attribution is in `kalaga/buildinfo/__init__.py`'s docstring and in this
  file.  MIT permits more than that, but no Rust code was copied, so there is
  nothing new to relicense.
- **`victory-low-end` and `DexNom/VIctory`:** GPL-3.0(-or-later).  No code was
  copied.  Their measurements and switch names are cited as research.  If code
  were ever merged, the combined runtime would need a GPL-3.0-compatible
  distribution decision; Kalaga's GPL-2.0-or-later can be upgraded for that,
  but the runtime's own GPL-3.0 already governs that tree.  This review does
  not make that decision.
- No game files, executable dumps, keys or saves are in the repository; the
  inspector reads the user's dump and writes reports outside it.

## Benchmarks

**No preset change was made.**  Patch 0152 is off by default, so the play
runtime is unchanged, and no before/after fps is claimed.  After the slot
freed, three launches were run (off 170 s, on 170 s, off 230 s, same preset
and save); all reached the world and the on log confirmed the switch, but the
arms loaded different texture sets.  The raw last residency lines were off
7,330 MB in use with 2,688 MB of textures, on 7,472/2,816, and off
8,056/3,008.  At matched 2,688 MB textures the on arm was 6,919 MB against
off's 7,126 MB (−207 MB), but the second off run at 2,752 MB textures was
6,913 MB; the scene difference is larger than the expected effect.  A second
on-arm was blocked when `switchab3` took the slot, so **these runs do not
establish a win** and the port stays off.  What was run:

| Measurement | Result |
|---|---|
| `kalaga inspect` on the real dump (109 files, 208.6 GiB) | 0.34 s wall, 0.02 s user |
| Files classified | 109; 22 RPF9, 16 PE DLL, 1 PE executable, 57 RDS5, 5 PNG, 3 XML, 1 PRI, 1 regf, 1 XVD, 1 unknown, 1 PE without entry |
| RPF9 headers read and hashed | 22; 0 bad |
| Preflight | x64 executable, entry in `.text` (0x56a1ec8), 0 missing dependencies after console modules are separated |
| Issues | 0 errors, 0 warnings |
| JSON / Markdown | 54 KB / 4 KB |
| Clamp port, tests | `cargo test -p victory-gpu clamp_tests`: 2 passed; cross-list host-device test with `VICTORY_CLAMP_POOL=1` and one thread |
| Clamp port, series | 129 patches (0001–0152) apply in order on `c0d38c34`; `cargo check -p victory-gpu` passes at the tip |
| Clamp port, in game | 3 runs, **inconclusive** (scene differed; matched-texture point favors on by 207 MB, second off run contradicts); no win claimed |

The fork's own fps and memory figures are quoted as upstream claims, not as
results from this machine.  The game was launched only for the three A/B arms;
the runtime port is off by default, and no fps is claimed.

## Enabling and disabling

The inspector has no effect on the runtime and needs no switch:

```powershell
python -m kalaga inspect                          # summary of the configured dump
python -m kalaga inspect --dir "D:\GTA 6\GTA6.Xbox.v1.0.2.1-CYBERLEEK" `
    --out logs\build-inspection.json --md logs\build-inspection.md
python -m kalaga inspect --diff logs\build-inspection.json   # after a re-extract
python -m kalaga inspect --hash-all               # explicit, slow: hashes every byte
```

The report is refused inside the inspected folder.  Exit code 0 means no error
finding, 2 means the build has a blocking finding, 1 means the report path or
the previous report was unusable.

With `--diff`, `--json` adds a `"diff"` key to the report object instead of
silently dropping the comparison.

The runtime port is separate and off unless asked for; add this to a copy of
the launch config (never the play config) and launch normally:

```toml
[launch.extra_env]
VICTORY_CLAMP_POOL = "1"
```

With the variable unset or `0`, the old allocation and reset paths run
unchanged.  To remove the port entirely, revert patch 0152 (or drop
`SPARE_CLAMP`, `clamp_*` and the reset branches); no preset or config refers to
it.

To revert the integration, delete `kalaga/buildinfo/` and
`tests/test_buildinfo.py`, drop the `buildinfo` import, `cmd_inspect` and the
`inspect` subparser from `kalaga/cli.py`, and remove the README/doc entries.
Nothing else imports it, and no runtime or preset refers to it.

Experimental runtime features stay off exactly as before; this review did not
change a preset.  The switches discussed here, if ever tried, are:

```text
VICTORY_CLAMP_POOL=1           (proposed in 0152; off; no win measured)
VICTORY_CARD_COPY_TRIM=0|1     (not implemented here; would need the 64 KiB floor)
VICTORY_CARD_BUFFERS_MIN_KB    (64 lowers the floor; quality preset pins 1 MiB; Eight tier default 16 MiB)
VICTORY_FILL_WORKERS           (not present in this tree)
VICTORY_PARALLEL_PRELUDES      (not present in this tree)
```

## Rejected, and why

| Item | Reason |
|---|---|
| Replacing VIctory-RDNA with `victory-low-end` | Different base (VI-BR-PORT), CPU-bound target, and its 8 GB tuning is for a 4C/8T CPU; replacing a measured runtime with an unmeasured fork violates the handoff rules. |
| `VICTORY_CARD_BUFFERS_MIN_KB=64` without the trim | Reallocates the card-buffer cap toward thousands of tiny copies, evicting larger ones on a card already over budget. |
| DexNom's RT path | 1.1–1.3 fps on 24 GB; our card is smaller and already at 4–5 fps in 4K quality. |
| DexNom's FSR 4.1.2 | RX 9000 requirement. |
| RDS5/ETPF deep block expansion in our inspector | It would make Kalaga parse game archives, which `docs/architecture.md` explicitly forbids ("never parses an archive beyond its four-byte header").  Signature-level identification is kept. |
| Bink KB2j/KB2n index verification | Needs per-file frame tables and a video decoder context; no failure mode here has pointed at it. |
| XBOX-Inspector's GUI, MCP server, fonts, snapshot-bound indexes | Kalaga is a CLI glue layer, stdlib only; the indexes are bound to another tool's snapshots and cannot be reused safely. |
| Copying the inspector's Rust | Every useful part is a few hundred lines of header parsing; a Python port avoids a second toolchain and fits the existing CLI. |

## Known limitations

- RPF9 catalogs are **not** parsed; only the 64-byte header and a candidate
  region are reported.  No encryption is claimed from entropy or byte
  patterns, matching both upstream's and our own rule.
- RDS5/ETPF stores are identified by signature only; their tables and blocks
  are not decoded.
- The preflight is static.  "Ready" means the declared executable exists, is
  x64, has an entry point in executable code, and its non-system,
  non-console imports are present.  It does not prove a launch.
- The console-module list is tied to VIctory-RDNA's HLE as of 2026-12-01.  If
  a future runtime drops one, the inspector will keep calling it supplied; the
  list is one constant (`CONSOLE_DLLS`) and should be reviewed with the HLE.
- `--hash-all` reads every byte (208.6 GiB here) and is deliberately opt-in.
- Diff keys are lower-cased paths (Windows is case-insensitive); a rename that
  only changes case appears as a reclassification or a pair of add/remove.
- A symlink test skips on accounts that cannot create symlinks; the code path
  is shared with Windows reparse points, which are skipped without creating
  anything.
- Patch 0152 has unit and series checks and three in-game runs, but they are
  confounded by scene differences; it stays off until a matched A/B.

## Follow-ups

1. Repeat the clamp-buffer A/B when the slot is free, with enough runs to
   interleave and with the save restored each time: same diag build,
   `rx7600-rdna-quality`, `VICTORY_CLAMP_POOL=0/1/0/1`, and compare card use
   at matched texture bytes and `host lists alive` (no fps claim).  If it does
   not separate the arms, drop 0152 rather than carrying an unproven pool.
2. If the card-copy floor is ever lowered to 64 KiB, port
   `VICTORY_CARD_COPY_TRIM` with it and A/B the card's resident bytes and
   preparing time at the boat.
3. Ask the shader chat to check DexNom's cube-map explicit-gradient mip fix
   against our emitter; a capture showing the defect would justify a patch.
4. If a CPU-bound scene is ever measured, try `VICTORY_FILL_WORKERS` and
   parallel preludes there, not on the boat.
5. Keep `D:\portwatch` out of the repository; re-clone by commit if a
   follow-up needs the sources.

## Second pass, 2026-12-06: what is still online, and two RX 7600 references

Read from a cloud session on 2026-12-06 (no game, no PC: nothing below was run
here). Every figure is the owner's, from their README or logs, at the commit
named. `python scripts/portwatch.py --amd --live` makes the same survey from the
tracker at any time, and the **PortWatch watch** job of
`.github/workflows/runtimes.yml` runs it daily.

### The upstreams are gone

PortWatch records Take-Two DMCA notices on 2026-12-01 (Marvisak/VIctory with 38
repositories, victory-gta6 with 13, VIctory-NVIDIA, AnyXboxX and others) and
2026-12-03 (kelvaroq, xcl, Xbox2Windows, TuxBox, OpenScarlett), and a ToS removal
of Belobug and avatarmanz on 2026-11-27. `git ls-remote` now asks for a login
for **XaviFortes/VIctory-RDNA (this series' pin `c0d38c34`)**, Marvisak,
fxceless/victory-fork, DexNom, trustno1-coder/VIctory-NVIDIA, xcl-dev/xcl,
stellarr-studio/kelvaroq and Zettrox/ztrx. Consequences:

- The pin exists only in `D:\VIctory-RDNA` and its worktrees. **Keep a backup
  of that clone on another disk**: `python scripts/pinbundle.py rdna
  D:\VIctory-RDNA E:\backup` writes and verifies a `git bundle` of
  `c0d38c34` (likewise `belobug`). A new machine cannot fetch it, and this
  repository still does not re-host it (`*.bundle` is git-ignored).
- CI's rdna legs skip; the series is checked only by agents on the PC.
- The pin was not sought in reposts of the taken-down repositories.

### Still online, measured on this card

| Repository (commit) | Base | Their PC | What they report |
|---|---|---|---|
| `luannzin/port-gellhorn` (`77c5ada`) | ReVIctory 0.5.0 + one patch (`patches/rx7600.patch`, 84 files) | **RX 7600 8 GB, driver 32.0.32029.2010** (ours), Xeon E5-2680 v4, 16 GB, Win 10, PCIe 3.0 x8 | Series S profile (1280x720 → 1080p): **26.6-27.2 fps** in the first room, 24-28 standing in the city, 8-16 in the prologue cutscene; FSR frame generation 30-40 shown with the HUD kept out; 1440p→4K (Series X) 10-11 fps. "Gone Fishing" played to the end. Moving to larp's AMD channel next (larp: 19.3 fps at the same city spot, interiors lit by working RT) |
| `extremista13/extreme` (`1595002`) | ReVIctory 0.5.0 + ReVIctory PRs #41/#51/#69/#77/#113 + VGLALALA/ReVictory-RDNA3 fixes | RX 7600 8 GB, i5-12400F, 32 GB, Win 10 | Series S: **~28 fps** heavy city standing (~56 with FG), 26.0 avg / 11.4 1 %-low with FSR Quality, ~5.5 GB VRAM; 8 h 17 min over four sessions with no game error or driver reset. ReVIctory v0.6.0 and `main` of 12-06 measured *slower* (23.9-25.5) |
| `gamingwithhomie/larp` (`ed3d31d`, AMD channel `amd-v1.1.8`) | VIctory (Marvisak) community fork, 996 PRs | — | Working RT, all pipelines made at the menu; `series-s.cmd` for 8-12 GB cards |
| `caiocpl/victory-low-end` (`6fa8ab7`) | VI-BR-PORT | RX 7600 8 GB, 4C/8T | Reviewed at `738b5f9` above; since then an aperture back-off and a descriptor-kind fix |

The comparison that matters: our play2 build measured **12.4 fps** at
`rx7600-rdna-retail` (Series X, 4K output at dynamic 1080-1440). Both RX 7600
references run the **Series S** profile, so the gap is part profile and part
runtime. The cheapest way to separate them is one run of our series with
`--console series-s` at 1080p output, in the same window as the bench.

### Port list for agents on the PC (rdna 0181+)

Not ported here: this session has no copy of `c0d38c34`, and a patch that
cannot be applied or tested is not one. Each row names the source exactly.
Order is expected value on this card; each needs its own switch, default off,
and a bench A/B.

| # | What | Source | Notes / their measurement |
|---|---|---|---|
| 1 | Small view heap that fits the CPU-writable part of the card (`VICTORY_VIEW_HEAP=small`) | port-gellhorn `rx7600.patch`, `descriptor/host.rs` | 43.8 → 39.2-41.1 ms a frame without ReBAR. We have no `GPU_UPLOAD` heap on this card either (`docs/performance.md`), so this is the same situation |
| 2 | Shader writes to big copies stay on the card (`VICTORY_CARD_KEEP_MB=4`) | port-gellhorn, `host.rs` | 17-22 MB a frame not read back; 52-58 ms vs 57-65 in ten of ten pairs. Our wall is 71-74 MB/frame of readback: the most direct match |
| 3 | Write-watched memory for big default-allocator blocks (`VICTORY_ALLOC_WATCHED_KB=1024`) | port-gellhorn, `xmem.rs` | One 21 MB buffer compared whole 2.1×/frame (11.7 ms); submit 66-71 → 56-59 ms |
| 4 | Quiet watched memory sleeps (`VICTORY_ASK_SLEEP=1`) | port-gellhorn, `watch/quiet.rs` (468 lines) | 110 asks/frame over 840 MB; submit 36.5 → 34.6 ms |
| 5 | Uniform-branch hint for the shader compiler (`VICTORY_UNIFORM_BRANCH=1`) | port-gellhorn, `victory-shader` emit | One pass 140,925 → 67,851 instructions, 1.5 → 0.8 ms, same picture. Check against our `docs/shader-coverage.md` first |
| 6 | Packed small textures (`VICTORY_POOL_SMALL=1`), tight alignment (`VICTORY_POOL_TIGHT`) | port-gellhorn, `pool.rs` | 6,606 → 5,370 MB of card in the cell. Compare with our 0135 (`VICTORY_TEXTURE_FIT`) before porting |
| 7 | Opus decode off the mixer thread (`VICTORY_APU_ASYNC`, on there) | port-gellhorn `audio.rs`; caiocpl "Opus off the mixer thread" | Sound 68-97 % → 97-100 % of real time |
| 8 | "Gone Fishing" hang guard (`VICTORY_VIEW_FINISH_GUARD`) | port-gellhorn `victory-loader/src/view_finish.rs` (415 lines), after larp PR #103 | Pairs with our 0180 (range allocator), which is the other half of the same hang family |
| 9 | Heap indices read as one value per wave on AMD | ReVIctory PR #205 (`087d7d9`) | RDNA 2 device loss; check whether RDNA 3 needs it |
| 10 | Never make a sampler in a view slot, or a view in a sampler slot | caiocpl `f7872e9` (38+/15−, `descriptor/host.rs`, `host.rs`) | Small; a device-loss class fix |
| 11 | Aperture back-off: flights land while a memory segment is near full (`VICTORY_SEGMENT_TIGHT`) | caiocpl `58f3e23`, `b084391`, `6fa8ab7` | For the 8 GB card's over-budget runs (`docs/performance.md`: 7,767 of 6,432 MB) |
| 12 | Barrier dedupe/collapse | larp PRs #1430 (`7774086`), #1485 (`17cbb1e`), #1508 (`4baa512`) | Our measured cost is barrier *entries* (`docs/performance.md`), which is what these remove |
| 13 | Tiered WDDM residency priorities | larp PR #1450 (`e834d67`) | Our 0141 measured +2 % inside the spread; read it for what differs |
| 14 | Pipeline hitches: never budget-drop one-time LUT/decoration pipelines; warm last runs' pipelines first | ReVIctory PRs #195 (`2396423`), #214 (`f7cb056`); larp #1277, #1344 | With our 0175 (urgent pipeline workers) |
| 15 | FSR 4 ML camera from the title's velocity pass | ReVIctory PR #169 (`02baf5c`) | For the frame-generation chat; port-gellhorn's FG runs on ReVIctory 0.4.0+ with the Series S profile |

Already here, so not to port again: the range allocator fix (0180), the
placed-view width (0179), the ordered clamp, `VICTORY_INPLACE`/card windows
(ours differ: `VICTORY_INPLACE_MB`), and a BC7 dictionary fix (0049). Check
0049 against port-gellhorn's BC7 note (*"skipped two bytes of a dictionary and
read 31 index words where there are 32"*, 2,101,646 of 2,866,176 blocks wrong)
before assuming they are the same fix.

### What not to spend runs on (their measurements, this card)

From port-gellhorn's "What didn't work" and extreme's "Testado sem ganho":
`lodScale`/`grassLod`/motion blur in `settings.xml` (the console build ignores
them); `VICTORY_OUTPUT=1280x720` (divide by zero at world load); a texture pool
of 1,536 MB (endless reload) or 2,048 MB (frozen cutscene cast: use 3,072);
frame generation on a compute queue (driver closes the game); 960x540; light
passes every second frame (flicker); kernel mitigations off; profile-guided and
`target-cpu=native`/fat-LTO builds; `VICTORY_SUBMIT_FRAMES=2`/`SUBMIT_DEPTH=128`;
256 snapshot buffers instead of 64; keeping the card awake between jobs.

### Decision owed by the owner

The runtime under Kalaga sits on a base that cannot be fetched, at 4-12 fps,
while two RX 7600 owners report 19-28 fps on ReVIctory 0.5.0 and larp. The
options, in order of effort:

1. Keep `kalaga-prs` and port rows 1-8 above (weeks, measured one at a time).
2. Add ReVIctory 0.5.0 + `port-gellhorn/patches/rx7600.patch` as a second
   runtime (`patches/revictory/UPSTREAM.toml`, a preset with its
   `presets/rx7600.txt`), and bench it against play3 at matched profiles.
3. The same with larp's AMD channel, which is the one with working RT
   (black shadows are this project's open picture bug).

Option 2 is one evening's bench and answers whether option 1 is worth it.

### Option 2, ready to run: the `revictory` runtime (2026-12-06)

`patches/revictory/` is ReVIctory 0.5.0 (`44406e7`, `UPSTREAM.toml`) plus one
patch: Port Gellhorn's `rx7600.patch` at `77c5ada`, unchanged, as a mailbox patch
with its author kept. `python -m kalaga patches --runtime revictory --strict`
applies it to a clean `44406e7` checkout (84 files, +11,302/−526, the counts
its README gives). It was **not built here** (this session cannot build
downloaded code); CI's three `revictory` legs now build it on Windows, and the
`gnu` leg says whether the no-Visual-Studio build works for it. If it does not,
Port Gellhorn's own route is the MSVC build (`setup.ps1`: VS Build Tools).

The presets read Port Gellhorn's preset file, vendored as
`patches/revictory/rx7600.txt`, the way its launcher does (thread counts
scaled to this PC's share of its 28 threads: 8 translating threads on the
5600X):

| Preset | What |
|---|---|
| `rx7600-revictory` | Series S, FSR Quality, FSR 3.1 frame generation, 30 fps cap. Their numbers: ~27 drawn, 30-40 shown |
| `rx7600-revictory-nofg` | The same without frame generation: what the runtime draws, for the bench |
| `rx7600-revictory-extreme` | Port Gellhorn's set with extremista13/extreme's measured differences on this card and a 12-thread i5: 6 translating threads with `VICTORY_THIN_SPLIT=1`, `VICTORY_VRAM_TARGET_PERCENT=80`, `VICTORY_TEXTURE_ROOM_PERCENT=88` (its long sessions lost fps without), 2 GB of windows. The other bench arm |
| `rx7600-revictory-x` | Series X (1440p drawn, 4K shown): the sharper picture at 10-11 fps (theirs) |

#### The series after Port Gellhorn (2026-12-06)

Taken from the commits extreme credits for its V1 (27.9 fps in the heavy city
against 24.2-25.8 for its build before them), cherry-picked onto the patch with
authorship kept; all four apply in order and give the tree that was read:

| Patch | Source | What |
|---|---|---|
| 0002 | ReVIctory PR #41 `2d0ed64` (staticman256) | Root views read over a 4 MiB line: vehicles' black bodywork and missing panels. Picture |
| 0003 | ReVIctory PR #77 `6261a70` (SovietBearz0r) | Page budgets scaled with the card's memory: an 8 GB card holds 1 GiB of title-memory pages for ray tracing instead of 3, 256 spare instead of 1,024 (`VICTORY_RT_MEMORY_MB` overrides) |
| 0004 | ReVIctory `ef81a86` (zeex64) | The two leading multi-MB refreshes spread across all threads (3-4 ms of one thread otherwise), one thread at a time in texture handback, the AMD pipeline-worker cap lifted once the library is loaded, `VICTORY_GUARD_HOT=200` by default. Opt-outs as in extreme |

Read and **not** taken, each for a reason:
- ReVIctory #51 `VICTORY_THIN_SPLIT`: already in 0.5.0; it is a switch, on in
  the `-extreme` preset.
- ReVIctory #69 `VICTORY_TEXTURE_MIP_DROP`, #195 (LUT pipelines never
  budget-dropped), #205 (AMD heap indices): built on ReVIctory code after 0.5.0
  (`castable_r9g9b9e5`, `residency`, the split `lower/`); a port is a rewrite,
  left to someone who can build.
- `676f08c`/`b7eb289` (two more render functions recompiled): in the `render`
  group, which Port Gellhorn measured as moving work to the translating threads
  for little and left out of its preset; extreme gates them off. Inert here.
- ReVIctory #214 (auto-warm in `play.ps1`): Kalaga's `prepare` already runs
  `victory warm`.
- extreme's own `VICTORY_CARD_WINDOWS_IDLE` and `VICTORY_HIDE_CURSOR`: its code,
  with no upstream commit to take.

#### Resizable BAR: probably off on this PC

`docs/amd-settings.md` asks for Smart Access Memory / Resizable BAR, but every
run log here says `card memory the CPU maps supported=false`
(`docs/performance.md`): Windows 11 offers that heap when the BAR is resized,
so it is most likely off in the firmware. Port Gellhorn's numbers are with it
on (since 2026-12-05; `VICTORY_VIEW_HEAP=small` was its workaround before).
In the BIOS: Above 4G Decoding **and** Re-Size BAR Support on (CSM off), then
Adrenalin → Performance → Tuning shows Smart Access Memory enabled. Check the
next log for `supported=true`. It costs nothing to try and helps both runtimes.

Saves: these presets use their own folder,
`%LOCALAPPDATA%\victory\data-revictory`, because ReVIctory migrates the saves it
finds to its own layout. `kalaga launch` warns when a config points
`VICTORY_DATA_DIR` anywhere else (e.g. the play build's `logs\pc-data`).

On the PC, in a **copied** config (never `logs\rdna-config.toml`; `home`
writes `victory_dir` into the config it is given):

```powershell
copy logs\rdna-config.toml logs\revictory-config.toml   # then delete its VICTORY_DATA_DIR line
python -m kalaga home --checkout revictory --runtime-dir D:\ReVIctory --config logs\revictory-config.toml
python scripts\gameslot.py run --name revictory --minutes 20 -- python -m kalaga launch --preset rx7600-revictory-nofg --config logs\revictory-config.toml
```

The first launch translates every shader and warms the pipelines (Port
Gellhorn holds input until its counter reaches 100 %): measure from the second.
Compare with play3 in the same window of `scripts\bench.py`, at matched
profiles: `rx7600-revictory-nofg` against `rx7600-rdna` (Series S), and
`rx7600-revictory-x` against `rx7600-rdna-retail`; then `rx7600-revictory`
against `rx7600-revictory-extreme` to pick the thread and memory settings
(`python -m kalaga session --checkout revictory` runs the three in turn).

### Bug review of rdna 0174-0180 (2026-12-06, read, not run)

| Patch | Finding | Done |
|---|---|---|
| 0178 | `placed_twins` took the placed-texture lock and looked the texture up on **every** texture copy and then threw the result away when `VICTORY_PLACED_COPIED` was off (the default): a hot-path cost for nothing, and its comment named a `twin_would` counter that does not exist | **fixed**: returns at once with the switch off (same line count, hunks re-checked) |
| 0180 | Checked: `hash` in `run.rs` is the executable's plain hex digest (0012), and this PC's boot log shows `b99f876b74d4a77f…`, so the build check matches. The wrapper's three arguments match the Win64 registers the prologue reads (`rcx`, `edx`, `r8`) | nothing to fix; confirm `range allocator: slot ensure wrapped` in the first log with the switch on |
| 0175 | A draw can raise a worker just after it finished the pipeline: that worker then makes one more, unrelated pipeline at normal priority before dropping back. Harmless. Its test reads a process-wide counter, so it can fail if another test makes a pipeline wait at the same moment | noted; rerun alone if it fails |
| 0177 | The room after the library is `Vec` capacity: safe as long as the bytes are not copied into a new `Vec` (a clone keeps only the length) | noted; check `Blob::Held`'s users if the crash returns |
| 0179 | With the switch off, every width-0 view still works out its range for the log line | noted; cheap, kept for the diagnosis it gives |
| 0174, 0176 | Nothing found | — |
| `scripts/portwatch.py` | "Known" matched prefixes (`foo/bar` inside `foo/barbaz`) | **fixed**, with a test |
| `scripts/pinbundle.py` | Left a `kalaga-pin-*` branch in the PC's clone | **fixed**: the ref is removed after bundling, with a test |
