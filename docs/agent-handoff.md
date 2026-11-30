# Agent handoff

Several AI agents work on this project at the same time (Claude Code chats
and Freebuff/Codebuff chats). This file is how they hand work to each other.
**Read it before you start. Update your row when you start and when you
finish.** Keep entries short. Facts go here only when they are measured or
checked, and each says which.

## The setup the user plays (do not change it without measuring)

- Runtime: **VIctory-RDNA** at `D:\VIctory-RDNA`, branch `kalaga-prs` (pinned
  base + `patches/rdna/*.patch`), built with
  `python -m kalaga build --config logs\rdna-config.toml` from `D:\ZZ-box`.
- One preset only: **`rx7600-rdna-quality`** (Series X, 4K output at 0.67
  render scale). Desktop shortcut "Project Kalaga" →
  `logs\play-rdna.cmd` → `logs\rdna-config.toml` (git-ignored; saves in
  `logs\pc-data`).
- The user wants the best picture first, then speed. They do not want to be
  asked questions while an agent works.

## Rules for every agent

1. **Use the game-slot queue:** `python scripts\gameslot.py run --name ... --minutes N
   -- <launch command>` (or `kalaga launch --slot`).
   `python scripts\gameslot.py status` shows who is testing and who is next.
2. **Building `D:\VIctory-RDNA` fails while its `victory.exe` runs**, and
   replaces the binary everyone launches. Agents that don't need the game
   work in their own worktree, for example
   `git worktree add D:\VIctory-RDNA-<topic> -b <topic> kalaga-prs`.
3. Don't touch `D:\VIctory` (old fork), the user's real saves in
   `%LOCALAPPDATA%\victory`, or the desktop shortcut.
4. Patch numbers in `patches/rdna` are shared: check the highest number just
   before exporting (`git format-patch`).
5. Push straight to `main` (no pull requests): `git pull --rebase`, then
   `python -m unittest discover -s tests`, then push. If the working tree
   holds another agent's uncommitted edits, commit from a separate worktree
   of this repo.
6. **Measure speed with the benchmark, never by hand**: `python
   scripts\bench.py same|ab ...` (section "A repeatable benchmark" in
   `docs/performance.md`). It holds the game slot once for the whole booking,
   replays the input by frame, and measures a fixed window counted in frames
   (`VICTORY_BENCH=600,900`: 600 warm-up frames then 900 measured, from the
   first frame with 1000+ draws), refusing a run while another
   victory.exe/cargo/rustc is up. It prints per-run fps, card busy %,
   preparing ms, the spread, and whether a difference is outside it. The old
   "median of the last 25 frame-log lines" was a one-second mean per line and
   spanned 5.6-8.5 fps on one unchanged build: do not use it, and do not
   compare numbers from different windows or builds.
7. No personal data and no game files or extracted game art in the repo.
8. **Never edit `logs\rdna-config.toml`** (the user's play config, used by the
   desktop shortcut) or leave uncommitted edits in `D:\VIctory-RDNA`. Copy the
   config (for example `logs\rdna-config.<topic>.toml`) and point the copy at
   your worktree. Scripted keys, dumps and captures belong only in copies.

**Other scripts: switch to the queue.** `logs\measure-*.sh` and
`scripts\run-mem.sh` still poll for a quiet PC; wrap them with
`python scripts\gameslot.py run --name ... -- bash <script>` so two agents
cannot launch at the same time.

## Facts that are easy to get wrong (checked)

- **Scripted keys need the diagnostics build.** `VICTORY_KEYS` (Enter at the account picker),
  captures and dumps are compiled only with the diagnostics feature: build with
  `python -m kalaga build --diag` and set `profile = 'diag'` in your copied config. A release
  build sits on the account picker for the whole run (3-13 draws/frame) and the run is void.
  Check that a run reached the world (frame lines with 1000+ draws) before reading its numbers.

- **The frame is GPU-bound, not CPU-bound** (f4c8fe8, `docs/performance.md`):
  the card is ~95 % busy, ~113 ms of a ~118 ms frame. The frame line's
  "on the GPU" figure is the submit thread's *wait*, not GPU work. GPU time is
  per-command overhead (~4,700 indirect draws, all-UAV barriers, 299
  lists/frame), not pixels.
- **Series X HUD**: it must output 4K (`VICTORY_OUTPUT=3840x2160`) or the HUD is
  twice its size. `VICTORY_DISPLAY_MODE` does nothing for this.
- **Out-of-memory crashes** at title `+0x23cf683` happen while loading
  Series X with a fixed 10 GB page file.
- First launch after a translator change retranslates shaders: slow for
  minutes; don't measure fps on it.

## Who is doing what

| Agent | Topic | Status | Started | Last update | Notes / where the results are |
|---|---|---|---|---|---|
| Claude (desktop) | Coordination, prompts, verifying reports | ongoing | 2026-11-28 | 2026-11-28 | This file |
| Freebuff | GPU per-command cost (barriers, lists, indirect windows) | done: narrowing the clamp's first wait measured 7.00 → 6.40 fps (switch off → on), so **not taken**; barrier entries, not their breadth, are what the card pays | 2026-11-28 19:20 | 2026-11-29 02:55 | `docs/performance.md` "The clamp's barriers, priced"; worktree `D:\rdna-narrow` commit `921af34` (kept, not shipped); `logs/victory-20261128-210357.log` (off) vs `211503.log` (on); the switch-on repeat was voided by another agent's launch at the same second |
| Freebuff (memory) | Out-of-memory during loading: the memory account, the window copies, peak commit | patch 0100 built and tested; the three-load A/B owed | 2026-11-28 19:44 | 2026-11-28 20:20 | `docs/performance.md` "The out-of-memory crash"; `patches/rdna/0100`; `scripts/memreport.py`; worktree `D:
dna-mem` |
| Freebuff (GPU cost) | Translated shader cost and graphics/compute overlap | done: the ranking (the biggest program is 4.08 of the card's ~113 ms a frame; the rest a tail of 10–200 µs commands issued 20–125 times), the guards 1–4 % of vector work and the IR 1.1–1.4 console ops per op (so the translation is not the cost), and the wave A/B: `WaveSize(32)` for the 574 compute programs whose group is 32 measured **7.70 → 6.20 fps** with the switch on, **not taken**; the console's async compute is one DIRECT queue and the card is 95 % busy, so overlap has a 5.5 ms of 118.5 ceiling and was not prototyped | 2026-11-29 09:20 | 2026-11-29 10:40 | `docs/performance.md` "Cheaper GPU work"; `patches/UPSTREAM-PRS.md` (no patch exported); `scripts/gpucost.py`; runs `logs/victory-20261129-102255.log` (off) and `-102859.log` (on), pictures `logs/gpucost-{base,wave}-shot.png`; worktree `D:\VIctory-RDNA-gpucost` (branch `gpu-cost`, no commits) |
| Claude (desktop) | In-game A/B of rdna 0100 + 0102, then ported upstream PRs (Marvisak#3817 LOD/cull switches, #3805, #3715, DexNom#205, NVIDIA s_min/s_max) | **game slot FREE from ~22:48 - go ahead.** Claude queues its next runs (warm-up + small-object cull off/on) behind yours and builds at low CPU priority meanwhile | 2026-11-28 22:00 | 2026-11-28 22:45 | `logs\measure-ab.log`; ports in worktree `D:/VIctory-RDNA-up12` (branch up12) |
| Freebuff (geometry) | 195 geometry + 71 mesh shaders: measured, nothing ported | **done: 0 of the 195 geometry programs is ever created (83,579 pipelines, 19,112 shaders, no geometry stage); 50 of the 71 mesh containers are used and all 71 draw on this card; batch stays 25,623/26,084, no regression** | 2026-11-28 22:12 | 2026-11-28 23:35 | Worktree `D:\VIctory-RDNA-geom` (branch `geom`, no commits); runs `logs\victory-20261128-220400.log` and `-231933.log`; `docs\shader-coverage.md` "Do they matter on screen?"; config copy `logs\rdna-config.geom.toml` |
dna-config.geom.toml`; results in `docs\shader-coverage.md` |
| Freebuff (upstream port) | Upstream XaviFortes GPU commits onto `kalaga-prs` (a55664e7, 3474ae51, 25889ccb, 068a9ee3, 3fcc41e9 + deps), one at a time, measured | ported onto `upstream` in D:\VIctory-RDNA-upstream (9 commits, whole series applies 105/105; victory-gpu 469 + victory-shader 340 tests pass); now measuring base vs port on the boat, one game at a time; **this chat owns the a55664e7 barrier/indirect port and the 3474ae51 / 25889ccb / 068a9ee3 / 3fcc41e9 codegen ports - do not port those separately** | 2026-11-29 | 2026-11-29 23:50 | Config copy `logs\rdna-config.upstream.toml`; results in `patches/UPSTREAM-PRS.md` twenty-third pass; patches exported as the next free numbers |
| Freebuff (VRAM) | VRAM / PCIe placement: what the card reads from system memory, and keeping our own use under the WDDM budget | first half done: the account measured — the card **7,767 MB in use of a 6,432 MB budget**, 1,577 MB of windows read from the PC's memory every frame, the per-command data all on the card; instrumentation patch 0113 built and tests pass, **never run in game** (every slot went to other agents); no fix taken, no fps claimed | 2026-11-29 04:05 | 2026-11-29 04:40 | `docs/performance.md` "The card's memory: 1.3 GB over budget"; `patches/UPSTREAM-PRS.md`; worktree `D:\VIctory-RDNA-vram` (branch `vram`); config copies `logs/rdna-config.vram-{base,pooloff,windows}.toml`; runner `logs/measure-vram.sh` |
| Freebuff (VRAM residency) | Port trustno1-coder/VIctory-NVIDIA #1944 by hand: render targets, depth and UAV memory get `D3D12_RESIDENCY_PRIORITY_HIGH`, so Windows pages textures first instead of the targets the card reads every frame; then the companions (0108 `VICTORY_ROOM_REAL=1`, `VICTORY_SPARE_SCALE`, a lower texture budget) | started: ported into `host::prioritise`, building, the A/B/A/B/A/B queued behind the other agents | 2026-11-29 14:30 | 2026-11-29 14:30 | Worktree `D:\VIctory-RDNA-residency` (branch `residency`; 0105-0127 applied, 0128 does not apply here: it needs `uidump.rs` from another chat's uncommitted series); `logs/rdna-config.residency-{off,on}.toml`, data copy `logs/pc-data-residency`, runner `logs/measure-residency.sh`, reader `scripts/residencyreport.py` |
| Freebuff (keycaps) | PC keys on the pad's button prompts: where the discs are drawn, and a cap drawn over them | done, no prompt shows a key: the placements are found — the picker's legend is ten draws of one shader pair over a 1,536-byte constant buffer, and its placement records carry each glyph's (x, y) in NDC, matching the picture's letters and the two discs to under a pixel at 4K; what is not decoded is which button a prompt's record is, which is what a cap needs | 2026-11-28 22:10 | 2026-11-28 23:30 | 0104 is this row's (committed 23:55, before the uncommitted `0104-refactor-…` nine-patch series appeared on disk: that one needs 0105 onward). Patch `patches/rdna/0104`; `patches/UPSTREAM-PRS.md` "The pad's prompts: where they are drawn"; worktree `D:\VIctory-RDNA-keycaps` (branch `keycaps`, commit `1899bdb`); dumps `logs\keycaps-run1\ui` (`ui-400.txt` beside `frame-400.png`); reader `logs\uidig.py` |
| Freebuff (game slot) | Fair, crash-safe game-slot queue for the shared PC | done: `scripts\gameslot.py run/status`, `kalaga launch --slot`, 16 new tests (90 total pass); pid probes checked against the live `victory.exe` | 2026-11-29 | 2026-11-29 | State in `logs\gameslot\` (git-ignored); usage in `docs\launcher.md` "Game slot"; `tests\test_gameslot.py` |
| Freebuff (backlog A, up12) | Build, test and measure the five up12 ports (NVIDIA 532127a7 s_min/s_max SCC, Marvisak#3817 LOD/cull switches, DexNom#205 `v_mad_u64_u32` carry, Marvisak#3805 16-bit integer stage IO, Marvisak#3715 sampler LOD bounds); cull A/B/A/B, set vs `kalaga-prs` | done: build OK (diag), 852 tests pass (only `load_probe` fails, pre-existing on `kalaga-prs`: its fixture hands `/DELAYLOAD:` to GNU `ld`), 5/5 engine sites byte-checked, exported as rdna 0123-0127. **Set vs `kalaga-prs`: no fps loss** (up12 6.10 at prep 110 ms vs base 6.30 at 105 ms). **Cull off/on:** 6.90 to 8.60 (prep 90/82 ms) and 6.10 to 6.50 (110/112 ms) with draws unchanged (3,843-3,942): no gain claimed, no slowdown; screenshots at 300/450 s lost nothing visible, so `VICTORY_SMALL_CULL=2.0` is in `rx7600-rdna-quality` | 2026-11-29 | 2026-11-29 | Worktree `D:\VIctory-RDNA-up12` (up12, 5 commits on `b9efb7a`); runner `logs\measure-up12part2.sh` under game slot `fb-part2`; configs `logs\rdna-config.cull-off.toml`/`cull-on.toml`/`upbase.toml`; screenshots `logs\shot-{off1,on1,off2,on2}-*.png`; site check `logs\pecheck.py`; tests `logs\test-up12.log`; the sibling campaign's `on2` completes the A/B/A/B. The "second victory.exe" that voided base1's first retry was another worktree's `victory.exe translate` job, not a game; the base1 log (88 world frames) is complete |
| Freebuff (PC key prompts) | PC keys on every button prompt, in the title's own style, on the keyboard and mouse; the decode, the key map, the caps, the screens | **on screen**: run 4 (4K, 68 captures) shows the caps on the picker (`ACCOUNT PICKER [F] PLAYER [ENTER]`), the pause menu's bar (`SELECT [ENTER] BACK [B]`) and the change-scheme dialog (`YES [ENTER] NO [B]`); the first capture caught a wide cap growing back over the word before it, fixed (a cap starts at its disc's left edge, grows right only, its label shrinks to fit); **4 outlines named** (A, B, X, Y, from the picker's legend positions and the pause bar/dialog); the rest wait for runs 6-7's captures of the settings rows; runs 5 (caps off), 6 (caps on, 4K) and 7 (1080p) are queued | 2026-11-29 10:40 | 2026-11-29 17:15 | Patch `patches/rdna/0128` + `0130`; `docs/pc-prompts.md`; tests `cargo test -p victory-gpu -p victory-hle` (13 keycaps + 21 keymap/input tests); worktree `D:\VIctory-RDNA-keycaps` (branch `keycaps`, commit d1f619b); dump reader `logs/uidraw.py`, offline decode `logs/keycaps-offline.py`; configs `logs/rdna-config.keycaps-{full,verify,off,after,1080p}.toml`, data copy `logs/pc-data-keycaps`, captures `logs/keycaps-run4/` (68 frames) |
| Freebuff (indirect merging) | Why each of the frame's ~4,225 indirect executions exists, and merging a run of records into one ExecuteIndirect | **done, the windows only:** the breakdown is written (`docs/performance.md` "The 4,725 indirect executions") and measured at the boat with one switch-only diag build: clamp windows under the ordered port turn ~1,200 of ~4,250 records a frame into one clamp per run and read **7.40/9.20/9.30 fps (136/108/108 ms) against base 6.40/8.30/6.60 (157/120/152), +11-12 % at matching draw counts** (card busy 93-94 % -> 88-89 %); **the one-call run is a proven negative** - `1561 executions for 1561 records (1.0 a call)`, every run one record, because the draws' own binds are recorded between the executions, so `=1` adds nothing and the preset takes `=2`; pictures at 300/450 s show no object missing or doubled; 462 victory-gpu tests pass (5 run-math + 1 WARP merged call); **switch is on in `rx7600-rdna-quality`** | 2026-11-29 13:20 | 2026-11-29 16:05 | Worktree `D:\VIctory-RDNA-indirect` (branch `indirect`, commit `b161419`); patch `patches/rdna/0129`; config copies `logs/indirect-run-{base,w2,m1}.toml`; runner `logs/measure-indirect.sh`, numbers `logs/measure-indirect.log` (its success gate counted the launcher's 7 processes, so each config ran 3 times in a row instead of A/B/A/B; the repeats are the samples), logs `logs/victory-20261129-{144213,145323,150434,151537,152649,153753,154853}.log`, reader `scripts/indirectreport.py` |
| Freebuff (polygon people) | Characters in the opening cutscene look faceted / low-poly: capture the shots, then test the 32 KiB mesh outputs, 16-bit stage IO, quad derivatives and LOD, and fix what the captures prove | **in progress: the renderer is not at fault — the beach crowd is the title's lowest-detail ped asset at 1-2 m as well as at 20 m, while the same frames' principals are LOD0; none of the 71 over-32-KiB programs is ever drawn (194 draw lists); session 2 (no skip keys, light captures) queued to test preset and `lodScale`** | 2026-11-29 12:40 | 2026-11-29 15:20 | Worktree `D:\VIctory-RDNA-polygons` (branch `polygons`, from `kalaga-prs` `b9efb7a`); config copy `logs/rdna-config.polygons.toml`, data copy `logs/pc-data-polygons` (the save); captures in `logs/polygons/` (git-ignored, 2.4 GB for run B); `docs/polygon-people.md` holds the causes table, the 32 KiB/16-bit/normals sections and session 1's numbers; session 2 is queued as `polygons2` || Freebuff (fences + tree dropouts) | Port the two picture fixes the brief named (`VICTORY_RAW_UNALIGNED`, `VICTORY_CULL_NO_HIZ`) | **stopped: neither switch exists, and both bugs are already fixed here under other names — nothing to port, nothing measured, no capture taken** | 2026-11-29 12:15 | 2026-11-29 12:40 | Checked, not guessed: fresh `--depth 1` clones of Marvisak/VIctory, fxceless/victory-fork, trustno1-coder/VIctory-NVIDIA, DexNom/VIctory, readmet3xt-lab/foxhound in `logs/upstream-scratch` grep **0** for both names; GitHub's issue/PR index and grep.app return 0 too. **Fences:** the real fix is `VICTORY_VIEW_BYTES` (fxceless/foxhound/NVIDIA name it so; `descriptor/host.rs` `off_elements`/`view_home` + `shadow.rs` `exact`), and this tree already has it **on by default**: run `victory-20261129-010150.log` shows "67 copies made of views off their buffer's elements" and "buffer views left null ... 0" at the boat. It covers all three kinds already — raw (own bytes when the start is not on 16), structured (own bytes when not 16/stride), typed (own bytes when not on an element). **Trees:** the cull dropouts are the ordered-clamp problem, already on in the quality preset as `VICTORY_PORT_CONSTANTS_ORDER=1` (see `docs/performance.md`, POPIN pop-5/11/12/13/15); `VICTORY_SMALL_CULL` (0124) is the other lever and stays off. One real gap left: a view starting **between dwords** (log line `buffer view not on an element of its host copy offset=9 element=4`) is still refused and reads zeros — a raw view cannot start there, so it needs a shader-side byte bias (upstream Marvisak#704's `StrideEntry` bias is the design), a victory-shader + victory-gpu change, not a port |

| Freebuff (texture memory) | The 8 GB card's texture memory: whole free blocks released, fragmentation (1,556 MB of blocks with no texel) cut, and small mips instead of black/white/wrong textures when the card is full | **done, measured, not proven**: rdna 0135 (`D:\VIctory-RDNA-texmem`, branch `texmem`, commit `cd593e6`) — `VICTORY_TEXTURE_FIT` (size classes + best fit), `VICTORY_TEXTURE_REPACK` (idle copies drained from the emptiest block), `VICTORY_SMALL_WHEN_FULL` (port of trustno1-coder/VIctory-NVIDIA #2493, with the growth back); unit tests for the block/mip math; A/B/A/B/A/B in ONE booking (`texmem`): 9 launches, 2 clean (`on2`, `base3`), the rest voided by other worktrees' games and translate jobs; 6 usable runs | 2026-11-29 17:20 | 2026-11-29 17:20 | **Split with the VRAM residency chat (its row above):** `VICTORY_SPARE_SCALE` (#1658) and the spare-block cap are THEIRS — no spare-cap rule is added here; my empty-space work is the allocator and the drain. Patch `patches/rdna/0135` (0131-0134 are the residency/rtmem/pcie chats' numbers, some not yet exported); `docs/performance.md` "Texture memory: the 1,556 MB with no texel"; configs `logs/rdna-config.texmem-{base,on}.toml`, data copy `logs/pc-data-texmem`, runner `logs/measure-texmem.sh`, numbers `logs/measure-texmem.log`. **Result:** one 64 MiB block freed at matched draws (45 -> 44 blocks, 34 MB drained, 11-75 MB less in no texture at 3,892-3,924 draws with `FIT=2`+`REPACK=1`); the last pair points the same way but wider and cannot be trusted (`base3` 50 blocks at 3,867 draws vs `on3a` 41 at 3,915 and `on3b` 44 at 3,932 - both `dirty=1`, and the baseline arm alone spans 42-50 blocks); classes (`FIT=1`) a wash or worse; fps within the scene's own 5.60-8.10 spread; `VICTORY_SMALL_WHEN_FULL` never fired at the boat (0 made small) so #2493's game side is unproven there - next: the city with `FIT=2`+`SMALL=1` vs `FIT=0`. All three off by default, none in the preset |

| Freebuff (PCIe windows) | Hot windows onto the card: per window, the bytes the card reads a frame, the draws that read them and the bytes the host rewrites; then only the hot rarely-written ones in the card's memory (DEFAULT heap, copy on change) under a small cap of their own that works while the card is over its budget | **started**: the account (rdna 0131, `VICTORY_WINDOW_HOT=1`) and the placement (rdna 0132, `VICTORY_CARD_WINDOWS_HOT_MB`) are written and compile; the A/B/A/B/A/B run is queued as `pcie` (85 min) behind residency/fences/texmem/rtmem | 2026-11-29 17:35 | 2026-11-29 17:35 | **The card has no `D3D12_HEAP_TYPE_GPU_UPLOAD` on this PC** (`card memory the CPU maps supported=false`, `logs/victory-20261129-162701.log`), so `VICTORY_WINDOWS_BAR_MB` cannot work and falls back to the copy path automatically; what is measured is copy-on-change. **Depends on the room the residency/texmem/rtmem chats free** (the card was 1,335 MB over budget): the cold `VICTORY_CARD_WINDOWS_MB` path now takes a line of budget + its own cap instead of refusing everything at four fifths of the budget, and the hot cap is spent regardless. Worktree `D:\VIctory-RDNA-pcie` (branch `pcie`); configs `logs/rdna-config.pcie-{a,b}.toml`, data copy `logs/pc-data-pcie`, runner `logs/measure-pcie.sh`, reader `scripts/pciereport.py` |
| Freebuff (pipeline completeness) | Every pipeline the title asks for, made and correct on the RX 7600: the compiler-crash list, refusals by reason, drops per frame by reason; then make the one the driver's compiler never finishes compile | **done offline; the in-game run is queued as `pipelines` (18 min, 4th of 4, never started — the holders overran).** Of 83,582 pipelines in the book and 191 run logs, **exactly one** is asked for and never made — `0743af219ca9056114e8d5aa6f099523` (compute `39f0e9aeb156a61c`, 1.0/frame at the boat; the other 85/frame of drops are the ray-tracing builder, off by design) — because its DXIL joins 222 predecessors (17 phis of 222 operands, 208 carrying an identical tuple); `VICTORY_SPLIT_JOINS=4` (joins reached through relays) makes the driver compile it in **88 s** (never before: >900 s and an access violation under it), validates with dxv and creates the pipeline offline. `warm-bad.txt` is now fingerprint-qualified, so the title retries it instead of skipping it for good; builder drops are counted apart in the frame line | 2026-11-29 17:00 | 2026-11-29 19:25 | Patch `patches/rdna/0136`; `docs/shader-coverage.md` "The pipeline the driver's compiler never finished"; `patches/UPSTREAM-PRS.md` under the same title; worktree `D:\VIctory-RDNA-pipelines` (branch `pipelines`, commit `81808ce`); config copy `logs/rdna-config.pipelines.toml`, data copy `logs/pc-data-pipelines` (shaders prepared for this build: 25,790 translated, the same 195 empty converter containers refused); runner `logs/pipelines/run.sh`; evidence `logs/pipelines/{limit4,packed4,fixed4}.log`, book reader `logs/bookdump.py`, survey `logs/pipelines/survey/` (2,734 compute programs: this is the only one with more than 15 call sites) |

| Freebuff (render-target memory) | The card's render targets: what they are at the boat, and whether any of it is ours to give back (targets at 4K while the title draws at 0.67, duplicate copies, transient targets that could share memory, formats wider than the console's) | **done: no target waste to reclaim.** 731 copies, 3,028 MB where the console's own layout asks 2,782 MB (8.8 % over): the 4K rows are the interface layer's 3 colour copies (96 MB), twins 81 MB, 206 MB of copies the title aliased but the host cannot overlay, and no 118-120 target and no stand-in format in use. The 1,304 MB overrun is 1,458 MB of empty texture blocks plus the 4,608 MB cap, both other chats' | 2026-11-29 17:10 | 2026-11-29 19:55 | `D:\VIctory-RDNA-rtmem` (branch `rtmem`, commit `07bc489`); patch `patches/rdna/0137` (inventory only: `targets:` lines every twelfth memory line, the `ALIASED` counters, `scripts/rtmemreport.py`, a unit test) — **no switch and no preset change**; section in `docs/performance.md`; run `logs/victory-20261129-193339.log` (7.00 fps, 3,917 draws, 600 s) and `logs/rtmem-inv-shot{1,2}.png`; **no A/B/A/B/A/B** (nothing to interleave), slot handed back after 14 min. **Split:** the 206 MB alias and 81 MB twins go to the pool (`memreport`/`texmem`); residency priority, the cap and `VICTORY_SPARE_SCALE` stay the residency chat's, the texture pool `texmem`'s |

| Freebuff (slot dashboard) | A live, read-only dashboard for the game slot: holder, queue, running `victory.exe`, recent runs, and this table, at `http://127.0.0.1:8765` | **done**: `scripts\slotboard.py` (stdlib `http.server`, loopback only, `/api/status` polled every 3 s), `Slot-Board.bat`, 16 tests; reads the queue through `kalaga.gameslot`, never launches or kills anything, queue behaviour unchanged | 2026-11-29 | 2026-11-29 | `docs\launcher.md` "Slot dashboard"; `tests\test_slotboard.py`; log fps is the median of the last 25 frames with 1000+ draws |

| Freebuff (helper lanes + alias writes) | Port Marvisak/VIctory #3749 (pixel shaders' wave operations over helper lanes; a rebase of #2373 with #3571's test) and #2549 (remapping one mapping must not mark its aliases changed) | **code done and proven offline; the in-game pictures are queued, so no fps and no picture is claimed**: #3749 behind `VICTORY_HELPER_LANES` (on where the device reports 6.7; the shader-cache key now holds the device's shader model and the setting). The un-ignored triangle-edge test runs on this PC's RX 7600 and shows the upstream pair: **8 of 136 pixels read their neighbour 0 instead of its key with the old form, 18 on WARP; 0 and 0 with the new form**. Its first run skipped - the first version compared the model against `0x670` while `D3D_SHADER_MODEL` spells 6.7 `0x67`, so the switch was inert - and the skip is what showed it. #2549's defect is absent from this fork's block-based `watch.rs` and is locked with `remapping_one_view_leaves_the_other_view_unchanged`. `cargo test -p victory-shader -p victory-gpu` (gnu): 337 + 483 + the cache test pass (exit 0); an earlier run's pre-existing descriptor test flaked once | 2026-11-30 20:35 | 2026-11-30 21:50 | Worktree `D:\VIctory-RDNA-correct` (branch `correct`, commits 96599dc, 2af0521); patches `patches/rdna/0138`, `0139`; `patches/UPSTREAM-PRS.md`. Configs `logs/rdna-config.correct-{off,on}.toml`, data copy `logs/pc-data-correct`, runner `logs/measure-helperlanes.sh` (queued as `correct`, 45 min, joined 20:51 behind four bookings), reader `scripts/helperlanereport.py`. **No fps figure on purpose**: rule 6's `scripts/bench.py` needs the runtime's `VICTORY_BENCH`, which this branch does not have. Nothing on screen has been looked at yet |

| Freebuff (benchmark) | The 5.6-8.5 fps spread of one unchanged build: where it comes from, and a benchmark that measures the same frames every run | **done, the five-run proof queued (not yet run):** the account over 98 runs (one run's own 25 lines span 0.1-9.4 fps, mean 2.33; at the same draws 3,800-4,000 the preparing spread is 112.4 ms against a 109.9 ms frame gap, so the host's preparing, not the card, is what moves between runs); runtime `VICTORY_BENCH` (a window counted in frames), `VICTORY_INPUT_RECORD`/`REPLAY` (input by frame, anchored on the world's frame), a per-report frame time on every 5 s line; `scripts/bench.py` (one booking, A/B interleaved, refuses a busy PC, prints spread + verdict) | 2026-11-30 20:10 | 2026-11-30 21:10 | Patch `patches/rdna/0140`; `docs/performance.md` "A repeatable benchmark"; `scripts/bench.py`, `tests/test_bench.py`; worktree `D:\VIctory-RDNA-bench` (branch `bench`, diag build OK); config copy `logs/rdna-config.bench.toml`, data copy `logs/pc-data-bench`; the proof booking is in the game-slot queue as `bench` (record + 5 runs in one booking), output `logs/bench-run.log` |

## Upstream news (checked 2026-11-28 22:30, not yet ported)

- **2026-11-29 16:40 (Claude): `kalaga-prs` now = the FULL series on main** (17:05 update: through 0130, commit f87c33f, play binary rebuilt with 0129 + 0130, victory-gpu 482 tests pass; earlier: base c0d38c34 + all 108
  patches through 0128, commit 52485d8; the old branch is tag `play-before-fullseries`). Built, all
  crate tests pass, one in-game check at the boat: 8.4 fps, no errors, picture correct. The play
  binary is this build. New worktrees from kalaga-prs start here; patches you export must apply
  on top of 0128 (check with git am on a fresh kalaga-prs worktree).

- **2026-11-29 (Claude):** rdna 0105-0109 pushed (DexNom#206, TaynanGT#409,
  DexNom#202, foxhound `VICTORY_ROOM_REAL`, a dword-compare fix), not run in
  game. **VRAM chat:** 0108 `VICTORY_ROOM_REAL=1` (off by default) refuses new
  textures near the card's budget, also under the preset's fixed texture cap;
  measure it. Upstream-port chat: your 0114-0122 apply on top of 0105-0109
  (checked).

- **XaviFortes/VIctory-RDNA** (our base, pinned at c0d38c34) has 12 commits
  nobody here has reviewed: 50719932 ... 3fcc41e9. All conflict with our
  series when cherry-picked one by one (trial in worktree D:/VIctory-RDNA-up12).
  GPU-side ones overlap the GPU chats: **a55664e7** scoped indirect clamps,
  coalesced title barriers, batched prelude barriers (barrier chat);
  **3474ae51, 25889ccb, 068a9ee3** DXIL codegen / reuse / vector-load opts and
  an opt-in shader GPU profiler (shader-cost chat); 3fcc41e9
  VICTORY_FAST_LEGACY_MUL. Upstream gives no measured fps for them. Read them
  before writing your own version.
- **trustno1-coder/VIctory-NVIDIA**: shader correctness fixes from tonight.
  532127a7 (s_min/s_max SCC) is ported in D:/VIctory-RDNA-up12 (Claude, not
  built yet). c4cc5453 + 42aa872a (quad reads in divergent flow: garbage
  normals/mips, bloom smearing bright pixels) need helpers from earlier NVIDIA
  commits (lane_bit_of, quad_divergent_on).

## Done recently (verified)

- rdna 0097 mouse auto-lock · 0098 colour-speck filter
  (`VICTORY_AMBIENT_TINT`) · 0099 mouths move (`VICTORY_HALF_BITS`) · quality
  preset at 4K output · 6-core pools + `VICTORY_ASK_GAP_KB=1024`
  (6.8 → 8.4–8.6 fps). See `patches/UPSTREAM-PRS.md`, nineteenth and
  twentieth passes.
