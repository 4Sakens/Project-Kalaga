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
## Milestone 1: recompiled code running in the loader (2026-12-01)

The private static recompiler now emits something this runtime can execute: a
Windows DLL of **leaf** functions — no call out, no branch outside itself, no
indirect branch, no TLS, no SEH, no privileged instruction — with a table of
`{rva, end, patch_len, flags, FNV-1a hash, fn}`. The loader (`victory-loader`'s
`recomp::native`) maps it, verifies it, and replaces the title's entries one
function at a time. M1 is that path, and only that: the functions are the
smallest ones in the image, so the acceptance question is "does a recompiled
function behave exactly like the original inside a running game", not "is it
faster".

### Why leaf functions first

A leaf needs nothing from the runtime around it: its arguments arrive in
registers and on the stack, it touches memory through the image base, and it
returns. That makes the ABI bridge the only thing that can go wrong, and it
makes an offline equivalence test possible without booting anything: map the
image, run the native function and the recompiled C on identical random state,
compare everything. A function that calls out, walks TLS or unwinds would drag
the whole host environment into that comparison before the bridge was proven.

### What the loader does, in order

1. `VICTORY_RECOMP_DLL` names the DLL (nothing is loaded without it).
2. The DLL's header is checked: ABI, `sizeof(Ctx)`, patch length. A DLL built
   from a different header is refused, not guessed at.
3. `VICTORY_RECOMP_FUNCS` selects entries: `all`, a count, or a list of RVAs.
   Off unless it is set.
4. Every selected entry is checked **twice** before anything is patched: the
   RVA must be the start of a function in the title's own `.pdata`, and the
   live bytes `[rva, end)` must hash (FNV-1a 64) to what the DLL recorded. A
   mismatch — another build of the title, a different dump — leaves the
   function alone and says so.
5. A page of trampolines is allocated within ±2 GiB of the image (a free page
   is found by querying, not by hoping). Each trampoline is
   `push <index>; jmp qword ptr [rip + disp]`, the pointer being the bridge's
   own address in `victory.exe` — a rel32 would not reach it, because ASLR
   puts the runtime outside the image's 2 GiB — and the title's entry becomes
   a five-byte `jmp rel32` to the trampoline.

### The bridge, and the stack

The bridge is a naked function. On entry `[rsp]` is the trampoline's index and
`[rsp+8]` is the title function's own return address, so the guest's stack
pointer is the title's, untouched: stack arguments stay where the callee
expects them, the shadow space is the caller's own, and the callee's frame
grows below it exactly as the native one would have. The bridge saves the
argument and preserved registers, the flags, MXCSR and all sixteen vector
registers into a `Ctx` (768 bytes, 32-byte aligned, the same layout the DLL's
`recomp_runtime.h` defines), puts a sentinel at `[rsp]`, and calls the
recompiled C on a per-slot 16 KiB stack. `recomp_ret` pops the sentinel; the
bridge puts the real return address back, restores every register it saved,
and returns. Slots are taken with one `lock xchg`, so several title threads can
be inside recompiled functions at once.

Two things this design deliberately does *not* do: it does not switch stacks
for the guest (the title's stack must stay authoritative), and it does not
re-enter the C from the bridge's own thread state (the C reads `Ctx`, and the
bridge writes the live registers only on the way out).

The bridge has a unit test that calls through it with a synthetic recompiled
function and checks the argument and result registers. It caught a real
stack-layout bug in the first version (the index was `pop`ped before the
caller's `r11` was saved) before any game run could have.

Two more defects were found the same way, offline, before the first game run:
an integration test maps the real image, loads the shipped DLL and installs
every entry (it needs `VICTORY_TEST_IMAGE` and `VICTORY_TEST_DLL`, and is
ignored without them). There the loader turned out to be reading
`recomp_dll_get_header` and `recomp_dll_get_table` — functions returning
pointers — as if their code were the structs, so the ABI check refused the DLL
and the table was never reachable; and the trampoline's rel32 to the bridge
could never reach `victory.exe`. Both are fixed, and the test now checks every
entry's `jmp`, every trampoline's bytes and its pointer to the bridge; in the
game the load line reports `51 of 51 recompiled functions active (0 refused)`.

### Equivalence: the differential harness

`tools/diff` (in the private tree) is the acceptance test, and it is stronger
than a frame comparison: for one function it maps the image at its preferred
base, runs the **native** function and the recompiled C on identical random
register/memory state, and compares all 16 GPRs, all 16 YMM registers, the
arithmetic flags (`0xcd5`), MXCSR, and every changed byte of the writable
sections plus a 64 KiB scratch area and a 1 MiB stack window. Each function
runs in its own process, so a fault ends that process and not the run; the
native pass runs first, so an input the title's own function faults on is
reported as *skipped* — outside the function's domain — and never confused
with a fault in the recompiled code.

That harness found two real lifter defects on its first real run, both fixed in
the private tree:

- `vzeroupper` zeroed the whole YMM instead of only the upper 128 bits;
- legacy (non-VEX) SSE loads zeroed the upper half of the destination instead
  of preserving it.

Those two were the first. The larger runs below found five more, all fixed
in the private tree: the FMA forms were emitted as an integer compare
(`Vfmadd*` -> `_mm_cmpgt_epi64`); VEX-256 packed memory sources loaded only
128 bits; VEX scalar compares used the packed compare; VEX scalar max/min and
scalar FMA did not zero-extend; and the 132 form took its upper lanes from the
wrong source. The first two took the 32-function pass rate from 14 of 32 to 19
of 32; the whole population's measurement is in "The whole leaf population,
measured".

### What is shipped, and what is refused

`recomp leaves` classifies the image: **5,708 leaf functions** of the 299,257
`.pdata` functions (3,517 of them with vector code; all 5,708 together are
2,260,512 bytes), and rejects
282,321 for calls, 6,324 for TLS, 2,209 for indirect branches, 2,136 for
branches out, 349 for interrupts, 187 too small, 18 with no return and 5 whose
branch target is inside the patch.

Of the 32 smallest vector leaves first tested (36-92 bytes; `--top 32` orders
by size, and a leaf must be 32-4096 bytes), 19 passed and 13 were excluded: 8
faulted in the title's own code on the generated inputs (`+0x562e560`,
`+0x3a6f2b0`, `+0x4268830`, `+0x9b4370`, `+0x9bba70`), 2 were the harness's
stack window and pointer alignment, 5 were lifter defects and 1 was the
compare flag model (`+0xbe5660`). Re-run on the
**top 64** with 8 random trials each (2026-12-02), the same population gives
**51 pass and 13 skips**: the 13
skips are access violations in the title's own code on the generated inputs
(invalid arguments, not the recompiled code; `+0x562e560`, `+0x3a6f2b0`,
`+0x4268830`, `+0x9b4370`, `+0x9bba70`, `+0xe2df0`, `+0xc629e0`, `+0x4e23de0`,
`+0x13750e0`, `+0x374ebe0`, `+0xc80000`, `+0x428ba90`, `+0x4f10930`), and
there are no timeouts and no harness errors. The seven functions the first report called lifter defects:

| RVA | cause | fix |
|---|---|---|
| `+0x3ef2b00`, `+0x4dcdfc0` | not the lifter: the harness put the entry 768 KiB up its 1 MiB stack window, so their indexed reads left the allocation and the *native* code faulted; it also passed 16-byte-aligned pointers to a function with a 32-byte aligned load early in its body | harness: entry 256 KiB up the window, 32-byte-aligned arguments |
| `+0x257ff90` | `vpaddq ymm,ymm,m256` loaded only 128 bits of its operand | VEX.256 memory operands load 256 bits |
| `+0x55d5ac0`, `+0x44820b0`, `+0x4482120` | `vcmpless` (scalar) lifted as a packed compare, changing lanes 1-3 | scalar compares stay scalar |
| `+0x226f500` | `vpcmpgtq` folded into the FMA arm, so a fused multiply-add emitted a compare | the FMA and integer-compare arms are separate |

Fixing them exposed five more general defects, each with a regression test in
`src/emit.rs`: `vzeroupper` zero-extended the upper half through a cast whose
upper half GCC may treat as undefined; the VEX.128 merge forms
(`vmovlhps`/`vmovhlps`, `vmovlps`/`vmovhps`, `vrcpss`/`vsqrtss`) took the
untouched lanes from the wrong source and left the upper half undefined;
`vucomiss`/`vcomiss` on an unordered pair left CF clear, so a following `jae`
took the wrong side; and a scalar FMA's upper lanes are the destination's on
the title's CPU (AMD Zen; Xbox Scarlett is Zen 2), while GCC may encode the
intrinsic as any of 132/213/231 and take them from whichever register it
renamed; and the compare flag model's C comparison let GCC choose the
signaling `vcomiss`, which raises invalid on a quiet NaN where the title's
`vucomiss` does not (`+0xbe5660` differed by exactly that sticky bit). Two
harness defects were hiding results as well: it read its own
stale MXCSR instead of the run's, and it zeroed the return-address slot the
recompiled call sees while the native call sees its own.

The shipping DLL is the **51 passing leaves** (4,336 bytes of the image's
code); in the game the loader reports
`recomp native: 51 of 51 recompiled functions active (0 refused)`.

### The whole leaf population, measured (2026-12-02)

`recomp leaves` admits **5,708 functions** - 3,517 vector, 2,191 scalar,
2,260,512 bytes - and `tools/diff` now covers all of them. Two changes made
that practical: a 20-second per-function bound (some leaves spin on the
generated inputs) and a resume mode that keeps finished rows, so a run can be
continued instead of restarted. The full population runs in about 17 minutes for the baseline (26 with the
fixes) and ends with zero harness errors.

**Baseline, unmodified lifter.** 2,699 pass, 745 fail, 2,191 skipped, 73 timed
out. The skips are the title's own code faulting on the generated inputs
(2,170 access violations, 21 integer divides), not the recompiled code: 38.4 %
of the population cannot be judged by this harness at all. Among the 3,444
functions it could judge, **78.4 % pass strictly** and **83.8 % are
value-correct** - 187 failures differ only in MXCSR, with every register and
memory output matching. By code: vector 1,341/727 (64.8 %), scalar 1,358/18
(98.7 %); FMA forms 389/577 (40.3 %), everything else 2,310/168 (93.2 %).
Failure kinds: YMM 464, MXCSR 187, GPR 34, crash 29, flags 22, memory 9.

**The fixes, on the first 1,500 entries.** 717 pass, 193 fail, 528 skip, 62
timeout - 78.8 % strict, 94.1 % value-correct - with 24 fail->ok, 10
fail->timeout and no regressions. The 32 smallest vector leaves go from 19/5/8
to 20/4/8 as above.

**The fixed full population** (four fixes in the DLL). 2,755 pass, 679 fail,
2,191 skip, 83 timeout - **80.2 % strict, 93.7 % value-correct** (463
MXCSR-only). Vector 1,397/661 (67.9 %), scalar 1,358/18 (98.7 %); FMA forms
437/529 (45.2 %), everything else 2,318/150 (93.9 %). Failure kinds: YMM 155,
MXCSR 463, GPR 16, crash 18, flags 22, memory 5. Against the baseline: 57
fail->ok, 10 fail->timeout, and three single-row moves (one ok->fail, one
skip->fail and one fail->skip) still being looked at; the value failures fall
from 558 to 216. The value-correct rate rose from 83.8 % to 93.7 %, the strict
rate from 78.4 % to 80.2 %. The strict rate trails the value rate because the
FMA fix turns wrong upper lanes into right values with different MXCSR flags.
The remaining 155 YMM failures are the 132 form the fifth fix targets; the
other 61 value failures are GPR/crash/flags/memory, plus the scalar's 18.

**What shipping requires.**

- **Equivalence, honestly stated.** The values are what the game reads; the
  MXCSR exception flags are almost never read. The strict harness counts them,
  so it understates the fixed lifter: 93.7 % value-correct on the measured
  rows, about 98 % once the 132 fix is in. The remaining value failures are the
  GPR/crash/flags/memory cases and the scalar's 18.
- **The loader's ceiling.** The trampoline page is 64 KiB with the bridge at
  `+0xF000`, so at most **3,840 entries** can be installed; the population is
  5,708. Shipping the whole set needs a 128 KiB (or multi-page) allocation, the
  bridge moved out of the trampoline span, and a correct
  `FlushInstructionCache` length. `SLOTS=512` is concurrent calls, not entries.
- **The untestable third.** 2,191 leaves (38.4 %) fault in the title's own
  code on the harness's inputs; the harness cannot judge them. Real inputs may
  not fault, but the offline test cannot say so; they need a different argument
  (a game run with counters, or a targeted input corpus).
- **The timeouts.** 83 leaves (1.4 %) do not finish in 20 s; they are loops on
  the random inputs, and the game's run is the only way to know whether they
  matter.
- **The game.** M1's 19 are the shipped proof; the wider set needs the same
  install/hash/counter path at scale, and M2's calling-out functions before the
  population is useful.

### The switch, and the counters

```
VICTORY_RECOMP_DLL     = D:/.../recomp_leafs.dll   # nothing loads without it
VICTORY_RECOMP_FUNCS   = all | 8 | 0x7981d0,0x596110
VICTORY_RECOMP_COUNTS  = D:/.../counts.txt          # rva end calls trampoline
```

The counter file is rewritten every five seconds, so a run that ends itself
still leaves the measurement behind. The load line names every active entry:

```
recomp native: 51 of 51 recompiled functions active (0 refused): 0x7981d0, ...
```

The 51 functions are small (36-105 bytes). Whether the boat's frame calls any
of them is what the run's counter file answers; the measured A/B is the check
that turning them on costs nothing and changes nothing, and **M1 makes no
speed claim**.

### Where this stands (2026-12-02, measured)

- **In the game.** The diag build, whose DLL held the 19 functions that had
  passed at the time (2026-11-30), booted to the boat with **19 of 19
  recompiled functions active (0 refused)** in each of the three launches that
  had the switch on — the load line lists their RVAs — and every measured
  400-frame window of the six launches (three off, three on) ran without a
  crash, at 3,710–3,893 draws/frame.
- **The counters say which are called.** `logs/recomp-full-counts.txt` is
  rewritten every five seconds while a run lives, so what a launch leaves
  behind is its last tick. It has nineteen rows and, in each file that was
  read, the same five nonzero:
  `+0x4e95290` 428,478; `+0x596110` 111,668; `+0x4219e40` 4,066; `+0x7981d0`
  3,250; `+0x124c260` 69 — 547,531 calls in the second booking's last
  switch-on run (m1d's b3, a launch that ran 1,200 warm + 400 measured frames
  and its boot), 393,838 in the first booking's as it was recorded then (m1c's
  b, whose file the later runs overwrote). The totals differ because the
  counter runs from install to its last five-second tick, not over the
  measured window; the ranking does not move.
  The other fourteen are installed and verified but not reached in this scene;
  they are elsewhere in the title (shutdown, menus, other missions) and the
  classifier cannot tell that from the bytes.
- **No effect on fps is detectable at this power.** Same build, same save, one
  booking, four launches in a-b-b-a order (`bench.py ab --runs 4`, 1,200 warm +
  400 measured frames, no input tape): off 4.45 and 4.95 fps (mean 4.70, spread
  0.50, 7.5 % cv), recomp 4.99 and 4.80 (mean 4.89, spread 0.19, 2.7 % cv),
  both at 97–99 % card busy. The +4.0 % gap in the means is 0.19 fps against
  the bench's 0.35 fps allowance (Welch t 0.7), and the off arm's own spread —
  4.45 to 4.95 — brackets the recomp mean, so the verdict stays **not proven**.
  An earlier booking of one launch per arm had read 4.70 off against 4.91 on,
  with a zero allowance by construction. The honest reading is "no effect
  detectable at this power", not "identical": at two launches per arm this
  scene cannot resolve a few percent.
- **And it could not have shown one.** 547,531 calls in a launch that ran
  1,200 warm + 400 measured frames (and its boot) is about 340 calls a frame;
  each replaced entry is a handful of instructions, so even at a deliberately
  high 1 µs a call that is 0.34 ms of a 204 ms frame, 0.17 %. M1 replaces
  nineteen of the title's smallest vector leaves and keeps its own promise —
  it proves the path, not a gain. A measurable number needs more admitted
  functions, which is M2's job.
- **Why there was no tape.** The recorded tape is frame-indexed from its own
  launch: replayed on a different save it sends the camera elsewhere, and the
  first attempt measured 474 draws/frame and was void. `bench.py --input` is
  optional now (`docs/performance.md`, "When there is no tape").
- **Equivalence** is the differential harness: eight random trials per
  function, comparing all registers, all YMM state, the arithmetic flags,
  MXCSR and every changed byte of memory — 19 of 19 then; the top 64 with the
shipping DLL is 51 of 51 now (above). The milestone's
  "equivalence mode on the same inputs for K frames" *in the game* is
  substituted by that; it is a substitution and is named as one.
- **Where M2 starts, measured offline.** The leaf gate is what bounds M1 —
  1.9 % of the image's functions pass it — and the wider measurement above is
  what a larger DLL faces: 5,708 leaves, 93.3 % value-correct with the four
  fixes (about 98 % with the 132 fix), a trampoline page that caps at 3,840
  entries, and 38.4 % of leaves the offline harness cannot judge. Its largest
  refusal is still **calling out**: the first gate M2 must open, not the only
  one, because the classifier reports the first reason a function fails and
  some of those also walk TLS or take an indirect branch. Only ten title
  functions reference the title's D3D12 imports — eight slots of
  `d3d12_xs.dll` and `XboxBvhBuilder.dll` (device creation, virtual-memory
  configuration, root signature serialization, BVH builds) — and all ten are
  gated on the indirect call table (`recomp closure --imports d3d`). The
  renderer's cost is not in those ten wrappers but in the writers whose memory
  those calls consume, which is what M3's counters are for.
- Not started: M2's implementation, M3-M6.
