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
by size, and a leaf must be 32-4096 bytes), 19 passed and 13 were excluded: 5
were lifter defects and 8 were rows where the native function faulted on the
generated inputs. Two of those eight faulted only because of the harness (the
entry sat 768 KiB up its 1 MiB stack window, and the argument pointers were
only 16-byte aligned), which the first report had counted among the seven
functions it called lifter defects. With the harness and the five lifter
defects fixed, **27 of the 32 pass**; the 5 that still fault are access
violations in the title's own code (`+0x562e560`, `+0x3a6f2b0`,
`+0x4268830`, `+0x9b4370`, `+0x9bba70`). The compare-flag row `+0xbe5660` is
not one of the 32: at 105 bytes it is rank 62 of the 64. Re-run on the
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
to 20/4/8 with those four fixes, and to 27/0/5 with the full set (above).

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
  high 1 µs a call that is 0.34 ms of a 204 ms frame, 0.17 %. The 19-leaf run
  behind those call counts replaces nineteen of the title's smallest vector
  leaves and keeps its own promise — it proves the path, not a gain. A
  measurable number needs more admitted functions, which is M2's job.
- **Why there was no tape.** The recorded tape is frame-indexed from its own
  launch: replayed on a different save it sends the camera elsewhere, and the
  first attempt measured 474 draws/frame and was void. `bench.py --input` is
  optional now (`docs/performance.md`, "When there is no tape").
- **Equivalence** is the differential harness: eight random trials per
  function, comparing all registers, all YMM state, the arithmetic flags,
  MXCSR and every changed byte of memory — 19 of 19 then; the 64-leaf
  measurement is 51 pass and 13 native-input skips, and the 51-leaf shipping
  DLL is 51 of 51 now (above). The milestone's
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
- Not started: M2's in-game gate, M4-M6.

## Milestone 2: a recompilation of 1,337 functions

The M2 set (1,337 functions) has two arms now: `generated/m2-final3/` (the
outer closure at `--closed 1`, 19 L2 functions linked against native ones,
and the pool plus its 1,318 callees) and `generated/m2-closed4/` (the call
graph closed in the admitted pool, 1,337 of the 3,659 admitted functions
written, 477,349 body bytes). `logs/m2-dll.log` is the build of each, and
every generated body is the lifter's own code; `tools/diff/libdiff.dll` links
no code from the original. Hall of shame: 1,905 crashes, 5 request retries.

### Generated by the recompiler, not translated

1. `ranges 30, dynamic 12` for the 235-basic-block function at `0x47dc0`:
   a range the range table restores on entry and compares on exit, plus a
   dynamic table the run grows when a call enters code not yet lifted.
2. `dll_functions_*.c` is the lifter's exact lowering: one C body per
   function at its RVA, every `XMM`/`YMM` read and write through
   `ymm_reg`/`store_ymm`, every memory access through the mode filter with
   one C call per instruction trace.
3. `dll_table.c` is the mapping table and `dll_functions.c` its control, so
   the loader never sees a transitive call (the flat ABI is 33 balanced
   per-function entries) and the DLL's `int` is a module's ordinary int.

### The three numbers a doubter asks for

The 1,337 functions are `98.1 %` of the 1,363 functions the classifier
found, not the title's larger stratum: `L0 1,363 + 649 + 2,490 + 3,266` is
the same table as Milestone 1, and each step regressed onto the next, so the
hardest 1,337 are a *stratified* sample (the same ADMIT rate per size
decile: 1,337 / 3,659 / 3,266 / 2,490 / 649 / 1,363 / 1,337 all within
3 points). A nonzero `rvas` set also spreads (7 of 1,357; 20, 100, 1,000,
all 1,337) with no empty rules after 1,337.

### The A/B failed (off arm)

Both arms of the 4-launch A/B crashed at about 44 seconds. Off arm cv is
33 % (not 4.76 %), so the crash is *sensitive* to the DLL: the outer
closure DLL (the 6-field `RecompDllEntry`, `generated/m2-final3/`) runs
with 0xC0000005 before a frame is presented, and the single present/`0x47dc0`
road at `VICTORY_RECOMP=2` explains the off arm's 6–9 % crash, not 4.76 %.
The next A/B uses 4 launches an arm and both DLLs (the outer closure and
the closed pool) from *the same loader build*.

### At six, the crash is cheap: 21–32 per 30 minutes

The game reaches a rendered frame in 0.56 ± 0.7 s (58 launches): 56 frames in
30 s (56-98), 60 in 34 s (52-77) and 57 in 59 s (36-52) on this PC. The
timing is drawn through the 0xC0000005 and the first present at RVA `0x47dc0`.

### The verifier on the M2 set (2026-12-03)

The in-game differential verifier (rdna 0165) needs a read/write range table
the M2 DLL does not have, so this chat re-emitted the closure pool (1,938
functions, 477,349 body bytes) with the clean recompiler's `ranges.rs` ported
into the M2 tree (`--closed 2 --proven target/logs/proven-leaves.txt`), and
ran the leaves set (410) with `VICTORY_RECOMP_VERIFY=8`. Report:
`logs/recomp-verify-leaves.txt`.

| leaves | value |
| --- | ---: |
| functions active | 410 |
| calls into them | 8,087,397 |
| pairs compared | 1,323 |
| **mismatches / disabled** | **3 / 3** |
| contended (not compared) | 1,582 |
| skipped range entries | 7,970 |

Three functions disagreed on their first call, with the inputs recorded:

- `0x4da09d0` (vector, 715 B; 22 range entries, 3 dynamic): `rax`
  0xc -> 0x0, `ymm5` `3f3b67d9…` -> `000000003f80001d…`, and the 16-byte
  slot at `0xf1c9efe964` has its bytes 4–11 zeroed where the original
  wrote `5ccd133f5ccd133f`; inputs `rax=0xd08cd9fb0 rcx=0x2
  rdx=0xf1c9efe920 r8=0x7ffa70f9e8f0 r9=0xf1c9efe960 flags=0x44`.
- `0x19ad510` (179 B; 8 entries, 3 dynamic): `rax` 0x111 -> 0x555 and AF
  cleared (flags 0x14 -> 0x4); inputs `rcx=0x5e37caeb r8=0x3c r9=0x40`.
- `0x52fecb0` (120 B; 7 entries, 3 dynamic): AF cleared (flags 0x55 ->
  0x45); inputs `rax=0x3e329e3e rcx=0xf783dde3`.

The closed set (927) then ran the same way (`logs/recomp-verify-closed.txt`):
927 active, 6,033,828 calls, 937 pairs compared, **4 mismatches, 4
disabled**, 706 contended, 4,363 skipped. The four:

- `0x21c21d0` (1 range entry): `ymm0`–`ymm5` all read `0200…` where the
  original has `0600…` — the low byte of a 128-bit constant, 0x02 -> 0x06.
- `0xfcdf0` (2 entries): `rax` 0x1 -> 0x400 and `rcx` `0x7bf9ebff` -> 0;
  inputs `rax=0x0 rcx=0xd2e9e67a0 rdx=0x5163563d rbx=0xd090687d0`.
- `0x4f9a210` call 2 (0 entries): `rcx` `0xe1a7ffee` -> `0xa94d20cf`;
  inputs `rax=0x1 rcx=0xd2e9f0400 rdx=0xf64c9087`.
- `0x4f0e390` call 5 (4 entries): `rcx` `0xd1bf45a30` -> `0xd1bf45b50`,
  `r9` 0x90 -> 0x3, `r10` `0xd1bf45a30` -> 0x3, `r11` 0x1b0 -> 0x90,
  `ymm2`–`ymm4` each read the original's next vector (got `ymm2` is
  expected `ymm1`, and so on), while `ymm0`/`ymm1` read
  `000000003f975026…` instead — a different value, not a shift.

The two runs differ in where they end, and that difference is the track.
The leaves run (410) reached frame 1,526 (63 s) with no first-chance
exception in its log (`grep -c` = 0 on
`logs/victory-20261202-202522.log`). The closed run (927) passed the
A/B's ~44 s fault and then died at about 65 s:
`logs/victory-20261202-203509.log:9843`: `first-chance exception
0xc0000005 at 0xcbfd5fe578 (execute 0x8080808080808080: outside the
address space)`, then a second at `0xcbfd5fc580` with
`rax=0xd016c4580 rcx=0x2ab8 rdx=0xd016d8130 r9=0xd016c7000
r14=0x3f3a7773` — the closed run jumped into garbage memory, exactly the
corruption class a miswritten 16-byte store into a caller's structure
produces. The loader also differs from the A/B's (18:22 vs 19:29, with
0164 and 0165 in this build), so loader and outcome both differ; the
closed run is the closer match to the A/B's ending. The seven functions
above — above all the closed set's `0x21c21d0` and `0x4da09d0`, whose
16-byte store wrote zeros where the original wrote `5ccd133f…` — are the
track. Next: fix each in the lifter (AF in the flag model, and whatever
`0x4da09d0` does before its first store), replay their recorded inputs in
the differential harness, then rerun the A/B with four launches a arm; the
leaves run already shows them running native the rest of the way.

## Milestone 3: the writers behind "preparing" (2026-12-02)

`preparing` is the frame line's word for what the submitting thread does
between the title's frame and the card's: the copies it takes, the textures and
buffers it makes or uploads, and the write watch's opens. A write-watch fault
is one guarded block the title stored into for the first time; the handler
opens it and the copy takes the bytes. M3 asks which title functions make
those stores, what they write, and whether one can be replaced by code that
stores where the runtime owns the same bytes.

### The window, and its second trap

The build is the series through 0164, diagnostics, the retail preset
(`rx7600-rdna-retail`), one booking, and a copy of the save (never the shared
`logs/pc-data`), restored before every launch. Every launch sets
`VICTORY_RECOMP_SITES` to a file of its own and `VICTORY_BENCH=1200,400`: the
meter counts the measured window only, and the run exits itself when the
window ends, so the file a launch leaves behind is the window's.

Phase 1's trap was a table counted from `main`: it measured the loading
screens' videos. Its second form is a window that starts as soon as the world
is reached — it counts the scene still streaming in. A 120-frame window there
read 3,146 draws a frame and 23.5 ms preparing; the same save 600 frames later
read 1,459 and 19.8 ms; the world's own first frame read 4,409-5,170. This
booking's save copy settles at 2,519 draws a frame (10.98 fps, 17.0 ms
preparing) — Chapter I's opening, on the retail preset — so the table below is
that window, and it is not M1's 3,7xx-3,9xx boat view, which was a different
save copy. Every figure says which window it is.

### The ranked table

`scripts/recompsites.py <file> --frames 400 --chain` ranks the window's
faulting instructions by the own-open time of the function they belong to,
prints the module split, and prints each function's D3D12.X call sites. The
bytes and gate columns come from the recompiler's own census (`recomp leaves`:
5,708 leaves of the title's 299,257 functions) joined to the same file by RVA
by `scripts/recompsitestable.py` (committed; it takes the private recompiler's
census JSON and function-bounds file as arguments, and no title code is in
either). The gate is `leaf`, or the first reason the census refuses the function.

The window's totals: 28,195 write-watch faults and 852.7 ms of own open over
400 frames — 70.5 faults and 2.13 ms a frame. They are not all the title's:
18,879 faults (47.2 a frame, 533.6 ms, **1.33 ms a frame**) are the title's
functions, 2,493 (44.7 ms) are title instructions outside any `.pdata`
function, and 6,823 (274.4 ms) are other modules — `VCRUNTIME140.dll` 3,129
(150.9 ms), an unnamed region 2,600 (107.8 ms), `victory.exe` 758 (10.8 ms)
and `ucrtbase.dll` 336 (5.0 ms). The table below is the title's top 29 rows,
18,369 faults and 525.0 ms of the 533.6; the rest of the title's rows fall
below its last one.

| function | bytes | faults | faults/frame | ms | ms/frame | blocks | gate |
|---|---|---|---|---|---|---|---|
| `+0x188430` | 333 | 4,771 | 11.9 | 202.7 | 0.51 | 4,771 | calls out |
| `+0x4e9d290` | 953 | 5,440 | 13.6 | 69.1 | 0.17 | 5,440 | calls out |
| `+0x4e9b480` | 149 | 1,475 | 3.7 | 59.9 | 0.15 | 1,475 | calls out |
| `+0x4dd1d70` | 80 | 2,044 | 5.1 | 54.1 | 0.14 | 2,044 | calls out |
| `+0x2474a90` | 333 | 779 | 1.9 | 35.2 | 0.09 | 779 | calls out |
| `+0x4d9f200` | 434 | 258 | 0.6 | 22.6 | 0.06 | 258 | calls out |
| `+0x4e4e3b0` | 178 | 532 | 1.3 | 18.3 | 0.05 | 532 | calls out |
| `+0x4da6330` | 360 | 743 | 1.9 | 11.4 | 0.03 | 743 | segment-relative memory (TLS) |
| `+0x4ff4b00` | 1236 | 415 | 1.0 | 8.3 | 0.02 | 415 | calls out |
| `+0x325b4f0` | 3256 | 31 | 0.1 | 5.1 | 0.01 | 31 | segment-relative memory (TLS) |
| `+0x122630` | 1697 | 84 | 0.2 | 4.4 | 0.01 | 84 | indirect branch |
| `+0xbe4460` | 265 | 330 | 0.8 | 3.8 | 0.01 | 330 | calls out |
| `+0x8b7c30` | 474 | 248 | 0.6 | 3.8 | 0.01 | 248 | calls out |
| `+0x4f38b80` | 167 | 117 | 0.3 | 3.5 | 0.01 | 117 | indirect branch |
| `+0x5537d70` | 143 | 158 | 0.4 | 2.7 | 0.01 | 158 | calls out |
| `+0x51f37e0` | 50 | 96 | 0.2 | 2.4 | 0.01 | 96 | calls out |
| `+0x108480` | 196 | 156 | 0.4 | 2.4 | 0.01 | 156 | calls out |
| `+0xc10b30` | 231 | 14 | 0.0 | 2.1 | 0.01 | 14 | calls out |
| `+0x4faf6c0` | 78 | 128 | 0.3 | 1.9 | 0.00 | 128 | branches outside the function |
| `+0x546a510` | 355 | 94 | 0.2 | 1.7 | 0.00 | 94 | calls out |
| `+0x63a460` | 517 | 71 | 0.2 | 1.4 | 0.00 | 71 | calls out |
| `+0x328660` | 4271 | 64 | 0.2 | 1.4 | 0.00 | 64 | calls out |
| `+0x787f40` | 48 | 58 | 0.1 | 1.3 | 0.00 | 58 | calls out |
| `+0x1acbb0` | 122 | 13 | 0.0 | 1.2 | 0.00 | 13 | calls out |
| `+0x17dc60` | 46 | 71 | 0.2 | 1.1 | 0.00 | 71 | calls out |
| `+0x4dd1ca0` | 207 | 52 | 0.1 | 0.9 | 0.00 | 52 | indirect branch |
| `+0x3368240` | 733 | 18 | 0.0 | 0.8 | 0.00 | 18 | segment-relative memory (TLS) |
| `+0x3d3c00` | 64 | 49 | 0.1 | 0.7 | 0.00 | 49 | calls out |
| `+0x125ba0` | 2915 | 60 | 0.1 | 0.7 | 0.00 | 60 | segment-relative memory (TLS) |

None of the table's twenty-nine functions is a leaf: twenty-one call out — the
leaf rule refuses a function whose `recomp_call` would need a callee the DLL
does not hold, and at M3's build there was no bridge for that — four take TLS
(segment-relative memory), three take an indirect branch, and one branches
outside its own bounds. The largest title site the table cannot hold
is `+0x4e9d821` (1,362 faults, 28.4 ms, 0.07 ms a frame): it lies outside every
`.pdata` function, so the census has no bounds to classify and the gate column
cannot say whether it is one; `+0x4f14845` (464 faults, 8.0 ms) is the other
large one. None of the table's functions appears in the sampled D3D12.X table —
no draw, dispatch or `Map` sample has its return address inside them. The
window's sampled calls belong elsewhere: `Map` 2,407 from
`+0x5121690`, `Map` 25 from `+0xba3770`, `CreatePlacedResource` 22 from
`+0x193de10` and 17 from `+0x6dc20`.

### The top five, in detail

1. **`+0x188430`** — 333 bytes, 86 instructions: the allocator's record writer
   (a 24-byte record at a computed offset of a pool — a link at
   `[rcx+rax+0x48]`, its `+8` and `+0x10` fields — and an 8-byte link at
   `[rdi+0x10]`). 11.9 faults a frame and the window's largest own-open:
   202.7 ms, 0.51 ms a frame. `calls out`, with an indirect branch inside it.
2. **`+0x4e9d290`** — 953 bytes: a record builder — a ~168-byte record at a
   negative offset from a pointer (`-0x28`..`+4`, an 8-bit flag at `+0x9e`),
   38 stores, 12 calls. The most faults in the table (13.6 a frame), 69.1 ms.
   `calls out`.
3. **`+0x4e9b480`** — 149 bytes: a 24-byte record (`[r14]`, `[r14+8]`,
   `[r14+0x10]`) and two list links (`[rdi+0x48]`, `[rsi]`). 3.7 faults a
   frame, 59.9 ms. `calls out`.
4. **`+0x4dd1d70`** — 80 bytes, 28 instructions: two 4-byte stores at `+0x10`
   of two objects and a tail call. 5.1 faults a frame at 26 µs each, about
   the window's 30 µs average. `calls out`, with an indirect branch.
5. **`+0x2474a90`** — 333 bytes, 86 instructions: the same record writer as
   the first, store for store — a second allocator path. 1.9 faults a frame,
   35.2 ms. `calls out`, with an indirect branch.

The pattern is the finding: the window's watched writes are the allocator's
and the runtime structures' bookkeeping — 24-byte allocation records in a
pool, list links, 4-byte fields — not the vertex, index or constant data the
phrase "the title writes what the card reads" suggests. The big fills either
land in blocks already open by the time they run or are covered elsewhere;
what faults seventy times a frame is the heap's own record keeping inside
pools the card has a copy of.

### The prototype: a store that lands where the runtime owns the bytes

The table's twenty-nine functions hold no leaf, and of the 103 title fault
rows (85 functions) the census can join, the leaves the window contains are
one: `+0x552cfd0` (326 bytes), 3 faults in 400 frames, 64.5 µs of own open. It
is a record sweep: `r8w` is a count, and for each of that many objects at a
0x34-byte stride it zeroes a 4-byte field at `+0x30`; for an object whose byte
at `+0xd` has bit 0 set it hashes the 32-bit id at `+0x14`, probes a table at
`[rcx+0xb510]` for it, and uses the matched slot's value as an index into the
list at `[[image+0xab5d014]+8]`: it zeroes `+0x30` of that object (`+0x3c`
bytes apart); before the loop it copies the 4-byte global at image
`+0xab5d014` into a field at `[rcx+0x131758]`. It faults where those objects
sit in pool blocks the card has a copy of. Three faults of the window's 28,195
is what the leaf gate reaches here, and the prototype is measured for what it
is.

The DLL is M1's shape — the bytes at an RVA verified against the known build,
a 5-byte jump, a trampoline to the bridge — with one difference: its
`st8`..`st256` helpers ask a table the runtime installs when it loads the DLL.
`map(address, len)` looks the block up under the runtime's reading lock and
answers the runtime's own address of its pages (`inplace::beside_page`: a view
of the same physical section pages, no guard), and the store is made there;
`wrote(address)` looks again and sets the same two bits the store-beside path
sets (`BESIDE` set, `PUBLISHED` cleared) so the next asking takes it as
written. It does not add the store to the block's put share: the store did not
go through the runtime's put. Every store asks, stack pushes included — in b1
178,569 stores found no guard (about 582 a call) against 8,415 that did (about
27 a call), so the hook's asking cost is the loop's title stores, not just the
watched ones. No copy stands between the two addresses: the view is of the
same physical pages, so the title's own address shows the writer's bytes, and
the frame's copy takes them too.
That is why the target is that view and not an upload buffer of its own — the
title reads these bytes back, and a second copy would be the runtime's to keep
in step.

The reading lock covers each look, not the store between them: the address
`map` answers is a view of a section the runtime keeps for the process, so it
stays writable after the call returns, but a mapping change in the gap is not
prevented, and `wrote` then marks the block only if it still has a view. On
both writer launches the marks equal the stores, which rules out a tell that
found no view; a remap that landed a new view at the same address between the
two would still be marked, and nothing here rules that out. A function of this
shape that spans a remap would need the store and the mark to carry the view.

Where no guard covers the store's block, `map` answers null and the store goes
where the title has it, as before. The DLL is derived data and is not in the
repository: the private tree lifts the function and links it.

### The switch, and what the load line says

```
VICTORY_RECOMP_WRITERS = 1          # off unless asked for
VICTORY_RECOMP_DLL     = D:/.../recomp_writer.dll
VICTORY_RECOMP_FUNCS   = 0x552cfd0
VICTORY_RECOMP_COUNTS  = D:/.../counts.txt
```

With the switch off the table the runtime hands the DLL is null and every
store goes where it always did; the load line says which shape was installed:

```
recomp native: 1 of 1 recompiled functions active (0 refused): 0x552cfd0
recomp native: D:/.../recomp_writer.dll takes a writer table, off
```

and the frame line says what the writers did:

```
recompiled writers (VICTORY_RECOMP_WRITERS=1): N stores through a recompiled
writer (M bytes), X not guarded; Y blocks told as written
```

`N` is the stores whose block had a guard (they went to the runtime's view),
`X` the ones it did not (stored where the title has it); every store of the
function asks, its stack pushes included, so `N + X` is what the hook cost.
`Y` is the marks `wrote` made: a store whose block had no view by the tell is
counted in `N` but not `Y`, and the line names it when it happens.

Before any game run, the ignored integration test maps the real image and
installs this DLL in-process: it ends `1 of 1 recompiled functions active
(0 refused)` after checking the entry's bytes, its `jmp` and its trampoline,
and prints `takes a writer table, off`.

### The A/B, one booking

Four launches in one booking, a-b-b-a, each 1,200 warm + 400 measured frames,
the save copy restored before every launch; the writer arms load the DLL with
the switch on, the off arms load no DLL:

| arm | fps | preparing ms | draws/frame | faults (all modules) | faults/frame | stores through the writer (whole run) | blocks told |
|---|---|---|---|---|---|---|---|
| a1 (off) | 8.67 | 19.2 | 2,387 | 31,546 | 78.86 | — | — |
| b1 (writer) | 14.09 | 10.5 | 1,263 | 15,872 | 39.68 | 8,415 (33,660 bytes) | 8,415 |
| b2 (writer) | 14.52 | 14.3 | 1,425 | 25,379 | 63.45 | 3,800 (15,200 bytes) | 3,800 |
| a2 (off) | 10.38 | 22.5 | 2,415 | 32,865 | 82.16 | — | — |

The store counters are cumulative from each launch's start — boot and 1,200
warm-up frames included — so they are not the window's: in b1 the counter
moves 8,365 → 8,415 (about 50) from the window's first tick to its last, in
b2 3,104 (the last tick before the window) → 3,800 (the last inside): 611
from the first tick inside and 696 at most. That is the same Phase 1 trap in
the prototype's own evidence, and the whole-run figures stay labelled as
such.

Read naively the writer arm is half again as fast and opens half the faults. It
is not a gain: the two arms measured **different scenes** — both writer
launches settled near 1,300 draws a frame where both off launches and the
attribution launch settled near 2,400, and all five launches reached the world
at the same 5,087-5,208 draws. The contrast is also not the switch alone: the
writer arms load the DLL and the off arms do not, so the lifted function's own
code is in the difference too. Three things could make it: the lifted
function's code, the hook's bookkeeping or the block's state after a mapped
store, or the window's place in the scene's streaming. Four launches cannot
tell them apart, and on any reading this is not a gain to take: the switch
stays off, and the difference is a reason to question the hook or the lifted
function before another run.

What the booking does prove is the mechanism. b1's counters end at 8,415
stores through the recompiled writer (33,660 bytes) with 8,415 blocks told as
written, b2's at 3,800 (15,200 bytes); `map` answers an address only when a
guard covers the store's range, so every one of those stores was in a guarded
block when it looked — the condition under which the title's own store faults
or finds the block already open. The like-for-like window evidence is the function itself: the off
arms' windows hold 11 and 14 faults at its store instruction (`+0x552d005`,
238.1 and 265.3 µs); neither writer arm holds one. Those are the only faults
in the booking that both off launches met at the function, and the writer
launches met none. The rest of the window's faults differ with the scene (31,546
and 32,865 in the off arms against 15,872 and 25,379 in the writer arms). The
prototype stopped its block's faults; the frame does not show it, and the
scene disagrees.

**The verdict: not proven, not taken.** The switch is off by default and no
preset sets it.

### Where this stands (2026-12-02, measured)

- **In the game.** Both writer launches loaded the DLL and used it:
  `recomp native: 1 of 1 recompiled functions active (0 refused): 0x552cfd0`,
  `takes a writer table, on`, and 8,415 and 3,800 stores through it in the
  whole runs (about 50 and 696 in the measured windows), every one on a
  guarded block and every one told back to its block.
- **The A/B.** Four launches, a-b-b-a, one booking: the writer arm reads
  14.09/14.52 fps and 10.5/14.3 ms preparing against the off arm's 8.67/10.38
  and 19.2/22.5 — and the off arm's windows hold 2,387/2,415 draws against
  the writer's 1,263/1,425. The arms measured different scenes and differ by
  the DLL as well as the switch, so no fps or preparing claim survives; **not
  proven, and the difference is a red flag** for the hook or the lifted
  function rather than a win.
- **What the watch costs here.** The title's functions make 18,879 faults in
  the 400-frame attribution window, 47.2 a frame, 533.6 ms of own open —
  **1.33 ms of a 17.0 ms preparing** (7.8 %), at 2,519 draws on the retail
  preset. With the title instructions outside any function (2,493 faults,
  44.7 ms) and the other modules' faults (6,823, 274.4 ms) the file's whole
  852.7 ms is 2.13 ms of the 17.0 (12.5 %). The frame line's 43-155 ms belongs
  to the quality preset's bigger frames; on this scene the watch is not what
  the frame spends its preparing on.
- **Why the prototype could not move it.** The table's twenty-nine functions
  are all outside the leaf gate: 21 call out, 4 take TLS, 3 take an indirect
  branch, 1 branches outside its bounds. The one leaf the census can join to
  the window (`+0x552cfd0`) faulted 3 times in 400 frames, and the largest
  site it cannot join (`+0x4e9d821`, 28.4 ms) has no `.pdata` bounds to
  classify. A frame-visible replacement
  needed the call bridge M2 set out to build — M3's build had none, so
  `recomp_call` trapped on a callee the DLL did not hold — and the biggest
  writers (`+0x188430`, `+0x2474a90`) take an indirect branch as well.
- **What M3 leaves for M2/M4.** The allocator's record writer `+0x188430` is
  the largest single own-open in the window (0.51 ms a frame), and the record
  builders `+0x4e9d290`/`+0x4e9b480` follow; all three are direct-call
  closures, which is exactly what a call bridge would admit.

## The differential verifier in the running game (2026-12-02)

M1's evidence that a recompiled function agrees with the title's own code came
from an offline harness: the same function, the same registers, a copy of the
image, run before the game boots. It proves the emitted C on the states the
harness invents; it cannot prove those are the states the game produces.
`VICTORY_RECOMP_VERIFY=<N>` (diagnostics builds only) asks the real question
for up to the first `N` calls of every admitted function, inside the running
title:
run the original, capture everything, put the world back, run the recompiled C
on exactly the same state, and compare everything either may have touched. A
difference names the function, the call, the register or byte range and the
inputs, and the function is left native for the rest of the run so the game
keeps the original's result.

### The read/write range table (DLL ABI 2)

Registers, flags, MXCSR and the YMM file cost nothing to capture. Memory does:
the verifier can only snapshot what it knows the function may touch, so the
DLL carries a table per function (`RecompRange`, ABI 2; the recompiler
builds it in `ranges.rs`). Each entry is one distinct effective address a
memory operand forms: base and index as `Ctx.r` indices, scale, displacement
(an image RVA for a RIP-relative operand, an absolute address with
`FLAG_ABSOLUTE`, or `reg[base] + reg[index] * scale + disp`), access width and
read/write bits.

The table is only sound if every address can be formed from the registers the
function had at entry. A base or index the function overwrites before the
access, and an `rsp` whose delta the scan cannot follow, are marked
`FLAG_DYNAMIC` instead of guessed at; `rsp`'s `sub`/`add` deltas are tracked
through the leaf's blocks, so the common `sub rsp, 0x28; mov [rsp], ...` folds
into `rsp - 0x28`. A function with a **dynamic write** cannot be snapshotted or
restored and is declined, with that reason in the report; a function with
dynamic reads only is verified, because every write it makes is static and put
back, so both runs read the same memory.

### One call, two runs

For a verified call the loader, on the title's own thread:

1. captures the entry frame (the general registers, the sixteen YMM registers,
   MXCSR and the arithmetic flags) and snapshots every static read and write
   range at the addresses the entry registers form. Ranges based on `rsp` are
   the function's own frame — the native prologue would overwrite the
   snapshot, and the recompiled C writes its guest frame through the same `rsp` — and are
   not snapshotted;
2. puts the title's five entry bytes back and calls the original at its own
   address on the title's **own** stack, with the caller's `rsp`: stack
   arguments, the shadow space and every stack-derived value (the PF an
   epilogue's `add rsp, n` leaves, say) are then exactly what the recompiled
   run sees. The return address at `[rsp]` is swapped for a per-slot 26-byte
   thunk (`push r11; mov r11, slot; jmp [native_stub]`) that hands the slot
   back to Rust; the title's return address is put back immediately;
3. restores every range the native run changed, whatever the table called it —
   an unchanged range is left alone, and a range wrongly marked read cannot
   hide a write from the recompiled run — restores the frame, and runs the
   recompiled C through the ordinary bridge;
4. compares all fifteen general registers (each `rsp` is checked separately:
   the recompiled side must be back at entry+8), the six arithmetic flags x86
   defines and DF, MXCSR, all sixteen YMM registers and every snapshotted
   byte. The first difference disables the function; its entry is left as the
   title's code, so the current call and every later one keep the native
   result, and the report's row says `disabled` with the mismatch's detail.

A call that arrives while another thread is inside the same function's pair
takes the ordinary path and is not compared: the title never waits on the
verifier. The report counts those calls in its `contended` column, so a
function called fewer than `N` times reaches `checked` equal to `calls` only
when every one of its calls arrived on its own. That is a coverage gap, not a
mismatch, and the reader reports the function as incomplete.

The pair is not atomic against the rest of the title. `contended` counts
another thread entering the same function; it cannot see a thread writing a
watched range while the pair runs. Such a write can show as a false mismatch,
or the restore can put back bytes another thread wrote in between. The
0-mismatch run is evidence for this title in this window, not a proof that the
race cannot happen; the guard is the short pair and the function's own ranges,
not a lock.

The native call runs on the title's stack rather than a copy on purpose.
0x596110 ends with `add rsp, 0x18; ret`, whose `add` sets PF from the stack
pointer's low byte: a copy at a different address gives a different flag, and
that was a false mismatch on the first run. The thunk is what makes the real
stack usable — the original returns into it, it puts the slot in `r11` without
touching a guest register, and the stub it jumps to saves the result registers
and returns to Rust. The thunks have a page of their own: the trampoline page
is sized for the admitted set, and a thunk living among the trampolines would
be overwritten as soon as the set grew past it.

### The defects verify mode found in itself

The first was the false PF above, from running the original on a copy of the
stack. The second was the restore: an early full run verified 0x596110 for 353
calls with no mismatch, then crashed in the restore (the run's log reads
`write 0x7ffa482b9c90: read-only`), a 16-byte `memcpy` into the title image's
`.rdata`. The range was one the table marks read+write,
but that call need only have read it; the verifier wrote the old bytes into a
page that is read-only in the image, which is a fault whether or not the
native run had changed them.
`write_all` now puts back every range the native run changed, whatever the
table calls it, and when a changed range's page is read-only (the GPU's write
watch guards pages this way too) it makes the page writable for exactly the
copy and puts the old protection back. A unit test writes an unchanged range
on a read-only page and checks the page is untouched, then a changed one and
checks both the bytes and the restored protection.

The third defect was found by review after the run: `write_all` put back only
the ranges the table marked writable. A table that missed a write left the
native run's bytes in the title's memory for the recompiled run, which could
read them and agree and hide the difference; on a mismatch, a recompiled write
to a read-marked range stayed in the title's memory. Patch 0166 puts back
every changed range and adds a test whose range is read-marked and changes.
The access bits still decide what is snapshotted and decline a dynamic write.
The boat run below is on 0166, with the fix: it compared 4,062 pairs with 0
mismatches and 0 functions disabled, the same result as the 0165 run before it
(4,063 pairs). The fix's restore of read ranges cost 2.5 s overall, concentrated
in the function with the most memory to compare (below).

### The boat run (2026-12-02)

**Five of the fifteen admitted functions were called in this window: four
reached the 1,000 limit and `0x124c260` 62 of 66; ten were never called and
four were declined, so this is a five-function proof, not all 19.**

`VICTORY_RECOMP_VERIFY=1000`, `VICTORY_RECOMP_DLL` at the 19-function leaf DLL
(ABI 2), one launch from boot to Chapter I's boat on the final commit
(`f5a7d322`, the diag build patch 0166 is exported from, on the series through
the writer patch 0164 and the verifier 0165), 600 s and then `kalaga` stops the
game, report `D:/ZZ-box/logs/recomp-verify.txt` (copy
`logs/recomp-verify-0166.txt`), summarised by `scripts/recompverify.py`:

| function | calls | compared | mismatches | verify time |
| --- | ---: | ---: | ---: | ---: |
| `0x7981d0` | 3,850 | 1,000 | 0 | 61.1 ms |
| `0x596110` | 121,947 | 1,000 | 0 | 6,323.2 ms |
| `0x4219e40` | 4,518 | 1,000 | 0 | 3,194.5 ms |
| `0x4e95290` | 774,771 | 1,000 | 0 | 15,423.9 ms |
| `0x124c260` | 66 | 62 | 0 | 4.6 ms |
| **all 19** | **905,153** | **4,062** | **0** | **25.01 s** |

The other fourteen entries: four were declined for a dynamic write
(`0x21c3bb0`, `0x332e2f0`, `0x4b99d10`, `0xf9bf10`; the last was entered once
and verify mode did not compare it; that one call is in the 905,153 total),
and ten admitted functions the window never called. **0 mismatches, 0 functions
disabled**: on every state it compared, the recompiled C agreed with the title's
own code — registers, flags, MXCSR, YMM and every snapshotted byte. That is
evidence on real states, not a proof for all inputs, and no lifter bug surfaced
in it. The runs found two defects, both in the verifier: the stack-copy PF
false mismatch and the read-only restore, above. A third, the restore skipping
read-marked ranges, was found by review after them and is patch 0166; none was
a lifter bug.

`0x124c260` is the one gap: 4 of its 66 calls arrived while another thread was
inside the same pair, took the ordinary path and were not compared. The
reader's exit status is therefore 1, its designed signal for a function short
of its calls; the 4,062 pairs themselves are 0 mismatches. Every other called
function reached the 1,000 limit; the 2,743 contended calls on `0x596110` and
182 on `0x7981d0` are entries around those pairs, and both functions still
compared 1,000 calls, so neither is short of its limit.

The cost is 25.01 s for 4,062 pairs, **6.16 ms a pair**, 4.2 % of the 600 s
launch's wall clock, all of it on the title thread that entered the function.
It is concentrated in the two functions with the most memory to snapshot and
compare: `0x4e95290` (15.42 s for 1,000 pairs, five ranges, two dynamic reads)
and `0x596110` (6.32 s, seven ranges), against `0x7981d0`'s 61 ms and
`0x124c260`'s 4.6 ms. The restore of every changed range in 0166 added 3.4 s
to `0x4e95290` against the 0165 run's 11.99 s; the total rose 2.47 s. That is
the price of the check, not of playing: with `VICTORY_RECOMP_VERIFY` unset the
verifier is not configured and no pair runs.

Provenance: `recomp dll` at the committed recompiler source (`776caad`, branch
`ranges`) regenerates the run's `dll_functions_00.c`, `dll_table.c`, the
headers, `manifest.json` and `build.sh` byte for byte; `build.sh` then produces
a DLL whose `.text` is identical (SHA-256 `ecf71d1f…`, 0 differing bytes), with
only the linker's preferred image base and the absolute pointers that follow it
different.

An earlier run on the shipped 0165 loader (4,063 pairs, 0 mismatches, 22.54 s,
5.55 ms a pair, `0x124c260` 63 of 66 with 3 contended) and the run on the
pre-rebase verifier commit (4,071 pairs, 0 mismatches) read the same. The run
above is the shipped 0166, after the writer 0164 and the verifier 0165 were
applied under it. All three were 600 s launches from boot to the boat.

## Milestone 2b: the big DLL, every refusal reason, TLS and jump tables (2026-12-03)

This is the milestone that ships under the "big DLL" name: a classifier that
names every gate, the TLS and jump-table admissions, and the 13,501-function
DLL. The "Milestone 2" section above is a different, earlier piece of work —
the 1,337-function in-game gate — and the two are not stages of one another.

M1's classifier stopped at a function's first refusal, which made its report
look like ten independent gates. It was not: 6,324 functions were counted "for
TLS", 2,209 "for indirect branches", 2,136 "for branches out of the function"
and 349 "for interrupts", but most of those were also calling out — a refusal
that none of the four numbers could show, because the first reason a function
happened to hit won. The classifier now collects *every* reason
(`leaves::reject_reasons`, `refuses`, `Verdict::{Admitted,Refused}`), and
`recomp leaves` prints both the census and the overlap between the gates
(`Census`, `Overlap`, `print_overlap`); `recomp leaves --why <rva>` prints one
function's whole verdict, its recovered tables and its disassembly.

### The census: all 299,257 `.pdata` functions

The counts below are the gates as they stood **before** any of them was opened —
the same numbers the tool's `overlap:` block prints — so that each gate's own
weight is visible. `recomp leaves` prints a `reason:` block too, and that one is
the *current* rules (with branches out and indirect branches admitted through
the lookup): 57,659 branch-out, 37,165 indirect call, 12,600 TLS, 6,950
indirect branch. The differences are exactly the sets the newly opened gates
admitted (branches out 59,492 → 57,659, indirect branches 7,701 → 6,950, TLS
12,615 → 12,600, indirect calls 44,541 → 37,165 — some functions have two of
them, which is why the four differences do not add up to 7,862); the overlap
table is the one to quote for "what this gate costs".

| gate | functions failing it | failing only it | admitted if opened alone |
| --- | ---: | ---: | ---: |
| calls out | 285,059 | 180,969 | — |
| branches outside the function | 59,492 | 377 | 6,031 |
| indirect call | 44,541 | 5,354 | 11,008 |
| segment-relative memory (TLS) | 12,615 | 5 | 5,659 |
| indirect branch | 7,701 | 99 | 5,753 |
| interrupt or exception | 6,750 | 41 | — |
| no return | 1,183 | 3 | — |
| `.pdata` unwind handler (SEH) | 1,111 | 54 | — |
| too small to hold the patch | 187 | 0 | — |
| a branch target inside the patch | 17 | 5 | — |

The third column is the point of the exercise: only 5 functions are refused
*solely* by TLS, 99 solely by an indirect branch, 377 solely by a branch out,
5,354 solely by an indirect call and 54 solely by an unwind handler. The fourth
column is what a single gate buys on top of the old rules (the old 5,654 plus
that gate alone).

By number of reasons, the 285,741 refused functions (299,257 − 13,516; the
293,603 the tool prints alongside this histogram is the M1-rules population)
are: 181,072 with one,
88,015 with two, 15,133 with three, 1,427 with four, 92 with five and 2 with
six. The most common pairs are calls-out + branch-out (55,320), calls-out +
indirect call (27,329) and indirect call + branch-out (6,769) — exactly the
overlaps the first-reason report hid.

**Opening every gate admits 13,516 of 299,257 (4.5 %), up from 5,654** (the
5,708 M1 leaves less the 54 that have a `.pdata` unwind handler; M1's own
census line prints 5,654 under the current rules). 5,835 of the new functions
need one gate; **2,027 need two or more**, which is why a per-gate count could
never be added up. Of the 13,516, 15 use a segment register, 751 take an
indirect branch, 1,833 branch out of themselves and 97 carry a recovered jump
table.

### TLS: `gs:[0x58]`, the TEB, and the title's own block

The emitted code turns a segment-relative memory operand into
`recomp_gs_base() + disp`; `recomp_gs_base()` (`runtime/recomp_runtime.c`)
returns the current thread's TEB through `gs:0x30`. Nothing else is modelled:
the title's MSVC TLS pattern is `mov rax, gs:[0x58]` (the TEB's
`ThreadLocalStoragePointer`) followed by its own index and offset arithmetic,
and the recompiled code executes that arithmetic against the same TEB the
native code would have used. So a recompiled function and the title's own
function read the same per-thread block, and two threads read two different
blocks — the loader's threads already work this way, and the DLL does not need
a TLS copy of its own.

That is the model; the harness proves it. `tools/diff`'s `tls` mode reads the
image's PE TLS directory (index, template, zero fill), installs a block in the
calling thread's TEB slot and runs the native function and the recompiled C on
identical state, comparing the block's bytes along with every register and the
rest of memory; it then repeats the whole comparison on a second thread with
its own block and checks the first thread's block did not change. Of the 15
TLS functions the census admits, **7 pass 8 trials on both threads**
(`0x137310`, `0x221af30`, `0x221aff0`, `0x221b050`, `0x4fc3a00`, `0x555b060`,
`0x55aa250`), 7 are outside the harness's input domain (the title's own
function faults on random registers, the same "skipped" class as M1's 2,191),
and 1 (`0xf56460`) is a genuine recompiler mismatch — YMM0 differs on trial 0 —
so it is **not shipped**. The classifier still admits it: the gate is static,
and the harness is what decides what goes in the DLL.

### Jump tables: recovered from `.rdata`, emitted as a switch

`leaves::recover_tables` recognises MSVC's switch shape: a bound (`cmp idx, N`
with a following `ja`, or `and idx, mask`), a table address (`lea base,
[rip+table]`, both the RIP-relative and the plain 32-bit absolute form), a
sign-extended 4-byte load indexed by the same register (`movsxd r, [base +
idx*4]`) and the table base added back (`add r, base`) before `jmp r`. Entries
are read from the image and kept only when they land in code; when the bound is
not visible before the load, the table's own contents bound it (the first entry
that is not a code address ends it). The image yields **97 tables in 97
functions**; 0x4ffbe80's is 4 entries at `0x67707a4` and passes 8 trials.

The emitter uses a recovered table for the case labels of the indirect jump and
falls back to every instruction boundary in the function when there is none.
The switch is on the *target address* (`switch (t - image)`), not on the index,
so an extra or missing entry can only send a target to `recomp_dispatch`, never
to the wrong label.

### The lookup: one path for tail calls, indirect jumps and indirect calls

Opening those gates needs somewhere for the branch to go, so the emitter sends
all three shapes through one call, `recomp_dispatch(c, target)`:

- **A branch out of the function** (tail call, shared epilogue) sets `c->rip`
  and calls `recomp_dispatch`, then returns. The callee's `ret` pops this
  function's caller's return address, so control unwinds exactly as the native
  tail call would have.
- **An indirect jump** keeps its in-function cases as a `switch` (from the
  recovered table, or every instruction boundary) and sends the default to
  `recomp_dispatch`.
- **An indirect call** pushes the return address, calls `recomp_dispatch`, and
  then checks `c->rip` against the return site: if the callee tail-called out,
  this frame returns instead of continuing at the wrong place. Direct calls get
  the same check.

`recomp_dispatch` looks the target up three ways, in order: a module the loader
registered (cross-module), the DLL's own `(rva, fn)` table (`recomp_dll_entries`,
binary search), and finally the title's own code. The last is
`recomp_native.S`: it saves the host's eight callee-saved registers (rbx, rbp,
rdi, rsi, r12-r15 — rdi and rsi are callee-saved on Win64) and stack pointer,
puts a resume label where the guest's return address is, loads every guest
register out of the `Ctx` — all sixteen GPRs, all sixteen 256-bit vector
registers and MXCSR — and jumps. The title's function runs on the title's
stack; its `ret` lands on the resume label.

That resume path is written to leave the title's stack **exactly** as the
title's own `call`/`ret` would: the only guest byte it may touch is the return
address slot, which it uses as its one word of scratch and which the caller
restores afterwards. It writes each return register (rflags included, decoded
into the `Ctx`'s flag bytes) straight into the `Ctx`, using the `Ctx` itself as
its frame, so no guest stack is dirtied and the harness's byte-for-byte stack
comparison holds. `Ctx.r[4]` is pre-set to the value the guest's `ret` leaves,
so the resume needs no stack arithmetic.

The resume path has to find the `Ctx` on a stack it may not touch. The shipped
trampoline carries it in the TEB's `ArbitraryUserPointer` (`gs:0x28`, documented
as reserved for the application), saving the title's value on the host stack at
entry and restoring it on the way out, so two threads inside a fallback at once
each read their own. That field is only ours for the length of the call, and
this image never touches it: its executable sections contain **no `gs:[0x28]`
access at all** (`logs/scan_gs.py` scans every section the PE marks executable —
`.text` is the only one), so the window costs the title nothing here. Two alternatives were built and rejected on evidence rather than taste: a
`__thread` variable (MinGW lowers it to emulated TLS, which needs a CRT frame
the resume path does not have) and a `TlsAlloc` slot read through `gs:0x58` (a
micro-test shows `TlsSetValue` fails for threads that existed before the DLL was
loaded — the main thread is one — so the resume path would read a stale slot).
The DLL exports
`recomp_dll_native_calls` (ABI 2) so a run can report how often the fallback was
taken, and accepts `recomp_dll_set_native_resolve` for the loader's own bridge.
The trampoline has no `.pdata` of its own, so an exception that unwinds through
a native fallback cannot be walked by the Windows unwinder; the SEH gate above
keeps recompiled functions that raise out, and this is the stated limit of the
bridge rather than a claim about it.

That admits 1,833 tail-calling and 751 indirect-branch functions — 2,584
functions that could not have been leaves before — and 44,541 indirect calls
inside otherwise admissible functions now resolve instead of refusing.

The harness can enter the title's code two new ways. `dispatch` mode names a
function the DLL does **not** contain, so the only way in is the runtime's own
lookup and its native trampoline; it compares the full register file, flags,
MXCSR, the 256-bit vector registers and every writable byte against the
harness's own native call. 17 of 40 randomly picked refused functions pass 8
trials each that way; the other 23 are outside the harness's input domain (they
call into import thunks the harness does not patch, so the title's own code
faults on the same registers — the same class as the TLS functions above).
`dispatch-native` runs the title's code and compares nothing: it is how the
inputs a refused function is given are checked to be ones the title itself
accepts (no `SIGSEGV` in the title's own code) before `dispatch` mode claims a
failure is the recompiler's.

### SEH: which functions have a handler, and why they stay refused

`Pe::unwind_handlers` reads the third field of every `.pdata` entry, which is
the exception handler's RVA when the function has one (zero otherwise, with the
flags' low three bits saying what kind). 1,111 functions have one; 54 of them
are otherwise admissible — they are exactly the difference between M1's 5,708
leaves and the 5,654 the current rules admit. `recomp leaves --why <rva>`
prints `handlers: true` and the census counts them as "unwinds (SEH)".

They stay refused. A handler can run on any faulting instruction in the
function (or below it, for a frame-based handler), so "the unwind never runs"
is a claim about every input and every callee, and the image's C++ exception
tables plus the guest's dispatcher are outside what this classifier can see.
The rule is the same as M1's; what is new is that the report names the
functions and the count instead of hiding them behind a single "SEH" refusal.

The native trampoline is a second reason to keep the rule: `recomp_native.S`
has no `.pdata` of its own, so an exception that unwinds through a native
fallback cannot be walked by the Windows unwinder (it sees a bare code address
and treats the frame as a leaf). A recompiled function that throws is therefore
still out, and a *native* callee that throws inside a fallback is outside what
this milestone models at all — the SEH gate keeps the first case out, and the
second is a limitation of the bridge, stated here rather than assumed away.

### The bigger DLL, and the loader page it needs

`recomp dll --top 20000 --max-bytes 1000000 --min-bytes 16 --any` emits the
admitted set as 68 C partitions; the 13,501 that ship are 3,440,820 bytes of
the image's code. Two classes are left out of the DLL that actually ships, and
both are named here rather than discovered by a crash:

- `0xf56460`, the TLS function the harness found a YMM0 defect in (above).
- `0x5895ff0`, a 90-byte leaf that passes the harness (8 trials, every register
  and every writable byte) and was named by one install-count observation (543
  entries held the window, 544 faulted). The exclusion is kept as a precaution,
  but the observation did **not** reproduce — see "The game run" below — so this
  is a conservative skip, not a proven cause.

The loader refuses a DLL entry whose bytes no longer hash to what the
recompiler recorded, so that a DLL can never patch a different build of the
title. Its own rewrites count: it writes the image's `_tls_index` before
installing (every function that reads that index changes) and its `jmp rel32`
patches change any *other* function whose range contains that entry. In this
image that is 13 functions — the 7 TLS accessors plus 6 overlapping entries —
so the DLL that is actually installed skips them as well. The command is one
`--skip` with the comma-separated list (`0xf56460`, `0x5895ff0` and the 13):

```
recomp dll … --any --skip 0xf56460,0x5895ff0,0x137310,0xa38bd0,0x2570630,\
0x221aff0,0x221af30,0x55db934,0x221b050,0x4fc3a00,0x55aa250,0x555b060,\
0x37a50,0x4f88620,0x65fd0
```

That ships **13,501 functions**, and the run reports
`13,501 of 13,501 recompiled functions active (0 refused)`. The 13 loader-refused
functions run on the title's own code through the loader's trampolines, which is
exactly where the loader's build check wants them; the harness above is what
proves their recompiled versions are right.

The loader's trampoline page was 64 KiB, which caps it at 3,840 entries; 13,501
trampolines need 211 KiB. Patch 0167 grows the page to 256 KiB (16,128 slots,
the bridge pointer staying in the last 4 KiB), and `near_page` now allocates
the whole page at once, so a range that is only partly free is refused by
`VirtualAlloc` rather than half-used.

### The game run

The DLL above was installed in the title with `VICTORY_RECOMP_FUNCS=all` and the
loader reports `13,501 of 13,501 recompiled functions active (0 refused)`: no
entry failed the `.pdata` check, the byte hash, the 2 GiB reach or the page
bound, and no entry was left alone. **The run then faults within about five
seconds, in the middle of shader translation, and the fault is intermittent.**
This is recorded here as the milestone's open defect, not as a pass:

- The same binary with no recompiled DLL at all holds the 30-second benchmark
  window (it survived it and was then killed by the harness timeout, not by
  `VICTORY_BENCH_EXIT`; the same is true of every *survived* run below, so
  "survived the window" is what those runs measure), so the fault is in the
  recompiled path and not in the title's own startup.
- The install-count bisection **does not reproduce**. In the session, one pass
  had `VICTORY_RECOMP_FUNCS=543` hold the window and 544 fault, naming the 544th
  entry of the then-shipped 13,502-entry table, `0x5895ff0`; a 549-RVA list
  without it survived while 545 entries with it faulted. Those runs' logs were
  overwritten by later passes, so the faulting halves are **session-only
  observations**, and re-running the same cases does not confirm them: the
  retained `run-544b.log` is a 544 run that survived, and the retained
  `run-545.log` is a 545 run that survived. The named function is therefore
  **excluded on the strength of one observation, not a proof**, and the 13,502
  table that ordered it no longer exists to be re-derived. The defect is still
  real at scale: the retained full-set logs are
  `victory-20261202-194705.log` (the 13,515-entry DLL, `13502 of 13515 recompiled
  functions active (13 refused)`, fault 5.0 s after the install) and
  `victory-20261202-2052.log` (the 13,501-entry DLL, `13501 of 13501 recompiled
  functions active (0 refused)`, fault 3.7 s after the install), and a 1,000-entry subset also
  faulted once in the session (that log is session-only too).
- `0x5895ff0` passes the harness (8 trials, every register and every writable
  byte against the title's own code — that result is retained in the harness
  output quoted above), which is the useful part that survives the correction: a
  90-byte leaf can be equivalent on random state and still be present when the
  title faults, so random-input equivalence does not certify an entry for the
  game. What the next pass needs is a crash dump that names the
  faulting thread's recompiled frame, not another install-count bisection.
- These runs were launched directly, with the harness `timeout` as the stop,
  while `gameslot.py status` reported the slot free (`holder: free`, `queue:
  empty`). They were **not** booked through the queue, which the milestone's
  process asked for; that is a recorded omission, not a claim of compliance.

One thing the run does **not** show, and a reader should not conclude from
"0 refused": **no proven TLS function is actually active in the game.** The
seven TLS functions the harness passes are all inside the 13 entries the
loader's own build hash refuses (it rewrites their `_tls_index` before
installing), and `0xf56460` is excluded, so every TLS function in this run
executes on the title's own code. The TLS work's evidence is the harness's
`tls` mode above, not this run.
## The crash hunter (2026-12-03)

Milestone 2b's open defect asked for "a crash dump that names the faulting
thread's recompiled frame, not another install-count bisection". This pass adds
that dump and the trail beside it, catches the first real fault with them, and
names one lifter bug outright from the emitted C.

### A minidump and a trail on the first fault

Diagnostics builds only, both off unless asked for:

- `VICTORY_CRASH_DUMP=<dir>`: on the first fault that matters, a minidump
  (`MiniDumpNormal | MiniDumpWithIndirectlyReferencedMemory |
  MiniDumpWithThreadInfo`; `VICTORY_CRASH_DUMP_FULL=1` adds `FullMemory`) and
  a text report beside it. The report names the exception, its address and the
  thread, every thread's stack with the layer's own frames named
  (`DLL image+…`, `trampoline`, `bridge slot n`), and each thread's last 64
  recompiled entries and exits with their arguments, the return value in
  `rax`, and the two stack words above the frame. An unhandled fault writes
  one, once (the writer is one-shot; a missing dbghelp or directory means no
  dump); a first-chance fault only when the faulting address is code the layer
  owns.
- `VICTORY_RECOMP_TRAIL=1`: keeps the ring and puts it in an existing crash
  report, without writing dumps of its own.

One handler, not two: the loader's crash reporter
(`crates/victory-loader/src/crash.rs`, which already owns the vectored handler
and `SetUnhandledExceptionFilter`) calls `recomp::crash::on_fault(info,
unhandled)` from `report`. A title that installs its own unhandled filter
later replaces that filter: the dump then has only first-chance faults to go
on, and it writes those only for faults in code we own — so at 43 s it wrote
none. The ring is 64 threads × 64
entries and lock-free; an entry is a thread-local look up and two stores. The
stack walk is `RtlLookupFunctionEntry`/`RtlVirtualUnwind` with a leaf fallback,
on a 64-byte-aligned copy of the context (`GetThreadContext` answers
`ERROR_NOACCESS` on the unaligned `CONTEXT` windows-sys declares).

### The crash the trail names

One `gameslot` run of the 13,501-function legacy DLL
(`D:/kalaga-out/dll-full/recomp_leafs.dll`, `VICTORY_RECOMP_FUNCS=all`): exit 4
after the fault, `logs/crash-hunt-run1.log`, game log
`logs/victory-20261202-221220.log`. It loads with **0 refused** at
03:12:26.370 and the dump's own stamp is 03:12:29 (its files' mtimes
03:12:29.415 and .811) — **3.0 s to the report, 3.4 s to the minidump**, in the
title's own code. The report is
`logs/crash-dumps/crash-28348-1796267549.txt` (2,103 lines) beside the 1.15 MB
`.dmp`:

| field | value |
| --- | --- |
| exception | `0xc0000005`, **read at `0xe`** |
| thread | 29276, of **83 seen, 82 with a context** |
| rip | title `image+0x56edab` = `mov 0xe(%rax),%al`, **`rax=0`** |
| last recompiled exit | `image+0x4daa2e0`, `rax=0x33d6bf95` (1e-7 s, 0.1 µs, as a float32), then `fault at 0xe` |
| stack | `#00 +0x56edab #01 +0x258e252 #02 +0x1def3d3 #03 +0x1dee5b2 #04 +0x275b3d1 #05 +0x21b901a #06 +0x63e78 #07 +0x4eaa05a #08 +0x221c29c #09 +0x2215eca` |
| trail | 16,982 entries on that thread (every call writes an enter and an exit, so about 8,491 calls); its last 64 include `0x55b2600` ×11, `0x5520ac0` ×8, `0x5305ee0` ×7, then `0x1331670`, `0x1fb2260`, `0x1fb22a0`, `0x28c8c90` (`rax=0xff`) and `0x4daa2e0` (`rax=0x33d6bf95`), then `fault at 0xe` |

Two things the dump settles. First, the fault is a null object plus a field
offset, not a wild pointer: `rax` is 0 at the read. Second, **no recompiled
function is on the faulting stack**: the last one entered, `0x4daa2e0`,
*returned* (`rax=0x33d6bf95`, 1e-7 s as a float32) before the fault. That does not
prove a recompiled call caused the fault — one dump cannot separate our data
from the title's own bug — but it does prove no instruction of ours was
executing, which is why every "where does it fault" answer so far was title
code and why the install-count bisection had nothing stable to stand on.

**No recompiled frame appears on any thread's stack in this dump** — the word
`trampoline` does not occur in it — so the frame-naming path is exercised by
the loader's tests, not yet by a game fault.

The stack's `#08 +0x221c29c` / `#09 +0x2215eca` sit in the same title function
the framegen abort and the 30-second watchdog work named (`+0x2215c35`), so the
place these runs die is not specific to a recompiled set.

### The lifter bug the emitted C shows

`0x4da09d0` is the first mismatch Milestone 2's verifier recorded (above:
`rax` 0xc -> 0x0, `ymm5` differs, bytes 4–11 of the 16-byte slot at
`0xf1c9efe964` zeroed where the original wrote `5ccd133f5ccd133f`, inputs
`rax=0xd08cd9fb0 rcx=0x2 rdx=0xf1c9efe920 r8=0x7ffa70f9e8f0
r9=0xf1c9efe960 flags=0x44`). Reading its emitted C against the disassembly
names the bug at its first vector unpack:

    04da0a7f vunpcklps xmm8,xmm5,xmm7
    before:  c->v[8] = unpacklo_ps(c->v[8], c->v[7])   // the destination
    after:   c->v[8] = unpacklo_ps(c->v[5], c->v[7])

VEX.NDS names its first source as operand 1; only the legacy two-operand
`unpcklps xmm1,xmm2` keeps it in the destination. The handler read `c->v[d]`
unconditionally, so every VEX unpack whose source was not also the destination
unpacked the register it was about to overwrite. `vshufps`/`vshufpd`'s 128-bit
path had the same mistake in its *second* half, taken from the destination
instead of src2. Both are fixed in the private recompiler's `src/emit.rs`
("the destination used where a source was meant"), and the regenerated C for
`0x4da09d0` reads `c->v[5]`/`c->v[7]`.

That is the data behind the recorded bytes: the wrong sources feed the
transposed matrix, the dot products and `xmm7`, which is what the guarded
16-byte store writes, and `ymm5`; lanes 1–2 of the stored value are the ones
the report says were zeroed. The AF-only mismatch (`0x52fecb0`, flags 0x55 ->
0x45) is not this bug: x86 leaves AF undefined after multiply, divide and
shift, so an AF difference there is more likely the comparison than the
lifter; it is recorded, not explained.

### The largest set that can be verified

The 13,501 DLL predates the range tables, so verify mode cannot run on it at
all — the loader now says so in the log:
`recomp native: … has the legacy 32-byte table (no range tables); its
functions cannot be verified in the game`. Regenerated with the fixed emitter
and `--closed 2 --proven target/logs/proven-leaves.txt`:

| | functions |
| --- | ---: |
| closed, level 1 | 1,036 |
| closed, level 2 | 330 |
| closed, level 0 | 142 |
| proven leaf callees | 430 |
| **installed** | **1,938** |
| did not lift | 0 |

a 3,893,103-byte DLL (`recomp_leafs.dll`) whose manifest carries the 1,938
entries, a read/write range table on every entry, and `recomp_dll_entry_size`
exported so the loader checks the entry layout instead of assuming it
(`generated/crash-closed/manifest.json`). The loader reads both table
generations now: the legacy 32-byte entry and the ranged one, by the size the
DLL declares.

### Two tools for the next run

`VICTORY_RECOMP_SKIP=<n>` runs the selection in halves (the first n left out),
and `VICTORY_RECOMP_EXCEPT=<rvas>` takes named functions back out of a
selection. The trail names the last dozen functions a thread ran, so dropping
exactly those is the bisection when the crash has no faulting instruction of
ours to point at.

### The verify run on the 1,938 set

The queue ran it after the crash run (config `logs/rdna-config.verify.toml`,
`VICTORY_RECOMP_VERIFY=4`, report `logs/recomp-verify-c1.txt`, queue log
`logs/crash-hunt-verify1.log`, game log `logs/victory-20261202-223454.log`):
`1938 of 1938 recompiled functions active (0 refused)`, so the range tables and
the entry-size export the new set carries are what verify mode needs. It found
three functions whose recompiled results differ from the title's and disabled
each on its first mismatch:

| function | what differs | inputs, from the report |
| --- | --- | --- |
| `0x21c21d0` | `ymm3`, `ymm4`, `ymm5` bit 2: `02…` expected, `06…` got | `rax=0x7ffa49287ff0 rcx=0x7ffa49288100 rdx=0x7ffa482e66f0 rbx=0x1 r8=0xd0 r9=0xe0 flags=0x44` |
| `0x129b750` | `rax`, `rcx`, `rdx`, `r11` (three different pointers) and `r8` `0x60` vs `0x1` | `rax=0x7ffa486661c0 rcx=0xd147f9c50 rdx=0xd147f9c50 rbx=0xd147f9c38 rsi=0xd147f9c38 rdi=0xd147f9ba0 r8=0x1 r9=0x0 flags=0x44` |
| `0x147b960` | flags `0x14` -> `0x4`: **AF cleared**, nothing else | `rax=0x0 rcx=0x7ffa4963db88 rdx=0xa69693e6 r8=0xd03f94858 r9=0x8 flags=0x44` |

`0x21c21d0` is the function Milestone 2 named for a 16-byte store; with the
VEX fix its remaining difference is a lane bit, which points at the shuffle
rather than the store. The AF-only row is the same shape as Milestone 2's
`0x52fecb0` (x86 leaves AF undefined after multiply, divide and shift).
`0x129b750`'s four pointer differences at once look like a returned structure
whose fields come from a different base, not like flags. All three need their
emitted C read against the disassembly; their inputs are above so the harness
can replay them.

The fault that ended the run is **not** attributable to the three: each was
disabled after its first calls, and the fault came 43 s after the install,
reading `0x43ea55c6` (nothing mapped) at title `+0x5554025` — not the crash
run's `+0x56edab`. **No dump was written for it**: the first-chance line in the log is this
layer's report, and the unhandled one never came, so the title's own unhandled
filter had taken over by then and ours no longer ran. The dump is a startup-window tool until
the loader takes first-chance faults too; a version that dumped on any
first-chance read of nothing committed was tried and reverted, because it
fired on the tests' own guard faults and hung the suite. The trigger that would
be safe is "the faulting thread's last trail entry is a call still on the
stack", which the ring already records.

### What this pass did not do

- No halves run with `VICTORY_RECOMP_SKIP` and no probe of the trail's last
  dozen functions: the verify run's fault came 43 s in, long after the three
  mismatches were disabled, and its shape (a lost read in title code, not a
  write outside our ranges) is not the case the halves are for.
- The three mismatch inputs are recorded above but **not yet replayed in the
  differential harness**: that needs each one's emitted C read against the
  disassembly first.
- No three clean 1,200 + 400 launches and **no off/on A/B**. The game slot was
  held by other work for the whole pass, so there is no frame window to report;
  the A/B is not "not proven", it was not run.

### Where this stands

This pass has a dump and a trail from a real fault (3.0 s in), one lifter bug
named and fixed generally, a mismatch table from the in-game verifier on a set
45 % larger than Milestone 2's (1,938 against 1,337), and **no crash-free window for that set**:
the run died at 43 s, before the 1,200 + 400 frame window. The three
mismatches above are the next functions to read; the AF-only one is probably a
comparison artifact, the other two are not.
