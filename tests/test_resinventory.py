"""The inventory and hitch report reads a run log the way the runtime writes it."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.resinventory import correlation, parse_events, parse_inventory, report, worst

INVENTORY = (
    "2026-12-03T01:24:09Z  INFO victory_gpu::copystat: residency inventory (ours or "
    "the title's, MB on the card, touches a frame and the frames that had one): "
    "render targets 2844 MB (ours, the title's targets, 1.40 a frame, 8.5 MB a frame, in 60 % of them); "
    "textures 1411 MB (ours, the title's pixels, 0.90 a frame, 8.5 MB a frame, in 40 % of them); "
    "texture blocks 2048 MB (ours, 0.20 a frame, 8.5 MB a frame, in 12 % of them) (892 MB of them in no texel); "
    "card buffers 174 MB (ours, 0.00 a frame, 8.5 MB a frame, in 0 % of them); "
    "snapshots 309 MB (ours, in the PC's memory, 1.20 a frame, 8.5 MB a frame, in 55 % of them); "
    "texture blocks 308 MB (ours, staging, 0.60 a frame, 8.5 MB a frame, in 30 % of them); "
    "descriptors 67 MB (ours, 0.10 a frame, 8.5 MB a frame, in 9 % of them); "
    "windows 0 MB (ours, 0.00 a frame, 8.5 MB a frame, in 0 % of them); "
    "BVH arenas 0 MB (the title's, 0.00 a frame, 8.5 MB a frame, in 0 % of them); "
    "swap chain, pipelines and the title's own placed memory 1431 MB; "
    "total 6681 MB of a 6508 MB budget (over by 173 MB); "
    "12 cold host copies cut to their small levels (34 MB) since the start"
)
FRAMES = (
    "2026-12-03T01:24:09Z  INFO victory_gpu::host: frames: 2500 in the world, the last 2500 "
    "at p50 101.2 ms, p99 640.0 ms, p99.9 1300.1 ms, the longest 2100.0 ms; "
    "4 over 200 ms (1.9 s in them, 7.6 % of those frames' time); "
    "3 of the hitches had a residency event in the frame (textures 2, budget 1)"
)
HITCH = (
    "2026-12-03T01:24:09Z  WARN victory_gpu::reslog: hitch: frame 1234 waited 812 ms; "
    "since the frame before: 2 residency events: textures +64.0 MB (a block made); "
    "budget (the card's budget 6508 -> 6432 MB)"
)
HITCH_EMPTY = (
    "2026-12-03T01:24:10Z  WARN victory_gpu::reslog: hitch: frame 1240 waited 260 ms; "
    "since the frame before: 0 residency events: "
)
COLOURED = (
    "2026-12-03T01:24:09Z  WARN victory_gpu::reslog: hitch: frame 9 waited 400 ms; "
    "since the frame before: 1 residency events: BVH arenas +1.0 MB (the builder grew); "
    "\x1b[3mframe\x1b[0m\x1b[2m=\x1b[0m9 \x1b[3mms\x1b[0m\x1b[2m=\x1b[0m400 "
    "\x1b[3mevents\x1b[0m\x1b[2m=\x1b[0m1"
)
FRAME = (
    "2026-12-03T01:24:05Z  INFO victory_gpu::host: 7.2 fps, 138.4 ms/frame "
    "(35.4 preparing: copies 10.9 ms 15.3 MB; 0.0 on the GPU), 3873 draws/frame"
)
RESIDENCY = (
    "2026-12-03T01:24:06Z  INFO victory_gpu::copystat: residency, the card as the "
    "system counts it: budget 6508 MB, in use 6681 MB (over by 173 MB / 0 MB free); "
    "our blocks of textures 2048 MB"
)


def write(text: str) -> Path:
    handle = tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8", newline="\n")
    handle.write(text)
    handle.close()
    return Path(handle.name)


class InventoryTests(unittest.TestCase):
    def test_the_classes_and_their_touches_are_read(self) -> None:
        got = parse_inventory(INVENTORY)
        assert got is not None
        names = [entry["name"] for entry in got["classes"]]
        self.assertEqual(names[0], "render targets")
        self.assertIn("texture blocks", names)
        self.assertEqual(got["classes"][0]["mb"], 2844)
        self.assertEqual(got["classes"][0]["owner"], "ours, the title's targets")
        self.assertEqual(got["classes"][0]["touch"], 1.40)
        self.assertEqual(got["classes"][0]["mb_a_frame"], 8.5)
        self.assertEqual(got["classes"][0]["share"], 60)
        # A class with capitals is still a class: the BVH arenas.
        self.assertIn("BVH arenas", names)
        bvh = next(entry for entry in got["classes"] if entry["name"] == "BVH arenas")
        self.assertEqual((bvh["mb"], bvh["owner"], bvh["touch"]), (0, "the title's", 0.0))
        # The block line's empty part is kept apart from its size.
        blocks = next(entry for entry in got["classes"] if entry["name"] == "texture blocks")
        self.assertEqual(blocks["empty_mb"], 892)
        self.assertEqual(got["rest_mb"], 1431)
        self.assertEqual(got["total_mb"], 6681)
        self.assertEqual(got["budget_mb"], 6508)
        self.assertEqual(got["over_mb"], 173)
        self.assertEqual((got["cold"], got["cold_mb"]), (12, 34))

    def test_a_run_without_the_line_has_no_inventory(self) -> None:
        self.assertIsNone(parse_inventory(RESIDENCY))

    def test_the_frames_and_hitches_are_read(self) -> None:
        got = report(write("\n".join([RESIDENCY, FRAME, INVENTORY, FRAMES, HITCH, HITCH_EMPTY]) + "\n"))
        stats = got["frame_stats"]
        assert stats is not None
        self.assertEqual(stats["frames"], 2500)
        self.assertEqual((stats["p50"], stats["p99"], stats["p999"]), (101.2, 640.0, 1300.1))
        self.assertEqual((stats["hitches"], stats["threshold"]), (4, 200))
        self.assertEqual(stats["with_event"], 3)
        self.assertEqual(len(got["hitches"]), 2)
        self.assertEqual(got["hitches"][0]["ms"], 812)
        self.assertEqual(len(got["hitches"][0]["events"]), 2)
        self.assertEqual([f for f, _, _ in got["frames"]], [7.2])
        self.assertEqual(got["residency"][-1]["over"], 173)

    def test_a_coloured_line_and_its_fields_still_read(self) -> None:
        got = report(write(COLOURED + "\n"))
        self.assertEqual(
            got["hitches"][0]["events"],
            [{"class": "BVH arenas", "mb": 1.0, "what": "the builder grew"}],
        )
        self.assertEqual(correlation(got)["by_class"], {"BVH arenas": 1})

    def test_events_name_their_class_and_size(self) -> None:
        events = parse_events("textures +64.0 MB (a block made); budget (the card's budget 6508 -> 6432 MB)")
        self.assertEqual(events[0], {"class": "textures", "mb": 64.0, "what": "a block made"})
        self.assertEqual(events[1]["class"], "budget")
        self.assertEqual(events[1]["mb"], 0.0)
        # A list cut at six names still reads.
        self.assertEqual(len(parse_events("pipelines (a host pipeline made in 88 ms); ...")), 1)
        self.assertEqual(parse_events(""), [])

    def test_the_correlation_counts_hitches_per_class_and_their_time(self) -> None:
        got = report(write("\n".join([FRAMES, HITCH, HITCH_EMPTY]) + "\n"))
        corr = correlation(got)
        self.assertEqual(corr["hitches"], 2)
        self.assertEqual(corr["with_event"], 1)
        self.assertEqual(corr["ms_with_event"], 812)
        self.assertEqual(corr["ms_without"], 260)
        self.assertEqual(corr["by_class"], {"budget": 1, "textures": 1})

    def test_the_longest_hitches_come_first(self) -> None:
        got = report(write("\n".join([HITCH_EMPTY, HITCH]) + "\n"))
        self.assertEqual([h["frame"] for h in worst(got)], [1234, 1240])


if __name__ == "__main__":
    unittest.main()
