# Shader coverage: the retail pack, offline (2026-11-29)

How many of GTA VI's console shader programs the fork translates and DXIL
validates, what still fails, and what it would take to close the rest. No game
was run: every number here is the offline translator over `shaders.rpf`.

## What was run

| | |
|---|---|
| Runtime | VIctory-RDNA at `kalaga-prs` `d929d81` (patch `0099`), worktree `D:\VIctory-RDNA-shaders`, branch `shader-coverage-kalaga` |
| Build | `cargo +1.98.1-x86_64-pc-windows-gnu build --release -p victory --target x86_64-pc-windows-gnu`, GNU linker `gcc.exe`, target dir inside the worktree |
| Translator | `victory.exe translate "D:\GTA 6\GTA6.Xbox.v1.0.2.1-CYBERLEEK\shaders.rpf" --validate --list --jobs 10` |
| Validator | `dxil.dll` from `D:\projectz-deps\dxc` (`VICTORY_DXIL`) |
| Host | `VICTORY_HOST_RDNA=1` (the RX 7600 the title runs on), otherwise default switches |
| Machine | Ryzen 5 5600X (12 threads), Windows 11 26300 |

`victory translate` reads `shaders.rpf` directly: the archive holds two SGD5
tables (at `0x9000` and `0x1028_1000`) whose records are found by their marker.
`--list` prints one line per program and outcome, `--validate` adds the
`dxil.dll` check, and the tail of the output is the failure tally by reason.

## The number

**25,623 of 26,084 programs validate (98.23 %).** The same run twice gives the
same per-program outcomes.

| | count |
|---|---|
| Containers found | 26,503 (614 duplicates of an earlier container's code skipped) |
| Programs translated | 26,084 |
| Programs emitted and validated | **25,623** |
| Programs stopped | 195 geometry (one group), 71 mesh (one group) |

| Stage | Programs | Validated |
|---|---|---|
| Vertex (Vs) | 2,191 | 2,191 |
| Pixel (Ps) | 12,056 | 12,056 |
| Compute (Cs) | 2,682 | 2,682 |
| Mesh (Ms) | 8,765 | 8,694 |
| Geometry (Gs) | 195 | 0 |

The 195 merged geometry containers also hold an ES half each. The batch
translates the ES half but has no ES or GS output, so it is counted in
`programs` and never emitted or listed: 25,889 listed programs + 195 ES halves
= 26,084.

## What still fails

| Count | Stage | Reason | Example |
|---|---|---|---|
| 195 | Gs | `resources: an address in an SGPR that is no root parameter` | `GS_VoxelizeGeneric_b300ca2e_Wrapped` `#f3ce8cbe0a878df5`, at `0x44` |
| 71 | Ms | `validator: vertex plus primitive output size is greater than 32768` | `MSNC_VS_PedTransformSkinTransmissionFire_70522ddb_Wrapped` `#785fa27c88588b16` |

That is the whole of it: every other program in the pack translates, emits and
validates. The queue of groups the fork issue lists as open (a hardware SGPR
input, a descriptor read only as data, `v_permlanex16_b32`, `v_cvt_f32_f64`,
interpolation packing, out-of-bound coords, opaque lane masks) is **closed in
this tree**: those fixes are in `kalaga-prs` and no program of the pack stops on
any of them.

## Group 1: the 71 mesh programs over 32 KiB

Every one of the 71 is a 128-thread, 128-vertex mesh program (`threads 128`,
`SetMeshOutputCounts(128, 128)`) whose output signature has 65–71 scalars:

| Scalars | Programs | Bytes at 128 vertices (`4 × scalars × 128`) |
|---|---|---|
| 65 | 6 | 33,280 |
| 66 | 35 | 33,792 |
| 67 | 15 | 34,304 |
| 68 | 9 | 34,816 |
| 69 | 6 | 35,328 |
| 71 | 3 | 36,352 |

D3D12 charges 4 bytes per signature component per vertex and caps a mesh
shader's vertex plus primitive output at 32,768 bytes, which is 64 scalars at
128 vertices. The console's limit is larger, so the title ships programs that
only just pass it.

Checked, and the emitter is not at fault:

- **The signature is the console's own.** For the checked program
  (`#785fa27c88588b16`) the emitted DXIL's 20 elements and 66 components are
  component-for-component the container's `OSG1` rows (four `float4`, thirteen
  16-bit rows of 2–4 components, one `uint`, `SV_Position`), and all 19
  non-system rows are written by the program (verified in the emitted IR's
  `storeVertexOutput` calls). Nothing is declared that the console does not.
- **Declaring the values 16-bit does not help.** Measured with `dxc.exe` and
  `dxv.exe` on a synthetic mesh shader of 65 output scalars at 128 vertices:
  the `float` and the `min16float` (`-enable-16bit-types`) forms both fail with
  the same message. The validator charges 4 bytes per component whatever its
  width, as upstream's PR #397 also found.
- **The maxima are already down to the lanes.** `mesh_prologue` lowers the
  declared maxima to the thread count; for these programs the console's maxima
  are already 128. Lowering further would drop vertices the program emits.
- **This PC's driver accepts all 71.** With `--pipelines` on the same 71
  containers the RX 7600 makes all 71 pipelines (`71 pipelines`, no failure),
  and the runtime does not validate a shader before creating its pipeline. So
  these are **not** lost draws in game today; the validator is stricter than
  the hardware here. The batch's count is what refuses them.

What would close it: pack two 16-bit values into one 32-bit column in the mesh
shader's output signature *and* declare the same packed layout, with
per-vertex barycentric weighting, in the pixel shader that reads it. That is
**[PR #397 by RenzoWit35](https://github.com/fxceless/victory-fork/pull/397)**
(mesh store packing, `eval_packed` pixel reads, a host pipeline that uses the
pair when the driver reports barycentrics and otherwise falls back to the
separate translations). It is unmerged, and it is a *linked* translation: both
stages change together, so the pair is only known when the title creates the
pipeline.

Why the batch cannot measure it: the pairing is not in the container. The
pixel shaders that share a program key declare **different** semantics from the
mesh shader's outputs. For the `70522ddb` family, `PS_PedAlphaPrepass` and eight
siblings read `TEXCOORD 0–11, 15` with `COLOR0`, while the mesh shader writes
`TEXCOORD 0–13, 17, 19–21` with `COLOR0`; `TEXCOORD15` is not in the mesh
shader at all. Pairing on "the pixel shader reads a subset of the outputs" is
not sound either: 2,543 pixel shaders in the pack (linear depth, shadow
passes, fog volumes) declare inputs that are a subset of this mesh shader's
outputs, so a subset test cannot identify the real partner. Only the title's
pipeline knows it.

## Group 2: the 195 geometry programs

Each is a merged ES+GS stage: one container holds an ES (vertex) half and a GS
half. The batch translates both halves; the ES half is never emitted (no ES
output path), and the GS half stops in resource tracing:

```
GS_VoxelizeGeneric_b300ca2e_Wrapped #f3ce8cbe0a878df5 ~859cc4f2 Gs at 0x44
  resources: an address in an SGPR that is no root parameter
```

The printed layout shows why: for a merged stage the record's root-parameter
table is not the layout the parser reads. `native.rs` says so in its own notes
("Merged stages keep their stage data in another layout (not read)"), and the
container prints 13 immediate samplers with `base_register` values 0–32 and 60
table entries at `table_offset_dwords` 104–536 with `base_register` values
184–480 — a descriptor table read as a root signature, not a signature.

Even with that traced there is nowhere to go: **this tree has no geometry
emitter.** `HwStage::Gs` appears only in the native-record tables and the
shader cache; `emit/` has no `gs` module, and `lower` never produces a GS.
A GS half's input vertices come from the ES half's LDS records, and that ES
half is a *different container*, supplied only when the title creates the
pipeline.

What would close it: **[PR #400 by Revens2](https://github.com/fxceless/victory-fork/pull/400)**
and the four PRs it is stacked on (#309, #367, #373, #381), plus the six-gap
patch JRamos1993 posted on #400 (paired LDS accesses, SDWA word selects, the
merged wave's thread-count prologue, short last rows, `high_half` masks). With
all of it, the pair translates into a vertex and a geometry shader and makes
host pipelines for all 195 containers. It is unmerged, and *even there* the
batch tool still shows the geometry programs as failing: its own summary says
`195 stopped at GS emit`, because the batch cannot pair the halves. So no
batch-visible count is gained by porting it; the gain is in game (geometry
pipelines that exist instead of being dropped), and it has never been seen in
the title — #400's author reports no geometry pipeline was created in their
runs.

## What was tried and is not the answer

| Attempt | Result |
|---|---|
| 16-bit output declarations | Same 4 bytes per component; the 65-scalar case still fails (measured with `dxc`/`dxv`) |
| Dropping outputs the program never writes | All 19/20 rows are written; nothing to drop |
| Dropping outputs "no pixel shader reads" | The pixel shaders of the same key read a different semantic set, and 2,543 unrelated pixel shaders are subsets; the real partner is only known at pipeline creation |
| Refusing over-limit mesh outputs | Already what `VICTORY_MESH_OUTPUT_STRICT=1` does; it removes programs instead of adding them |
| The executable's embedded shaders | `game_scarlett_master.exe` holds 15 records; all 15 translate and validate |
| Reducing the declared maxima | Already at the lane count (128); lower drops emitted vertices |

## Regressions

None. No translator change was made in this pass, and two independent runs of
the full pack give the same per-program outcomes (25,623 validated).

## Still needed

- **In-game verification of anything here.** No game was launched (offline
  only), so nothing about the picture is claimed.
- **The 71 mesh programs** need #397 (or an equivalent linked packing) ported
  and then exercised in the title; until then they draw on this driver but are
  not "translated and validated" by the batch.
- **The 195 geometry programs** need the #400 stack, which is the largest
  remaining shader work in the tree and is not required for the picture to show
  (no geometry pipeline is created in the reachable scenes so far).

## Reproduce

```bash
cd D:\VIctory-RDNA-shaders
export PATH="/c/Users/Light/.cargo/bin:/d/projectz-deps/mingw64/bin:$PATH"
export CARGO_TARGET_DIR=/d/VIctory-RDNA-shaders/target
CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER=gcc.exe \
  cargo +1.98.1-x86_64-pc-windows-gnu build --release -p victory --target x86_64-pc-windows-gnu
VICTORY_DXIL=D:/projectz-deps/dxc/dxil.dll VICTORY_HOST_RDNA=1 \
  ./target/x86_64-pc-windows-gnu/release/victory.exe translate \
  "D:/GTA 6/GTA6.Xbox.v1.0.2.1-CYBERLEEK/shaders.rpf" --validate --list --jobs 10
```

`VICTORY_TRANSLATE_ONLY=<hash,...>` restricts a run to a few containers (a
hashed label contains the 16 hex digits), and `VICTORY_EMIT_DUMP=<dir>` (outside
the repository) writes each emitted shader; `VICTORY_FAIL_DUMP` and
`VICTORY_DUMP_MATCH=<dir>;<text>` take containers for inspection.