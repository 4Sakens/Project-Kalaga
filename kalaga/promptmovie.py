"""The PC's key and mouse prompts, by replacing the title's own glyph movie.

The title draws every button prompt from one Scaleform movie, ``input_icons.gfx``: a zlib stream in
``data.rpf`` holding 38 vector sprites exported as
``platform_xbsx.input_icons.Main_Button_<N>`` (N = 4..39, 58, 59). The HUD, the map and the generic
movies load it through a ``Loader`` and pick ``"platform_" + os + ".input_icons.Main_Button_" +
iconID`` for each prompt, so this one movie is every prompt on every screen. A movie with the same
export and class names but this PC's key caps and a mouse therefore turns them all into PC prompts
at once, and the runtime (``victory-hle``'s ``modules/promptmovie.rs``) answers the title's read
with it. No draw is patched and the archive is never written.

The method and the movie's layout are ProjectLeonida/mandy's (GPL-3.0; ``docs/prompt_glyphs.md``),
as are the tracer and the SWF writer this package ports (``promptpics`` and ``promptgfx``). What
this module adds is this project's own:

* the key map is ``crates/victory-gpu/src/keymap.rs``'s (Enter, R, Space, F, Tab, Q, Ctrl, C, Esc,
  V, W/A/S/D, the arrows, and the mouse's buttons and motion), and a ``VICTORY_KEYMAP`` file's
  first key per pad input is baked in when ``kalaga prepare`` names it, so the key a prompt shows
  is the key the input layer really presses;
* the stream is found by scanning the player's own ``data.rpf`` for the zlib stream whose movie
  exports those 38 sprites, instead of a fixed offset, so another build of the title works too;
* the movie is written beside the runtime together with a ``.meta`` naming the archive, the offset
  and the inflated size, which is what the runtime matches a read on.

Nothing here ships game files or game art: the title's movie is read to learn its length and its
non-drawing tags and never leaves the PC, and every shape drawn into the replacement is generated
(``promptpics.builtin``). ``kalaga prepare`` runs ``prepare`` below.
"""

from __future__ import annotations

import argparse
import mmap
import os
import re
import struct
import sys
import zlib
from collections import namedtuple
from pathlib import Path

from . import promptgfx, promptpics

MOVIE_NAME = "pc_prompt_glyphs.gfx"
META_NAME = MOVIE_NAME + ".meta"
DEFAULT_ARCHIVE = "data.rpf"
# The zlib headers a stream can start with (RFC 1950: CMF 0x78, FLG without preset dictionary).
# The bytes that can follow a zlib stream's 0x78 (RFC 1950: FLG without a preset dictionary).
ZLIB_FLAGS = frozenset((0x01, 0x5E, 0x9C, 0xDA))

# What each of the pad's inputs shows by default: the first key of its row in
# `crates/victory-gpu/src/keymap.rs`'s `default_map`, and this project's key map is the only reason
# the movie's caps are these. A `VICTORY_KEYMAP` file's first key replaces a row here.
#   ("key", label)            one key cap        ("wide", label)    a wider cap, for a long name
#   ("mouse", what)           "move", "updown", "leftright", or "left"/"right": that button lit
DEFAULT_KEYS = {
    "A": ("wide", "ENTER"),  # Enter: confirm; Shift sprints
    "B": ("key", "R"),  # R: reload, and it backs out of a menu (Backspace is bound too)
    "X": ("wide", "SPACE"),  # Space: jump
    "Y": ("key", "F"),  # F: enter and leave vehicles
    "LB": ("wide", "TAB"),  # Tab: weapon wheel
    "RB": ("key", "Q"),  # Q: cover, handbrake
    "LT": ("mouse", "right"),  # the right mouse button
    "RT": ("mouse", "left"),  # the left mouse button
    "L3": ("wide", "CTRL"),  # Ctrl: crouch
    "R3": ("key", "C"),  # C: look behind
    "Menu": ("key", "ESC"),  # Esc: pause
    "View": ("key", "V"),  # V: change camera
    "Up": ("key", "^"), "Down": ("key", "v"), "Left": ("key", "<"), "Right": ("key", ">"),
    "LeftStickUp": ("key", "W"), "LeftStickDown": ("key", "S"),
    "LeftStickLeft": ("key", "A"), "LeftStickRight": ("key", "D"),
    "RightStick": ("mouse", "move"),  # the mouse's motion
}
# The keys of a map file, as `keymap.rs`'s `Key::label` spells them, and the mouse's own names.
WORD_LABELS = {
    "enter": "ENTER", "esc": "ESC", "escape": "ESC", "tab": "TAB", "backspace": "BKSP", "bksp": "BKSP",
    "space": "SPACE", "lshift": "SHIFT", "rshift": "SHIFT", "shift": "SHIFT", "lctrl": "CTRL",
    "rctrl": "CTRL", "ctrl": "CTRL", "capslock": "CAPS", "caps": "CAPS",
    "up": "^", "down": "v", "left": "<", "right": ">",
}
MOUSE_CAPS = {
    "mouseleft": ("mouse", "left"), "mouseright": ("mouse", "right"), "mousemove": ("mouse", "move"),
    "mouse": ("mouse", "move"),
}

Build = namedtuple("Build", "place base data pictures notes")


def keeps(cap):
    """How a note names the cap an input keeps: `ENTER`, or the mouse's right button."""
    kind, label = cap
    if kind != "mouse":
        return label
    return {"left": "the mouse's left button", "right": "the mouse's right button"}.get(
        label, "the mouse, %s" % label)


class PromptMovieError(Exception):
    """The movie could not be found, built or checked."""


# ---------------------------------------------------------------- the table each slot shows


def table_for(keys):
    """The 38 slots, from one cap per pad input (`keys`). Pairs and clusters draw a label only, so a
    pad input whose cap is a mouse falls back to the default label there."""

    def text(pad):
        kind, label = keys[pad]
        return label if kind != "mouse" else DEFAULT_KEYS[pad][1]

    stick = ("cluster", text("LeftStickUp"),
             (text("LeftStickLeft"), text("LeftStickDown"), text("LeftStickRight")))
    dpad = ("cluster", text("Up"), (text("Left"), text("Down"), text("Right")))
    right = keys["RightStick"]
    return {
        4: keys["Up"], 5: keys["Down"], 6: keys["Left"], 7: keys["Right"],
        8: dpad, 9: dpad,
        10: ("pair", text("Up"), text("Down"), "v"),
        11: ("pair", text("Left"), text("Right"), "h"),
        12: keys["LeftStickUp"], 13: keys["LeftStickDown"],
        14: keys["LeftStickLeft"], 15: keys["LeftStickRight"], 16: keys["L3"],
        17: stick, 18: ("pair", text("LeftStickUp"), text("LeftStickDown"), "v"),
        19: ("pair", text("LeftStickLeft"), text("LeftStickRight"), "h"), 20: stick, 58: stick,
        21: right, 22: right, 23: right, 24: right, 26: right, 29: right, 59: right,
        25: keys["R3"],
        27: ("mouse", "updown") if right[0] == "mouse" else right,
        28: ("mouse", "leftright") if right[0] == "mouse" else right,
        30: keys["A"], 31: keys["B"], 32: keys["X"], 33: keys["Y"], 34: keys["LB"], 35: keys["LT"],
        36: keys["RB"], 37: keys["RT"], 38: keys["Menu"], 39: keys["View"],
    }


def cap_for(name):
    """The cap a key map file's key name draws, or None when the movie has no drawing for it."""
    lowered = name.strip().lower()
    if lowered in MOUSE_CAPS:
        return MOUSE_CAPS[lowered]
    label = WORD_LABELS.get(lowered)
    if label is None:
        if len(lowered) == 1 and lowered.isalnum():
            label = lowered.upper()
        elif re.fullmatch(r"f([1-9]|1[0-2])", lowered):
            label = lowered.upper()
        else:
            return None
    arrows = (promptpics.UP, promptpics.DOWN, promptpics.LEFT, promptpics.RIGHT)
    if label not in arrows and any(ch not in promptpics.LETTERS for ch in label):
        return None
    return ("wide", label) if len(label) > 2 else ("key", label)


def parse_keymap(text):
    """([(pad, first key name)], notes) of a `VICTORY_KEYMAP` file: one `PAD = KEY[, KEY...]` a line."""
    rows, notes = [], []
    known = {name.lower(): name for name in DEFAULT_KEYS}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        if line.count("=") != 1:
            notes.append("line %d: one `PAD = KEY[, KEY...]` a line, please; skipped" % number)
            continue
        pad, _, names = line.partition("=")
        pad = known.get(pad.strip().lower())
        keys = [name.strip() for name in names.split(",") if name.strip()]
        if pad is None:
            notes.append("line %d: no pad input named %r; skipped" % (number, line.partition("=")[0].strip()))
        elif not keys:
            notes.append("line %d: %s has no keys; it keeps its default" % (number, pad))
        else:
            rows.append((pad, keys[0]))
    return rows, notes


def builtin_table(keymap=None):
    """(the 38 slots, notes): this project's default table, with a `VICTORY_KEYMAP` file's first key
    per pad input in place of the default. A key the movie cannot draw keeps the default, noted."""
    keys = dict(DEFAULT_KEYS)
    notes = []
    if keymap:
        rows, notes = parse_keymap(keymap)
        for pad, name in rows:
            cap = cap_for(name)
            if cap is None:
                notes.append("%s = %s: the movie has no cap for that key; it keeps %s"
                             % (pad, name, keeps(keys[pad])))
                continue
            keys[pad] = cap
    return table_for(keys), notes


# ---------------------------------------------------------------- the archive's stream


def read_stream(archive, offset, size):
    """The movie at `offset` in `archive` if it inflates to `size` bytes of GFX; a PromptMovieError if not."""

    with open(archive, "rb") as f:
        f.seek(offset)
        raw = f.read(1 << 20)
    try:
        data = zlib.decompressobj().decompress(raw, size + 1)
    except zlib.error as error:
        raise PromptMovieError("%s at %#x is not a zlib stream (%s)" % (archive, offset, error)) from None
    if len(data) != size or data[:3] not in (b"GFX", b"FWS"):
        raise PromptMovieError(
            "%s at %#x inflates to %d bytes, not a %d byte GFX movie" % (archive, offset, len(data), size)
        )
    return data


def _exports(data):
    """The `Main_Button_<N>` exports of a movie, or None when it is not one of the title's movies."""

    try:
        tags, _ = promptgfx.read_tags(data)
        return promptgfx.exports_of(tags)
    except (struct.error, ValueError, IndexError, UnicodeDecodeError):
        return None


def find_movie(archive, offset=None, size=None):
    """(offset, inflated movie) of the title's glyph movie in `archive`, read-only.

    With `offset` and `size` the stream there is read and checked. Without them the archive is
    scanned for a zlib stream that inflates to a GFX movie exporting all 38 `Main_Button_<N>`
    sprites: the table of contents is not needed (and this build's is encrypted), and the stream's
    own bytes say what it is.
    """

    if offset is not None:
        if size is None:
            raise PromptMovieError("--offset needs --size (the movie's inflated length)")
        return offset, read_stream(archive, offset, size)
    wanted = set(promptgfx.GLYPHS)
    with open(archive, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        # One pass over the archive: every 0x78 whose next byte is a zlib FLG (a stream's start).
        at = mm.find(b"x")
        while at != -1:
            if at + 1 < len(mm) and mm[at + 1] in ZLIB_FLAGS:
                data = b""
                try:
                    data = zlib.decompressobj().decompress(mm[at : at + (1 << 16)], 1 << 20)
                except zlib.error:
                    pass
                if data[:3] in (b"GFX", b"FWS") and len(data) > 4096:
                    names = _exports(data)
                    if names and set(names.values()) == wanted:
                        return at, data
            at = mm.find(b"x", at + 1)
    raise PromptMovieError(
        "%s has no zlib stream exporting the 38 input_icons.Main_Button sprites: not this title's"
        " movie, or an archive this tool does not know (pass --offset and --size)" % archive
    )


# ---------------------------------------------------------------- the meta the runtime matches on


def meta_text(place):
    """The `.meta` beside the movie: the archive's name, the stream's offset and its inflated size."""

    archive, offset, size = place
    return (
        "# Project Kalaga: the PC key and mouse prompt movie, and where this PC's\n"
        "# %s holds the title's own glyph movie. Written by `kalaga prepare`; read by\n"
        "# the runtime's modules/promptmovie.rs. Keep both files together, outside the\n"
        "# repository.\n"
        "archive = %s\n"
        "offset = %#x\n"
        "inflated = %d\n" % (archive, archive, offset, size)
    )


def parse_meta(text):
    """(archive, offset, inflated) of a meta file's text; the inverse of `meta_text`."""

    found = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key not in ("archive", "offset", "inflated"):
            raise PromptMovieError("line %d: unknown key %r" % (number, key))
        found[key] = value
    try:
        archive = found["archive"]
        offset = int(found["offset"], 0)
        size = int(found["inflated"], 10)
    except KeyError as missing:
        raise PromptMovieError("no %s = line" % missing.args[0]) from None
    except ValueError:
        raise PromptMovieError("offset or inflated is not a number") from None
    if not archive or offset < 0 or size <= 0:
        raise PromptMovieError("archive, offset and inflated must name a real stream")
    return archive, offset, size


# ---------------------------------------------------------------- building it


def build(archive, pictures=None, offset=None, size=None, keymap=None):
    """The movie built over the title's own, and the pictures it was built from.

    `pictures` is the built-in set, drawn from `builtin_table(keymap)`, unless a folder of your own
    pictures is named (see `promptpics.read_folder`). `notes` says what a key map file asked for and
    the movie could not draw.
    """

    at, base = find_movie(archive, offset, size)
    table, notes = builtin_table(keymap)
    pictures = pictures or promptpics.builtin(table)
    glyphs = promptpics.trace(pictures)
    try:
        data = promptpics.build_over(base, glyphs)
    except ValueError as error:
        raise PromptMovieError("the set does not fit the title's movie: %s" % error) from None
    if len(data) != len(base):
        raise PromptMovieError("the movie came out %d bytes, not the title's %d" % (len(data), len(base)))
    return Build((Path(archive).name, at, len(base)), base, data, pictures, notes)


def differs(data, pictures):
    """{N: share of its opaque area the built movie differs from its picture by}, drawn back."""

    placed = promptpics.read_movie(data)
    out = {}
    for n in sorted(pictures):
        w, h, rgba = pictures[n]
        canvas = promptpics.draw(placed[n], w, w // (promptpics.CANVAS + 2 * promptpics.MARGIN))
        total, _, _, opaque = promptpics.difference(canvas, rgba)
        out[n] = total / max(opaque, 1)
    return out


def write(out_dir, data, place):
    """Writes the movie and its meta into `out_dir` (each whole, before it takes its name)."""

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    movie, meta = out / MOVIE_NAME, out / META_NAME
    for path, body in ((movie, data), (meta, meta_text(place).encode("utf-8"))):
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(body)
        os.replace(tmp, path)
    return movie, meta


def prepare(archive, out_dir, keymap=None, check=True, log=print):
    """Builds the movie into `out_dir` and returns a one-line note; raises PromptMovieError."""

    if not archive or not Path(archive).is_file():
        raise PromptMovieError("no %s in the game folder" % DEFAULT_ARCHIVE)
    built = build(archive, keymap=keymap)
    for note in built.notes:
        log("prompt movie: %s" % note)
    worst = max(differs(built.data, built.pictures).values()) if check else None
    movie, _ = write(out_dir, built.data, built.place)
    room = promptpics.used(built.data, (32, 39))
    spare = promptpics.budget(built.base) - room
    note = "%d bytes beside %s (%s at %#x, %d to spare" % (
        len(built.data), movie.parent, built.place[0], built.place[1], spare)
    if worst is not None:
        note += "; worst glyph %.2f %% of its opaque area differs from its picture" % (100 * worst)
    return note + ")"


# ---------------------------------------------------------------- the command line


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--archive", help="the title's data.rpf (read-only); without it only --write-pictures")
    ap.add_argument("--out", help="the folder to write %s and its .meta into" % MOVIE_NAME)
    ap.add_argument("--offset", type=lambda v: int(v, 0), help="where the stream is (else scan for it)")
    ap.add_argument("--size", type=int, help="the stream's inflated length (with --offset)")
    ap.add_argument("--keymap", help="a VICTORY_KEYMAP file whose first keys the caps show")
    ap.add_argument("--pictures", help="a folder of your own key-cap pictures (*Main_Button_<N>.png)")
    ap.add_argument("--write-pictures", help="write the built-in pictures (this PC's key map) here as PNGs")
    ap.add_argument("--sheet", help="write a contact sheet of the movie's sprites, drawn back, here")
    ap.add_argument("--quiet", action="store_true", help="do not check the movie against its pictures")
    args = ap.parse_args(argv)
    if args.size is not None and args.offset is None:
        ap.error("--size goes with --offset")

    pictures = promptpics.read_folder(args.pictures) if args.pictures else None
    keymap = None
    if args.keymap:
        try:
            keymap = Path(args.keymap).read_text(encoding="utf-8")
        except OSError as error:
            print("prompt movie: %s" % error, file=sys.stderr)
            return 2
    if args.write_pictures:
        table, notes = builtin_table(keymap)
        for note in notes:
            print("prompt movie: %s" % note)
        pictures = pictures or promptpics.builtin(table)
        Path(args.write_pictures).mkdir(parents=True, exist_ok=True)
        for n, picture in sorted(pictures.items()):
            path = Path(args.write_pictures) / ("platform_pc.input_icons.Main_Button_%d.png" % n)
            path.write_bytes(promptpics.write_png(*picture))
        print("%d pictures in %s" % (len(pictures), args.write_pictures))
    if not args.archive:
        if not args.write_pictures:
            ap.error("give --archive (or --write-pictures)")
        return 0
    try:
        built = build(args.archive, pictures, args.offset, args.size, keymap)
    except (PromptMovieError, OSError) as error:
        print("prompt movie: %s" % error, file=sys.stderr)
        return 2
    for note in built.notes:
        print("prompt movie: %s" % note)
    took, room = promptpics.used(built.data, (32, 39)), promptpics.budget(built.base)
    print("%d bytes; shapes and sprites take %d of the %d the title's movie leaves (%d to spare)"
          % (len(built.data), took, room, room - took))
    if not args.quiet:
        shares = differs(built.data, built.pictures)
        worst = sorted(shares.items(), key=lambda kv: -kv[1])[:5]
        print("drawn back: worst glyphs %s" % ", ".join("N %d (%.2f %%)" % (n, 100 * s) for n, s in worst))
        if args.sheet:
            placed = promptpics.read_movie(built.data)
            drawn = {n: promptpics.draw(placed[n], built.pictures[n][0],
                                        built.pictures[n][0] // (promptpics.CANVAS + 2 * promptpics.MARGIN))
                     for n in built.pictures}
            size = next(iter(built.pictures.values()))[0]
            Path(args.sheet).parent.mkdir(parents=True, exist_ok=True)
            Path(args.sheet).write_bytes(promptpics.write_png(*promptpics.sheet(drawn, size)))
            print("sheet: %s" % args.sheet)
    if args.out:
        movie, meta = write(args.out, built.data, built.place)
        print("movie: %s\nmeta : %s" % (movie, meta))
    return 0


if __name__ == "__main__":
    sys.exit(main())
