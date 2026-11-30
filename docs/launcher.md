# Project Kalaga tooling (`kalaga`)

`kalaga` is the glue layer of Project Kalaga. It does not reimplement the
runtime: it locates and validates the local console dump, checks what the
machine can actually build and run, builds the Rust runtime with the correct
toolchain, stages the shader compiler, starts the title through it, and writes
logs and a machine-readable report when something fails.

It is plain Python 3.11+ with no third-party dependencies, so it runs on a fresh
Windows install before anything else is set up.

## Why a separate layer

The repository already contains three implementations of the hard parts
(XCL's platform runtime, VIctory's GTA VI layer, FiveStar's C# port). The
missing piece was never another runtime — it was a repeatable way to answer
"are my files good, can this machine build it, and what exactly ran?".
That is what this layer does, and it is the piece that a launcher needs.

## Install

Nothing to install; run it from the repository root:

```powershell
python -m kalaga --help
python -m unittest discover -s tests -v      # 33 tests
```

Optionally install the console entry point:

```powershell
pip install -e .
kalaga doctor
```

## Configuration

Copy `kalaga.example.toml` to `kalaga.toml` (git-ignored) and set the paths.
Resolution order: `--config`, `KALAGA_CONFIG`, `kalaga.toml`, defaults.

| Key | Meaning |
|---|---|
| `game.dir` | the dump to run |
| `game.root` | where `locate` searches when `dir` is empty |
| `game.expected_title_id` / `expected_version` | refuse anything else |
| `game.manifest` | `.torrent` used as a file/size manifest |
| `runtime.preferred` | `victory` or `xcl` |
| `runtime.victory_dir` / `xcl_dir` | checkouts of the runtimes |
| `runtime.target` | Rust target triple; empty = host default |
| `runtime.toolchain` | rustup toolchain to use, e.g. `1.98.1-x86_64-pc-windows-gnu` |
| `runtime.toolchain_bin` | folder prepended to PATH for builds (mingw-w64 `bin`) |
| `runtime.profile` | `release` (default) or `diag` (diagnostics aids) |
| `runtime.dxc_dir` | folder with `dxcompiler.dll` + `dxil.dll` |
| `launch.console` | `series-x` or `series-s` |
| `launch.warp` | software D3D12 adapter (safe diagnostics) |
| `launch.log` | runtime log filter |
| `launch.extra_env` / `extra_args` | escape hatches |

## Commands

| Command | What it does |
|---|---|
| `locate` | finds dumps under `game.root`, prints title id / version / name |
| `validate` | identity, executable, RPF9 headers, and manifest file/size check |
| `doctor` | OS, GPU, driver, RAM, free disk, cargo/rustc/link/dxcompiler/dotnet |
| `plan` | per-runtime readiness with the exact fix for every blocker |
| `build` | builds the selected runtime with the configured target |
| `launch` | stages DXC, composes the command, runs it, tees the log |
| `report` | one JSON document with all of the above |

Exit codes: `0` ok, `2` invalid/unsupported dump, `3` prerequisites missing,
`4` the runtime failed.

### validate

```text
game dir   : D:\GTA 6\GTA6.Xbox.v1.0.2.1
title      : Grand Theft Auto VI  id=7952987A  version=1.0.2.1
publisher  : Rockstar Games
executable : game_scarlett_master.exe
files      : 109  (208.6 GiB)
archives   : 22 RPF9, 0 unrecognised
manifest   : 108/108 files, 0 missing, 0 wrong size, 1 extra
  [warn] not in manifest: game_scarlett_master.exe
result     : OK
```

Validation is deliberately cheap: it reads `MicrosoftGame.Config`, stats every
file and reads four bytes per archive, so a 200 GiB dump validates in seconds.
Piece hashes are not checked (that would read everything); exact sizes catch
the realistic failure, truncation.

### doctor

Reports hardware and toolchain, and names what is missing for a run. On the
development machine it correctly reported the absent MSVC linker and shader
compiler while finding cargo/rustc/rustup/dotnet.

### plan

Every blocker carries its fix, e.g.:

```text
[victory] build=True run=True
    note: VIctory boots the title and runs its menus at the title's own 30 fps; ...
    note: On a real GPU the world can hang the display driver; use `kalaga launch --warp` ...
[xcl] build=True run=False
    warn: xcl is not built yet
             fix: run `kalaga build`
```

### launch

```powershell
python -m kalaga launch --dry-run     # print the exact command and env
python -m kalaga launch --warp        # software adapter, safest diagnostic run
python -m kalaga launch
```

`launch` copies `dxcompiler.dll`/`dxil.dll` next to the runtime executable when
`runtime.dxc_dir` is set, exports `VICTORY_DXC_DIR`/`XCL_DXC_DIR`, sets
`VICTORY_LOG`, runs from the runtime checkout with `VICTORY_CONFIG` pointed at
its `victory.toml`, honours `--warp` and `--timeout`, and tees output to
`logs/<runtime>-<stamp>.log`.
`--framegen` turns on AMD FSR 3.1 frame generation for the run: it adds
`VICTORY_FRAMEGEN=1` and (unless already set) `VICTORY_FSR_4K=quality` to the
launch, forces `console = 'series-x'`, and stages AMD's two FidelityFX SDK
2.4.0 DLLs next to `victory.exe` from a SHA-256 pinned copy of the GPUOpen
release (`kalaga/fidelityfx.py`, kept in `deps/fidelityfx/`, git-ignored). The
preset `rx7600-rdna-framegen-6core` is the same thing in preset form. Without
the DLLs or without `VICTORY_FSR_4K`, the runtime presents as before (one line
says why); `docs/performance.md` has the switches and what the game runs
showed (as of 2026-11-30: no generated frame yet, the title aborts under the
proxy swap chain).
 On exit it prints the code in hex, the last lines
of the runtime's `crashes.log`, and a hint for the common Windows/D3D12 failure
codes.

Measured on the development machine: steady 30.0 fps in the title's first-boot
screen, 21 draws/frame, 0 dropped pipelines, audio APU/DSP connected — see
[status.md](status.md).

### Game slot (several agents, one PC)

Only one `victory.exe` may run at a time: the card and memory are shared, and
fps measured beside another run is worthless. `scripts\gameslot.py` is a fair,
crash-safe FIFO queue for that slot (stdlib only; state in `logs\gameslot\`,
git-ignored).

```powershell
# Join the queue, wait for your turn, run your launch. The slot is released
# when the command ends, on Ctrl+C or on a crash, and its exit code is passed
# through.
python scripts\gameslot.py run --name narrow-barriers --minutes 40 -- python -m kalaga launch --preset rx7600-rdna-quality --config logs\rdna-config.narrow.toml

# The same queue built into the launcher. --slot is optional: without it,
# `kalaga launch` behaves exactly as before.
python -m kalaga launch --slot narrow-barriers --slot-minutes 40

# Who holds the slot, who is next, and whether a game outside the queue runs.
python scripts\gameslot.py status
```

A holder or waiting entry whose process is gone is removed automatically. A
holder past twice its expected time is shown in `status` but never killed. If
an unqueued `victory.exe` is running (an older script that still polls for a
quiet PC), the queue waits for it to end before starting. Set
`KALAGA_GAMESLOT_DIR` to share a queue from another checkout (default
`logs\gameslot`); `--dir` does the same for `gameslot.py`.

Use one form or the other, not both: `gameslot.py run -- kalaga launch` (no
`--slot`) or `kalaga launch --slot`. Existing scripts can be wrapped without
editing them, from Git Bash:
`python scripts\gameslot.py run --name cull --minutes 90 -- bash logs/measure-cull.sh`.

### Slot dashboard

`Slot-Board.bat` (or `python scripts\slotboard.py --port 8765`) serves a live,
read-only page on <http://127.0.0.1:8765>: the holder with its progress bar and
`OVERDUE` past twice the expected time, the waiting line with estimated start
times, every `victory.exe` running now (orange when the queue does not know it),
the last ten `logs\victory-*.log` runs with their worktree and median world fps
(the last 25 frames with 1000+ draws), and the "Who is doing what" table from
`docs\agent-handoff.md`. The page refreshes itself every three seconds through
`/api/status`; it binds 127.0.0.1 only, needs nothing beyond the standard
library, and never writes the queue's state.

```powershell
python scripts\slotboard.py            # http://127.0.0.1:8765
python scripts\slotboard.py --port 9000
```

The log summaries are cached by file size and modification time, so only the
tail of a large log is read and only when it changed.

A logo is optional and stays out of the repository: put a picture at
`logs\slotboard-logo.webp` (or `.png`, `.jpg`, `.svg`) and the page shows it;
without one the header shows the name only. Never embed artwork in the page.

## Tests

`python -m unittest discover -s tests` covers identity parsing (including the
UTF-8 BOM in `MicrosoftGame.Config`), archive magic and truncation detection,
manifest comparison, config layering, planner decisions (missing linker,
missing DXC, unbuilt runtime, invalid dump), target-triple layout, command
composition, DXC staging, CLI exit codes, and the game-slot queue (FIFO order,
stale holders, release on exceptions, two processes racing for the lock).

Set `KALAGA_REAL_GAME` to a real dump to add the integration check:

```powershell
$env:KALAGA_REAL_GAME = 'D:\GTA 6\GTA6.Xbox.v1.0.2.1'
python -m unittest tests.test_kalaga.RealDumpTests -v
```

## Limits

The tooling never modifies game files, never downloads game content, and never
runs anything with elevated rights. It cannot make a runtime finish rendering a
scene it does not yet support; it makes that state visible and diagnosable.
