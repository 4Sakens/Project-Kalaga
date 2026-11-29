# The PC's own prompts, everywhere

Xbox Series GTA VI on a PC draws its button prompts from the pad's own art:
filled discs with the button's letter punched out, tessellated geometry with no
texture behind it (rdna 0103, 0104). With `VICTORY_KBM_GTA=1` the game is
played on the keyboard and mouse, so those prompts show the wrong device. This
is how they show the PC's own keys instead — every prompt, in the game's own
style, behind `VICTORY_PC_KEYCAPS`.

Status: **in progress, and on screen.** Run 4 (4K output, the `VICTORY_GLYPHS`
table holding the account picker's two buttons) shows the caps on the picker,
on the pause menu's bar and on the `CHANGE CONTROL SCHEME?` dialog; the first
look also caught the one thing the unit tests could not — a wide cap centred on
its disc growing back over the word before it — and the cap now starts at the
disc's left edge and grows right only (`keycaps: a cap grows right...`, patch
0130). What is still owed: the rest of the outlines named (runs 6 and 7 capture
the settings page and the pause menu's tabs), and the same-build A/B of the
caps on and off (run 5). The sections below say what is decoded, what is
drawn, and what is not yet true.

## What a prompt is, decoded

From the translated shaders of the one pipeline every prompt uses (`d166c341988178de`
vertex, `e370f602fa0db9b2` pixel) and the buffers its draws bind:

- A **vertex** is 16 bytes: `COLOR0` (RGBA8 — the glyph's colour), `COLOR1`
  (RGBA8 — its third byte, `z`, is the glyph's *record slot*; its `w` scales
  the alpha), and `POSITION0`, two `float32` in the glyph's own local box.
  The box is not fixed: the record's rows map it to NDC, so the same mesh can
  be 8 px or 80 px across.
- A **record** is 64 bytes, four `float4`s: `add`, `mult`, `rowX`, `rowY`. The
  vertex shader loads the slot's four 16-byte rows at
  `int(COLOR1.z * 1020 + k)` for `k = 2, 3, 0, 1` — i.e. `4 * byte(COLOR1.z) + k`,
  since `1020 = 4 * 255` — and places the vertex at

  ```text
  x = POSITION0.x * rowX.x + POSITION0.y * rowX.y + rowX.w
  y = POSITION0.x * rowY.x + POSITION0.y * rowY.y + rowY.w
  ```

  (`rowX`/`rowY` are diagonal in every prompt record; the shader keeps the
  general form.) The pixel shader has no texture: it draws
  `saturate(COLOR0.rgb * mult.rgb + add.rgb)` with alpha
  `saturate(COLOR0.a * mult.a + add.a) * COLOR1.w`.
- A **draw** is one line of the UI: its index buffer names vertices in batches
  of one record slot (a contiguous run of indices whose vertices carry the same
  slot), and its 1,536-byte constant buffer holds 24 records — the line's
  glyphs, the discs, and the letters. One line's digits: `ACCOUNT PICKER Ⓨ
  PLAYER Ⓐ` was ten draws, its two discs at NDC x 0.8071 and 0.9440, 27 px
  across at 1080p, which is what put the decode under a pixel.
- A **prompt** is a disc (a circle in *pixels*, so twice as tall in NDC as it
  is wide on a 16:9 output) **drawn twice** — its fill and a ring the same size
  or a hair larger — and the button's letter inside it, which may itself be
  several batches (a letter's outline can be more than one ribbon). The disc's
  record carries the colour and opacity of the moment, so a prompt fades in and
  out by changing only that record.
- **Which batch is the disc, and which the letter**, took three runs to get
  right, and the answer is the mesh sizes, not the bounds: `A`'s box is square,
  like a circle's, and a small disc is 327 vertices, like an icon's inset. What
  holds on every screen measured: a letter's box is a few tenths of the disc's
  (the `A`'s 0.17 of its area, the widest seen 0.44), while the title's other
  two-tone shapes — a black outline with a white inset — fill 0.8 of it and are
  left as they are. The title draws a disc's fill first and its ring after, so
  the first round batch of a prompt is the disc and the ring is skipped with
  it. The meshes themselves: discs 570 (fill) and 1152 (ring) vertices, though
  a smaller disc can be 327; letters 30 to 354.
- **Which button** a prompt is: the letter's *outline*, hashed — its local box
  and its vertex count (`GLYPHS`). The same button drawn on another screen is
  the same mesh of the same font, so the same hash; the hash names it in the
  table, and the table names the key.

## The key map

`crates/victory-gpu/src/keymap.rs` is the one table of what the pad's inputs
are on the keyboard and mouse. `victory-hle`'s GameInput stand-in builds the
pad it feeds the title from it (`GTA_BUTTONS` no longer exists as a table of
its own), and the prompts read the same table, so a rebind changes what the
game receives *and* what the prompt says.

`VICTORY_KEYMAP=<file>` replaces it: one line per pad input,
`PAD = KEY[, KEY...]`, the first key the one a prompt shows. A file only names
what it rebinds.

```text
# my keys
A = Enter, LShift
X = Space
LT = MouseRight
LeftStickUp = W
```

Names: `A B X Y LB RB LT RT L3 R3 Up Down Left Right View Menu LeftStickUp
LeftStickDown LeftStickLeft LeftStickRight RightStick`; keys are letters,
digits, `Enter Esc Tab Backspace Space LShift RShift LCtrl RCtrl CapsLock
Up Down Left Right F1..F12`, and `MouseLeft MouseRight MouseMiddle WheelUp
WheelDown MouseMove`, or `VK` + a hex virtual-key code.

The default is the GTA V PC-style table the KBM layer has used since rdna 0020.

## The caps

Each prompt draw is decoded in `crates/victory-gpu/src/keycaps.rs`:

1. group the draw's indices into runs of one record slot;
2. a **round** batch (a circle in pixels: its NDC width over `9/16` equals its
   height) with the button's letter inside it is a **disc** — the title draws
   the disc's fill and its ring as two batches (sometimes as one record's
   batch), so the letter, not the pair, is what makes a prompt;
3. everything drawn inside the disc's own box (its ring, the letter, any extra
   piece of it) belongs to the prompt; the letter is the biggest batch inside
   it whose area is under 55 % of the disc's — a letter fills 0.17–0.44 of it,
   while the title's two-tone icons fill ~0.81 and are left alone — and the
   outline hash of every piece under that share names the button;
4. the cap starts at the disc's left edge and grows to its right: its height
   is the disc's, its width the label's (a word makes it wider) or the disc's,
   and the room it may grow into is the next glyph on its line in the same
   draw, or else the screen's edge. It never grows left, because the word a
   prompt follows is usually drawn by another draw — the picker's legend is
   ten — so its end is not known here, and a cap centred on the disc covered
   that word (caught in the first capture: `PLAYER (A)`'s `ENTER` over the
   `R`);
5. the cap is drawn by the title's own pipeline, from vertices in the command
   list's scratch memory: a rounded rectangle in the **disc's** record and
   colour, and the key's label as strokes in the **letter's** record and
   colour. So the cap lands exactly on the disc, scales with the HUD at every
   output size, fades and highlights with the disc's own animation, and its
   label comes out in exactly the shade the title used for its letter.
6. the disc, its ring and every piece inside it are left out of the title's
   draw: the draw is issued as the ranges *between* them (its kept indices) and
   the cap. Nothing in the title's memory changes.
7. a cap wider than its disc pushes the text after it right: the prompt draw
   records the extra width and the draw's own vertices are re-uploaded with
   the glyphs to the right of the disc moved, so no cap overlaps a word. The
   same record carries to the draws that follow on the same line (the UI draws
   a line's prompts before its text).

The label is our own font (a condensed geometric sans drawn as strokes, in
`keycaps.rs`, `A–Z 0–9` and `< ^ > v`): no game font art is used. Labels are
the key's name (`Enter`, `Esc`, `Bksp`, `Shift`, `Ctrl`, `Space`, `Tab`), the
F-keys, or a single letter. A prompt bound to the **mouse** draws the mouse
instead: its body and the split between its buttons, with the left, the right
or the middle button filled in, or an arrow for the wheel, or the motion mark
for the look — the same shapes the caps use elsewhere, at 27 px in a 1080p
frame and 54 px at 4K.

A cap's vertices carry the `COLOR1.w` of the glyph they replace, so a prompt's
fade-out is the title's own: the cap dims exactly as the disc did, on the same
frame's records.

`VICTORY_GLYPHS=<file>` adds to the glyph table from a file, `hash = PAD` per
line (`hash` in hex as `VICTORY_KEYCAPS_LOG=1` prints it), so a capture can
name a new outline without a rebuild. With `VICTORY_KEYCAPS_LOG=1` a
diagnostics build logs every prompt draw's batches — outline hash, place,
size, colour and record — once per distinct screen.

**Which device's prompts are shown**: the caps are drawn while the last input
was the keyboard or the mouse, and the title's own pad prompts come back the
moment a pad is used (a pad's buttons, triggers or sticks over 20 %, or any
key or mouse motion, sets the last device). `VICTORY_PC_KEYCAPS=0` turns the
caps off entirely (the pad's prompts, as on the console); it defaults on when
`VICTORY_KBM_GTA=1`.

## The first capture

Run 4 (`logs/rdna-config.keycaps-verify.toml`, 4K output, the table holding the
picker's two buttons) is the first run with the caps on the screen. The
captures (`logs/keycaps-run4/frame-*.png`, 68 of them, the 3840x2160 output at
half size) show:

- **The picker's legend** (frames 150-500): `ACCOUNT PICKER [F] PLAYER
  [ENTER]` — each disc gone, a rounded cap in its rectangle, the label in the
  letter's own colour. The `ENTER` cap grew back over the `R` of `PLAYER`: the
  legend's words are draws of their own, so nothing was measured on the cap's
  line and the old 2.4x default let it grow. A cap now starts at its disc's
  left edge and grows right only, into the next glyph of its own draw or the
  screen's edge, and its label shrinks to whatever width it gets.
- **The pause menu's bar** (frames 1867-3469): `PHOTO STUDIO [X] SELECT
  [ENTER] BACK [B]`. The `X` and `B` were still the title's discs in this run
  (their outlines were not named yet); they became caps once the table named
  them (the X at NDC x 0.696, the B at 0.944).
- **The change-control dialog** (frame 4096): `YES [ENTER] NO [B]`. The
  title's own black ring is still drawn around the prompt on this screen (it
  is a batch of another draw), and the cap sits inside it.
- **The controls rows** (frames 3585-4008): the page's prompts are logged at
  NDC x 0.038 and 0.661, but that run's capture list stopped at frame 3400;
  runs 6 and 7 capture 200-5300.

The fps A/B is run 5 (caps off) against run 6 (caps on), same build and tour.

## The tests

- `crates/victory-gpu/src/keymap.rs`: the default table is the GTA V PC one,
  the text form round-trips, and a file only rebinds what it names.
- `victory-hle`'s `gameinput`: the stand-in pad presses exactly what the key
  map says (`the_pad_presses_what_the_key_map_says`), so a prompt and the
  input layer cannot disagree.
- `crates/victory-gpu/src/keycaps.rs`: a synthetic prompt draw (a disc drawn
  twice, its letter, the text after it) becomes one cap in the disc's own
  rectangle, with the right label; a disc drawn once (fill and ring in one
  record) is a prompt too; a cap keeps the alpha its disc fades with; an
  unknown letter leaves the pad alone; a wide cap moves the text and only the
text; a cap is square in pixels; every label of the map stays inside its cap;
  every mouse shape stays inside its cap; the glyph file's lines parse.

## The screens

The checklist and where each one stands. A screen is **yes** when every prompt
on it shows the PC's key or mouse; **pending** when it has not been captured
yet; **no** only with the specific reason it cannot.

| Screen | PC keys | Notes |
| --- | --- | --- |
| Boot and legal | pending | no prompts expected; captured as the run starts |
| Account picker | partial | run 4 (frames 150-500) draws both discs as caps (`ACCOUNT PICKER [F] PLAYER [ENTER]`), but the wide `ENTER` cap reached back over `PLAYER`'s `R`; the right-growth fix is built but not captured yet (run 6) |
| Start screen | pending | `PRESS Ⓐ` |
| Setup wizard (brightness, HDR) | pending | |
| Pause menu, every tab | partial | run 4 (frames 1867-4008) caps the bar's `SELECT [ENTER]`; its `X` and `B` discs were still the title's (their outlines were named after the run), and the tabs' own prompts were not captured |
| Map | pending | legend and the controls list |
| Settings, every page | pending | |
| The Controls page | partial | run 4's `CHANGE CONTROL SCHEME?` (frame 4096) caps `YES [ENTER]` and still shows the title's `Ⓑ` for `NO` (named after the run); the page's own rows (frames 3585-4008, prompts at NDC x 0.038 and 0.661) are logged but were not captured |
| The phone | pending | |
| Help and tips panels | pending | |
| Loading-screen tips | pending | |
| Text with prompts inline | pending | a line like `Press Ⓐ to continue` |
| Chapter I (the boat) tutorials | pending | |
| On-foot interaction prompts | pending | |
| Vehicle prompts | pending | |
| Weapon and radio wheel | pending | |

Captures and their A/B are in `logs/keycaps-final/` (git-ignored), described
in the handoff row.
