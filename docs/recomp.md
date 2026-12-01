# The recomp layer: replacing the title's hot functions

The title's CPU code is already x86-64 and already runs in our process. What
costs the PC is the console's model underneath it:

* **unified memory.** The title writes vertex, index, constant and descriptor
  data straight into memory the GPU reads. The runtime has to watch those
  writes (a guarded page for every block it has a card copy of), open the block
  on the first write, and copy it back to the card. That is the "preparing"
  figure in the frame line: 43-155 ms a frame at the boat, the main source of
  the fps swings.
* **console-format command lists.** Every indirect draw is clamped and
  rewritten; ~4,700 of them a frame.

A *replacement* is one title function that stops doing that. The bytes at its
entry are verified against the known build (1.0.2.1, `game_scarlett_master.exe`,
BLAKE3 `b99f876b…`), a jump to our code takes over, and our code produces the
same result where the PC wants it — into a host upload or default resource the
runtime owns, or as the equivalent D3D12 work — so the runtime has less to
watch, copy and clamp.

Nothing of the title's code is kept in the repository: addresses (RVAs), the
bytes a patch verifies itself against, and our own code only.

## Phase 0: one registry for what already exists

Before this layer, every patch point lived in the module that owned it
(`engine.rs`, `resolution.rs`, `frame_rate.rs`, `descriptor_sites.rs`,
`write_sites.rs`), each with its own switch and its own line in the log. Phase
0 puts them behind one registry without changing any of them:

* `crates/victory-loader/src/recomp/` — `Entry` (id, RVA, the bytes verified,
  what the replacement does, its switch), `install` / `install_site`,
  `report` (one line at load naming what is active), and `install_functions`,
  which gives the runtime the title's function bounds.
* Each patching module declares its entries (`REPLACED`) and records each one
  it actually installs. Nothing about *how* a site is patched moved.
* The layer only runs against the known build: `recomp::begin` is given the
  build `victory_game::identify` returns, and the registry records nothing on
  any other. That is the bookkeeping gate; what refuses an actual write is
  each patching module's own byte verification (`site_patch.rs`'s model,
  `docs/agent-handoff.md`).
* `crates/victory-core/src/recomp.rs` — the title's functions (its `.pdata`),
  shared by the loader that installs them and the write-watch handler that
  attributes a fault to one. `crates/victory-pe` reads the exception directory
  (`ImageInfo::runtime_functions`).

The log at the start of every run names the layer, the title's function
bounds, and each entry that is active (the quality preset's run, 2026-11-30):

```
INFO victory_loader::recomp: recomp: the layer runs on the known build build="Xbox Series master"
INFO victory_loader::recomp: recomp: the title's function bounds installed (its .pdata) functions=299257 base=0x7ffa36cb0000
INFO victory_loader::recomp: recomp: replaced function installed id="engine::small-cull" rva=0x2243651 switch="VICTORY_SMALL_CULL" what="…"
INFO victory_loader::recomp: recomp: active id="resolution::own-scale" rva=0x28f1e78 switch="VICTORY_RENDER_SCALE" what="…"
functions      299257 in the title's exception directory
```

Nine entries were active in that run (the quality preset's switches); the
registry's own catalogue is 24, the rest off with their switches.

Tests: `cargo test -p victory-core -p victory-pe -p victory-loader --lib`
(20, 41 and 63: the registry's catalogue, the build gate, the `.pdata` reader
and the function map). The loader's `load_probe` integration test does not
build on this GNU toolchain (`/DELAYLOAD:` handed to `ld`, pre-existing); the
crate's `--lib` tests are the ones cited. Phase 0 changes no behaviour: the same switches patch the same bytes, and
the only new output is the load line.

## Phase 1: the hot list, measured not guessed

`crates/victory-gpu/src/sites.rs` (`VICTORY_RECOMP_SITES=<file>`, diagnostics
builds) answers "whose writes are these?" with two tables, rewritten every
five seconds so a run that ends itself at the end of its window still leaves
them behind:

* **write-watch faults**, exact (the handler has the faulting instruction's
  address): for every instruction, its function (from the title's `.pdata`,
  installed at load), the faults, the blocks each fault opened, and the
  nanoseconds this thread spent opening (a wait on another thread's open is
  that fault's to account for, not this one's);
* **D3D12.X calls**, sampled 1 in 16 (`RtlCaptureStackBackTrace`, first return
  address inside the title's image): `DrawInstanced`, `DrawIndexedInstanced`,
  `ExecuteIndirect`, `Dispatch`, `Map`, `CreateCommittedResource`,
  `CreatePlacedResource`, `SetGraphicsRoot32BitConstants`,
  `SetGraphicsRootDescriptorTable`, each against the title function that
  called it.

`scripts/recompsites.py` ranks both (text or `--json`, `--frames` to turn the
own-open nanoseconds into milliseconds a frame).

### The trap this measurement found first

The table the meter kept first (`logs/recomp-sites.txt`, a 150-frame probe
before the gate existed) counts from the moment the process started: 119,571
faults, 86,887 of them (72.7 %) in `victory-image-cb71456919aada87.dll` —
which the loader's own log names **bink2scarlett.dll**, Bink Video's decoder —
at offsets `0xc4b1`-`0x1cb8c`, busiest around `0x1c355`-`0x1c96b`. It was
measuring the **loading screens' videos**, not the boat: a video decoder
writing frames into a buffer a card copy covers. Those numbers say nothing
about the scene, and a hot list built on them would have sent the layer off to
replace a video decoder.

The meter now counts only the measured benchmark window when `VICTORY_BENCH`
asks for one (`bench::counting`); without a window it counts everything, so an
ordinary run still attributes its whole life. The fault and call tables are
written once more as the window ends, before the run exits itself.

The lesson generalises: an attribution that starts at `main` measures the
loading screen. Every table this layer publishes is the boat's measured
window and nothing else — which is why the first one is still owed (see
below), and why the figures quoted here are only the trap's.

### Where this stands (2026-11-30)

Built and checked: the registry (Phase 0), the `.pdata` function map, the
attribution meter with its window gate, the reader and its tests — 490
`victory-gpu` tests, 63 `victory-loader`, 20 `victory-core`, 41 `victory-pe`
and the repository's Python suite (177 tests, 1 skipped) passes (one `victory-loader` test,
`threads::tests::exit_ends_the_other_threads_first`, failed once under another
chat's build and passes alone: a flake under load, not this work).

Not yet measured: the boat's ranked table and Phase 0's in-game A/B. The
game slot is one queue and four other chats held followed bookings (an 85
minute churn run, 46, 14 and two frame-generation runs) through this turn; a
booking queued now would launch after the turn ended, so none was left behind
and none is claimed to have run. The two commands, unchanged:

```
# the boat's hot list: the attributed window only, 120 frames
python scripts/bench.py same --config logs/rdna-config.recomp.toml \
    --input D:/ZZ-box/logs/bench-input.txt --runs 1 --warm 60 --window 120 \
    --warmup-runs 0 --name recomp-window --minutes 10

# Phase 0's proof: the same build with the registry only, against the bench build
python scripts/bench.py ab --a logs/rdna-config.recomp-base.toml \
    --b logs/rdna-config.recomp-plain.toml --input D:/ZZ-box/logs/bench-input.txt \
    --runs 2 --warm 120 --window 250 --warmup-runs 0 --name recomp-phase0 \
    --label-a base --label-b recomp --minutes 20
```

The first writes `logs/recomp-window-sites.txt`; `python
scripts/recompsites.py logs/recomp-window-sites.txt --frames 120` ranks it.

That table decides Phase 2's target, and the only figures there are yet come
from the trap run's *main image* rows (a video decoder cannot explain those):
an allocator's free-list link (`+0x188430`, 13,033 faults) and an object
constructor's vtable store (`+0x4da6330`, 12,899) top the title's own
functions there, and neither can be replaced for gain — the write is the
allocation, and it lands in a block the card copies. The video-dominated
rows are why the table has to be re-measured in the window before a target
is chosen.
That is why the ranked table has to come before the replacement, not after.
