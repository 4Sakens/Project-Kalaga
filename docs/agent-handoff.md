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

1. **One game process at a time.** `kalaga launch` closes any running
   `victory.exe`. Before launching, check whether one is running. If it is,
   another agent may be testing: wait, don't kill it.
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
6. Measure fps the same way every time: median of the last 25 frame-log
   lines with 1000+ draws/frame, same save (Chapter I, the boat), against a
   same-build baseline.
7. No personal data and no game files or extracted game art in the repo.

## Facts that are easy to get wrong (checked)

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
| Freebuff | GPU per-command cost (barriers, lists, indirect windows) | handed over | 2026-11-28 | — | Prompt based on `docs/performance.md` (f4c8fe8) |
| Freebuff (memory) | Out-of-memory during loading: the memory account, the window
  copies, peak commit before/after | patch 0100 built and tested; the three-load
  A/B is still owed | 2026-11-28 19:44 | 2026-11-28 20:20 |
  `docs/performance.md` "The out-of-memory crash"; `patches/rdna/0100`;
  `scripts/memreport.py`; worktree `D:dna-mem` |

## Done recently (verified)

- rdna 0097 mouse auto-lock · 0098 colour-speck filter
  (`VICTORY_AMBIENT_TINT`) · 0099 mouths move (`VICTORY_HALF_BITS`) · quality
  preset at 4K output · 6-core pools + `VICTORY_ASK_GAP_KB=1024`
  (6.8 → 8.4–8.6 fps). See `patches/UPSTREAM-PRS.md`, nineteenth and
  twentieth passes.
